"""Which Mona SPM Studio runs (since 0.0.33: Mona is a module, see ``mona_module``).

Kept for the callers of 0.0.24–0.0.32 (``app.py``, the host contract's ``agent_hub_versions``): SPM Studio ships no
copy of Mona any more. :func:`activate` loads the newest compatible copy that is installed as SPM Studio's module, in
the Python environment, or as the standalone Mona app — or nothing, when Mona is not installed or turned off.
"""
from __future__ import annotations

from . import mona_module

NEEDS = mona_module.NEEDS


def activate(log=None) -> dict:
    """Load the Mona to use (call once, before importing ``agent_hub``). Never raises."""
    return mona_module.activate(log=log)


def available() -> bool:
    return mona_module.available()


def info() -> dict:
    """``{'bundled', 'host_version', 'active', 'source', 'note', 'needs', …}`` for Mona's Updates page; ``bundled``
    is empty (nothing comes with SPM Studio), which tells Mona's page that it is a module."""
    return mona_module.info()
