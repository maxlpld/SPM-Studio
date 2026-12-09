"""v0.0.22: Agent Hub (Mona) — the web interface in SPM Studio's docked panel, the host-contract check, and the copy of
older assistant data into the new engine (originals untouched). v0.0.33: Mona is a module: installing it only from a
verified release, and the "with Mona" download."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name, folder in (('XDG_CONFIG_HOME', 'config'), ('XDG_DATA_HOME', 'data'), ('XDG_CACHE_HOME', 'cache')):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('AGENT_HUB_DATA', raising=False)
    monkeypatch.setenv('SPM_STUDIO_BETA_NO_KEYRING', '1')
    monkeypatch.setenv('SPM_STUDIO_BETA_API', 'http://127.0.0.1:9')
    monkeypatch.setenv('SPM_STUDIO_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('SPM_STUDIO_NO_ONBOARDING', '1')
    (tmp_path / 'home').mkdir()
    return tmp_path


def test_mona_module_has_its_web_interface_and_fits():
    """v0.0.33: no copy in SPM Studio; the Mona module (installed in the test environment) brings its web pages."""
    assert not (ROOT / 'src' / 'agent_hub').exists()
    import agent_hub
    from agent_hub import host
    from spm_studio.assistant import CONTRACT_RANGE
    assert host.compatible(*CONTRACT_RANGE) and tuple(int(x) for x in agent_hub.__version__.split('.')[:3]) >= (0, 12, 0)
    assert (Path(agent_hub.__file__).resolve().parent / 'web' / 'src' / 'index.html').is_file()


def _fake_release(tmp: Path, tamper: str = '', contract=(1, 3)) -> Path:
    from spm_studio.assistant import mona_versions
    pkg = tmp / 'build' / 'agent_hub'
    (pkg / 'web' / 'src').mkdir(parents=True)
    (pkg / '__init__.py').write_text("__version__ = '9.9.9'\n")
    (pkg / 'host.py').write_text(f'CONTRACT = {tuple(contract)}\n')
    (pkg / 'web' / 'src' / 'index.html').write_text('<!doctype html>')
    tree = mona_versions.tree_sha256(pkg)
    rel = tmp / 'release'
    rel.mkdir()
    wheel = rel / 'agent_hub-9.9.9-py3-none-any.whl'
    with zipfile.ZipFile(wheel, 'w') as z:
        for p in pkg.rglob('*'):
            if p.is_file():
                data = p.read_bytes() + (b'# changed\n' if tamper == 'tree' and p.name == 'host.py' else b'')
                z.writestr('agent_hub/' + p.relative_to(pkg).as_posix(), data)
        z.writestr('agent_hub/web/dist/index.html', '<!doctype html>built')       # left out of the pinned tree
        z.writestr('agent_hub-9.9.9.dist-info/METADATA', 'Metadata-Version: 2.1\nName: agent-hub\nVersion: 9.9.9\n'
                   'Requires-Dist: PySide6>=6.6\n')
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (rel / 'agent_hub.pin.json').write_text(json.dumps({'version': '9.9.9', 'contract': list(contract),
                                                        'commit': 'c' * 40, 'wheel': wheel.name, 'tree_sha256': tree,
                                                        'wheel_sha256': digest if tamper != 'pin' else '0' * 64}))
    (rel / 'SHA256SUMS.txt').write_text(f"{digest if tamper != 'sums' else 'f' * 64}  {wheel.name}\n")
    return rel


@pytest.mark.parametrize('tamper', ['', 'tree', 'pin', 'sums', 'contract'])
def test_mona_module_installs_only_a_verified_release(home, tamper):
    """Install Mona (from the "with Mona" folder here): the wheel against the checksum file and the pin, then the
    package files against the pin, and the host contract; anything wrong installs nothing."""
    from spm_studio.assistant import mona_module, mona_versions
    rel = _fake_release(home, tamper if tamper != 'contract' else '', contract=(2, 0) if tamper == 'contract' else (1, 3))
    root = home / 'versions'
    if tamper:
        with pytest.raises(mona_module.MonaError):
            mona_module.install(rel, root=root)
        assert mona_versions.installed(root) == [] and mona_module.choice() is None
        return
    got = mona_module.install(rel, root=root)
    assert got['version'] == '9.9.9' and (root / '9.9.9' / 'agent_hub' / 'web' / 'src' / 'index.html').is_file()
    assert mona_module.choice() is True
    assert [c['version'] for c in mona_module.candidates(root, use_standalone=False)][0] == '9.9.9'
    out = mona_module.uninstall(root)
    assert out['removed'] == ['9.9.9'] and mona_module.choice() is False and not mona_module.enabled(root)


def test_with_mona_download_carries_the_release(home, monkeypatch):
    """The release builds two zips; the "with Mona" one has the Mona release in mona/, neither has Mona's code."""
    import release_tools
    rel = _fake_release(home)
    out = home / 'dist'
    zipped = release_tools.archive_with_mona(out, rel)
    plain = out / zipped.name.replace('-with-Mona', '')
    with zipfile.ZipFile(zipped) as z:
        names = z.namelist()
    with zipfile.ZipFile(plain) as z:
        plain_names = z.namelist()
    top = names[0].split('/')[0]
    assert {f'{top}/mona/agent_hub-9.9.9-py3-none-any.whl', f'{top}/mona/agent_hub.pin.json',
            f'{top}/mona/SHA256SUMS.txt'} <= set(names)
    assert not any('/mona/' in n for n in plain_names)
    assert not any('/src/agent_hub/' in n for n in names + plain_names)
    assert set(plain_names) <= set(names)


def test_incompatible_agent_hub_shows_a_message_and_spm_keeps_working(home, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication, QMainWindow
    app = QApplication.instance() or QApplication([])
    from spm_studio.assistant import host as spm_host
    from spm_studio.assistant.controller import AssistantController
    monkeypatch.setattr(spm_host.SPMHost, 'contract', (2, 0))
    main = QMainWindow()
    controller = AssistantController(main)
    assert controller.ensure() is None                                # no exception
    assert 'host contract 2.0' in controller.problem
    assert controller.open_panel() is None and not controller.is_open()
    main.close()
    app.processEvents()


def test_classic_data_is_copied_into_the_new_engine(home, tmp_path):
    """Older assistant chats are copied into the engine of the web interface; the originals stay unchanged."""
    from agent_hub.engine.core import Engine
    from spm_studio.assistant import migrate

    class Host:
        def classic_histories(self):
            return {'old-session': [{'role': 'user', 'content': 'Fit the step height'},
                                    {'role': 'assistant', 'content': 'Use the profile tool.'}]}
    engine = Engine(tmp_path / 'hub', detect=False)
    try:
        result = engine.call(lambda: migrate.run(engine, Host(), None))
        assert result['chats'] == 1
        titles = [c['title'] for c in engine.store.chats()]
        assert any('classic panel' in t for t in titles)
        assert engine.call(lambda: migrate.run(engine, Host(), None)) == {}          # once
    finally:
        engine.shutdown()


EMBED = r'''
import sys, json
from PySide6.QtCore import Qt, QCoreApplication, QTimer
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL)
from PySide6.QtWidgets import QApplication, QMainWindow
app = QApplication(['spm'])
main = QMainWindow(); main.resize(1300, 820)
main.scan = None
from spm_studio.assistant.controller import AssistantController
controller = AssistantController(main)
main.ai_dock = controller
main.show()
out = {}
def go():
    dock = controller.open_panel()
    out['web'] = controller.web
    out['dock'] = type(dock).__name__
    out['open'] = controller.is_open()
    controller.ask('Summarise this scan', send=False)
import time
started = time.time()
def probe():
    if controller.dock is None:
        QTimer.singleShot(500, probe); return
    controller.dock.web.page.runJavaScript(
        "JSON.stringify({ui: !!document.querySelector('.sidebar'), host: document.documentElement.classList.contains('in-host'), text: (document.querySelector('.composer textarea')||{}).value || ''})",
        lambda r: check(json.loads(r or '{}')))
def check(found):
    out.update(found)
    # slow CI machines: wait for the page (and the queued question) instead of a fixed delay
    if (found.get('ui') and found.get('text')) or time.time() - started > 90:
        finish()
    else:
        QTimer.singleShot(500, probe)
def finish():
    try:
        controller.dock_panel(); controller.undock_panel(show=False); out['detached'] = controller.detached()
        controller.dock_panel(); out['docked'] = not controller.detached()
        print('RESULT', json.dumps(out), flush=True)
    finally:
        controller.shutdown(); app.quit()
QTimer.singleShot(300, go); QTimer.singleShot(1000, probe)
app.exec()
'''


def test_web_interface_in_the_docked_panel(home, tmp_path):
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        pytest.skip('Qt WebEngine is not installed (PySide6-Addons)')
    from spm_studio.assistant.host import SPMHost
    hub_dir = Path(SPMHost(None).data_dir())
    hub_dir.mkdir(parents=True, exist_ok=True)
    (hub_dir / 'settings.json').write_text(json.dumps({'interface': 'web', 'first_run_done': True, 'mode': 'local'}))
    from agent_hub.store import Store                      # earlier chats: the page first opens one of them
    store = Store(hub_dir)
    for i in range(3):
        c = store.new_chat(title=f'Earlier chat {i}')
        store.add_message(c['id'], 'user', 'hello')
    script = tmp_path / 'embed.py'
    script.write_text(EMBED)
    xvfb = shutil.which('xvfb-run')
    env = dict(os.environ, QT_QPA_PLATFORM='xcb' if xvfb else 'offscreen',
               QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu --no-sandbox', LIBGL_ALWAYS_SOFTWARE='1',
               PYTHONPATH=str(ROOT / 'src'))
    cmd = [sys.executable, str(script)]
    if xvfb:
        cmd = [xvfb, '-a', '-s', '-screen 0 1400x900x24'] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=180)
    line = next((x for x in r.stdout.splitlines() if x.startswith('RESULT ')), '')
    if not line:
        if r.returncode < 0 or r.returncode == 133:
            pytest.skip(f'Qt WebEngine cannot render on this machine (exit {r.returncode})')
        raise AssertionError(r.stdout[-2000:] + r.stderr[-2000:])
    out = json.loads(line[7:])
    assert out['web'] and out['dock'] == 'HubWebDock' and out['open'], out
    assert out.get('ui') and out.get('host'), out
    assert out['text'] == 'Summarise this scan'                    # the editors' "ask the assistant" reaches the page
    assert out['detached'] and out['docked'], out


def test_tree_hash_is_the_same_in_a_windows_checkout(tmp_path):
    """git on Windows may check text files out with CRLF line ends: the pin must still match (web files too)."""
    import agent_hub
    from spm_studio.assistant import mona_versions
    src = Path(agent_hub.__file__).resolve().parent
    copy = tmp_path / 'agent_hub'
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    changed = 0
    for p in copy.rglob('*'):
        if p.is_file() and p.suffix in mona_versions.TEXT_SUFFIXES:
            data = p.read_bytes()
            if b'\n' in data and b'\r\n' not in data:
                p.write_bytes(data.replace(b'\n', b'\r\n'))
                changed += 1
    assert changed and any((copy / 'web' / 'src' / 'js').glob('*.js'))
    assert mona_versions.tree_sha256(copy) == mona_versions.tree_sha256(src)
