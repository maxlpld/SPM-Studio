"""The two dialogs of the AI panel: **Connections** (connect, sign in or remove an AI; a few options) and a
project's settings (its name, what the AI is told in it, its folder)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .. import accounts, models as model_lists
from . import theme


def _title(text: str) -> QLabel:
    label = QLabel(text)
    f = label.font()
    f.setBold(True)
    label.setFont(f)
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName('aiHint')
    label.setWordWrap(True)
    return label


def _line() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setObjectName('aiRule')
    return line


class ConnectionsDialog(QDialog):
    """Connect your own AI — three ways, nothing else: signed in with the browser, a cloud AI with an API key, a
    local AI with an API on this computer. Several can be connected at once."""

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self.setWindowTitle('Connections')
        self.setObjectName('aiConnections')
        self.resize(620, 720)
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.lay.setSpacing(8)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # ---- what is connected
        self.lay.addWidget(_title('Connected'))
        self.connected_box = QVBoxLayout()
        self.connected_box.setSpacing(4)
        self.lay.addLayout(self.connected_box)
        self.lay.addWidget(_line())

        # ---- 1. signed in with the browser
        self.lay.addWidget(_title('Sign in with your browser'))
        self.lay.addWidget(_hint('Uses your own account (your subscription). The provider’s command-line program '
                                 'on this computer does the sign-in and keeps it; SPM Studio never sees it. This AI '
                                 'can read and change the files of the project a chat is in.'))
        self.browser_rows = {}
        for key, meta in accounts.BROWSER.items():
            row = QHBoxLayout()
            name = QLabel(meta['label'])
            name.setMinimumWidth(90)
            status = QLabel('')
            status.setObjectName('aiMeta')
            status.setWordWrap(True)
            button = QPushButton('Connect')
            button.setAccessibleName(f'Connect {meta["label"]}')
            button.clicked.connect(lambda _=False, k=key: self.connect_browser(k))
            row.addWidget(name)
            row.addWidget(status, 1)
            row.addWidget(button)
            self.lay.addLayout(row)
            self.browser_rows[key] = (status, button)
        again = QPushButton('Check again')
        again.setToolTip('After the sign-in in the terminal window: look again')
        again.clicked.connect(self.refresh)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(again)
        self.lay.addLayout(row)
        self.lay.addWidget(_line())

        # ---- 2. a cloud AI with an API key
        self.lay.addWidget(_title('A cloud AI with an API key'))
        self.lay.addWidget(_hint('The key is kept in the system keyring (a private file of your account when this '
                                 'computer has none). Use is billed by the provider. This AI answers in the chat; a '
                                 'file it writes is saved after your click.'))
        form = QFormLayout()
        self.api_provider = QComboBox()
        for pid, meta in accounts.PROVIDERS.items():
            if meta['kind'] == 'api':
                self.api_provider.addItem(meta['label'], pid)
        self.api_provider.currentIndexChanged.connect(self._api_provider_changed)
        self.api_base = QLineEdit()
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText('paste the key')
        form.addRow('Provider', self.api_provider)
        form.addRow('Address', self.api_base)
        form.addRow('API key', self.api_key)
        self.lay.addLayout(form)
        add_api = QPushButton('Connect')
        add_api.setAccessibleName('Connect the API key')
        add_api.clicked.connect(lambda: self.add_connection(self.api_provider.currentData(), self.api_base.text(),
                                                            self.api_key.text()))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(add_api)
        self.lay.addLayout(row)
        self.lay.addWidget(_line())

        # ---- 3. a local AI with an API
        self.lay.addWidget(_title('A local AI on this computer'))
        self.lay.addWidget(_hint('A model server that runs here and answers at an address. Nothing leaves the '
                                 'computer.'))
        form = QFormLayout()
        self.local_provider = QComboBox()
        for pid, meta in accounts.PROVIDERS.items():
            if meta['kind'] == 'local':
                self.local_provider.addItem(meta['label'], pid)
        self.local_provider.currentIndexChanged.connect(self._local_provider_changed)
        self.local_base = QLineEdit()
        form.addRow('Program', self.local_provider)
        form.addRow('Address', self.local_base)
        self.lay.addLayout(form)
        add_local = QPushButton('Connect')
        add_local.setAccessibleName('Connect the local AI')
        add_local.clicked.connect(lambda: self.add_connection(self.local_provider.currentData(),
                                                              self.local_base.text(), ''))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(add_local)
        self.lay.addLayout(row)
        self.lay.addWidget(_line())

        # ---- options
        self.lay.addWidget(_title('Options'))
        conf = core.conf
        self.opt_rings = QCheckBox('Show the use of each account (5-hour and weekly rings) under the chat list')
        self.opt_rings.setChecked(bool(conf.get('usage_rings', True)))
        self.opt_refresh = QCheckBox('Read them again when the panel opens (for Claude: one tiny request)')
        self.opt_refresh.setChecked(bool(conf.get('usage_auto_refresh', True)))
        self.opt_enter = QCheckBox('Enter sends the message (Shift+Enter: new line)')
        self.opt_enter.setChecked(bool(conf.get('send_with_enter', True)))
        self.voice_language = QComboBox()
        for code, name in (('en', 'English'), ('fr', 'French'), ('de', 'German')):
            self.voice_language.addItem(name, code)
        self.voice_language.setCurrentIndex(max(0, self.voice_language.findData(conf.get('voice_language', 'en'))))
        for box in (self.opt_rings, self.opt_refresh, self.opt_enter):
            self.lay.addWidget(box)
        row = QHBoxLayout()
        row.addWidget(QLabel('Language of the voice input (works offline)'))
        row.addWidget(self.voice_language)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.lay.addStretch(1)

        self.message = _hint('')
        outer.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        buttons.accepted.connect(self.accept)
        outer.addWidget(buttons)
        self.setStyleSheet(theme.settings_stylesheet())
        self._api_provider_changed()
        self._local_provider_changed()
        self.refresh()

    # ---- state
    def _api_provider_changed(self, *_):
        meta = accounts.PROVIDERS.get(self.api_provider.currentData() or '', {})
        self.api_base.setText(meta.get('base', ''))
        self.api_base.setPlaceholderText('https://…/v1')

    def _local_provider_changed(self, *_):
        meta = accounts.PROVIDERS.get(self.local_provider.currentData() or '', {})
        self.local_base.setText(meta.get('base', ''))

    def say(self, text: str):
        self.message.setText(text)

    def refresh(self):
        """Looks again at what is installed, signed in and connected."""
        self.core.refresh_backends()
        while self.connected_box.count():
            item = self.connected_box.takeAt(0)
            if item.layout():
                while item.layout().count():
                    w = item.layout().takeAt(0).widget()
                    if w is not None:
                        w.deleteLater()
            elif item.widget():
                item.widget().deleteLater()
        if not self.core.backends:
            self.connected_box.addWidget(_hint('Nothing yet. Connect one below.'))
        for a in self.core.backends:
            row = QHBoxLayout()
            name = QLabel(a['label'])
            f = name.font()
            f.setBold(True)
            name.setFont(f)
            listed = self.core.models(a['key'])
            if not a.get('ready', True):
                state = a.get('ready_note') or 'Not ready'
            elif listed:
                state = f"{len(listed)} model{'s' if len(listed) != 1 else ''}: " + ', '.join(m['name'] for m in listed[:5]) + \
                    (' …' if len(listed) > 5 else '')
            else:
                state = model_lists.cached(a['key']).get('error') or 'Reading its models…'
            info = QLabel(state)
            info.setObjectName('aiMeta')
            info.setWordWrap(True)
            remove = QPushButton('Disconnect' if a['section'] == 'browser' else 'Remove')
            remove.setAccessibleName(f"Remove {a['label']}")
            remove.clicked.connect(lambda _=False, key=a['key']: self.remove(key))
            row.addWidget(name)
            row.addWidget(info, 1)
            row.addWidget(remove)
            self.connected_box.addLayout(row)
        for key, (status, button) in self.browser_rows.items():
            state = accounts.browser_state(key)
            wanted = (self.core.conf.get('browser') or {}).get(key)
            connected = accounts.find(self.core.backends, key) is not None
            if not state['installed']:
                status.setText('Its command-line program is not on this computer yet.')
                button.setText('Install…')
            elif not state['signed_in']:
                status.setText('Installed; not signed in yet.')
                button.setText('Sign in…')
            elif connected:
                status.setText('Connected.')
                button.setText('Sign in again…')
            else:
                status.setText('Signed in on this computer' + ('; disconnected here.' if wanted is False else '.'))
                button.setText('Connect')

    # ---- actions
    def connect_browser(self, key: str):
        meta = accounts.BROWSER[key]
        state = accounts.browser_state(key)
        conf = dict(self.core.conf)
        browser = dict(conf.get('browser') or {})
        if not state['installed']:
            command = accounts.install_command(key)
            answer = QMessageBox.question(
                self, f'Connect {meta["label"]}',
                f'{meta["label"]} is used through its provider’s own command-line program, which is not on this '
                f'computer yet.\n\nInstall it now? A terminal window opens and runs the provider’s installer:\n\n'
                f'{command}\n\nWhen it has finished, click Connect again.')
            if answer != QMessageBox.StandardButton.Yes:
                return
            failed = accounts.open_in_terminal('install-' + key, [], f'Installing the {meta["label"]} program',
                                               shell_line=command)
            self.say(f'Run this in a terminal: {failed}' if failed else
                     'The installer runs in the terminal window. When it has finished, click Connect again.')
            return
        if not state['signed_in'] or accounts.find(self.core.backends, key) is not None:
            argv = accounts.signin_argv(key, state['installed'])
            failed = accounts.open_in_terminal('sign-in-' + key, argv,
                                               f'Sign in to {meta["label"]}: your browser opens. Come back here '
                                               'when it says you are signed in.')
            browser[key] = True
            conf['browser'] = browser
            self.core.save_settings(conf)
            self.say(f'Run this in a terminal: {failed}' if failed else
                     'Finish the sign-in in the terminal window and your browser, then click “Check again”.')
            QTimer.singleShot(4000, self.refresh)
            return
        browser[key] = True
        conf['browser'] = browser
        self.core.save_settings(conf)
        self.refresh()
        self.say(f'{meta["label"]} is connected. Its models are being read.')

    def add_connection(self, provider: str, base: str, key: str):
        conf = dict(self.core.conf)
        try:
            conn = accounts.add_connection(conf, provider, base=base, key=key)
        except ValueError as exc:
            self.say(str(exc))
            return
        self.core.conf['connections'] = conf['connections']
        self.core.refresh_backends()
        account = accounts.find(self.core.backends, 'conn:' + conn['id'])
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            found = model_lists.refresh(account) if account else {'models': [], 'error': 'not added'}
        finally:
            QApplication.restoreOverrideCursor()
        if not found.get('models'):
            accounts.remove_connection(conf, conn['id'])
            self.core.conf['connections'] = conf['connections']
            self.refresh()
            self.say('Not connected: the address did not list its models (' +
                     (found.get('error') or 'no answer') + '). Check the address' +
                     (' and the key' if key else ' and that the program is running') + '.')
            return
        self.api_key.clear()
        self.core.modelsChanged.emit(account['key'])
        self.refresh()
        self.say(f"{account['label']} is connected: {len(found['models'])} models. Choose one in the message box "
                 'of a chat.')

    def remove(self, key: str):
        conf = dict(self.core.conf)
        if key in accounts.BROWSER:
            browser = dict(conf.get('browser') or {})
            browser[key] = False
            conf['browser'] = browser
            self.core.save_settings(conf)
            self.say('Disconnected here. The sign-in itself stays with its program on this computer.')
        else:
            accounts.remove_connection(conf, key.partition(':')[2])
            self.core.conf['connections'] = conf['connections']
            self.say('Removed, with its key.')
        self.refresh()

    def accept(self):
        conf = dict(self.core.conf)
        conf.update(usage_rings=self.opt_rings.isChecked(), usage_auto_refresh=self.opt_refresh.isChecked(),
                    send_with_enter=self.opt_enter.isChecked(), voice_language=self.voice_language.currentData())
        self.core.save_settings(conf)
        super().accept()

    def reject(self):
        self.accept()


class ProjectDialog(QDialog):
    """A project: its name, what the AI is told in every chat of it, and (optional) the folder it works in."""

    def __init__(self, core, project: dict | None, parent=None):
        super().__init__(parent)
        self.core = core
        self.project = project
        builtin = bool(project and project.get('builtin'))
        self.setWindowTitle('Project' if project else 'New project')
        self.resize(520, 420)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit((project or {}).get('name', ''))
        self.name.setPlaceholderText('For example: KPFM on graphene')
        form.addRow('Name', self.name)
        lay.addLayout(form)
        lay.addWidget(QLabel('What the AI should know in this project'))
        self.instructions = QPlainTextEdit((project or {}).get('instructions', ''))
        self.instructions.setPlaceholderText('The context, how you like the answers, what never to do …')
        lay.addWidget(self.instructions, 1)
        row = QHBoxLayout()
        self.folder = QLineEdit((project or {}).get('folder', '') if not builtin else '')
        self.folder.setPlaceholderText('No folder: the AI only talks')
        choose = QPushButton('Choose…')
        choose.clicked.connect(self._choose)
        row.addWidget(QLabel('Folder'))
        row.addWidget(self.folder, 1)
        row.addWidget(choose)
        lay.addLayout(row)
        if builtin:
            from .. import projects
            self.folder.setText(str(projects.folder_of(project) or ''))
            self.folder.setReadOnly(True)
            choose.hide()
            lay.addWidget(_hint('A built-in project: its folder is SPM Studio’s own, and the AI is also given the '
                                'guide of that folder.'))
        else:
            lay.addWidget(_hint('With a folder, an AI signed in with the browser can read and change the files in '
                                'it, and an AI connected by API can save the files it writes there after your click.'))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.setStyleSheet(theme.settings_stylesheet())

    def _choose(self):
        start = self.folder.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, 'Folder of the project', start)
        if chosen:
            self.folder.setText(chosen)

    def _save(self):
        name = self.name.text().strip()
        folder = self.folder.text().strip()
        builtin = bool(self.project and self.project.get('builtin'))
        if folder and not builtin and not Path(folder).expanduser().is_dir():
            QMessageBox.warning(self, 'Project', 'This folder does not exist.')
            return
        try:
            if self.project is None:
                self.core.store.add_project(name, self.instructions.toPlainText().strip(), folder)
            else:
                fields = {'name': name, 'instructions': self.instructions.toPlainText().strip()}
                if not builtin:
                    fields['folder'] = folder
                self.core.store.update_project(self.project['id'], **fields)
        except ValueError as exc:
            QMessageBox.warning(self, 'Project', str(exc))
            return
        self.accept()
