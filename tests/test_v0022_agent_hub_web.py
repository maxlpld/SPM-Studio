"""v0.0.22: the bundled Agent Hub 0.4 — the web interface in SPM Studio's docked panel, the host-contract check,
the update tool (fetch → verify by hash → pin → CI → commit), and the copy of older assistant data into the
new engine (originals untouched)."""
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


def test_bundled_agent_hub_matches_its_release_pin():
    pin = json.loads((ROOT / 'src' / 'spm_studio' / 'assistant' / 'agent_hub.pin.json').read_text())
    import vendor_agent_hub
    assert vendor_agent_hub.tree_sha256(ROOT / 'src' / 'agent_hub') == pin['tree_sha256']
    assert tuple(int(x) for x in pin['version'].split('.')[:3]) >= (0, 4, 0) and pin['contract'][0] == 1 and pin.get('wheel_sha256')
    from agent_hub import host
    from spm_studio.assistant import CONTRACT_RANGE
    assert host.compatible(*CONTRACT_RANGE)
    assert (ROOT / 'src' / 'agent_hub' / 'web' / 'src' / 'index.html').is_file()
    assert not (ROOT / 'src' / 'agent_hub' / 'web' / 'dist').exists()


def _fake_release(tmp: Path, tamper: str = '') -> Path:
    import vendor_agent_hub
    pkg = tmp / 'build' / 'agent_hub'
    (pkg / 'web' / 'src').mkdir(parents=True)
    (pkg / '__init__.py').write_text("__version__ = '9.9.9'\n")
    (pkg / 'host.py').write_text('CONTRACT = (1, 1)\n')
    (pkg / 'web' / 'src' / 'index.html').write_text('<!doctype html>')
    tree = vendor_agent_hub.tree_sha256(pkg)
    rel = tmp / 'release'
    rel.mkdir()
    wheel = rel / 'agent_hub-9.9.9-py3-none-any.whl'
    with zipfile.ZipFile(wheel, 'w') as z:
        for p in pkg.rglob('*'):
            if p.is_file():
                data = p.read_bytes() + (b'# changed\n' if tamper == 'tree' and p.name == 'host.py' else b'')
                z.writestr('agent_hub/' + p.relative_to(pkg).as_posix(), data)
        z.writestr('agent_hub/web/dist/index.html', '<!doctype html>built')       # left out of the pinned tree
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (rel / 'agent_hub.pin.json').write_text(json.dumps({'version': '9.9.9', 'contract': [1, 1], 'commit': 'c' * 40,
                                                        'wheel': wheel.name, 'tree_sha256': tree,
                                                        'wheel_sha256': digest if tamper != 'pin' else '0' * 64}))
    (rel / 'SHA256SUMS.txt').write_text(f"{digest if tamper != 'sums' else 'f' * 64}  {wheel.name}\n")
    return rel


@pytest.mark.parametrize('tamper', ['', 'tree', 'pin', 'sums'])
def test_update_tool_verifies_wheel_and_tree(tmp_path, monkeypatch, tamper):
    import update_agent_hub as upd
    rel = _fake_release(tmp_path, tamper)
    work = tmp_path / 'work'
    work.mkdir()
    for name in rel.iterdir():
        shutil.copy(name, work / name.name)
    pin = json.loads((work / 'agent_hub.pin.json').read_text())
    got = {'pin': pin, 'wheel': work / pin['wheel'], 'sums': (work / 'SHA256SUMS.txt').read_text()}
    if tamper:
        with pytest.raises(SystemExit, match='not installing'):
            upd.verify(got, work)
        return
    package = upd.verify(got, work)
    assert (package / 'web' / 'src' / 'index.html').is_file() and not (package / 'web' / 'dist').exists()
    target, pin_file = tmp_path / 'src' / 'agent_hub', tmp_path / 'pin.json'
    monkeypatch.setattr(upd.vendor, 'TARGET', target)
    monkeypatch.setattr(upd.vendor, 'PIN', pin_file)
    written = upd.install(package, got, 'v9.9.9', 'owner/repo')
    assert written['release'] == 'owner/repo@v9.9.9' and upd.vendor.check()


def test_update_tool_commits_only_when_ci_is_green(tmp_path, monkeypatch):
    import update_agent_hub as upd
    calls = []
    monkeypatch.setattr(upd, 'fetch', lambda *a: {'pin': {}, 'wheel': None, 'sums': ''})
    monkeypatch.setattr(upd, 'verify', lambda got, into: into)
    monkeypatch.setattr(upd, 'install', lambda *a: {'version': '9', 'commit': 'c' * 40, 'tree_sha256': 't' * 64,
                                                     'wheel_sha256': 'w' * 64})
    monkeypatch.setattr(upd.vendor, 'check', lambda: True)
    monkeypatch.setattr(upd, 'run_ci', lambda allow_dirty: False)
    monkeypatch.setattr(upd.subprocess, 'run', lambda *a, **k: calls.append(a) or subprocess.CompletedProcess(a, 0))
    assert upd.main(['v9']) == 1 and calls == []                    # red: nothing committed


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
    import vendor_agent_hub
    src = ROOT / 'src' / 'agent_hub'
    copy = tmp_path / 'agent_hub'
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    changed = 0
    for p in copy.rglob('*'):
        if p.is_file() and p.suffix in vendor_agent_hub.TEXT:
            data = p.read_bytes()
            if b'\n' in data and b'\r\n' not in data:
                p.write_bytes(data.replace(b'\n', b'\r\n'))
                changed += 1
    assert changed and any((copy / 'web' / 'src' / 'js').glob('*.js'))
    assert vendor_agent_hub.tree_sha256(copy) == vendor_agent_hub.tree_sha256(src)
