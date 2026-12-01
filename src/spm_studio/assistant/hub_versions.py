"""Which Agent Hub SPM Studio runs (v0.0.24).

SPM Studio ships one Agent Hub (``src/agent_hub``, pinned). Agent Hub can also be updated on its own from its Updates
page: the newer release is checked and unpacked into the user's Agent Hub folder (``…/agent-hub/versions/<version>``),
never into SPM Studio's install folder. At start, before anything imports Agent Hub, :func:`activate` loads the
newest copy that fits SPM Studio's host contract — user-installed, bundled, or the standalone Agent Hub app on the
same computer — and falls back to the bundled copy (one line in the log and on the Updates page) when that copy
fails. The selection itself is Agent Hub's ``versions.py``, read from the bundled copy by path.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

NEEDS = (1, 3)                    # the host contract SPM Studio is written for
_active: dict | None = None


def bundled_package() -> Path | None:
    spec = importlib.util.find_spec('agent_hub') if 'agent_hub' not in sys.modules else None
    if spec is not None and spec.submodule_search_locations:
        return Path(list(spec.submodule_search_locations)[0])
    here = Path(__file__).resolve().parents[2] / 'agent_hub'
    return here if (here / '__init__.py').is_file() else None


def _pin_version() -> str:
    try:
        return json.loads((Path(__file__).with_name('agent_hub.pin.json')).read_text(encoding='utf8'))['version']
    except (OSError, ValueError, KeyError):
        return ''


def activate(log=None) -> dict:
    """Load the Agent Hub to use (call once, before importing ``agent_hub``). Never raises: any problem keeps the
    bundled copy."""
    global _active
    if _active is not None or 'agent_hub' in sys.modules:
        return info()
    bundled = bundled_package()
    loader = bundled / 'versions.py' if bundled else None
    if bundled is None or loader is None or not loader.is_file():
        _active = {'source': 'bundled', 'bundled': _pin_version(), 'note': ''}
        return info()
    try:
        spec = importlib.util.spec_from_file_location('spm_agent_hub_versions', loader)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _active = mod.activate(bundled, NEEDS, use_standalone=not os.environ.get('SPM_STUDIO_NO_STANDALONE_HUB'))
    except Exception as exc:                          # the bundled copy is imported normally later
        for name in [m for m in sys.modules if m == 'agent_hub' or m.startswith('agent_hub.')]:
            del sys.modules[name]
        _active = {'source': 'bundled', 'bundled': _pin_version(),
                   'note': f'The Agent Hub version check failed ({type(exc).__name__}); using the bundled version.'}
    if log is not None and _active.get('note'):
        try:
            log(_active['note'])
        except Exception:
            pass
    return info()


def info() -> dict:
    """``{'bundled', 'host_version', 'active', 'source', 'note', 'needs', 'restart'}`` for Agent Hub's Updates page."""
    try:
        from spm_studio.core.updates import current_version
        host_version = current_version()
    except Exception:
        host_version = ''
    data = dict(_active or {'source': 'bundled', 'bundled': _pin_version(), 'note': ''})
    active = data.get('version') or ''
    if not active:
        try:
            import agent_hub
            active = agent_hub.__version__
        except Exception:
            active = data.get('bundled', '')
    return {'bundled': data.get('bundled') or _pin_version(), 'host_version': host_version, 'active': active,
            'source': data.get('source', 'bundled'), 'note': data.get('note', ''), 'needs': NEEDS}
