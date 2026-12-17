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


class KeyPageDialog(QDialog):
    """Two steps, no terminal: the provider's page opens in the browser (sign in, create a key), then paste."""

    def __init__(self, provider: str, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        meta = accounts.PROVIDERS[provider]
        self.setWindowTitle(f'Connect {meta["label"]}')
        self.resize(500, 220)
        url = meta.get('key_url', '')
        box = QVBoxLayout(self)
        steps = QLabel(f'1. Your browser opens {meta["label"]}’s page. Sign in and create a key.'
                       + (f' {meta["key_hint"]}' if meta.get('key_hint') else '') +
                       '<br>2. Copy the key and paste it below.'
                       f'<br><br>The page did not open? <a href="{url}">Open it</a>.')
        steps.setWordWrap(True)
        steps.setTextFormat(Qt.TextFormat.RichText)
        steps.setOpenExternalLinks(True)
        box.addWidget(steps)
        self.field = QLineEdit()
        self.field.setEchoMode(QLineEdit.EchoMode.Password)
        self.field.setPlaceholderText('paste the key')
        self.field.setAccessibleName(f'{meta["label"]} key')
        box.addWidget(self.field)
        note = _hint('The key is kept in the system keyring, never in a settings file.')
        box.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Connect')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        if url:
            QTimer.singleShot(0, lambda: QDesktopServices.openUrl(QUrl(url)))

    def key(self) -> str:
        return self.field.text().strip()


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
        self.lay.addWidget(_hint('Only your browser opens — no terminal window. Claude and ChatGPT use your own '
                                 'subscription through their program on this computer, which keeps the sign-in (SPM '
                                 'Studio never sees it) and can read and change the files of the chat’s project. '
                                 'For the others, you sign in on their page, create a key there and paste it here; '
                                 'it is kept in the system keyring.'))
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
        # v0.0.41: providers connected through their web page (a key created there), no program needed
        self.browser_key_rows = {}
        for pid in accounts.BROWSER_KEY_PROVIDERS:
            meta = accounts.PROVIDERS[pid]
            row = QHBoxLayout()
            name = QLabel(meta['label'])
            name.setMinimumWidth(90)
            status = QLabel('Sign in on its page, create a key, paste it.')
            status.setObjectName('aiMeta')
            status.setWordWrap(True)
            button = QPushButton('Connect…')
            button.setAccessibleName(f'Connect {meta["label"]} with the browser')
            button.clicked.connect(lambda _=False, k=pid: self.connect_with_key_page(k))
            row.addWidget(name)
            row.addWidget(status, 1)
            row.addWidget(button)
            self.lay.addLayout(row)
            self.browser_key_rows[pid] = status
        again = QPushButton('Check again')
        again.setToolTip('Look again at what is installed and signed in on this computer')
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
        from .signin import RunWindow, shell_argv
        if not state['installed']:
            command = accounts.install_command(key)
            answer = QMessageBox.question(
                self, f'Connect {meta["label"]}',
                f'{meta["label"]} is used through its provider’s own program, which is not on this computer yet.'
                f'\n\nInstall it now? SPM Studio runs the provider’s installer for you (no terminal window):\n\n'
                f'{command}')
            if answer != QMessageBox.StandardButton.Yes:
                return
            window = RunWindow(f'Installing the {meta["label"]} program',
                               'The provider’s installer runs in the background. This takes a minute.',
                               shell_argv(command), self,
                               finished_when=lambda: bool(accounts.browser_state(key)['installed']),
                               success='Installed. Signing in next…')
            window.start()
            window.exec()
            installed = window.succeeded()
            window.deleteLater()
            self.refresh()
            if not installed:
                self.say('The installer did not finish. Open Details in its window to see why.')
                return
            state = accounts.browser_state(key)
        if not state['signed_in'] or accounts.find(self.core.backends, key) is not None:
            argv = accounts.signin_argv(key, state['installed'])
            agent = meta['agent']
            before = accounts.signin_stamp(agent)       # an existing sign-in must not end a new one at once
            window = RunWindow(f'Sign in to {meta["label"]}',
                               'Your browser opens: sign in there with your account. This window closes by itself '
                               'when the sign-in is done. No password passes through SPM Studio.',
                               argv, self,
                               finished_when=lambda: accounts.signed_in(agent)[0] and
                               accounts.signin_stamp(agent) > before,
                               success='Signed in.')
            window.start()
            window.exec()
            ok = window.succeeded() or accounts.signed_in(agent)[0]
            window.deleteLater()
            if ok:
                browser[key] = True
                conf['browser'] = browser
                self.core.save_settings(conf)
            self.refresh()
            self.say(f'{meta["label"]} is connected. Its models are being read.' if ok else
                     'Not signed in. Try again, or open Details in the sign-in window to see why.')
            return
        browser[key] = True
        conf['browser'] = browser
        self.core.save_settings(conf)
        self.refresh()
        self.say(f'{meta["label"]} is connected. Its models are being read.')

    def connect_with_key_page(self, provider: str):
        """v0.0.41: connect a cloud AI through its web page: the page opens in the browser, the key is pasted."""
        meta = accounts.PROVIDERS[provider]
        dialog = KeyPageDialog(provider, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.key():
            self.add_connection(provider, meta['base'], dialog.key())
        dialog.deleteLater()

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
