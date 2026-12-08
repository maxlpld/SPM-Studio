"""The Daily Paper in the native window: a sidebar entry (with a dot while an edition is unread) opens this window —
the editions, newest first, and one edition rendered by ``newspaper.render`` (the same layout as the web page and
the print version). Per article: Open PDF, Discuss in chat, Get full text, Star, the two ratings, quick tags and a
comment. "Prepare an edition now" and "Print this edition" are on the toolbar.

When no engine runs (the native interface owns the data folder), this module also runs the newspaper's schedule:
``NativePaper`` ticks every 30 s in a thread, and as the desktop it prints the edition itself when printing is set
to a paired desktop. It is a thin layer over ``agent_hub.newspaper`` (Qt-free), like the calendar windows over
``agent_hub.organizer``.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import threading
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)

TAGS = ('Too long', 'Too technical', 'Unclear figure explanation', 'Great pick', 'Not my field')


class NativeHooks:
    """``newspaper.job.Hooks`` for the native window (no engine)."""

    def __init__(self, core, relay: 'Relay'):
        self.core, self.relay = core, relay

    def backends(self):
        return [dict(b) for b in list(getattr(self.core, 'backends', []) or [])]

    def ai_conf(self):
        return dict(getattr(self.core, 'ai_conf', {}) or {})

    def limits(self, group):
        try:
            return self.core.limits.get(group)
        except Exception:
            return None

    def api_key(self, backend):
        from ..engine.paper import EngineHooks
        return EngineHooks.api_key(self, backend)

    def record_usage(self, row):
        usage = {k: row.get(k) for k in ('input_tokens', 'output_tokens', 'cached_tokens', 'cost_usd', 'source')
                 if row.get(k) is not None}
        self.core.ledger.record(chat='', project='', backend=row.get('backend', ''), group=row.get('group', ''),
                                account='Daily Paper', model=row.get('model', ''), usage=usage, mode='daily-paper')
        self.relay.event.emit('usage.changed', {})

    def notify(self, kind, title, text, **data):
        self.relay.notice.emit(title, text)

    def publish(self, event, **payload):
        self.relay.event.emit(event, payload)

    def client(self, contact):
        from ..newspaper import net
        return net.Client(contact)

    def now(self):
        return dt.datetime.now()

    def create_chat(self, title, summary, context):
        store = self.core.store
        project = 'research' if store.project('research') else ''
        chat = store.new_chat(project=project, title=title)
        store.add_message(chat['id'], 'assistant', 'From the Daily Paper (stored presentation, not a new summary):\n\n'
                          + summary + '\n\nExtracted text of the paper:\n\n' + context[:60000], kind='daily-paper')
        self.relay.event.emit('chat.created', {'chat': chat['id']})
        return {'chat': chat['id'], 'title': title, 'files': []}

    def chat_texts(self, projects):
        out = []
        for pid in projects:
            for c in self.core.store.chats(project=pid)[:30]:
                full = self.core.store.get_chat(c['id']) or {}
                out += [m.get('display') or m.get('content', '') for m in full.get('messages') or []
                        if m.get('role') == 'user']
        return out


class Relay(QObject):
    """Brings the newspaper's threads back to the Qt thread."""
    event = Signal(str, dict)
    notice = Signal(str, str)


class NativePaper(QObject):
    """The newspaper service of the native window, with its 30 s schedule check."""
    changed = Signal()
    openChat = Signal(str)

    def __init__(self, core, parent=None):
        super().__init__(parent)
        from ..newspaper.job import Newspaper
        self.core = core
        self.relay = Relay(self)
        self.paper = Newspaper(Path(core.root), NativeHooks(core, self.relay))
        self.relay.event.connect(self._event)
        self.relay.notice.connect(self._notice)
        self._tick_thread = None
        self.timer = QTimer(self)
        self.timer.setInterval(30_000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        QTimer.singleShot(5000, self.tick)
        self.paper.devices.announce('this-desktop', 'This computer')       # the native app is a printing desktop

    def tick(self):
        if self._tick_thread is not None and self._tick_thread.is_alive():
            return
        self.paper.devices.announce('this-desktop', 'This computer')
        self._tick_thread = threading.Thread(target=self._safe_tick, daemon=True, name='daily-paper-native')
        self._tick_thread.start()

    def _safe_tick(self):
        try:
            self.paper.tick()
        except Exception:
            pass

    def _event(self, event, payload):
        if event == 'newspaper.print':                       # this desktop is the printer
            try:
                from ..newspaper import printing
                path = self.paper.store.edition_dir(payload['edition']) / 'print.pdf'
                printing.print_file(path, self.paper.conf)
            except Exception:
                pass
        if event == 'chat.created':
            self.core.chatsChanged.emit()
            self.openChat.emit(payload.get('chat', ''))
        if event == 'usage.changed':
            self.core.usageChanged.emit()
        if event.startswith('newspaper.'):
            self.changed.emit()

    def _notice(self, title, text):
        """A desktop notification through the running organizer notifier (its tray message), if any."""
        try:
            from .organizer.notifier import ACTIVE
            if ACTIVE:
                ACTIVE[0]._tray_message(title, text)
        except Exception:
            pass

    def unread(self) -> int:
        try:
            return self.paper.store.unread()
        except Exception:
            return 0


_SERVICES: dict[int, NativePaper] = {}


def service(core) -> NativePaper:
    svc = _SERVICES.get(id(core))
    if svc is None:
        svc = _SERVICES[id(core)] = NativePaper(core)
    return svc


def actions_html(a: dict, fb: dict) -> str:
    """Links under each article (``paper:`` addresses handled by the window)."""
    key = urllib.parse.quote(a.get('key', ''))
    link = lambda action, label: f'<a href="paper:{action}/{key}">{html.escape(label)}</a>'      # noqa: E731
    parts = [link('pdf', 'Open PDF'), link('discuss', 'Discuss in chat')]
    if a.get('abstract_only'):
        parts.append(link('fulltext', 'Get full text'))
    parts.append(link('star', 'Unstar' if a.get('star') else 'Star'))
    stars = lambda kind, value: ' '.join(                                                          # noqa: E731
        f'<a href="paper:rate-{kind}-{n}/{key}">{"<b>" if value == n else ""}{n}{"</b>" if value == n else ""}</a>'
        for n in range(1, 6))
    tags = ' · '.join(f'<a href="paper:tag-{i}/{key}">{"<b>" if t in (fb.get("tags") or []) else ""}{html.escape(t)}'
                      f'{"</b>" if t in (fb.get("tags") or []) else ""}</a>' for i, t in enumerate(TAGS))
    comments = ''.join(f'<li>{html.escape(c.get("text", ""))}</li>' for c in fb.get('comments') or [])
    return (f'<p>{" · ".join(parts)}</p><p>Quality of the presentation: {stars("quality", fb.get("quality"))}<br>'
            f'Relevance to me: {stars("relevance", fb.get("relevance"))}<br>{tags}<br>'
            f'<a href="paper:comment/{key}">Add a comment…</a></p>' + (f'<ul>{comments}</ul>' if comments else ''))


class NewspaperWindow(QMainWindow):
    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self.svc = service(core)
        self.setWindowTitle('Daily Paper')
        self.setObjectName('hubNewspaper')
        self.resize(1100, 820)
        central = QWidget()
        v = QVBoxLayout(central)
        bar = QHBoxLayout()
        self.status = QLabel('')
        self.status.setObjectName('hubHint')
        bar.addWidget(self.status, 1)
        self.run_button = QPushButton('Prepare an edition now')
        self.run_button.clicked.connect(self.run)
        bar.addWidget(self.run_button)
        self.print_button = QPushButton('Print this edition')
        self.print_button.clicked.connect(self.print_edition)
        bar.addWidget(self.print_button)
        v.addLayout(bar)
        split = QSplitter()
        self.list = QListWidget()
        self.list.setObjectName('hubNewspaperList')
        self.list.currentRowChanged.connect(self._chosen)
        split.addWidget(self.list)
        self.view = QTextBrowser()
        self.view.setObjectName('hubNewspaperEdition')
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._link)
        split.addWidget(self.view)
        split.setSizes([240, 860])
        v.addWidget(split, 1)
        self.setCentralWidget(central)
        self.current = ''
        self.svc.changed.connect(self.refresh)
        self.refresh()

    # ---- editions
    def refresh(self):
        try:
            editions = self.svc.paper.editions()
            st = self.svc.paper.status()
        except Exception as exc:
            self.status.setText(f'The Daily Paper could not be read: {exc}')
            return
        self.run_button.setEnabled(not st['running'])
        prog = st.get('progress') or {}
        self.status.setText(f"Preparing: {prog.get('stage', '')}…" if st['running'] else
                            (f"Next edition: {st['next'].replace('T', ' at ')}" if st.get('next') else
                             'Turn it on in Settings › Daily Paper.' if not st.get('enabled') else ''))
        keep = self.current
        self.list.blockSignals(True)
        self.list.clear()
        for e in editions:
            label = e['date'] + (f" ({e['id'][11:]})" if len(e['id']) > 10 else '')
            label += {'ready': f" · {len(e['titles'])} paper(s)", 'failed': ' · failed'}.get(e.get('status'), ' · preparing')
            unread = not e['read'] and e.get('status') == 'ready'
            item = QListWidgetItem(label + (' · new' if unread else ''))
            if unread:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            item.setData(256, e['id'])
            item.setToolTip('\n'.join(e.get('titles') or []))
            self.list.addItem(item)
        self.list.blockSignals(False)
        ids = [e['id'] for e in editions]
        if ids:
            self.list.setCurrentRow(ids.index(keep) if keep in ids else 0)
        else:
            self.view.setHtml('<h2>No edition yet</h2><p>Set your interests in Settings › Daily Paper, then prepare '
                              'an edition.</p>')

    def _chosen(self, row):
        item = self.list.item(row)
        if item is None:
            return
        self.show_edition(item.data(256))

    def show_edition(self, eid: str):
        from ..newspaper import render
        self.current = eid
        try:
            e = self.svc.paper.edition(eid, mark_read=True)
        except KeyError:
            return
        self.print_button.setEnabled(e.get('status') == 'ready')
        if e.get('status') != 'ready':
            self.view.setHtml(f"<h2>{'This edition failed' if e.get('status') == 'failed' else 'Preparing…'}</h2>"
                              f"<p>{html.escape(e.get('error', ''))}</p>")
            return
        page = render.html_edition(e, private=True)
        for a in e.get('articles') or []:
            marker = f'<article id="a-{html.escape(a["id"])}">'
            block = page.find(marker)
            end = page.find('</article>', block)
            if block >= 0 and end >= 0:
                page = page[:end] + actions_html(a, a.get('feedback') or {}) + page[end:]
        self.view.setHtml(page)

    # ---- actions
    def _link(self, url: QUrl):
        text = url.toString()
        if text.startswith(('https://', 'http://')):
            QDesktopServices.openUrl(url)
            return
        m = re.match(r'paper:([\w-]+)/(.+)$', text)
        if not m or not self.current:
            return
        action, key = m.group(1), urllib.parse.unquote(m.group(2))
        paper, eid = self.svc.paper, self.current
        try:
            if action == 'pdf':
                found = paper.open_pdf(eid, key)
                QDesktopServices.openUrl(QUrl.fromLocalFile(found['path']) if found.get('path') else QUrl(found['url']))
                return
            if action == 'discuss':
                out = paper.discuss(eid, key)
                self.svc.openChat.emit(out.get('chat', ''))
                return
            if action == 'fulltext':
                res = paper.get_full_text(eid, key)
                QMessageBox.information(self, 'Daily Paper', 'Rewritten from the full text.' if res.get('rewritten')
                                        else res.get('reason') or 'Done.')
            elif action == 'star':
                a = paper.article(eid, key)
                paper.star(eid, key, not a.get('star'))
            elif action.startswith('rate-'):
                _r, kind, n = action.split('-')
                paper.rate(eid, key, **{kind: int(n)})
            elif action.startswith('tag-'):
                tag = TAGS[int(action.split('-')[1])]
                tags = set(paper.feedback.get(paper.article(eid, key)['id']).get('tags') or [])
                tags.symmetric_difference_update({tag})
                paper.rate(eid, key, tags=sorted(tags))
            elif action == 'comment':
                text, ok = QInputDialog.getMultiLineText(self, 'Comment', 'A comment for the writer:')
                if ok and text.strip():
                    paper.rate(eid, key, comment=text.strip())
        except Exception as exc:
            QMessageBox.warning(self, 'Daily Paper', str(exc))
        self.show_edition(eid)

    def run(self):
        try:
            self.svc.paper.start(scheduled=False)
        except RuntimeError as exc:
            QMessageBox.information(self, 'Daily Paper', str(exc))
        self.refresh()

    def print_edition(self):
        if not self.current:
            return
        try:
            res = self.svc.paper.print_edition(self.current, 'engine')
        except Exception as exc:
            QMessageBox.warning(self, 'Daily Paper', str(exc))
            return
        QMessageBox.information(self, 'Daily Paper', 'Printing.' if res.get('ok') else
                                'Not printed: ' + (res.get('output') or res.get('reason') or ''))


_WINDOWS: dict[int, NewspaperWindow] = {}


def open_paper(core, parent=None) -> NewspaperWindow:
    win = _WINDOWS.get(id(core))
    try:
        if win is not None:
            win.isVisible()
    except RuntimeError:
        win = None
    if win is None:
        win = _WINDOWS[id(core)] = NewspaperWindow(core)
        try:
            icon = parent.windowIcon() if parent is not None else None
            if icon is not None and not icon.isNull():
                win.setWindowIcon(icon)
        except (RuntimeError, AttributeError):
            pass
    win.show()
    win.raise_()
    win.activateWindow()
    return win
