"""Settings › Updates (native): like SPM Studio's — current version, check against the Agent Hub GitHub releases,
changelog of the new version, download + checksum, install, restart; optional check at start.

* Standalone: installed with pipx / pip, then Agent Hub restarts.
* Inside a host that supports it (host contract 1.3, ``Host.agent_hub_versions()``): the same page plus the
  versions — the one that comes with the host and the one in use. A newer release is checked (checksum, wheel
  hash, package tree hash) and unpacked into a user folder, never into the host's install folder; the host uses it
  from its next start. "Return to the bundled version" and "Use the previous version" go back. The host's own
  update check stays on the page.
* Inside an older host: Agent Hub is updated together with the host (the host's update action is shown)."""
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
        try:
            self.hosted = (self.host.agent_hub_versions() or None) if self.host.name != 'standalone' else None
        except Exception:
            self.hosted = None
        if self.host.name != 'standalone' and self.hosted is None:
            self.status = QLabel(f'Agent Hub comes with {html.escape(self.host.label)}: it is updated together '
                                 f'with {html.escape(self.host.label)}.')
            self.status.setWordWrap(True)
            v.addWidget(self.status)
            if action:
                v.addLayout(self._host_button(action))
            self.auto.hide()
            self.check_btn = self.install_btn = None
            v.addStretch(1)
            return
        if self.hosted is not None:
            self._versions_box(v)
        row = QHBoxLayout()
        self.check_btn = QPushButton('Check for Agent Hub updates' if self.hosted is not None else 'Check now')
        self.check_btn.clicked.connect(self.check)
        self.install_btn = QPushButton('Download and install')
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self.install)
        self.restart_btn = QPushButton(f'Restart {self.host.label}' if self.hosted is not None else 'Restart Agent Hub')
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
        if self.hosted is not None:
            v.addLayout(self._back_row)
        if self.hosted is not None and action:
            v.addLayout(self._host_button(action))

    def _host_button(self, action: dict):
        from .collapsible import mnemonic_safe
        b = QPushButton(mnemonic_safe(action.get('label') or f'Check for {self.host.label} updates'))
        b.setObjectName('hubHostUpdate')
        b.clicked.connect(lambda: action['open'](self))
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch(1)
        return row

    def _versions_box(self, v):
        """Inside a host: the version in use, the one that comes with the host, going back."""
        from .. import versions
        info = self.hosted
        host = html.escape(self.host.label)
        source = {'bundled': f'the version that comes with {host}', 'user': 'installed from the Updates page',
                  'standalone': 'from the Agent Hub app on this computer'}.get(info.get('source', ''), '')
        self.version.setText(f"<b>Agent Hub {html.escape(str(info.get('active') or updates.current_version()))}</b>"
                             + (f' — {source}' if source else ''))
        bundled = QLabel(f"Comes with {host} {html.escape(str(info.get('host_version', '')))}: Agent Hub "
                         f"{html.escape(str(info.get('bundled', '')))}. Agent Hub can also be updated on its own; "
                         f'{host} then uses the newest version that fits it.')
        bundled.setWordWrap(True)
        bundled.setObjectName('hubHint')
        v.addWidget(bundled)
        if info.get('note'):
            note = QLabel(html.escape(str(info['note'])))
            note.setWordWrap(True)
            note.setObjectName('hubError')
            v.addWidget(note)
        row = self._back_row = QHBoxLayout()
        self.bundled_btn = QPushButton('Return to the bundled version')
        self.bundled_btn.setToolTip(f'{self.host.label} uses its own Agent Hub from its next start. The installed '
                                    'versions are kept, so you can go back.')
        self.bundled_btn.clicked.connect(self.use_bundled)
        self.previous_btn = QPushButton('Use the previous version')
        self.previous_btn.clicked.connect(self.use_previous)
        installed = versions.installed()
        active = str(info.get('active') or '')
        self.previous = next((i['version'] for i in installed if i['version'] != active), '')
        self.previous_btn.setVisible(bool(self.previous) and info.get('source') == 'user')
        if self.previous:
            self.previous_btn.setText(f'Use the previous version ({self.previous})')
        self.bundled_btn.setVisible(info.get('source') != 'bundled')   # added below the update check
        row.addWidget(self.bundled_btn)
        row.addWidget(self.previous_btn)
        row.addStretch(1)

    def use_bundled(self):
        from .. import versions
        versions.set_choice('bundled')
        self.bundled_btn.setEnabled(False)
        self.status.setText(f'{self.host.label} uses the Agent Hub that comes with it from its next start. The '
                            'installed versions are kept.')
        self._offer_restart()

    def use_previous(self):
        from .. import versions
        if self.previous:
            versions.set_choice(self.previous)
            self.status.setText(f'{self.host.label} uses Agent Hub {self.previous} from its next start.')
            self._offer_restart()

    def _offer_restart(self):
        restart = (self.hosted or {}).get('restart')
        self.restart_btn.setVisible(bool(restart))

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
        if self.hosted is not None:
            from ..host import CONTRACT
            needs = tuple(self.hosted.get('needs') or CONTRACT)

            def hosted_work(progress):
                info = updates.install_for_host(self.release, folder, needs, progress=progress)
                return {'ok': True, 'log': '', 'version': info['version']}
            self._run(hosted_work, self._installed)
            return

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
        if result['ok'] and self.hosted is not None:
            self.status.setText(f"Installed Agent Hub {self.release['version']} (checksum, wheel and files verified) "
                                f"in your user folder. {self.host.label} uses it from its next start.")
            self._offer_restart()
        elif result['ok']:
            self.status.setText(f"Installed Agent Hub {self.release['version']} (checksum verified). Restart to use "
                                'it.')
            self.restart_btn.show()
        else:
            self.status.setText('The installation failed:\n' + result['log'][-600:])
            self.install_btn.setEnabled(True)

    def restart(self):
        restart = (self.hosted or {}).get('restart')
        if restart:
            restart()
            return
        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication
        cmd = updates.restart_later()            # waits for this process to exit, then starts the new version
        if QProcess.startDetached(cmd[0], cmd[1:]):
            QApplication.instance().quit()
