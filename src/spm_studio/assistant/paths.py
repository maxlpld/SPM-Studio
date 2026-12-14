"""Where the AI panel keeps its data (Qt-free): ``<SPM Studio data>/assistant`` — chats, projects, settings, usage.

``$SPM_ASSISTANT_DATA`` replaces it (tests)."""
from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    env = os.environ.get('SPM_ASSISTANT_DATA', '').strip()
    if env:
        folder = Path(env).expanduser()
    else:
        from spm_studio.core import paths
        folder = Path(paths.data_dir()) / 'assistant'
    folder.mkdir(parents=True, exist_ok=True)
    try:
        folder.chmod(0o700)
    except OSError:
        pass
    return folder


def models_dir() -> Path:
    """Offline speech models (downloaded once, when the user asks for voice input)."""
    folder = data_dir() / 'models'
    folder.mkdir(parents=True, exist_ok=True)
    return folder
