"""One owner of a data folder at a time, compatible with the native interface's lock (Qt ``QLockFile``
``hub.lock``: "pid, application, host name" lines). A second engine or a native window on the same data folder
sees it as taken and connects to the owner instead of opening the store."""
from __future__ import annotations

import os
import socket
from pathlib import Path


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259                                         # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _process_name() -> str:
    """The name Qt's QLockFile compares with the running process (else it treats the lock as stale)."""
    import sys
    try:
        return os.path.basename(os.readlink('/proc/self/exe'))
    except OSError:
        return os.path.basename(os.path.realpath(sys.executable))


def owner(root: Path) -> int:
    """The pid owning the data folder (0 when free or stale)."""
    try:
        lines = (Path(root) / 'hub.lock').read_text(encoding='utf8', errors='replace').splitlines()
        pid = int(lines[0])
        host = lines[2] if len(lines) > 2 else ''
    except (OSError, ValueError, IndexError):
        return 0
    if host and host != socket.gethostname():
        return 0
    return pid if _alive(pid) else 0


_HELD: set[str] = set()                 # lock files held by this process (a second engine here must not take them)


class DataLock:
    def __init__(self, root: Path):
        self.path = Path(root) / 'hub.lock'
        self.held = False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pid = owner(self.path.parent)
                if pid and (pid != os.getpid() or str(self.path.resolve()) in _HELD):
                    return False
                try:
                    self.path.unlink()                    # stale (its process is gone)
                except OSError:
                    return False
                continue
            with os.fdopen(fd, 'w', encoding='utf8') as f:
                f.write(f'{os.getpid()}\n{_process_name()}\n{socket.gethostname()}\n')
            self.held = True
            _HELD.add(str(self.path.resolve()))
            return True
        return False

    def release(self):
        if self.held:
            _HELD.discard(str(self.path.resolve()))
            try:
                self.path.unlink()
            except OSError:
                pass
            self.held = False
