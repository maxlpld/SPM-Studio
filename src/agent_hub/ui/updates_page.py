"""Settings › Updates (native): like SPM Studio's — current version, check against the Agent Hub GitHub releases,
changelog of the new version, download + checksum, install (pipx / pip), restart; optional check at start.
Inside a host app it says that updates come with the host and shows the host's update action instead."""
from __future__ import annotations

import html

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextBrowser, QVBoxLayout,
                               QWidget)

from .. import updates
from ..host import current as current_host


class _Task(QThread):
    done = Signal(object)
    progress = Signal(int)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit))
        except Exception as exc:
            self.done.emit(exc)


class UpdatesPage(QWidget):
    def __init__(self, core, conf: dict, parent=None):
        super().__init__(parent)
        self.setObjectName('hubUpdatesPage')
        self.core = core
        self.host = current_host()
        self.release = None
        self.wheel = None
        self.tasks = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.version = QLabel(f'<b>Agent Hub {html.escape(updates.current_version())}</b>')
        v.addWidget(self.version)
        self.auto = QCheckBox('Check for updates at start')
        self.auto.setToolTip('Looks at the Agent Hub releases on GitHub once when the app opens.')
        self.auto.setChecked(bool(conf.get('update_check_at_start', True)))
        action = None
        try:
            action = self.host.update_action() if self.host.name != 'standalone' else None
        except Exception:
            action = None
        if self.host.name != 'standalone':
            self.status = QLabel(f'Agent Hub comes with {html.escape(self.host.label)}: it is updated together '
                                 f'with {html.escape(self.host.label)}, never on its own.')
            self.status.setWordWrap(True)
            v.addWidget(self.status)
            if action:
                b = QPushButton(action.get('label') or f'Check for {self.host.label} updates')
                b.setObjectName('hubHostUpdate')
                b.clicked.connect(lambda: action['open'](self))
                row = QHBoxLayout()
                row.addWidget(b)
                row.addStretch(1)
                v.addLayout(row)
            self.auto.hide()
            self.check_btn = self.install_btn = None
            v.addStretch(1)
            return
        row = QHBoxLayout()
        self.check_btn = QPushButton('Check now')
        self.check_btn.clicked.connect(self.check)
        self.install_btn = QPushButton('Download and install')
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self.install)
        self.restart_btn = QPushButton('Restart Agent Hub')
        self.restart_btn.hide()
        self.restart_btn.clicked.connect(self.restart)
        for b in (self.check_btn, self.install_btn, self.restart_btn):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self.auto)
        self.status = QLabel('Not checked yet.')
        self.status.setWordWrap(True)
        self.status.setObjectName('hubHint')
        v.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.hide()
        v.addWidget(self.bar)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMinimumHeight(180)
        self.notes.hide()
        v.addWidget(self.notes, 1)

    def _run(self, fn, done):
        task = _Task(fn, self.core)
        task.done.connect(done)
        task.progress.connect(lambda n: (self.bar.show(), self.bar.setValue(n)))
        task.finished.connect(task.deleteLater)
        self.tasks.append(task)
        task.start()

    def check(self):
        self.status.setText('Checking the Agent Hub releases on GitHub…')
        self.check_btn.setEnabled(False)
        self._run(lambda progress: updates.check(), self._checked)

    def _checked(self, release):
        try:
            self.check_btn.setEnabled(True)
        except RuntimeError:
            return
        if isinstance(release, Exception) or release.get('error'):
            self.status.setText(str(release) if isinstance(release, Exception) else release['error'])
            return
        self.release = release
        if release['newer']:
            self.status.setText(f"Agent Hub {release['version']} is available (you have "
                                f"{updates.current_version()}).")
            self.install_btn.setEnabled(bool(release.get('wheel') and release.get('sums')))
        else:
            self.status.setText(f"You have the latest version ({updates.current_version()}).")
        if release.get('notes'):
            self.notes.setMarkdown(f"## What's new in {release['version']}\n\n" + release['notes'])
            self.notes.show()

    def install(self):
        if not self.release:
            return
        self.install_btn.setEnabled(False)
        self.status.setText('Downloading and checking the SHA-256 checksum…')
        folder = self.core.root / 'updates'

        def work(progress):
            wheel = updates.download(self.release, folder, progress)
            ok, log = updates.install(wheel)
            progress(100)
            return {'ok': ok, 'log': log, 'wheel': str(wheel)}
        self._run(work, self._installed)

    def _installed(self, result):
        try:
            self.bar.hide()
        except RuntimeError:
            return
        if isinstance(result, Exception):
            self.status.setText('Not installed: ' + str(result))
            self.install_btn.setEnabled(True)
            return
        if result['ok']:
            self.status.setText(f"Installed Agent Hub {self.release['version']} (checksum verified). Restart to use "
                                'it.')
            self.restart_btn.show()
        else:
            self.status.setText('The installation failed:\n' + result['log'][-600:])
            self.install_btn.setEnabled(True)

    def restart(self):
        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication
        cmd = updates.restart_later()            # waits for this process to exit, then starts the new version
        if QProcess.startDetached(cmd[0], cmd[1:]):
            QApplication.instance().quit()
