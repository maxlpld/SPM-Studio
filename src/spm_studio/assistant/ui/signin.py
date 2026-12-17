"""Sign in, or install a provider's program, without a terminal window (v0.0.41).

Before 0.0.41 a click on *Connect* opened a terminal window that ran the provider's command-line program; the
program then opened the browser. Now the program runs hidden, inside this small window: only the browser opens.

* The output of the program is read here. Every web address it prints is shown as a link, in case the browser
  did not open by itself.
* When the browser shows a code to paste back (Claude does that when its page cannot reach this computer), it is
  pasted in the field of this window and sent to the program.
* The window watches the program's own sign-in files (never their content) and closes when the sign-in is there.

The same window runs a provider's installer, hidden, with its output in *Details*.

Nothing here sees a password: the sign-in happens in the browser, the program keeps it.
"""
from __future__ import annotations

import re
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QToolButton,
                               QVBoxLayout)

URL = re.compile(r'https?://[^\s<>"\'`\]\)]+')
ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07')
CREATE_NO_WINDOW = 0x08000000


def hidden_process(parent=None) -> QProcess:
    """A QProcess that never shows a console window (Windows) and has no terminal (everywhere)."""
    process = QProcess(parent)
    process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
    if sys.platform == 'win32':
        def no_window(args):
            args.flags |= CREATE_NO_WINDOW
        try:
            process.setCreateProcessArgumentsModifier(no_window)
        except Exception:                                           # pragma: no cover - very old PySide6
            pass
    env = QProcessEnvironment.systemEnvironment()
    try:
        from spm_studio.ai import platform_util as pu
        for key, value in pu.command_env().items():
            env.insert(key, str(value))
    except Exception:
        pass
    env.insert('NO_COLOR', '1')
    env.insert('FORCE_COLOR', '0')
    env.insert('CI', '')                                            # some programs refuse to sign in under CI=1
    process.setProcessEnvironment(env)
    return process


class RunWindow(QDialog):
    """Runs one command hidden and reports it. ``done(ok: bool)`` when it ends (or when ``finished_when()`` turns
    true while it runs, which ends it)."""
    done = Signal(bool)

    def __init__(self, title: str, intro: str, argv: list[str], parent=None, *, finished_when=None,
                 code_prompt: str = '', success: str = 'Done.'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setObjectName('aiSignIn')
        self.resize(560, 280)
        self._argv = list(argv)
        self._finished_when = finished_when
        self._success = success
        self._urls: list[str] = []
        self._ok = False
        self._closing = False
        box = QVBoxLayout(self)
        self.intro = QLabel(intro)
        self.intro.setWordWrap(True)
        box.addWidget(self.intro)
        self.state = QLabel('Starting…')
        self.state.setObjectName('aiMeta')
        self.state.setWordWrap(True)
        box.addWidget(self.state)
        self.link = QLabel('')
        self.link.setWordWrap(True)
        self.link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.link.setOpenExternalLinks(False)
        self.link.linkActivated.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.link.hide()
        box.addWidget(self.link)
        self.code_row = QHBoxLayout()
        self.code = QLineEdit()
        self.code.setPlaceholderText(code_prompt or 'Code shown by the browser')
        self.code.setAccessibleName('Code from the browser')
        self.send = QPushButton('Send code')
        self.send.clicked.connect(self._send_code)
        self.code.returnPressed.connect(self._send_code)
        self.code_row.addWidget(self.code, 1)
        self.code_row.addWidget(self.send)
        box.addLayout(self.code_row)
        self._show_code(bool(code_prompt))
        self.details_button = QToolButton()
        self.details_button.setText('Details')
        self.details_button.setCheckable(True)
        self.details_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumBlockCount(800)
        self.details.hide()
        self.details_button.toggled.connect(self._toggle_details)
        box.addWidget(self.details_button, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.details, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_button = QPushButton('Cancel')
        self.close_button.clicked.connect(self.reject)
        row.addWidget(self.close_button)
        box.addLayout(row)
        self.process = hidden_process(self)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self._watch = QTimer(self)
        self._watch.setInterval(1500)
        self._watch.timeout.connect(self._check)

    # ---- running
    def start(self):
        if not self._argv:
            self._end(False, 'Nothing to run.')
            return
        self.state.setText('Running…')
        self.process.start(self._argv[0], self._argv[1:])
        self._watch.start()

    def _toggle_details(self, on: bool):
        self.details.setVisible(on)
        self.resize(self.width(), 460 if on else 280)

    def _show_code(self, on: bool):
        self.code.setVisible(on)
        self.send.setVisible(on)

    def _read(self):
        raw = bytes(self.process.readAllStandardOutput()).decode('utf-8', 'replace')
        text = ANSI.sub('', raw).replace('\r', '\n')
        if not text.strip():
            return
        self.details.appendPlainText(text.rstrip())
        for url in URL.findall(text):
            url = url.rstrip('.,;:')
            if url not in self._urls and 'localhost' not in url and '127.0.0.1' not in url:
                self._urls.append(url)
                self.link.setText(f'If the browser did not open: <a href="{url}">open the sign-in page</a>.')
                self.link.show()
        lowered = text.lower()
        if 'paste' in lowered and 'code' in lowered:
            self._show_code(True)
            self.state.setText('The browser shows a code: paste it below and click Send code.')
        last = [line.strip() for line in text.splitlines() if line.strip()]
        if last and not self.code.isVisible():
            self.state.setText(last[-1][:220])

    def _send_code(self):
        code = self.code.text().strip()
        if not code or self.process.state() != QProcess.ProcessState.Running:
            return
        self.process.write((code + '\n').encode('utf-8'))
        self.code.clear()
        self.state.setText('Code sent. Waiting for the program…')

    def _check(self):
        if self._finished_when is None:
            return
        try:
            ok = bool(self._finished_when())
        except Exception:
            ok = False
        if ok:
            self._end(True, self._success)

    def _finished(self, code, _status):
        if self._closing:
            return
        ok = code == 0
        if self._finished_when is not None:
            try:
                ok = bool(self._finished_when())
            except Exception:
                ok = False
        self._end(ok, self._success if ok else 'It did not finish. Details shows what the program said.')

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._end(False, 'The program could not be started: ' + self.process.errorString())

    def _end(self, ok: bool, message: str):
        if self._closing:
            return
        self._closing = True
        self._ok = ok
        self._watch.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(2000)
        self.state.setText(message)
        self._show_code(False)
        self.close_button.setText('Close')
        if not ok:
            self.details_button.setChecked(True)
        self.done.emit(ok)
        if ok:
            QTimer.singleShot(900, self.accept)

    def reject(self):
        if not self._closing:
            self._closing = True
            self._watch.stop()
            if self.process.state() != QProcess.ProcessState.NotRunning:
                self.process.kill()
                self.process.waitForFinished(2000)
            self.done.emit(False)
        super().reject()

    def succeeded(self) -> bool:
        return self._ok


def shell_argv(line: str) -> list[str]:
    """The installer line of a provider, run by the system shell (still without a window)."""
    from spm_studio.ai import platform_util as pu
    if pu.IS_WINDOWS:
        return ['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', line]
    return ['bash', '-lc', line]
