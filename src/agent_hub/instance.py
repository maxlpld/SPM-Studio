"""One owner of the shared store at a time (Qt).

The standalone app, SPM Studio's panel and any other host on the same computer share the same chats. To make
sure two processes never run the same chat twice or overwrite each other's files, the first one takes a lock
(``hub.lock`` in the data folder, released automatically if that process dies) and listens on a local socket
(user-only). A second process does not open the store: it asks the owner to come to the front.

0.5 (one engine for both apps): a second app first looks for a running *engine* for the folder (background service
or the other app's web interface) and connects to it; when the owner is a native window instead, it asks that window
to hand the folder over (accepted only when no agent is working there), so the same chats, accounts, settings and
skills open in the app the user is using now. ``acquire_shared`` does all of that.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def _name(root: Path) -> str:
    return 'agent-hub-' + hashlib.sha1(str(Path(root).resolve()).encode()).hexdigest()[:12]


class InstanceGuard(QObject):
    activateRequested = Signal()
    handoffRequested = Signal(object)        # reply(bool): True = this process released the folder

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = QLockFile(str(self.root / 'hub.lock'))
        self.lock.setStaleLockTime(0)                  # stale only when the owning process is gone
        self.server = None

    def acquire(self) -> bool:
        # A live owner first (an engine of another app, the background service or a native window): on some
        # systems Qt treats a lock written by another program as stale and would take it over.
        from .engine.lock import owner
        if owner(self.root) and not self.lock.isLocked():
            return False
        if not self.lock.tryLock(150):
            # removeStaleLockFile() removes the file whatever its state: only when its process is really gone
            # (an engine of another app or the background service holds it the same way)
            from .engine.lock import owner
            if owner(self.root):
                return False
            if not (self.lock.removeStaleLockFile() and self.lock.tryLock(150)):
                return False
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(_name(self.root))
        self.server.listen(_name(self.root))
        self.server.newConnection.connect(self._incoming)
        return True

    def owner_pid(self) -> int:
        try:
            info = self.lock.getLockInfo()
            ok, pid = info[0], info[1]
            return int(pid) if ok else 0
        except Exception:
            return 0

    def _incoming(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)

    def _read(self, sock):
        data = bytes(sock.readAll()).strip()
        if data == b'show':
            self.activateRequested.emit()
            sock.write(b'ok\n')
            sock.flush()
        elif data == b'handoff':
            answered = {'done': False}

            def reply(released: bool, s=sock):
                if answered['done']:
                    return
                answered['done'] = True
                try:
                    s.write(b'released\n' if released else b'busy\n')
                    s.flush()
                    s.disconnectFromHost()
                except RuntimeError:
                    pass
            self.handoffRequested.emit(reply)
            reply(False)                     # nobody released it synchronously: busy
            return
        sock.disconnectFromHost()

    def ask_owner_to_show(self, timeout_ms: int = 1500) -> bool:
        sock = QLocalSocket()
        sock.connectToServer(_name(self.root))
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(b'show\n')
        sock.flush()
        ok = sock.waitForReadyRead(timeout_ms)
        sock.disconnectFromServer()
        return ok

    def request_handoff(self, timeout_ms: int = 8000) -> bool:
        """Ask the native window owning the folder to release it. True when it did (then ``acquire`` again)."""
        sock = QLocalSocket()
        sock.connectToServer(_name(self.root))
        if not sock.waitForConnected(1500):
            return False
        sock.write(b'handoff\n')
        sock.flush()
        ok = sock.waitForReadyRead(timeout_ms) and bytes(sock.readAll()).strip() == b'released'
        sock.disconnectFromServer()
        return ok

    def release(self):
        if self.server is not None:
            self.server.close()
            self.server = None
        if self.lock.isLocked():
            self.lock.unlock()


def acquire_shared(root: Path) -> tuple[str, object]:
    """How a native app opens the shared data folder.

    ``('native', guard)`` — this process owns it (it was free, or the native window that had it handed it over);
    ``('connect', {'url', 'token'})`` — an engine runs for it: show its web pages connected to that engine;
    ``('incompatible', message)`` — that engine speaks another major host contract;
    ``('busy', guard)`` — another native window owns it and agents are working there (it was brought to the front).
    """
    guard = InstanceGuard(root)
    if guard.acquire():
        return 'native', guard
    from .engine.runner import open_shared
    shared = open_shared(root)
    if shared['mode'] == 'connect':
        return 'connect', shared
    if shared['mode'] == 'incompatible':
        return 'incompatible', shared['message']
    if shared['mode'] == 'start' and guard.acquire():     # an older idle engine handed the folder over
        return 'native', guard
    if guard.request_handoff() and guard.acquire():
        return 'native', guard
    guard.ask_owner_to_show()
    return 'busy', guard
