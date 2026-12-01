"""Settings › Skills (native): add a skill from whatever was copied, check it in a preview card, manage the
installed ones.

* "Add a skill": one field for a GitHub address, ``owner/repo``, an install command (``npx skills add …``,
  ``/plugin marketplace add …``; only read, never run) or a pasted ``SKILL.md``; "Import file" (.zip / .skill),
  "Import folder", or drop a zip or folder on the page.
* The preview card shows the name, description, source, every file (scripts marked), the commit or content hash
  it is pinned to and which agents get it; a repository with several skills shows a checklist. Install / Cancel.
* Installed skills: name, one-line description, source, an enable switch, "Check for update" (shows the card
  again before anything changes) and Remove (asks first).

The same card is used when a chat asks to install a skill (``SkillPreviewDialog``).
"""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from .collapsible import mnemonic_safe
from .svg_icons import icon as line_icon


class _Work(QThread):
    done = Signal(object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as exc:                 # shown to the user as a sentence
            self.done.emit(exc)


def _label(text: str, name: str = '', rich: bool = False) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
    if name:
        lab.setObjectName(name)
    return lab


def _button(text: str, icon_name: str = '', primary: bool = False, tip: str = '') -> QPushButton:
    b = QPushButton(mnemonic_safe(text))
    if icon_name:
        b.setIcon(line_icon(icon_name))
        b.setIconSize(QSize(16, 16))
    if primary:
        b.setProperty('primary', True)
    if tip:
        b.setToolTip(tip)
    return b


class SkillPreview(QFrame):
    """The preview card of one fetched source. ``finished(result | None)``: installed (result) or cancelled."""
    finished = Signal(object)

    def __init__(self, library, card: dict, parent=None):
        super().__init__(parent)
        self.library = library
        self.card = card
        self.setObjectName('hubCard')
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        skills = card.get('skills') or []
        if card.get('kind') == 'skill' and len(skills) == 1:
            title = skills[0]['name']
            desc = skills[0].get('description') or 'No description in its SKILL.md.'
        elif card.get('kind') == 'skill':
            title = f'{len(skills)} skills'
            desc = 'This repository has several skills: tick the ones to install.'
        elif card.get('kind') == 'mcp':
            title = (card.get('mcp') or {}).get('name') or 'Tool server'
            desc = 'A tool server (MCP). It is added switched off; you switch it on yourself.'
        else:
            title = 'A repository without skills'
            desc = 'It is cloned into your repositories folder; nothing is linked into the agents.'
        head = _label(title, 'hubCardTitle')
        v.addWidget(head)
        v.addWidget(_label(desc))
        facts = [('Source', card.get('origin') or card.get('source', '')),
                 ('Pinned to', card.get('pin', '')),
                 ('Agents that get it', ', '.join(card.get('agents') or []) or
                  'none found on this computer yet (it is linked when Claude Code, Codex or Pi is installed)')]
        if card.get('command'):
            facts.append(('From the command', f"\"{card['command']}\" was read, not run: Agent Hub installs the "
                                              'same files itself.'))
        if card.get('update'):
            facts.append(('Update', 'A skill with this name is installed: installing replaces it.'))
        for name, value in facts:
            row = _label(f'<span style="font-weight:600">{html.escape(name)}:</span> {html.escape(str(value))}',
                         rich=True)
            row.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v.addWidget(row)
        missing = card.get('requested_missing') or []
        if missing:
            v.addWidget(_label('Not found in this source: ' + ', '.join(missing) + '. Pick from the list below.',
                               'hubError'))
        self.choices = {}
        if card.get('kind') == 'skill' and len(skills) > 1:
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(4)
            for s in skills:
                check = QCheckBox(mnemonic_safe(s['name'] + (f" — {s['description']}" if s.get('description') else '')))
                check.setChecked(bool(s.get('selected', True)))
                check.toggled.connect(self._sync)
                bl.addWidget(check)
                self.choices[s['name']] = check
            v.addWidget(box)
        files = card.get('files') or []
        scripts = set(card.get('scripts') or [])
        v.addWidget(_label(f"Files ({card.get('file_count', len(files))})"
                           + (f" — {len(scripts)} script{'s' if len(scripts) != 1 else ''}, marked below: read "
                              'them before installing' if scripts else ' — no scripts'), 'hubHint'))
        self.file_list = QListWidget()
        self.file_list.setObjectName('hubFileList')
        for f in files:
            size = f.get('size', 0)
            text = f"{f['path']}   {size:,} bytes" + ('   script' if f.get('script') else '')
            item = QListWidgetItem(line_icon('warning' if f.get('script') else 'prompt'), text)
            if f.get('script'):
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setToolTip('A script: it can run on your computer when an agent uses the skill.')
            self.file_list.addItem(item)
        self.file_list.setMaximumHeight(min(220, 26 * max(2, len(files)) + 8))
        v.addWidget(self.file_list)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel = _button('Cancel')
        self.cancel.clicked.connect(self._cancel)
        self.install = _button('Install', 'download', primary=True)
        self.install.clicked.connect(self._install)
        row.addWidget(self.cancel)
        row.addWidget(self.install)
        v.addLayout(row)
        self.status = _label('', 'hubHint')
        self.status.hide()
        v.addWidget(self.status)
        self._sync()

    def selected(self) -> list[str] | None:
        if not self.choices:
            return None
        return [name for name, check in self.choices.items() if check.isChecked()]

    def _sync(self, *_):
        chosen = self.selected()
        self.install.setEnabled(chosen is None or bool(chosen))
        if chosen is not None:
            self.install.setText(f'Install {len(chosen)}' if len(chosen) != 1 else 'Install 1')

    def _cancel(self):
        try:
            self.library.reject(self.card['id'])
        finally:
            self.finished.emit(None)

    def _install(self):
        self.install.setEnabled(False)
        self.cancel.setEnabled(False)
        try:
            result = self.library.approve(self.card['id'], self.card['hash'], self.selected())
        except Exception as exc:
            self.status.setText('Not installed: ' + str(exc))
            self.status.setObjectName('hubError')
            self.status.show()
            self.cancel.setEnabled(True)
            return
        self.finished.emit(result)


class SkillPreviewDialog(QDialog):
    """The preview card in its own window (a chat asked to install a skill)."""

    def __init__(self, library, card: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Install a skill')
        self.result_ = None
        v = QVBoxLayout(self)
        self.preview = SkillPreview(library, card, self)
        self.preview.finished.connect(self._done)
        v.addWidget(self.preview)
        self.resize(560, 520)

    def _done(self, result):
        self.result_ = result
        self.accept() if result is not None else self.reject()


class SkillsPage(QWidget):
    """``SkillsPage(core)``; ``core.skill_library()`` does the work (the web interface uses the same library)."""

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self.library = core.skill_library()
        self.works = []
        self.setAcceptDrops(True)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        title = _label('Add a skill', 'hubSectionTitle')
        v.addWidget(title)
        v.addWidget(_label('Paste what the skills website gives you: a GitHub address, owner/repo, an install '
                           'command such as "npx skills add …" (read, never run), or the text of a SKILL.md. You see '
                           'what it contains before anything is installed.', 'hubHint'))
        self.input = QPlainTextEdit()
        self.input.setObjectName('hubSkillInput')
        self.input.setPlaceholderText('https://github.com/owner/repo  ·  owner/repo  ·  npx skills add owner/repo '
                                      '--skill name  ·  /plugin marketplace add owner/repo  ·  a pasted SKILL.md')
        self.input.setTabChangesFocus(True)
        self.input.setFixedHeight(self.input.fontMetrics().lineSpacing() * 3 + 18)
        self.input.setAccessibleName('Add a skill')
        v.addWidget(self.input)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.add_btn = _button('Preview', 'search', primary=True, tip='Fetch it and show what it contains')
        self.add_btn.clicked.connect(self._from_input)
        self.file_btn = _button('Import file', 'import', tip='A .zip or .skill file')
        self.file_btn.clicked.connect(self._from_file)
        self.folder_btn = _button('Import folder', 'folder', tip='A folder with a SKILL.md')
        self.folder_btn.clicked.connect(self._from_folder)
        row.addWidget(self.add_btn)
        row.addWidget(self.file_btn)
        row.addWidget(self.folder_btn)
        row.addStretch(1)
        drop = _label('or drop a .zip or a folder here', 'hubHint')
        row.addWidget(drop)
        v.addLayout(row)
        self.status = _label('', 'hubHint')
        self.status.hide()
        v.addWidget(self.status)
        self.preview_box = QVBoxLayout()
        v.addLayout(self.preview_box)
        v.addSpacing(6)
        v.addWidget(_label('Installed skills', 'hubSectionTitle'))
        v.addWidget(_label('Each enabled skill is linked into Claude Code, Codex and Pi; chat-only models get its '
                           'instructions when a message matches it.', 'hubHint'))
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(0)
        v.addLayout(self.list_box)
        self.fill()
        try:
            core.skillsChanged.connect(self._changed)
        except (AttributeError, RuntimeError):
            pass

    # ---- sources
    def _set_status(self, text: str, error: bool = False):
        self.status.setText(text)
        self.status.setObjectName('hubError' if error else 'hubHint')
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setVisible(bool(text))

    def _run(self, fn, what: str):
        self._set_status(what)
        for b in (self.add_btn, self.file_btn, self.folder_btn):
            b.setEnabled(False)
        work = _Work(fn, self.core)
        work.done.connect(self._fetched)
        work.finished.connect(work.deleteLater)
        self.works.append(work)
        work.start()

    def _from_input(self):
        text = self.input.toPlainText().strip()
        if not text:
            self._set_status('Paste a GitHub address, owner/repo, an install command or a SKILL.md first.', True)
            return
        from ..skill_input import parse
        try:
            found = parse(text)                    # checked here first: a clear sentence without waiting
        except ValueError as exc:
            self._set_status(str(exc), True)
            return
        self._run(lambda: self.library.prepare_input(text), 'Fetching ' + (found['source'] if found['kind'] !=
                                                                          'text' else 'the pasted SKILL.md') + '…')

    def _from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import a skill', str(Path.home()), 'Skills (*.zip *.skill)')
        if path:
            self.add_path(path)

    def _from_folder(self):
        path = QFileDialog.getExistingDirectory(self, 'Import a skill folder', str(Path.home()))
        if path:
            self.add_path(path)

    def add_path(self, path: str):
        self._run(lambda: self.library.prepare(str(path)), f'Reading {Path(path).name}…')

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if urls and all(u.isLocalFile() and (Path(u.toLocalFile()).is_dir() or
                                             u.toLocalFile().lower().endswith(('.zip', '.skill'))) for u in urls):
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            self.add_path(urls[0].toLocalFile())
            event.acceptProposedAction()

    def _fetched(self, card):
        try:
            for b in (self.add_btn, self.file_btn, self.folder_btn):
                b.setEnabled(True)
        except RuntimeError:                       # the settings window was closed meanwhile
            return
        if isinstance(card, Exception):
            self._set_status('Could not read it: ' + str(card), True)
            return
        self._set_status('')
        self.show_card(card)

    def show_card(self, card: dict):
        while self.preview_box.count():
            w = self.preview_box.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        preview = SkillPreview(self.library, card, self)
        preview.finished.connect(self._installed)
        self.preview_box.addWidget(preview)
        self.preview = preview

    def _installed(self, result):
        preview = getattr(self, 'preview', None)
        if preview is not None:
            preview.deleteLater()
            self.preview = None
        if result is None:
            self._set_status('Cancelled: nothing was installed.')
            return
        names = result.get('installed') or [result.get('mcp') or result.get('repo') or '']
        self._set_status('Installed: ' + ', '.join(n for n in names if n) + '.')
        self.input.clear()
        self.fill()

    # ---- installed list
    def _changed(self, kind: str):
        if kind == 'skills.changed':
            try:
                self.fill()
            except RuntimeError:
                pass

    def fill(self):
        while self.list_box.count():
            w = self.list_box.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.rows = {}
        skills = self.library.list()
        if not skills:
            self.list_box.addWidget(_label('No skill installed yet.', 'hubHint'))
            return
        for meta in skills:
            self.list_box.addWidget(self._row(meta))

    def _row(self, meta: dict) -> QWidget:
        row = QFrame()
        row.setObjectName('hubListRow')
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(line_icon('skill').pixmap(18, 18))
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        h.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(_label(meta['name'], 'hubRowTitle'))
        desc = (meta.get('description') or '').strip().splitlines()[0] if meta.get('description') else ''
        if desc:
            d = _label(desc if len(desc) <= 160 else desc[:157] + '…')
            d.setToolTip(meta.get('description', ''))
            text.addWidget(d)
        src = meta.get('origin') or meta.get('source') or ''
        pin = meta.get('pin') or (f"commit {meta['commit'][:12]}" if meta.get('commit') else '')
        text.addWidget(_label(src + (f'  ·  {pin}' if pin else ''), 'hubHint'))
        h.addLayout(text, 1)
        switch = QCheckBox('Enabled')
        switch.setChecked(bool(meta.get('enabled', True)))
        switch.setToolTip('Off: the skill stays installed but no agent gets it.')
        switch.toggled.connect(lambda on, n=meta['name']: self._enable(n, on))
        update = _button('Check for update', 'refresh', tip='Fetch the source again; you see the changes before '
                                                            'anything is replaced.')
        update.clicked.connect(lambda _=False, n=meta['name']: self._update(n))
        remove = _button('Remove', 'trash')
        remove.clicked.connect(lambda _=False, n=meta['name']: self._remove(n))
        for w in (switch, update, remove):
            h.addWidget(w, 0, Qt.AlignmentFlag.AlignTop)
        row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.rows[meta['name']] = {'enabled': switch, 'update': update, 'remove': remove}
        return row

    def _enable(self, name: str, on: bool):
        try:
            self.library.set_enabled(name, on)
        except KeyError:
            self.fill()

    def _update(self, name: str):
        def done(card):
            if isinstance(card, Exception):
                self._set_status(f'Could not check {name}: {card}', True)
            elif card is None:
                self._set_status(f'{name} is up to date.')
            elif card.get('changed_locally'):
                self._set_status(f'{name} was changed on this computer since it was installed; the source has '
                                 'not changed.')
            else:
                self._set_status(f'A new version of {name} is available: check it below before updating.')
                self.show_card(card)
        self._set_status(f'Checking {name}…')
        work = _Work(lambda: self.library.check_update(name), self.core)
        work.done.connect(lambda r: _alive(self, done, r))
        work.finished.connect(work.deleteLater)
        self.works.append(work)
        work.start()

    def _remove(self, name: str):
        ask = QMessageBox.question(self, 'Remove skill', f'Remove the skill "{name}"? It is unlinked from every '
                                   'agent and deleted from the library.')
        if ask == QMessageBox.StandardButton.Yes:
            try:
                self.library.uninstall(name)
            except KeyError:
                pass
            self._set_status(f'Removed {name}.')
            self.fill()


def _alive(widget, fn, *args):
    try:
        widget.objectName()
    except RuntimeError:
        return
    fn(*args)
