"""Mona, the standalone app, as SPM Studio's partner (v0.0.36, Qt-free).

SPM Studio and Mona are two programs. Each works alone; when both are installed they work together through the
engine the user's Mona uses (the Mona app's own engine on this computer, its background service, or the user's
server), never by running Mona inside SPM Studio:

* :func:`find_command` finds the installed Mona (``agent-hub``) and :func:`launch` opens it (or brings it forward);
* :func:`link` asks Mona (``agent-hub link``) where its engine is and registers SPM Studio with it;
* :class:`Client` talks to that engine (``/api/v1``) with the device token Mona gave;
* :class:`FolderSync` keeps a folder of SPM Studio and Mona's copy of it in step, both ways, so a script patched
  from the phone reaches SPM Studio at its next start. A file changed on both sides keeps SPM Studio's version and
  Mona's arrives next to it as ``<name>.from-mona<ext>``: nothing is lost.

Nothing here imports Mona: it lives in its own environment.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

APP_ID = 'spm-studio'
COMMAND_ENV = 'SPM_MONA_COMMAND'
SKIP_NAMES = {'.git', '__pycache__', '.DS_Store', '.mona-sync', 'node_modules', '.venv', '.factory_backups'}
MAX_FILE = 50_000_000
CONFLICT_MARK = '.from-mona'


class MonaUnavailable(RuntimeError):
    """A message meant for the user."""


# ------------------------------------------------------------------ the installed app
def _candidates() -> list[Path]:
    home = Path.home()
    out = []
    data = Path(os.environ.get('XDG_DATA_HOME') or home / '.local' / 'share')
    out += [home / '.local' / 'bin' / 'agent-hub', data / 'agent-hub-app' / 'venv' / 'bin' / 'agent-hub',
            Path('/opt/agent-hub/bin/agent-hub'), Path('/usr/local/bin/agent-hub')]
    local = os.environ.get('LOCALAPPDATA')
    if local:                                               # Windows (the venv of Mona's install guide)
        out += [Path(local) / 'agent-hub-venv' / 'Scripts' / 'agent-hub.exe',
                Path(local) / 'Mona' / 'venv' / 'Scripts' / 'agent-hub.exe']
    if sys.platform == 'darwin':
        out += [home / 'Library' / 'Application Support' / 'agent-hub-app' / 'venv' / 'bin' / 'agent-hub']
    return out


def find_command() -> list[str] | None:
    """The command that starts the installed Mona (``SPM_MONA_COMMAND`` first, for developers and tests)."""
    configured = os.environ.get(COMMAND_ENV, '').strip()
    if configured:
        if configured.lower() in ('none', 'off', '0'):
            return None
        return configured.split('\x1f') if '\x1f' in configured else [configured]
    found = shutil.which('agent-hub')
    if found:
        return [found]
    for path in _candidates():
        if path.is_file() and os.access(path, os.X_OK):
            return [str(path)]
    return None


def installed() -> bool:
    return find_command() is not None


def launch(*args: str) -> bool:
    """Open Mona (a second start brings the open window forward). Returns False when Mona is not installed."""
    command = find_command()
    if command is None:
        return False
    kwargs = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL,
              'close_fds': True}
    if sys.platform == 'win32':
        kwargs['creationflags'] = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(
            subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    else:
        kwargs['start_new_session'] = True
    env = dict(os.environ)
    for name in ('QT_QPA_PLATFORM', 'PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV'):
        if name == 'QT_QPA_PLATFORM' and env.get(name) == 'offscreen':
            continue                                    # tests start a window-less Mona
        env.pop(name, None)
    try:
        subprocess.Popen(command + list(args), env=env, **kwargs)
    except OSError:
        return False
    return True


# ------------------------------------------------------------------ 0.0.37: the link without Mona's command
def mona_data_dir() -> Path:
    """Where Mona keeps its settings on this computer (the same rule as Mona's own)."""
    env = os.environ.get('AGENT_HUB_DATA', '').strip()
    if env:
        base = Path(env).expanduser()
    elif sys.platform == 'win32':
        base = Path(os.environ.get('APPDATA', Path.home() / 'AppData' / 'Roaming')) / 'Agent Hub'
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support' / 'Agent Hub'
    else:
        base = Path(os.environ.get('XDG_DATA_HOME', '') or Path.home() / '.local' / 'share') / 'agent-hub'
    return base / 'hub'


def _keyring_token(url: str) -> str:
    """This computer's device token for Mona's server: the entry Mona's app keeps in the system keyring."""
    from urllib.parse import urlsplit
    parts = urlsplit(url.strip())
    name = 'agent-hub-server:' + f'{parts.scheme}://{parts.netloc}'.lower()
    try:
        import keyring
        return keyring.get_password('spm-studio-ai', name) or ''
    except Exception:
        return ''


def _hello(url: str, timeout: float = 4.0) -> dict | None:
    try:
        with urllib.request.urlopen(url.rstrip('/') + '/api/v1/hello', timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf8') or '{}') if resp.status == 200 else None
    except (OSError, ValueError):
        return None


def known_to_this_computer() -> bool:
    """Mona was set up on this computer (its settings exist), whether or not its command is found."""
    return (mona_data_dir() / 'settings.json').is_file()


def native_link() -> dict:
    """Where Mona's engine is, read from Mona's own settings: works with any version of the Mona app on this
    computer (an older app has no ``link`` command), as long as the engine itself is recent enough."""
    root = mona_data_dir()
    try:
        conf = json.loads((root / 'settings.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        raise MonaUnavailable('Mona is not set up on this computer: open Mona once.') from None
    out = {'data_root': str(root), 'native': True}
    remote = str(conf.get('remote_url') or '').strip()
    if conf.get('mode') == 'remote' and remote:
        hello = _hello(remote)
        out.update(mode='server', url=remote.rstrip('/'), token=_keyring_token(remote), running=hello is not None,
                   engine_version=str((hello or {}).get('version', '')), contract=list((hello or {}).get('contract') or []))
        return out
    url = token = ''
    try:
        url = str(json.loads((root / 'engine' / 'server.json').read_text(encoding='utf8')).get('url') or '')
        token = (root / 'engine' / 'local-token').read_text(encoding='utf8').strip()
    except (OSError, ValueError):
        pass
    hello = _hello(url) if url else None
    out.update(mode='local', url=url if hello else '', token=token if hello else '', running=hello is not None,
               engine_version=str((hello or {}).get('version', '')), contract=list((hello or {}).get('contract') or []))
    return out


def explain(where: dict) -> str:
    """Why the link is not working, in one sentence for the user ('' when it works)."""
    if where.get('running') and where.get('url') and where.get('token'):
        contract = tuple(int(x) for x in (where.get('contract') or [])[:2]) if where.get('contract') else None
        if contract is not None and contract < (1, 7):
            return (f"Mona on {where['url']} is version {where.get('engine_version') or 'older than 0.18'}: "
                    'update it (Mona › Settings › Updates) so it can work with SPM Studio.')
        return ''
    if where.get('mode') == 'server':
        if not where.get('running'):
            return f"Mona's server ({where.get('url')}) does not answer now."
        return ("This computer is not paired with Mona's server yet (or the system keyring is locked): open the "
                'Mona app here once and pair it.')
    return 'Mona is not running on this computer: open Mona (its folders are linked as soon as it runs).'


def link(register: dict | None = None, timeout: float = 45.0) -> dict:
    """Where Mona's engine is, and SPM Studio registered with it: ``agent-hub link`` (Mona 0.18+) and, when this
    computer's Mona app is older or its command is not found, Mona's own settings read directly."""
    try:
        return _command_link(register, timeout)
    except MonaUnavailable as first:
        if not known_to_this_computer():
            raise
        try:
            return native_link()
        except MonaUnavailable:
            raise first from None


def _command_link(register: dict | None = None, timeout: float = 45.0) -> dict:
    command = find_command()
    if command is None:
        raise MonaUnavailable('Mona is not installed')
    args = command + ['link'] + (['--register', '-'] if register is not None else [])
    env = dict(os.environ)
    for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV'):
        env.pop(name, None)
    try:
        done = subprocess.run(args, input=json.dumps(register) if register is not None else '', text=True,
                              capture_output=True, timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        raise MonaUnavailable(f'Mona could not be asked ({exc})') from exc
    line = (done.stdout or '').strip().splitlines()[-1:] or ['']
    try:
        data = json.loads(line[0])
    except ValueError:
        raise MonaUnavailable('This Mona is too old to work with SPM Studio: update it (Mona › Settings › '
                              'Updates).') from None
    if not isinstance(data, dict) or 'mode' not in data:
        raise MonaUnavailable('Unexpected answer from Mona')
    return data


# ------------------------------------------------------------------ the engine's API
class Client:
    def __init__(self, url: str, token: str):
        self.url = url.rstrip('/')
        self.token = token

    def request(self, method: str, path: str, body=None, raw: bytes | None = None, timeout: float = 30.0):
        headers = {'Authorization': 'Bearer ' + self.token}
        data = None
        if raw is not None:
            data = raw
            headers['Content-Type'] = 'application/octet-stream'
        elif body is not None:
            data = json.dumps(body).encode('utf8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = resp.read()
                kind = resp.headers.get('Content-Type', '')
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read().decode('utf8')).get('error') or exc.reason
            except (ValueError, OSError):
                message = exc.reason
            raise MonaUnavailable(f'Mona: {message}') from exc
        except (OSError, ValueError) as exc:
            raise MonaUnavailable(f'Mona cannot be reached ({exc})') from exc
        return json.loads(payload.decode('utf8') or 'null') if 'json' in kind else payload

    def get(self, path, **kw):
        return self.request('GET', path, **kw)

    def post(self, path, body=None, **kw):
        return self.request('POST', path, body if body is not None else {}, **kw)

    def put(self, path, body=None, **kw):
        return self.request('PUT', path, body, **kw)

    def delete(self, path, **kw):
        return self.request('DELETE', path, **kw)

    @staticmethod
    def q(**params) -> str:
        return '?' + urllib.parse.urlencode(params)


# ------------------------------------------------------------------ folders kept in step
def digest(data: bytes) -> str:
    """The same fingerprint as Mona's (CRLF counted as LF in text files, so Windows and Linux agree)."""
    if b'\0' not in data[:8000]:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def manifest(folder: Path) -> dict:
    out = {}
    folder = Path(folder)
    if not folder.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_NAMES and not d.endswith('.egg-info'))
        for name in sorted(filenames):
            if name in SKIP_NAMES or name.endswith(('.pyc', '.mona-tmp')) or name.startswith('.factory_state'):
                continue
            path = Path(dirpath) / name
            try:
                if path.stat().st_size > MAX_FILE:
                    continue
                out[path.relative_to(folder).as_posix()] = {'sha': digest(path.read_bytes())}
            except OSError:
                continue
    return out


class FolderSync:
    """One folder of SPM Studio and Mona's synced copy (``direction`` 'both', or 'push': SPM Studio's side wins)."""

    def __init__(self, key: str, local: Path, base_dir: Path, direction: str = 'both'):
        self.key, self.local, self.direction = key, Path(local), direction
        self.base_file = Path(base_dir) / f'{APP_ID}-{key}.json'

    def _base(self, engine: str) -> dict:
        try:
            data = json.loads(self.base_file.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}
        if data.get('engine') != engine or data.get('local') != str(self.local):
            return {}                                   # another engine or folder: start again (nothing deleted)
        return data.get('files') or {}

    def _save_base(self, engine: str, files: dict):
        self.base_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.base_file.with_suffix('.tmp')
        tmp.write_text(json.dumps({'engine': engine, 'local': str(self.local), 'files': files, 'at': time.time()}),
                       encoding='utf8')
        os.replace(tmp, self.base_file)

    def sync(self, client: Client, engine: str) -> dict:
        report = {'pulled': [], 'pushed': [], 'deleted_here': [], 'deleted_there': [], 'conflicts': []}
        self.local.mkdir(parents=True, exist_ok=True)
        base_path = f'/api/v1/apps/{APP_ID}/sync/{self.key}'
        remote = {k: v['sha'] for k, v in (client.get(base_path).get('files') or {}).items()}
        local = {k: v['sha'] for k, v in manifest(self.local).items()}
        base = self._base(engine)
        out = {}

        def pull(rel):
            data = client.get(base_path + '/file' + Client.q(path=rel))
            target = self.local / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name('.' + target.name + '.mona-tmp')
            tmp.write_bytes(data)
            os.replace(tmp, target)
            return digest(data)

        def push(rel):
            data = (self.local / rel).read_bytes()
            client.request('PUT', base_path + '/file' + Client.q(path=rel), raw=data)
            return digest(data)

        for rel in sorted(set(remote) | set(local) | set(base)):
            lv, rv, bv = local.get(rel), remote.get(rel), base.get(rel)
            try:
                if lv == rv:
                    if lv:
                        out[rel] = lv
                    continue
                if self.direction == 'push':
                    if lv:
                        out[rel] = push(rel)
                        report['pushed'].append(rel)
                    else:
                        client.delete(base_path + '/file' + Client.q(path=rel))
                        report['deleted_there'].append(rel)
                    continue
                if lv == bv:                            # changed in Mona only
                    if rv is None:
                        (self.local / rel).unlink(missing_ok=True)
                        report['deleted_here'].append(rel)
                    else:
                        out[rel] = pull(rel)
                        report['pulled'].append(rel)
                elif rv == bv:                          # changed here only
                    if lv is None:
                        client.delete(base_path + '/file' + Client.q(path=rel))
                        report['deleted_there'].append(rel)
                    else:
                        out[rel] = push(rel)
                        report['pushed'].append(rel)
                elif lv is None:                        # deleted here, changed in Mona: keep the change
                    out[rel] = pull(rel)
                    report['pulled'].append(rel)
                elif rv is None:                        # deleted in Mona, changed here: keep the change
                    out[rel] = push(rel)
                    report['pushed'].append(rel)
                else:                                   # changed on both sides: SPM Studio's stays, Mona's beside it
                    p = Path(rel)
                    copy = (p.parent / f'{p.stem}{CONFLICT_MARK}{p.suffix}').as_posix()
                    data = client.get(base_path + '/file' + Client.q(path=rel))
                    (self.local / copy).parent.mkdir(parents=True, exist_ok=True)
                    (self.local / copy).write_bytes(data)
                    out[rel] = push(rel)
                    client.request('PUT', base_path + '/file' + Client.q(path=copy), raw=data)
                    out[copy] = digest(data)
                    report['conflicts'].append(rel)
            except (OSError, MonaUnavailable):
                if bv:
                    out[rel] = bv                       # try again next time
        self._save_base(engine, out)
        return report


def state_dir() -> Path:
    try:
        from spm_studio.core import paths
        folder = Path(paths.data_dir()) / 'mona'
    except Exception:
        folder = Path(tempfile.gettempdir()) / 'spm-studio-mona'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


# ------------------------------------------------------------------ installing the app (Settings › Updates, installers)
def _download(url: str, target: Path, timeout: float = 300):
    from .mona_module import _get
    target.write_bytes(_get(url, timeout=timeout))
    return target


def install(source: Path | None = None, log=print) -> dict:
    """Install the standalone Mona app for this user: from ``source`` (the ``mona/`` folder of the "with Mona"
    download: its wheel, checksum file and Mona's own installer) or the newest release that links with SPM Studio.
    Mona gets its own environment, menu entry and updates (Mona › Settings › Updates). Raises
    :class:`MonaUnavailable` with a sentence for the user."""
    from . import mona_module
    source = Path(source) if source else None
    wheel = next(iter(sorted(source.glob('agent_hub-*.whl'))), None) if source and source.is_dir() else None
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        rel = None
        if wheel is not None:
            sums = source / 'SHA256SUMS.txt'
            if sums.is_file():
                expected = mona_module._expected_sha(sums.read_text(encoding='utf8', errors='replace'), wheel.name)
                if expected and hashlib.sha256(wheel.read_bytes()).hexdigest() != expected:
                    raise MonaUnavailable(f'{wheel.name}: checksum mismatch, not installed')
        else:
            try:
                rel = mona_module.latest_release(needs=mona_module.LINK_NEEDS)
            except mona_module.MonaError as exc:
                raise MonaUnavailable(str(exc)) from exc
            wheel = _download(rel['wheel_url'], tmp / rel['wheel'])
            expected = mona_module._expected_sha(mona_module._get(rel['sums_url'], timeout=30).decode('utf8', 'replace'),
                                                 wheel.name)
            if not expected or hashlib.sha256(wheel.read_bytes()).hexdigest() != expected:
                raise MonaUnavailable('The Mona download does not match its checksum: nothing was installed')
        if sys.platform == 'win32':
            return _install_windows(wheel, log)
        script = source / 'install-desktop.sh' if source and (source / 'install-desktop.sh').is_file() else None
        if script is None:
            if rel is None:
                try:
                    rel = mona_module.latest_release(needs=mona_module.LINK_NEEDS)
                except mona_module.MonaError as exc:
                    raise MonaUnavailable(str(exc)) from exc
            if not rel.get('script_url'):
                raise MonaUnavailable('This Mona release has no desktop installer')
            script = _download(rel['script_url'], tmp / 'install-desktop.sh', timeout=60)
        log(f'Installing Mona from {wheel.name} (its own app, with its menu entry)…')
        env = dict(os.environ)
        for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV'):
            env.pop(name, None)
        done = subprocess.run(['bash', str(script), '--wheel', str(wheel), '--no-start'], capture_output=True,
                              text=True, timeout=1800, env=env, stdin=subprocess.DEVNULL)
        for line in (done.stdout or '').splitlines()[-6:]:
            log(line)
        if done.returncode != 0:
            raise MonaUnavailable('Mona could not be installed: ' + ((done.stderr or done.stdout or '').strip()[-400:]
                                                                    or f'exit code {done.returncode}'))
    command = find_command()
    return {'installed': command is not None, 'command': command}


def _install_windows(wheel: Path, log) -> dict:
    """Mona's install guide for Windows: its own venv, the wheel with [all], the Start menu shortcut."""
    local = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
    venv = local / 'agent-hub-venv'
    py = shutil.which('py')
    base = [py, '-3'] if py else [sys.executable]
    log('Installing Mona (its own app)…')
    steps = [base + ['-m', 'venv', str(venv)],
             [str(venv / 'Scripts' / 'python.exe'), '-m', 'pip', 'install', '-q', '--upgrade', 'pip'],
             [str(venv / 'Scripts' / 'python.exe'), '-m', 'pip', 'install', '-q', f'{wheel}[all]']]
    for step in steps:
        if step[0] is None:
            continue
        done = subprocess.run(step, capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
        if done.returncode != 0:
            raise MonaUnavailable('Mona could not be installed: ' + (done.stderr or done.stdout or '').strip()[-400:])
    exe = venv / 'Scripts' / 'agent-hub.exe'
    try:
        subprocess.run([str(exe), 'install-desktop'], capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
    return {'installed': exe.is_file(), 'command': [str(exe)]}


def ensure(log=print) -> dict:
    """After an SPM Studio update: who used Mona inside SPM Studio (the old module) gets the standalone app."""
    if installed():
        return {'installed': True}
    try:
        from . import mona_module
        if not (mona_module.choice() or mona_module.used_before()):
            return {'installed': False}
    except Exception:
        return {'installed': False}
    try:
        return install(log=log)
    except MonaUnavailable as exc:
        log(f'Mona was not installed now ({exc}); install it in SPM Studio › Settings › Updates.')
        return {'installed': False}


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog='python -m spm_studio.assistant.mona_app',
                                     description='Mona, the standalone app that works with SPM Studio')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    p = sub.add_parser('install')
    p.add_argument('--from', dest='source', help='folder with the wheel (the "with Mona" download)')
    sub.add_parser('ensure')
    args = parser.parse_args(argv)
    if args.command == 'status':
        command = find_command()
        print(json.dumps({'installed': command is not None, 'command': command}))
        return 0
    try:
        result = install(Path(args.source) if args.source else None) if args.command == 'install' else ensure()
    except MonaUnavailable as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
