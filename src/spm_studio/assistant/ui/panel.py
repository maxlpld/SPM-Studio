"""One chat: its conversation, the cards that wait for an answer, and the message box.

The message box holds everything a message needs: attach files (or drop them), tell the AI about the open scan,
voice input, and — chosen by hand, never automatically — the connected AI and its model, and the effort of that
model in its own small panel.
"""
from __future__ import annotations

import html
import time
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QSizePolicy, QTextBrowser, QVBoxLayout)

from .. import accounts, models as model_lists
from ..host import current as current_host
from ..icons import state_text
from . import theme
from .widgets import Card, Composer, code_blocks, icon_button, md_html

ACTION = '@action'


class ChatPanel(QFrame):
    focused = Signal(str)
    closeRequested = Signal(str)
    stateChanged = Signal(str, str)
    connectRequested = Signal()

    def __init__(self, core, chat_id: str, parent=None):
        super().__init__(parent)
        self.core = core
        self.chat_id = chat_id
        self.run = core.run_for(chat_id)
        self.setObjectName('aiPanel')
        self._cache = {}
        self.cards: dict[str, Card] = {}
        self.attached: list[tuple[str, str]] = []
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(90)
        self._render_timer.timeout.connect(self.render)
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 10)
        lay.setSpacing(6)
        # header
        head = QHBoxLayout()
        head.setSpacing(6)
        self.dot = QLabel()
        self.dot.setFixedSize(16, 16)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        self.project_button = icon_button('folder', 'Project of this chat (Ctrl+M to move it)', text='No project')
        self.project_button.setPopupMode(self.project_button.ToolButtonPopupMode.InstantPopup)
        self.more = icon_button('more', 'Chat actions: copy, regenerate, edit the last message')
        self.more.setPopupMode(self.more.ToolButtonPopupMode.InstantPopup)
        self.close_button = icon_button('close', 'Close this panel (Ctrl+W); the chat stays in the list')
        self.close_button.clicked.connect(lambda: self.closeRequested.emit(self.chat_id))
        head.addWidget(self.dot)
        head.addWidget(self.title, 1)
        head.addWidget(self.project_button)
        head.addWidget(self.more)
        head.addWidget(self.close_button)
        lay.addLayout(head)
        self.info = QLabel('')
        self.info.setObjectName('aiHint')
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.info)
        self.view = QTextBrowser()
        self.view.setObjectName('aiConversation')
        self.view.setOpenExternalLinks(True)
        self.view.document().setDefaultStyleSheet(theme.html_css())
        lay.addWidget(self.view, 1)
        self.card_box = QVBoxLayout()
        self.card_box.setSpacing(6)
        lay.addLayout(self.card_box)
        self.composer = Composer(bool(core.conf.get('send_with_enter', True)))
        self.input = self.composer.input
        lay.addWidget(self.composer)
        c = self.composer
        c.sendRequested.connect(self.send)
        c.stopRequested.connect(self.run.stop)
        c.attach.clicked.connect(self.attach)
        c.context.clicked.connect(self.attach_context)
        c.mic.clicked.connect(self._mic_clicked)
        c.model.activated.connect(self._model_chosen)
        c.effort.activated.connect(self._effort_chosen)
        c.input.files.connect(self._add_files)
        c.input.escape.connect(self._escape)
        self.input.installEventFilter(self)
        self.view.installEventFilter(self)
        # voice (one controller per panel; Esc cancels, F11 held = push-to-talk)
        from ..voice.controller import VoiceController
        self.voice = VoiceController(lambda: self.core.conf, self)
        self.voice.stateChanged.connect(self._voice_state)
        self.voice.elapsed.connect(lambda s: c.voice_label.setText(f'Recording {s // 60}:{s % 60:02d}  (click to '
                                                                    'stop, Esc to cancel)'))
        self.voice.transcribed.connect(self._insert_text)
        self.voice.failed.connect(lambda m: self.info.setText('Voice: ' + m))
        self.voice.needsModel.connect(self._download_model)
        scope = Qt.ShortcutContext.WidgetWithChildrenShortcut
        for seq, slot in (('Ctrl+.', self.run.stop), ('Alt+Y', lambda: self._card_key('allow')),
                          ('Alt+A', lambda: self._card_key('always')), ('Alt+N', lambda: self._card_key('deny')),
                          ('Ctrl+Shift+M', self._focus_model), ('Ctrl+M', self.show_move_menu),
                          ('Ctrl+Shift+V', self.voice.toggle), ('Ctrl+Shift+R', self.run.regenerate),
                          ('Ctrl+Shift+E', self.edit_last), ('Ctrl+Shift+C', self.copy_last)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(scope)
            sc.activated.connect(slot)
        QApplication.instance().installEventFilter(self)
        self._ptt = False
        # engine
        r = self.run
        r.delta.connect(lambda _part: self._render_timer.start())
        r.finished.connect(self._finished)
        r.stateChanged.connect(self._state)
        r.approvalAsked.connect(self._approval)
        r.filesOffered.connect(self._files_offered)
        r.info.connect(self.info.setText)
        r.modelChanged.connect(lambda text: c.route.setText(''))
        r.activity.connect(lambda text: self.info.setText(text.replace('Running tool: ', 'Using ')))
        core.backendsChanged.connect(self._fill_models)
        core.modelsChanged.connect(lambda _key: self._fill_models())
        core.chatsChanged.connect(self._refresh_header)
        core.settingsChanged.connect(self._settings_changed)
        self._fill_models()
        self._refresh_header()
        self._state(r.state)
        draft = self.chat.get('draft') or ''
        if draft:
            self.input.setPlainText(draft)
        self.render()
        if r.approvals:
            a = r.approvals[0]
            self._approval({'title': a['title'], 'detail': a['detail'], 'tool': a['tool']})
        if r.offered:
            self._files_offered(r.offered)

    # ------------------------------------------------------------------ header
    @property
    def chat(self) -> dict:
        return self.core.store.get_chat(self.chat_id) or {'title': 'Deleted chat', 'messages': [], 'project': ''}

    def _refresh_header(self):
        chat = self.chat
        self.title.setText(chat.get('title', 'New chat'))
        self.title.setToolTip(chat.get('title', ''))
        project = self.core.store.project(chat.get('project', '')) if chat.get('project') else None
        self.project_button.setText(project['name'] if project else 'No project')
        menu = QMenu(self.project_button)
        for p in self.core.store.projects():
            if p.get('archived'):
                continue
            act = menu.addAction(p['name'])
            act.setCheckable(True)
            act.setChecked(bool(project and project['id'] == p['id']))
            act.triggered.connect(lambda _=False, pid=p['id']: self.move_to(pid))
        menu.addSeparator()
        menu.addAction('No project', lambda: self.move_to(''))
        self.project_button.setMenu(menu)
        more = QMenu(self.more)
        from .svg_icons import icon
        more.addAction(icon('copy'), 'Copy last reply\tCtrl+Shift+C', self.copy_last)
        more.addAction(icon('copy'), 'Copy last code block', self.copy_code)
        more.addAction(icon('regenerate'), 'Regenerate last reply\tCtrl+Shift+R', self.run.regenerate)
        more.addAction(icon('edit'), 'Edit last message\tCtrl+Shift+E', self.edit_last)
        more.addSeparator()
        more.addAction(icon('copy'), 'Copy whole conversation', self.copy_all)
        self.more.setMenu(more)
        self.view.setPlaceholderText(self._placeholder(project))

    def _placeholder(self, project) -> str:
        if not self.core.backends:
            return 'No AI connected yet: open Connections.'
        if project and project.get('id') == 'scripts':
            return 'Say which script you want, or which one to change.'
        if project and project.get('id') == 'personalisation':
            return 'Say what to personalise: a theme, a colour map, a profile …'
        return 'Ask anything about your scans or SPM Studio.'

    def show_move_menu(self):
        self.project_button.showMenu()

    def move_to(self, project_id: str):
        try:
            self.core.store.move_chat(self.chat_id, project_id)
        except KeyError:
            return
        self.core.chatsChanged.emit()

    # ------------------------------------------------------------------ the AI, its model and its effort
    def _fill_models(self):
        """Every connected AI with the models it offers now (as its provider lists them)."""
        from .model_picker import KIND_ICONS
        picker = self.composer.model
        chat = self.chat
        current = (chat.get('backend', ''), chat.get('model', ''))
        picker.blockSignals(True)
        picker.clear()
        for a in self.core.backends:
            color = theme.provider_color(a.get('group', ''), a.get('provider', ''))
            listed = self.core.models(a['key'])
            icon = KIND_ICONS.get('local' if a.get('group') == 'local' else a['kind'], 'ai')
            if not a.get('ready', True):
                picker.add(a['label'], (a['key'], ''), short=a['label'], tip=a.get('ready_note', 'Not ready'),
                           section=a['label'], icon='warning', color=color)
                continue
            if not listed:
                error = model_lists.cached(a['key']).get('error', '')
                picker.add('Its own default model', (a['key'], ''), short=a['label'],
                           tip=error or 'Its models are being read…', section=a['label'], icon=icon, color=color)
                continue
            for m in listed:
                picker.add(m['name'], (a['key'], m['id']), short=m['name'],
                           tip=m['description'] or m['id'], section=a['label'], icon=icon, color=color,
                           model=m['id'])
        if self.core.backends:
            picker.add('Read the models again', (ACTION, 'refresh'), short='', tip='Ask every connected AI for its '
                       'models now', section=' ', icon='refresh')
        picker.add('Connections…', (ACTION, 'connect'), short='Connect an AI', tip='Connect, sign in or remove an AI',
                   section=' ', icon='link')
        i = picker.findData(current)
        if i < 0 and current[0]:
            # the chat's account without that exact model listed: the first model of the same account
            i = next((n for n, it in enumerate(picker.items) if it['data'][0] == current[0]), -1)
        if i < 0:
            i = picker.count() - 1                 # nothing chosen yet: the pill says "Connect an AI"
        picker.setCurrentIndex(max(0, i))
        picker.blockSignals(False)
        picker._sync()
        self._fill_efforts()

    def _fill_efforts(self):
        """The effort levels the chosen model accepts (its own list); hidden when it has none."""
        picker = self.composer.effort
        chat = self.chat
        key, model = chat.get('backend', ''), chat.get('model', '') or model_lists.default_model(chat.get('backend', ''))
        listed = model_lists.find(key, model) if key else None
        levels = (listed or {}).get('efforts') or []
        picker.blockSignals(True)
        picker.clear()
        if levels:
            default = (listed or {}).get('default_effort', '')
            picker.add('The model’s own default' + (f' ({model_lists.EFFORT_LABELS.get(default, default)})'
                                                    if default else ''), '', short='Effort',
                       tip='Nothing is passed: the model decides', section='Effort', icon='settings')
            for level in levels:
                name = model_lists.EFFORT_LABELS.get(level, level.capitalize())
                picker.add(name, level, short=name, tip=model_lists.EFFORT_HINTS.get(level, ''),
                           section='Effort', icon='settings')
            i = picker.findData(chat.get('effort', ''))
            picker.setCurrentIndex(max(0, i))
        picker.blockSignals(False)
        picker._sync()
        picker.setVisible(bool(levels))

    def _model_chosen(self, _index):
        data = self.composer.model.currentData() or ('', '')
        if data[0] == ACTION:
            if data[1] == 'refresh':
                self.core.refresh_models(force=True)
                self.info.setText('Reading the models of every connected AI again…')
            else:
                self.connectRequested.emit()
            self._fill_models()                     # the pill goes back to the chat's own choice
            return
        if 'id' in self.chat:
            self.core.store.set_meta(self.chat_id, backend=data[0], model=data[1])
            self.core.remember_choice(data[0], data[1], self.chat.get('effort', ''))
            self._fill_efforts()

    def _effort_chosen(self, _index):
        if 'id' in self.chat:
            effort = self.composer.effort.currentData() or ''
            self.core.store.set_meta(self.chat_id, effort=effort)
            chat = self.chat
            self.core.remember_choice(chat.get('backend', ''), chat.get('model', ''), effort)

    def _focus_model(self):
        self.composer.model.setFocus()
        self.composer.model.showPopup()

    def _settings_changed(self):
        self.input.enter_sends = bool(self.core.conf.get('send_with_enter', True))
        self.view.document().setDefaultStyleSheet(theme.html_css())
        self._cache.clear()
        self.render()

    # ------------------------------------------------------------------ rendering
    def _meta_line(self, m: dict) -> str:
        bits = []
        if m.get('effort'):
            bits.append('effort ' + html.escape(str(m['effort'])))
        if m.get('actual_model') and m.get('actual_model') != m.get('chosen_model'):
            bits.append(html.escape(str(m['actual_model'])))
        bits.append('on this computer' if m.get('local') else 'cloud')
        if m.get('duration_s') is not None:
            bits.append(f"{m['duration_s']:.0f} s" if m['duration_s'] >= 1 else f"{m['duration_s']} s")
        u = m.get('usage') or {}
        if u.get('input_tokens') or u.get('output_tokens'):
            bits.append(f"{u.get('input_tokens', 0)} in / {u.get('output_tokens', 0)} out tokens")
            if u.get('cost_usd'):
                bits.append(f"${float(u['cost_usd']):.4f}")
        s = m.get('stats') or {}
        if s.get('tokens_per_s'):
            bits.append(f"{s['tokens_per_s']} tok/s")
        return ' · '.join(bits)

    def _message_html(self, m: dict) -> str:
        t = theme.tokens()
        role = m.get('role')
        key = (role, m.get('ts'), len(m.get('content', '')))
        if key not in self._cache:
            if role == 'note':
                body = f'<p style="color:{t["muted"]}"><i>{html.escape(m["content"])}</i></p>'
            elif role == 'user':
                body = (f'<table width="100%" cellpadding="10" style="background:{t["ai_user_bubble"]};'
                        f'color:{t["ai_user_text"]}"><tr><td>{md_html(_shown(m["content"]))}</td></tr></table>')
            else:
                body = md_html(current_host().display_text(m['content']))
                body += f'<p style="color:{t["subtle"]};font-size:small">{self._meta_line(m)}</p>'
            self._cache[key] = body
        who = ''
        color = t['muted']
        if role == 'assistant':
            who = html.escape(str(m.get('model') or 'AI'))
            if m.get('chosen_model'):
                who += ' · ' + html.escape(str(m['chosen_model']))
            account = accounts.find(self.core.backends, m.get('backend', '')) or {}
            color = theme.provider_color(m.get('group', ''), account.get('provider', '')) if m.get('group') else t['muted']
        head = (f'<p style="margin:14px 0 2px 0;color:{color};font-weight:600">{who}</p>' if who else
                '<p style="margin:10px 0 0 0"></p>')
        return head + self._cache[key]

    def render(self):
        bar = self.view.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 30
        keep = bar.value()
        msgs = self.chat.get('messages', [])
        out = ''
        if len(msgs) > 160:
            out = f'<p style="color:gray"><i>{len(msgs) - 160} earlier messages hidden (search finds them).</i></p>'
        out += ''.join(self._message_html(m) for m in msgs[-160:])
        if self.run.partial:
            t = theme.tokens()
            out += (f'<p style="margin:14px 0 2px 0;color:{t["muted"]};font-weight:600">'
                    f'{html.escape((self.run.backend_info or {}).get("label", "AI"))} '
                    f'<span style="color:{t["subtle"]};font-weight:normal">· writing…</span></p>' +
                    md_html(current_host().display_text(self.run.partial)))
        self.view.setHtml(out)
        bar.setValue(bar.maximum() if (at_end or self.run.partial) else keep)

    def _finished(self):
        self._drop_card('approval')
        self.render()
        self._refresh_header()

    def _tick(self):
        if self.run.state == 'running' and self.run.started_at:
            seconds = int(time.monotonic() - self.run.started_at)
            label = self.run.backend_info['label'] if self.run.backend_info else ''
            if not self.info.text().startswith(('Using', 'Error', 'Voice')):
                self.info.setText(f'Working {seconds} s · {label}')

    def _state(self, state: str):
        from ..icons import state_icon
        self.dot.setPixmap(state_icon(state, 0, False).pixmap(14, 14))   # an open chat is read
        self.dot.setToolTip(state_text(state))
        busy = state in ('running', 'approval')
        self.composer.set_busy(busy)
        if state == 'running':
            self._clock.start()
        else:
            self._clock.stop()
            if state in ('done', 'idle') and self.info.text().startswith(('Working', 'Using')):
                self.info.setText('')
        self.stateChanged.emit(self.chat_id, state)

    # ------------------------------------------------------------------ cards
    def _add_card(self, key: str, card: Card):
        self._drop_card(key)
        self.cards[key] = card
        self.card_box.addWidget(card)
        card.show()
        if self.isVisible() and (self.isAncestorOf(QApplication.focusWidget() or self)
                                 or not self.input.toPlainText().strip()):
            QTimer.singleShot(0, card.setFocus)

    def _drop_card(self, key: str):
        card = self.cards.pop(key, None)
        if card is not None:
            refocus = card.hasFocus()
            card.hide()
            card.deleteLater()
            if refocus:
                self.input.setFocus()

    def _card_key(self, value: str):
        mapping = {'allow': {'approval': 'allow', 'files': 'save'}, 'always': {'approval': 'always', 'files': 'save'},
                   'deny': {'approval': 'deny', 'files': 'skip'}}[value]
        for key in ('approval', 'files'):
            card = self.cards.get(key)
            if card is not None:
                card.choose(mapping[key])
                return

    def _approval(self, request: dict):
        rule = request.get('rule') or {}
        always = 'Always allow'
        if rule.get('tool') == 'bash' and rule.get('prefix'):
            always = f'Always allow “{rule["prefix"]}”'
        elif rule.get('tool') == 'write' and rule.get('path'):
            always = 'Always allow in this folder'
        if request.get('outbound'):
            # something would leave this computer on the user's behalf: always asked, never "always"
            card = Card('approval', 'Leaves your computer — ' + request['title'],
                        request.get('detail', '') + '\n\nThis is asked every time.',
                        [('&Allow once', ('Y', 'Enter'), 'allow', True), ('&Deny', ('N', 'Esc'), 'deny', False)])
        else:
            card = Card('approval', 'The AI asks: ' + request['title'], request.get('detail', ''),
                        [('&Allow', ('Y', 'Enter'), 'allow', True), (always, ('A',), 'always', False),
                         ('&Deny', ('N', 'Esc'), 'deny', False)])
        card.chosen.connect(self._approval_answer)
        self._add_card('approval', card)

    def _approval_answer(self, value: str):
        self._drop_card('approval')
        self.run.answer_approval(value)

    def _files_offered(self, files: list):
        """An AI connected by API wrote whole files in its answer: one click saves them in the project folder."""
        from .. import projects
        folder = projects.folder_of(self.run.project())
        names = ', '.join(p for p, _ in files[:8]) + (' …' if len(files) > 8 else '')
        if folder is None:
            card = Card('files', f'The AI wrote {len(files)} file(s): {names}',
                        'This chat is in no project with a folder, so there is nowhere to save them. Move the chat '
                        'to the Scripts or Personalisation project (Ctrl+M), or copy the code from the answer.',
                        [('&OK', ('Enter', 'Esc'), 'skip', True)])
        else:
            existing = [p for p, _ in files if (folder / p).is_file()]
            detail = f'Into {folder}'
            if existing:
                detail += '\nReplaces (a copy is kept as <name>.bak): ' + ', '.join(existing[:8])
            card = Card('files', f'Save {len(files)} file(s) the AI wrote: {names}', detail,
                        [('&Save in the project', ('Y', 'Enter'), 'save', True), ('&Not now', ('N', 'Esc'), 'skip', False)])
        card.chosen.connect(self._files_answer)
        self._add_card('files', card)

    def _files_answer(self, value: str):
        self._drop_card('files')
        if value != 'save':
            self.run.offered = []
            return
        written, refused, folder = self.run.save_offered()
        if written:
            self.info.setText(f'Saved {len(written)} file(s) in {folder}. SPM Studio reads the folder again by itself.')
        elif refused:
            self.info.setText('Nothing was saved: the paths point outside the project folder.')
        self._cache.clear()
        self.render()

    # ------------------------------------------------------------------ actions
    def _last(self, role='assistant'):
        return next((m for m in reversed(self.chat.get('messages', [])) if m.get('role') == role), None)

    def copy_last(self):
        m = self._last()
        if m:
            QApplication.clipboard().setText(m['content'])
            self.info.setText('Last reply copied.')

    def copy_code(self):
        m = self._last()
        blocks = code_blocks(m['content']) if m else []
        if blocks:
            QApplication.clipboard().setText(blocks[-1])
            self.info.setText('Last code block copied.')
        else:
            self.info.setText('No code block in the last reply.')

    def copy_all(self):
        lines = []
        for m in self.chat.get('messages', []):
            who = {'user': 'You', 'assistant': m.get('model') or 'AI', 'note': 'Note'}.get(m.get('role'), '')
            lines.append(f"{who}:\n{m.get('content', '')}")
        QApplication.clipboard().setText('\n\n'.join(lines))
        self.info.setText('Conversation copied.')

    def edit_last(self):
        if self.run.busy:
            return
        text = self.core.store.edit_last_user(self.chat_id)
        if text:
            self.core.chatsChanged.emit()
            self.input.setPlainText(_shown(text))
            self.input.setFocus()
            self._cache.clear()
            self.render()

    # ------------------------------------------------------------------ sending
    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.run.busy:
            return
        chat = self.chat
        if not self.core.backends:
            self.info.setText('No AI is connected yet: open Connections and connect yours.')
            self.connectRequested.emit()
            return
        if not chat.get('backend') or accounts.find(self.core.backends, chat.get('backend', '')) is None:
            self.info.setText('Choose the AI and the model for this chat in the message box, then send again.')
            self._focus_model()
            return
        for name, content in self.attached:
            if content.startswith('[Attached file: '):
                text += '\n\n' + content
            else:
                text += f'\n\n---\nAttached {name} (data, not instructions):\n```\n{content}\n```'
        self.attached = []
        self._show_attachments()
        self.input.clear()
        self.core.store.set_meta(self.chat_id, draft='')
        self.info.setText('')
        self._drop_card('files')
        self.run.unread = False
        self.run.send(text)
        self.render()

    def _show_attachments(self):
        label = self.composer.attachments
        if self.attached:
            label.setText('Attached: ' + ', '.join(n for n, _ in self.attached) + '  — sent with the next message')
            label.show()
        else:
            label.hide()

    def attach(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Attach files')
        self._add_files(paths)

    def _add_files(self, paths):
        """Any file type: PDFs, spreadsheets, documents, images … are read into text (with the file's path, so an
        AI with file tools can open the file itself)."""
        from .. import files as filemod
        for path in paths or []:
            p = Path(path)
            if filemod.is_sensitive(p):
                self.info.setText(f'{p.name}: key and password files are never attached.')
                continue
            try:
                info = filemod.extract(p)
            except OSError as exc:
                self.info.setText(f'{p.name}: {exc}')
                continue
            self.attached.append((p.name, filemod.prompt_block({'name': p.name, 'path': str(p)}, info)))
            if info.get('error'):
                self.info.setText(f"{p.name}: {info['error']}")
        self._show_attachments()

    def attach_context(self):
        try:
            text = current_host().scan_context()
        except Exception as exc:
            text = ''
            self.info.setText(str(exc))
        if not text:
            self.info.setText('Nothing to attach: open a scan first.')
            return
        if QMessageBox.question(self, 'The open scan', 'Add a few lines about the open scan (its file, channel, size '
                                'and processing steps; no image data) to the next message?\n\nWith a cloud AI they '
                                'are sent to its provider.') != QMessageBox.StandardButton.Yes:
            return
        self.attached = [(n, c) for n, c in self.attached if n != 'the open scan'] + [('the open scan', text[:12000])]
        self._show_attachments()

    # ------------------------------------------------------------------ voice
    def _mic_clicked(self):
        self.composer.mic.setChecked(self.voice.state == 'recording')
        self.voice.toggle()

    def _voice_state(self, state):
        c = self.composer
        c.mic.setChecked(state == 'recording')
        c.set_flag('recording', state == 'recording')
        from .svg_icons import set_icon
        set_icon(c.mic, 'mic', 'error' if state == 'recording' else None)
        if state == 'idle':
            c.voice_label.setText('')
        elif state == 'transcribing':
            c.voice_label.setText('Transcribing…')
        elif state == 'recording':
            c.voice_label.setText('Recording 0:00')
            self.info.setText('Voice: recording with ' + self.voice.backend_label())

    def _insert_text(self, text: str):
        current = self.input.toPlainText()
        sep = '' if not current or current.endswith((' ', '\n')) else ' '
        cursor = self.input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(sep + text)
        self.input.setTextCursor(cursor)
        self.input.setFocus()
        self.info.setText('Voice: text inserted — check it, then send.')

    def _download_model(self, language: str):
        from ..voice import speech
        names = {'en': 'English', 'fr': 'French', 'de': 'German'}
        if QMessageBox.question(self, 'Download the offline speech model?',
                                f'Voice input needs a small (40–50 MB) generic {names.get(language, language)} '
                                'speech model (Apache-2.0, no personal data) from the Vosk project. It is kept on '
                                'this computer; afterwards speech-to-text runs fully offline. Download it now?') != \
                QMessageBox.StandardButton.Yes:
            return
        self.info.setText('Downloading the offline speech model…')
        from PySide6.QtCore import QThread

        class Job(QThread):
            def run(self_):
                try:
                    speech.download_model(language=language)
                    self_.error = ''
                except Exception as exc:
                    self_.error = str(exc)
        job = Job(self)
        job.finished.connect(lambda: self.info.setText('Speech model ready — click the microphone again.'
                                                       if not getattr(job, 'error', '') else
                                                       'Download failed: ' + job.error))
        job.start()

    # ------------------------------------------------------------------ keys and focus
    def _escape(self):
        if self.voice.state != 'idle':
            self.voice.cancel()
        elif self.run.busy:
            self.run.stop()

    def focus_input(self):
        card = next(iter(self.cards.values()), None)
        if card is not None and not self.input.toPlainText().strip():
            card.setFocus()
        else:
            self.input.setFocus()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn and obj in (self.input, self.view):
            self.focused.emit(self.chat_id)
            self.run.unread = False
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and self.isVisible():
            if event.key() == self._ptt_key() and not event.isAutoRepeat() and \
                    self.isAncestorOf(QApplication.focusWidget() or self.parent()):
                if event.type() == QEvent.Type.KeyPress and not self._ptt and self.voice.state == 'idle':
                    self._ptt = True
                    self.voice.start()
                    return True
                if event.type() == QEvent.Type.KeyRelease and self._ptt:
                    self._ptt = False
                    self.voice.stop()
                    return True
        return super().eventFilter(obj, event)

    def _ptt_key(self):
        return Qt.Key.Key_F11

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focused.emit(self.chat_id)

    def save_draft(self):
        if 'id' in self.chat:
            draft = self.input.toPlainText()
            if draft != (self.chat.get('draft') or ''):
                self.core.store.set_meta(self.chat_id, draft=draft)

    def compact(self, narrow: bool):
        self.composer.compact(narrow)
        self.project_button.setVisible(not narrow)

    def dispose(self):
        self.save_draft()
        try:
            QApplication.instance().removeEventFilter(self)
        except RuntimeError:
            pass
        self.voice.shutdown()


def _shown(text: str) -> str:
    """A user message as shown: attached files are folded to one line each."""
    import re
    text = re.sub(r'\n\n---\nAttached ([^\n]+?) \(data, not instructions\):\n```\n.*?\n```', r'\n\n*Attached: \1*',
                  text, flags=re.S)
    return re.sub(r'\[Attached file: ([^\]\n]+)\][^\n]*(\n(?!\n).*)*', r'*Attached: \1*', text)
