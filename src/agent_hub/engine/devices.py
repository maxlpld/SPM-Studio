"""Paired devices: a one-time pairing code (and QR) shown by the engine; the device receives a long random token
and the engine stores only its SHA-256 hash. Revocable from the device list. Pairing attempts are rate limited.

The engine's own computer gets a local device token in a file readable only by its owner (``local-token``), so
the app and SPM Studio on that computer connect without pairing; every API call still carries a token.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path

from ..agents.security import atomic_json, private_dir

ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'          # no 0/O, 1/I
CODE_SECONDS = 300
ATTEMPTS_PER_MINUTE = 8


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf8')).hexdigest()


class Devices:
    def __init__(self, folder: Path):
        self.folder = private_dir(Path(folder))
        self.file = self.folder / 'devices.json'
        self._lock = threading.Lock()
        self._codes: dict[str, dict] = {}               # code hash → {'expires', 'name'}
        self._attempts: dict[str, list[float]] = {}
        self._seen_write = 0.0

    # ---- storage
    def _load(self) -> dict:
        try:
            return json.loads(self.file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {'devices': []}

    def _save(self, data: dict):
        atomic_json(self.file, data)

    def list(self) -> list[dict]:
        return [{k: v for k, v in d.items() if k != 'hash'} for d in self._load().get('devices', [])]

    # ---- local device (this computer)
    def local_token(self) -> str:
        path = self.folder / 'local-token'
        with self._lock:
            try:
                token = path.read_text(encoding='utf8').strip()
                if token and self._find(_hash(token)):
                    return token
            except OSError:
                pass
            token = secrets.token_urlsafe(32)
            data = self._load()
            data['devices'] = [d for d in data.get('devices', []) if d.get('kind') != 'local'] + [
                {'id': secrets.token_hex(6), 'name': 'This computer', 'kind': 'local', 'hash': _hash(token),
                 'created': time.time(), 'last_seen': 0}]
            self._save(data)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w', encoding='utf8') as f:
                f.write(token)
            return token

    def _find(self, digest: str) -> dict | None:
        for d in self._load().get('devices', []):
            if secrets.compare_digest(d.get('hash', ''), digest):
                return d
        return None

    # ---- pairing
    def _pending(self) -> dict:
        """Codes made by another process on this computer (the app's settings), hashed, until they expire."""
        try:
            found = json.loads((self.folder / 'pending-codes.json').read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}
        now = time.time()
        return {h: c for h, c in found.items() if isinstance(c, dict) and c.get('expires', 0) > now}

    def new_code(self, name: str = '') -> dict:
        code = ''.join(secrets.choice(ALPHABET) for _ in range(8))
        with self._lock:
            now = time.time()
            self._codes = {h: c for h, c in self._codes.items() if c['expires'] > now}
            entry = {'expires': now + CODE_SECONDS, 'name': name[:60]}
            self._codes[_hash(code)] = entry
            pending = self._pending()
            pending[_hash(code)] = entry
            atomic_json(self.folder / 'pending-codes.json', pending)
        return {'code': code, 'expires': now + CODE_SECONDS, 'seconds': CODE_SECONDS}

    def rate_limited(self, client: str) -> bool:
        now = time.time()
        with self._lock:
            recent = [t for t in self._attempts.get(client, []) if now - t < 60]
            total = sum(1 for times in self._attempts.values() for t in times if now - t < 60)
            recent.append(now)
            self._attempts[client] = recent
            return len(recent) > ATTEMPTS_PER_MINUTE or total > 4 * ATTEMPTS_PER_MINUTE

    def pair(self, code: str, name: str, client: str = '') -> str | None:
        """Exchange a valid code for a device token (shown once). None when wrong, expired or rate limited."""
        if self.rate_limited(client or 'any'):
            raise PermissionError('too many pairing attempts: wait a minute')
        code = ''.join(ch for ch in str(code).upper() if ch in ALPHABET)
        with self._lock:
            entry = self._codes.pop(_hash(code), None)
            pending = self._pending()
            from_file = pending.pop(_hash(code), None)
            if from_file is not None:
                atomic_json(self.folder / 'pending-codes.json', pending)     # used once, wherever it was made
            entry = entry or from_file
        if entry is None or entry['expires'] < time.time():
            return None
        token = secrets.token_urlsafe(32)
        with self._lock:
            data = self._load()
            data.setdefault('devices', []).append({
                'id': secrets.token_hex(6), 'name': (name or entry.get('name') or 'Device')[:60], 'kind': 'paired',
                'hash': _hash(token), 'created': time.time(), 'last_seen': time.time()})
            self._save(data)
        return token

    def verify(self, token: str) -> dict | None:
        if not token or len(token) > 200:
            return None
        digest = _hash(token)
        with self._lock:
            data = self._load()
            for d in data.get('devices', []):
                if secrets.compare_digest(d.get('hash', ''), digest):
                    if time.time() - d.get('last_seen', 0) > 60:
                        d['last_seen'] = time.time()
                        self._save(data)
                    return {k: v for k, v in d.items() if k != 'hash'}
        return None

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            data = self._load()
            before = len(data.get('devices', []))
            data['devices'] = [d for d in data.get('devices', []) if d.get('id') != device_id]
            self._save(data)
            return len(data['devices']) < before

    def rename(self, device_id: str, name: str) -> bool:
        with self._lock:
            data = self._load()
            for d in data.get('devices', []):
                if d.get('id') == device_id:
                    d['name'] = name[:60]
                    self._save(data)
                    return True
        return False


def qr_svg(text: str, dark: str = '#111', light: str = '#fff') -> str:
    """The pairing link as an SVG QR code ('' when the optional ``segno`` package is missing)."""
    try:
        import segno
    except ImportError:
        return ''
    import io
    out = io.BytesIO()
    segno.make(text, error='m').save(out, kind='svg', scale=6, border=2, dark=dark, light=light, xmldecl=False,
                                     svgns=True)
    return out.getvalue().decode('utf8')
