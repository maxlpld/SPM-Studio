"""Secrets of the research sources (Consensus sign-in, zotero.org key), Qt-free.

The system keyring when there is one, else the engine's encrypted vault (a server without a keyring), else memory
only (lost at a restart; the settings page says so). Never a plain JSON file.

The research tools also run as a helper process that the agents start (the MCP server and the command line). That
process finds the vault through ``MONA_RESEARCH_VAULT`` (the engine sets it), so it reads the same secrets.
"""
from __future__ import annotations

import os
from pathlib import Path

SERVICE = 'mona-research'


def _store():
    from ..agents.security import CredentialStore
    if CredentialStore.vault is None and CredentialStore().keyring is None:
        folder = os.environ.get('MONA_RESEARCH_VAULT', '')
        if folder and (Path(folder) / 'vault.key').is_file():
            try:
                from ..engine.vault import Vault
                CredentialStore.vault = Vault(Path(folder))
            except Exception:
                pass
    return CredentialStore


def put(name: str, value: str) -> str:
    """Store a secret; returns where it went, in words for the user."""
    store = _store()
    ring = store().keyring
    if ring is not None:
        try:
            ring.set_password(SERVICE, name, value)
            return 'stored in the system keyring'
        except Exception:
            pass
    if store.vault is not None:
        store.vault.set(SERVICE, name, value)
        return 'stored in the encrypted file of the server'
    store._volatile[f'{SERVICE}:{name}'] = value
    return 'kept until Mona restarts (this computer has no secure keyring)'


def get(name: str) -> str:
    store = _store()
    key = f'{SERVICE}:{name}'
    if key in store._volatile:
        return store._volatile[key]
    ring = store().keyring
    if ring is not None:
        try:
            value = ring.get_password(SERVICE, name)
            if value:
                return value
        except Exception:
            pass
    if store.vault is not None:
        try:
            return store.vault.get(SERVICE, name)
        except Exception:
            return ''
    return ''


def clear(name: str):
    store = _store()
    store._volatile.pop(f'{SERVICE}:{name}', None)
    ring = store().keyring
    if ring is not None:
        try:
            ring.delete_password(SERVICE, name)
        except Exception:
            pass
    if store.vault is not None:
        try:
            store.vault.delete(SERVICE, name)
        except Exception:
            pass
