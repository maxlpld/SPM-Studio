"""Secrets on a headless server without a keyring: one encrypted file readable only by its owner.

``vault.enc`` holds the secrets encrypted with Fernet (AES-128-CBC + HMAC-SHA256, from ``cryptography``); the key
lives in a separate file ``vault.key`` (mode 600, folder 700). Used only when no secure keyring exists
(``agent-hub serve`` turns it on); a desktop keeps using the system keyring.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from ..agents.security import private_dir


class Vault:
    def __init__(self, folder: Path):
        from cryptography.fernet import Fernet
        self.folder = private_dir(Path(folder))
        self.key_file = self.folder / 'vault.key'
        self.file = self.folder / 'vault.enc'
        self._lock = threading.Lock()
        if not self.key_file.is_file():
            fd = os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as f:
                f.write(Fernet.generate_key())
        self._fernet = Fernet(self.key_file.read_bytes().strip())

    def _read(self) -> dict:
        try:
            return json.loads(self._fernet.decrypt(self.file.read_bytes()).decode('utf8'))
        except (OSError, ValueError):
            return {}
        except Exception:                         # wrong key / damaged file: never guess
            return {}

    def _write(self, data: dict):
        blob = self._fernet.encrypt(json.dumps(data).encode('utf8'))
        tmp = self.file.with_suffix('.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.file)

    def get(self, service: str, name: str) -> str:
        with self._lock:
            return str(self._read().get(f'{service}:{name}', ''))

    def set(self, service: str, name: str, value: str):
        with self._lock:
            data = self._read()
            data[f'{service}:{name}'] = value
            self._write(data)

    def delete(self, service: str, name: str):
        with self._lock:
            data = self._read()
            data.pop(f'{service}:{name}', None)
            self._write(data)


def install(folder: Path) -> Vault | None:
    """Use the vault for the engine's credentials when no secure keyring is available."""
    from ..agents.security import CredentialStore
    if CredentialStore().keyring is not None:
        return None
    vault = Vault(folder)
    CredentialStore.vault = vault
    try:
        from ..organizer import secrets as org_secrets
        org_secrets.VAULT = vault
    except Exception:
        pass
    return vault
