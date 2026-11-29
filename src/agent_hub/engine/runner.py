"""Starting the engine in its three run modes.

* **Embedded** — ``start_embedded()``: inside the app or SPM Studio, on a free port of 127.0.0.1.
* **Local background service** — the same as server mode, started by systemd / launchd / a log-on task
  (``engine.service``), so runs continue after every window is closed.
* **Server** — ``agent-hub serve``: headless, for a home server or a VPS (reached through Tailscale Serve).

``connect_local()`` finds an engine already running for this data folder (``engine/server.json``) and returns its
address and this computer's device token, so a second window never opens the store twice.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path


class Handle:
    def __init__(self, engine, server, lock, ticker):
        self.engine, self.server, self.lock, self.ticker = engine, server, lock, ticker

    @property
    def url(self) -> str:
        return self.server.url

    def token(self) -> str:
        return self.server.local_token()

    def stop(self):
        if self.ticker is not None:
            self.ticker.close()
        self.server.stop()
        self.engine.shutdown()
        self.lock.release()


def data_root() -> Path:
    from ..host import current
    return Path(current().data_dir())


def start(root: Path | None = None, host: str = '127.0.0.1', port: int = 0, ticker: bool = True,
          detect: bool = True, vault: bool = False) -> Handle:
    from .core import Engine
    from .lock import DataLock
    from .server import Server
    root = Path(root) if root else data_root()
    lock = DataLock(root)
    if not lock.acquire():
        raise RuntimeError('Agent Hub is already running for this data folder (another window or the background '
                           'service): connect to it instead.')
    try:
        if vault:
            from .vault import install
            install(root / 'engine')
        engine = Engine(root, detect=detect)
        server = Server(engine, host=host, port=port).start()
        tick = None
        if ticker:
            from .background import Ticker
            tick = Ticker(engine)
            engine.ticker = tick
            engine.loop.call_soon(tick.start)
        return Handle(engine, server, lock, tick)
    except Exception:
        lock.release()
        raise


def start_embedded(root: Path | None = None, **kwargs) -> Handle:
    return start(root, host='127.0.0.1', port=0, **kwargs)


def connect_local(root: Path | None = None, timeout: float = 2.0) -> dict | None:
    """{'url', 'token'} of a running engine for this data folder, or None."""
    root = Path(root) if root else data_root()
    try:
        info = json.loads((root / 'engine' / 'server.json').read_text(encoding='utf8'))
        token = (root / 'engine' / 'local-token').read_text(encoding='utf8').strip()
    except (OSError, ValueError):
        return None
    from .lock import owner
    if not owner(root):
        return None
    try:
        with urllib.request.urlopen(info['url'] + '/api/v1/hello', timeout=timeout) as resp:
            if resp.status != 200:
                return None
    except (OSError, ValueError, KeyError):
        return None
    return {'url': info['url'], 'token': token}
