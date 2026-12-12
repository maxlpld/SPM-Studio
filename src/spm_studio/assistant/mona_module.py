"""Mona, SPM Studio's AI assistant, as a module you can install, update and remove on its own (0.0.33, Qt-free).

SPM Studio and Mona are separate programs. Mona lives in its own versions folder
(``<Mona data>/versions/<version>/agent_hub``), outside SPM Studio's install, so:

* an SPM Studio update never changes Mona, and a Mona update (Mona › Settings › Updates) never needs an SPM Studio
  release;
* **Install Mona** (SPM Studio › Settings › Updates) downloads the newest Mona release that fits SPM Studio's host
  contract, checks it (SHA-256 of the wheel against the release's checksum file and its pin, then the package files)
  and unpacks it there; the "with Mona" download carries that release in its ``mona/`` folder and its installer
  installs it from there, without the network;
* **Uninstall Mona** turns the module off and removes the copies SPM Studio installed. Mona's data (chats, notes,
  calendar, settings) stays in Mona's data folder, so installing it again finds everything;
* without Mona, SPM Studio shows nothing of it: no Mona button, no menu entry, no to-do or calendar entries.

At start, :func:`activate` loads the newest compatible copy: a module copy, a copy installed in this Python
environment (developers: ``pip install -e ../Agent-Hub``), or the standalone Mona app on the same computer.

Command line (the installers use it)::

    python -m spm_studio.assistant.mona_module status
    python -m spm_studio.assistant.mona_module install [--from FOLDER]
    python -m spm_studio.assistant.mona_module uninstall
    python -m spm_studio.assistant.mona_module ensure     # after an update: keep Mona for those who used it
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from . import mona_versions as mv

NEEDS = (1, 3)                       # the host contract SPM Studio is written for
LINK_NEEDS = (1, 7)                  # v0.0.36: Mona as its own app, linked with SPM Studio (agent-hub link)
DEFAULT_REPO = 'maxlpld/Agent-Hub'
STATE_FILE = 'mona.json'             # in SPM Studio's settings folder: {"enabled": true | false}
SKIP_REQUIREMENTS = ('pyside6',)     # SPM Studio brings its own Qt
_active: dict | None = None


class MonaError(RuntimeError):
    """A message meant for the user."""


# ------------------------------------------------------------------ the on / off choice
def _state_path() -> Path:
    configured = os.environ.get('XDG_CONFIG_HOME')
    if configured:                                    # the same folder as spm_studio.core.paths.config_dir()
        return Path(configured) / 'spm-studio-ai' / STATE_FILE
    try:
        from spm_studio.core import paths
        folder = paths.config_dir()
    except Exception:
        folder = Path.home() / '.config' / 'spm-studio-ai'
    return Path(folder) / STATE_FILE


def _read_state() -> dict:
    try:
        data = json.loads(_state_path().read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def set_enabled(on: bool):
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(_read_state(), enabled=bool(on), changed=time.time())
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=1), encoding='utf8')
    os.replace(tmp, path)


def choice() -> bool | None:
    """True / False when the user chose (Install / Uninstall), None before any choice."""
    value = _read_state().get('enabled')
    return value if isinstance(value, bool) else None


def used_before() -> bool:
    """Mona has data on this computer (chats, settings): it was used, inside SPM Studio or as its own app."""
    root = mv.data_root()
    return any((root / name).exists() for name in ('hub', 'settings.json', 'engine'))


# ------------------------------------------------------------------ copies on this computer
def environment_copy() -> dict:
    """A Mona installed in this Python environment (developers, the test suite), not loaded yet."""
    if 'agent_hub' in sys.modules:
        module = sys.modules['agent_hub']
        paths = list(getattr(module, '__path__', []) or [])
        info = mv.package_info(Path(paths[0])) if paths else {}
        return dict(info, source='environment') if info else {}
    try:
        spec = importlib.util.find_spec('agent_hub')
    except (ImportError, ValueError):
        spec = None
    if spec is None or not spec.submodule_search_locations:
        return {}
    info = mv.package_info(Path(list(spec.submodule_search_locations)[0]))
    return dict(info, source='environment') if info else {}


def _standalone_allowed() -> bool:
    return not os.environ.get('SPM_STUDIO_NO_STANDALONE_HUB')


def candidates(root: Path | None = None, use_standalone: bool | None = None) -> list[dict]:
    """Every compatible copy, newest first (module copies first among equal versions)."""
    if use_standalone is None:
        use_standalone = _standalone_allowed()
    pool = mv.installed(root)
    env = environment_copy()
    if env:
        pool.append(env)
    if use_standalone:
        try:
            pool += mv.standalone_candidates()
        except (OSError, RuntimeError):                # e.g. no home folder: no standalone app to find
            pass
    seen, out = set(), []
    for c in pool:
        if not c.get('contract') or not mv.compatible(tuple(c['contract']), NEEDS) or c['path'] in seen:
            continue
        seen.add(c['path'])
        out.append(c)
    order = {'user': 0, 'environment': 1, 'standalone': 2}
    return sorted(out, key=lambda c: (mv.parse_version(c['version']), -order.get(c['source'], 3)), reverse=True)


def enabled(root: Path | None = None) -> bool:
    chosen = choice()
    if chosen is not None:
        return chosen
    return bool(candidates(root))                  # no choice yet: on when a copy is there (e.g. "with Mona")


# ------------------------------------------------------------------ loading at start
def activate(log=None, root: Path | None = None, use_standalone: bool | None = None) -> dict:
    """Load the Mona to use, before anything imports ``agent_hub``. Never raises."""
    global _active
    if _active is not None:
        return info()
    if use_standalone is None:
        use_standalone = _standalone_allowed()
    if not enabled(root):
        _active = {'source': 'off', 'version': '', 'note': '', 'why': f'turned off or not installed (choice {choice()})'}
        return info()
    state = mv.read_state(root)
    pool = [c for c in candidates(root, use_standalone)
            if not (c['source'] == 'user' and c['version'] in state['failed'])]
    if state['choice'] not in ('newest', 'bundled'):
        pool.sort(key=lambda c: c['version'] != state['choice'])          # a version chosen on Mona's page first
    note, last_error = '', ''
    for c in pool:
        try:
            if c['source'] == 'environment' and 'agent_hub' in sys.modules:
                module = sys.modules['agent_hub']
            else:
                module = mv.load_package(Path(c['path']))
            from importlib import import_module
            host = import_module('agent_hub.host')
            if not mv.compatible(tuple(host.CONTRACT), NEEDS):
                raise RuntimeError(f'host contract {host.CONTRACT} does not fit')
            _active = {'source': c['source'], 'version': getattr(module, '__version__', c['version']),
                       'path': c['path'], 'note': note}
            break
        except BaseException as exc:                  # noqa: BLE001 — try the next copy
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            mv._purge()
            if c['source'] == 'user':
                state['failed'][c['version']] = f'{type(exc).__name__}: {exc}'[:300]
                try:
                    mv.write_state(state, root)
                except OSError:
                    pass
            note = f"Mona {c['version']} could not be loaded ({type(exc).__name__})."
            last_error = f'{type(exc).__name__}: {exc}'[:300]
    else:
        why = f"{len(pool)} candidate(s) failed: {last_error}" if pool else 'no compatible copy found'
        _active = {'source': 'none', 'version': '', 'why': why, 'note': note or (
            'Mona is on, but no copy that fits this SPM Studio was found: Settings › Updates › Install Mona.'
            if choice() else '')}
    if log is not None and _active.get('note'):
        try:
            log(_active['note'])
        except Exception:
            pass
    return info()


def available() -> bool:
    """Mona is loaded: SPM Studio shows its button, menus, to-do and calendar. The app's start activates Mona
    first; a main window made without it (tests, extensions' tools) activates it here."""
    if _active is None:
        activate()
    if not _active or _active.get('source') in ('off', 'none'):
        return False
    if 'agent_hub' not in sys.modules and _active.get('path'):     # removed meanwhile: the chosen copy again
        try:
            mv.load_package(Path(_active['path']))
        except Exception:
            return False
    return 'agent_hub' in sys.modules


def info() -> dict:
    """What the Updates pages show: ``{'enabled', 'active', 'source', 'note', 'installed', 'needs', 'bundled',
    'host_version'}`` (``bundled`` is empty: SPM Studio ships no copy of Mona)."""
    try:
        from spm_studio.core.updates import current_version
        host_version = current_version()
    except Exception:
        host_version = ''
    data = dict(_active or {})
    try:
        installed = [i['version'] for i in mv.installed()]
    except OSError:
        installed = []
    return {'enabled': data.get('source') not in ('off',) if data else enabled(), 'active': data.get('version', ''),
            'source': data.get('source', ''), 'note': data.get('note', ''), 'installed': installed,
            'needs': NEEDS, 'bundled': '', 'host_version': host_version, 'choice': choice(), 'why': data.get('why', '')}


# ------------------------------------------------------------------ installing
def repository() -> str:
    try:
        from spm_studio.core.updates import config
        return str(config().get('mona_repository') or DEFAULT_REPO)
    except Exception:
        return DEFAULT_REPO


def _get(url: str, timeout: float = 60, progress=None) -> bytes:
    from spm_studio.core import updates
    accept = 'application/vnd.github+json' if '/api.github.com/' in url or url.startswith(updates.API) else \
        'application/octet-stream'
    return updates._get(url, timeout=timeout, accept=accept, progress=progress)


def latest_release(include_prereleases: bool = False, needs: tuple = NEEDS) -> dict:
    """The newest Mona release that fits SPM Studio: ``{'tag', 'version', 'wheel', 'wheel_url', 'pin', 'sums_url',
    'script_url'}`` (v0.0.36: ``script_url`` is Mona's own desktop installer, ``needs`` the host contract wanted)."""
    from spm_studio.core import updates
    try:
        releases = json.loads(_get(f'{updates.API}/repos/{repository()}/releases?per_page=20', timeout=20))
    except Exception as exc:
        raise MonaError(f'The Mona releases could not be read ({exc}). Check the internet connection.') from exc
    for rel in releases if isinstance(releases, list) else []:
        if rel.get('draft') or (rel.get('prerelease') and not include_prereleases):
            continue
        assets = {a.get('name', ''): a.get('browser_download_url', '') for a in rel.get('assets') or []}
        wheel = next((n for n in assets if re.fullmatch(r'agent_hub-[\w.]+-py3-none-any\.whl', n)), '')
        if not wheel or 'agent_hub.pin.json' not in assets or 'SHA256SUMS.txt' not in assets:
            continue
        try:
            pin = json.loads(_get(assets['agent_hub.pin.json'], timeout=20))
        except Exception:
            continue
        if not mv.compatible(tuple(pin.get('contract') or (0, 0)), needs):
            continue
        return {'tag': rel.get('tag_name', ''), 'version': str(pin.get('version', '')), 'wheel': wheel,
                'wheel_url': assets[wheel], 'pin': pin, 'sums_url': assets['SHA256SUMS.txt'],
                'script_url': assets.get('install-desktop.sh', '')}
    raise MonaError('No Mona release that fits this SPM Studio was found.')


def _expected_sha(sums: str, name: str) -> str:
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip('*') == name:
            return parts[0].lower()
    return ''


def requirements(wheel: Path) -> list[str]:
    """``Requires-Dist`` of the wheel without extras (Qt left out: SPM Studio brings it)."""
    out = []
    with zipfile.ZipFile(wheel) as z:
        meta = next((n for n in z.namelist() if n.endswith('.dist-info/METADATA')), '')
        text = z.read(meta).decode('utf8', 'replace') if meta else ''
    for line in text.splitlines():
        if not line.startswith('Requires-Dist:'):
            continue
        spec = line.split(':', 1)[1].strip()
        if 'extra ==' in spec:
            continue
        name = re.split(r'[\s<>=!~;\[(]', spec, maxsplit=1)[0]
        if name and name.lower() not in SKIP_REQUIREMENTS:
            out.append(spec)
    return out


def ensure_requirements(wheel: Path, log=None) -> list[str]:
    """Install the Python packages Mona needs that this environment lacks (best effort). Returns what was missing."""
    from importlib import metadata
    missing = []
    for spec in requirements(wheel):
        name = re.split(r'[\s<>=!~;\[(]', spec, maxsplit=1)[0]
        marker = spec.split(';', 1)[1].strip() if ';' in spec else ''
        if marker and 'win32' in marker and not sys.platform.startswith('win'):
            continue
        try:
            metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(spec.split(';', 1)[0].strip())
    if missing:
        if log:
            log('Installing what Mona needs: ' + ', '.join(missing))
        try:
            subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', *missing], check=True, timeout=600,
                           stdin=subprocess.DEVNULL, capture_output=True)
        except (OSError, subprocess.SubprocessError) as exc:
            if log:
                log(f'Could not install {", ".join(missing)} ({type(exc).__name__}); Mona may miss some features.')
    return missing


def install(source: Path | None = None, progress=None, log=None, root: Path | None = None) -> dict:
    """Install Mona as SPM Studio's module: from ``source`` (a folder with the release's wheel, pin and checksum
    file, as in the "with Mona" download) or the newest compatible release on GitHub. Turns the module on.
    Raises :class:`MonaError` with a sentence for the user."""
    say = log or (lambda _line: None)
    with tempfile.TemporaryDirectory(prefix='spm-mona-') as tmp:
        if source is not None:
            folder = Path(source)
            wheels = sorted(folder.glob('agent_hub-*.whl'))
            if not wheels or not (folder / 'agent_hub.pin.json').is_file() or not (folder / 'SHA256SUMS.txt').is_file():
                raise MonaError(f'{folder} holds no complete Mona release (wheel, pin and checksum file).')
            wheel = wheels[-1]
            pin = json.loads((folder / 'agent_hub.pin.json').read_text(encoding='utf8'))
            sums = (folder / 'SHA256SUMS.txt').read_text(encoding='utf8')
        else:
            say('Looking for the newest Mona release…')
            rel = latest_release()
            say(f"Downloading Mona {rel['version']}…")
            wheel = Path(tmp) / rel['wheel']
            try:
                wheel.write_bytes(_get(rel['wheel_url'], timeout=300, progress=progress))
                sums = _get(rel['sums_url'], timeout=30).decode('utf8', 'replace')
            except Exception as exc:
                raise MonaError(f'Mona could not be downloaded ({exc}).') from exc
            pin = rel['pin']
        expected = _expected_sha(sums, wheel.name)
        if not expected:
            raise MonaError(f'The checksum file does not list {wheel.name}. Not installed.')
        say('Checking and unpacking…')
        try:
            installed = mv.install_wheel(wheel, expected, pin, root=root, needs=NEEDS)
        except ValueError as exc:
            raise MonaError(str(exc)) from exc
        ensure_requirements(wheel, say)
    set_enabled(True)
    say(f"Mona {installed['version']} is installed. It starts with SPM Studio from the next start.")
    return {'version': installed['version'], 'folder': installed['folder']}


def uninstall(root: Path | None = None) -> dict:
    """Turn the module off and remove the copies SPM Studio installed. Mona's data is kept."""
    set_enabled(False)
    removed = []
    for c in mv.installed(root):
        if mv.remove(c['version'], root):
            removed.append(c['version'])
    return {'removed': removed, 'data_kept': str(mv.data_root())}


def ensure(log=None, root: Path | None = None) -> dict:
    """After an SPM Studio update (the installers call it), and at start: someone who used Mona keeps it. Before
    0.0.33 Mona came inside SPM Studio; now it is a module, installed here when it is on (or was used) and missing."""
    chosen = choice()
    if chosen is False:
        return {'action': 'none', 'reason': 'Mona is turned off.'}
    if candidates(root):
        return {'action': 'none', 'reason': 'Mona is installed.'}
    if chosen is None and not used_before():
        return {'action': 'none', 'reason': 'Mona was never used here.'}
    try:
        return dict(install(log=log, root=root), action='installed')
    except MonaError as exc:
        return {'action': 'failed', 'reason': str(exc)}


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog='python -m spm_studio.assistant.mona_module',
                                     description="Install, remove or check Mona, SPM Studio's AI assistant module.")
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    i = sub.add_parser('install')
    i.add_argument('--from', dest='source', default='', help='a folder with the release files (offline)')
    sub.add_parser('uninstall')
    sub.add_parser('ensure')
    args = parser.parse_args(argv)
    try:
        if args.command == 'install':
            result = install(Path(args.source) if args.source else None, log=print)
        elif args.command == 'uninstall':
            result = uninstall()
            print("Mona is removed from SPM Studio; its data stays in", result['data_kept'])
        elif args.command == 'ensure':
            result = ensure(log=print)
            print(result.get('reason') or ('Mona ' + result.get('version', '') + ' installed.'))
        else:
            result = {'enabled': enabled(), 'choice': choice(),
                      'copies': [{k: c[k] for k in ('version', 'source', 'path')} for c in candidates()]}
            print(json.dumps(result, indent=1))
    except MonaError as exc:
        print('Mona: ' + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
