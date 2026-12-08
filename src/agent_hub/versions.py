"""Agent Hub versions installed next to a host app's bundled copy (Qt-free, standard library only).

A host app (SPM Studio) ships one Agent Hub. Agent Hub is released more often, so it can also be updated on its own
from inside the host: the Updates page downloads a newer release, checks it and unpacks it into a user folder
(``<data>/versions/<version>/agent_hub``, e.g. ``~/.local/share/agent-hub/versions/0.6.1/``), never into the host's
install folder. At start the host calls :func:`activate`, which loads the newest copy that is compatible with its
host contract: a user-installed version, the bundled one, or the standalone Agent Hub app installed on the same
computer, whichever is newer. If the chosen copy fails to load, the bundled one is used and a one-line note says so.

This file imports nothing from the rest of Agent Hub: a host loads it from its bundled copy by path, before any
``agent_hub`` module is imported (``importlib.util.spec_from_file_location``).

``state.json`` in the versions folder: ``{'choice': 'newest' | 'bundled' | '<version>', 'failed': {version: reason}}``.
"Return to the bundled version" sets ``choice`` to ``bundled``; the user-installed versions are kept (the newest
and the one before it), so going back is one click.
"""
from __future__ import annotations

import glob
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

KEEP = 2                           # user-installed versions kept: the newest and the previous one (rollback)
MANIFEST = 'install.json'


# ---- folders
def data_root() -> Path:
    """Agent Hub's data folder (same rule as ``agent_hub.paths.data_dir``, repeated here on purpose)."""
    env = os.environ.get('AGENT_HUB_DATA', '').strip()
    if env:
        return Path(env).expanduser()
    if sys.platform == 'win32':
        return Path(os.environ.get('APPDATA', Path.home() / 'AppData' / 'Roaming')) / 'Agent Hub'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'Agent Hub'
    return Path(os.environ.get('XDG_DATA_HOME', '') or Path.home() / '.local' / 'share') / 'agent-hub'


def versions_dir(root: Path | None = None) -> Path:
    return Path(root) if root else data_root() / 'versions'


# ---- versions and contracts, read from the files (nothing imported)
def parse_version(text: str) -> tuple:
    nums = re.findall(r'\d+', str(text or '').split('-')[0].split('+')[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def package_info(pkg: Path) -> dict:
    """``{'version', 'contract', 'path'}`` of an ``agent_hub`` package folder, read from its source files."""
    pkg = Path(pkg)
    try:
        init = (pkg / '__init__.py').read_text(encoding='utf8')
        host = (pkg / 'host.py').read_text(encoding='utf8')
    except OSError:
        return {}
    v = re.search(r'''__version__\s*=\s*['"]([^'"]+)['"]''', init)
    c = re.search(r'^CONTRACT\s*=\s*\((\d+)\s*,\s*(\d+)\)', host, re.M)
    if not v or not c:
        return {}
    return {'version': v.group(1), 'contract': (int(c.group(1)), int(c.group(2))), 'path': str(pkg)}


def compatible(contract: tuple, needs: tuple) -> bool:
    """A copy providing ``contract`` can serve a host written for ``needs`` (same major, minor at least as high)."""
    return tuple(contract[:1]) == tuple(needs[:1]) and tuple(contract) >= tuple(needs)


def installed(root: Path | None = None) -> list[dict]:
    """User-installed versions, newest first: ``{'version', 'contract', 'path', 'folder', 'manifest'}``."""
    out = []
    base = versions_dir(root)
    if not base.is_dir():
        return out
    for folder in base.iterdir():
        info = package_info(folder / 'agent_hub') if folder.is_dir() else {}
        if not info:
            continue
        try:
            manifest = json.loads((folder / MANIFEST).read_text(encoding='utf8'))
        except (OSError, ValueError):
            manifest = {}
        if not manifest.get('verified'):
            continue                                   # an unpacking that did not finish: never used
        out.append(dict(info, folder=str(folder), manifest=manifest, source='user'))
    return sorted(out, key=lambda i: parse_version(i['version']), reverse=True)


def standalone_candidates() -> list[dict]:
    """The standalone Agent Hub app on this computer (a pipx install or the one-command installer), when its Python
    matches this one."""
    found = []
    tag = f'python{sys.version_info.major}.{sys.version_info.minor}'
    homes = [os.environ.get('PIPX_HOME', ''), str(Path.home() / '.local' / 'share' / 'pipx'),
             str(Path.home() / '.local' / 'pipx')]
    sites = []
    for home in [h for h in homes if h]:
        sites += glob.glob(os.path.join(home, 'venvs', 'agent-hub', 'lib', tag, 'site-packages', 'agent_hub')) + \
            glob.glob(os.path.join(home, 'venvs', 'agent-hub', 'Lib', 'site-packages', 'agent_hub'))
    # 0.9.2: the one-command desktop installer (install-desktop.sh) puts the app in <data home>/agent-hub-app/venv
    data_home = os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local' / 'share')
    sites += glob.glob(os.path.join(data_home, 'agent-hub-app', 'venv', 'lib', tag, 'site-packages', 'agent_hub'))
    for site in sites:
        info = package_info(Path(site))
        if info and not any(f['path'] == info['path'] for f in found):
            found.append(dict(info, source='standalone'))
    return found


# ---- state
def _state_file(root: Path | None) -> Path:
    return versions_dir(root) / 'state.json'


def read_state(root: Path | None = None) -> dict:
    try:
        data = json.loads(_state_file(root).read_text(encoding='utf8'))
    except (OSError, ValueError):
        data = {}
    return {'choice': str(data.get('choice') or 'newest'), 'failed': dict(data.get('failed') or {})}


def write_state(state: dict, root: Path | None = None):
    path = _state_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1), encoding='utf8')
    os.replace(tmp, path)


def set_choice(choice: str, root: Path | None = None):
    """'newest', 'bundled' or a user-installed version (rollback). A version chosen again is tried again."""
    state = read_state(root)
    state['choice'] = choice
    state['failed'].pop(choice, None)
    write_state(state, root)


# ---- selection
def select(bundled: dict, needs: tuple, root: Path | None = None, extra: list[dict] | None = None) -> dict:
    """The copy to load: ``{'chosen': info, 'bundled': info, 'reason': text}``. ``bundled``: ``package_info`` of the
    host's own copy; ``needs``: the host contract the host was written for; ``extra``: other candidates (the
    standalone app). Incompatible copies and versions that failed before are skipped."""
    state = read_state(root)
    bundled = dict(bundled, source='bundled')
    pool = [bundled] + installed(root) + list(extra or [])
    usable = [c for c in pool if c.get('contract') and compatible(tuple(c['contract']), tuple(needs))
              and (c['source'] == 'bundled' or c['version'] not in state['failed'])]
    if state['choice'] == 'bundled':
        return {'chosen': bundled, 'bundled': bundled, 'reason': 'You chose the version that comes with the app.'}
    if state['choice'] not in ('newest', 'bundled'):
        pick = next((c for c in usable if c['source'] == 'user' and c['version'] == state['choice']), None)
        if pick:
            return {'chosen': pick, 'bundled': bundled, 'reason': f"You chose version {pick['version']}."}
    best = max(usable, key=lambda c: (parse_version(c['version']), c['source'] == 'bundled'), default=bundled)
    return {'chosen': best, 'bundled': bundled, 'reason': ''}


def cleanup(bundled_version: str, root: Path | None = None, keep: int = KEEP) -> list[str]:
    """Remove user-installed versions that are not newer than the bundled one, and all but the ``keep`` newest of
    the others (the newest and the one before it stay for going back). Returns the removed versions."""
    removed = []
    state = read_state(root)
    newer = []
    for info in installed(root):
        if parse_version(info['version']) <= parse_version(bundled_version):
            shutil.rmtree(info['folder'], ignore_errors=True)
            removed.append(info['version'])
        else:
            newer.append(info)
    for info in newer[keep:]:
        if info['version'] != state['choice']:
            shutil.rmtree(info['folder'], ignore_errors=True)
            removed.append(info['version'])
    if removed and state['choice'] in removed:
        state['choice'] = 'newest'
        write_state(state, root)
    return removed


# ---- loading
def _purge():
    for name in [m for m in sys.modules if m == 'agent_hub' or m.startswith('agent_hub.')]:
        del sys.modules[name]


def load_package(pkg: Path):
    """Import ``agent_hub`` from ``pkg`` (a folder) so that every later ``import agent_hub…`` uses that copy."""
    _purge()
    pkg = Path(pkg)
    spec = importlib.util.spec_from_file_location('agent_hub', pkg / '__init__.py',
                                                  submodule_search_locations=[str(pkg)])
    module = importlib.util.module_from_spec(spec)
    sys.modules['agent_hub'] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        _purge()
        raise
    return module


def activate(bundled_pkg: Path, needs: tuple, root: Path | None = None, use_standalone: bool = True,
             probe=None) -> dict:
    """Load the newest compatible Agent Hub (see :func:`select`) and return what happened:
    ``{'version', 'source', 'path', 'bundled', 'note'}``. ``probe(module)`` may check the loaded copy further
    (raise to refuse it). Any failure falls back to the bundled copy; ``note`` is one sentence for the user."""
    bundled = package_info(Path(bundled_pkg))
    if not bundled:
        raise RuntimeError(f'The bundled Agent Hub at {bundled_pkg} is incomplete.')
    try:
        cleanup(bundled['version'], root)
    except OSError:
        pass
    extra = standalone_candidates() if use_standalone else []
    picked = select(bundled, needs, root, extra)
    chosen, note = picked['chosen'], ''
    if chosen['source'] != 'bundled':
        try:
            module = load_package(Path(chosen['path']))
            from importlib import import_module
            host = import_module('agent_hub.host')
            if not compatible(tuple(host.CONTRACT), tuple(needs)):
                raise RuntimeError(f'host contract {host.CONTRACT} does not fit')
            if probe is not None:
                probe(module)
        except BaseException as exc:                   # noqa: BLE001 — any failure: back to the bundled copy
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            _purge()
            if chosen['source'] == 'user':
                state = read_state(root)
                state['failed'][chosen['version']] = f'{type(exc).__name__}: {exc}'[:300]
                write_state(state, root)
            note = (f"Agent Hub {chosen['version']} could not be loaded ({type(exc).__name__}); using the version "
                    f"that comes with the app ({bundled['version']}).")
            chosen = picked['bundled']
    if chosen['source'] == 'bundled':
        load_package(Path(bundled['path']))
    return {'version': chosen['version'], 'source': chosen['source'], 'path': chosen['path'],
            'bundled': bundled['version'], 'note': note, 'reason': picked['reason'],
            'installed': [i['version'] for i in installed(root)]}


# ---- installing a downloaded release
TEXT_SUFFIXES = ('.py', '.ts', '.svg', '.json', '.md', '.txt', '.js', '.css', '.html', '.webmanifest', '.toml',
                 '.yml', '.desktop', '.sh')


def tree_sha256(pkg: Path) -> str:
    """The same tree hash as the release pin (``agent_hub.pin.json``, ``tools/build_dist.py``): every file's path
    and bytes in sorted order, caches and the built web interface (``web/dist``) left out, CRLF read as LF."""
    h = hashlib.sha256()
    pkg = Path(pkg)
    for p in sorted(pkg.rglob('*')):
        if p.is_dir():
            continue
        rel = p.relative_to(pkg).as_posix()
        if '__pycache__' in rel or '.pyc' in rel or rel.startswith('web/dist'):
            continue
        data = p.read_bytes()
        if p.suffix in TEXT_SUFFIXES:
            data = data.replace(b'\r\n', b'\n')
        h.update(rel.encode() + b'\0' + data + b'\0')
    return h.hexdigest()


def install_wheel(wheel: Path, expected_wheel_sha256: str, pin: dict | None = None, root: Path | None = None,
                  needs: tuple | None = None) -> dict:
    """Unpack a verified wheel into ``<versions>/<version>/agent_hub``. Refused (ValueError, nothing kept) when
    the wheel's SHA-256 is not the expected one, when the pin's wheel hash or package tree hash differ, or when
    its host contract does not fit ``needs``. Returns the installed copy's info."""
    wheel = Path(wheel)
    data = wheel.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if not expected_wheel_sha256 or got != expected_wheel_sha256:
        raise ValueError(f'Checksum mismatch for {wheel.name}: expected {str(expected_wheel_sha256)[:12]}…, got '
                         f'{got[:12]}…. Not installed.')
    pin = pin or {}
    pin_wheel = str(pin.get('wheel_sha256', ''))
    if pin_wheel and pin_wheel != got:
        raise ValueError('The wheel does not match the release pin. Not installed.')
    base = versions_dir(root)
    base.mkdir(parents=True, exist_ok=True)
    staging = base / f'.staging-{os.getpid()}-{int(time.time())}'
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                if not name.startswith('agent_hub/') or name.endswith('/'):
                    continue
                target = (staging / name).resolve()
                if staging.resolve() not in target.parents:
                    raise ValueError('unsafe path in the wheel: ' + name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(name))
        info = package_info(staging / 'agent_hub')
        if not info:
            raise ValueError('The wheel holds no complete agent_hub package.')
        want_tree = str(pin.get('tree_sha256', ''))
        if want_tree and tree_sha256(staging / 'agent_hub') != want_tree:
            raise ValueError('The package files do not match the release pin. Not installed.')
        if needs is not None and not compatible(info['contract'], tuple(needs)):
            raise ValueError(f"Agent Hub {info['version']} uses host contract {'.'.join(map(str, info['contract']))},"
                             f" which this app cannot use. Not installed.")
        manifest = {'version': info['version'], 'contract': list(info['contract']), 'wheel': wheel.name,
                    'wheel_sha256': got, 'tree_sha256': tree_sha256(staging / 'agent_hub'), 'verified': True,
                    'installed': time.time()}
        (staging / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding='utf8')
        final = base / info['version']
        old = base / f".old-{info['version']}-{os.getpid()}"
        if final.exists():
            os.replace(final, old)
        os.replace(staging, final)
        shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    state = read_state(root)
    state['failed'].pop(info['version'], None)
    if state['choice'] == 'bundled':
        state['choice'] = 'newest'                     # installing a version means: use it
    write_state(state, root)
    return dict(package_info(final / 'agent_hub'), folder=str(final), manifest=manifest, source='user')


def remove(version: str, root: Path | None = None) -> bool:
    for info in installed(root):
        if info['version'] == version:
            shutil.rmtree(info['folder'], ignore_errors=True)
            return True
    return False
