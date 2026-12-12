"""SPM Studio 0.0.33 — Mona is a module: SPM Studio without it shows nothing of it, Settings › Updates installs or
removes it, an update keeps it for those who used it, and Mona's pages follow SPM Studio's theme."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name, folder in (('XDG_CONFIG_HOME', 'config'), ('XDG_DATA_HOME', 'data'), ('XDG_CACHE_HOME', 'cache')):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'mona-data'))
    monkeypatch.setenv('SPM_STUDIO_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('SPM_STUDIO_NO_ONBOARDING', '1')
    monkeypatch.setenv('SPM_STUDIO_BETA_NO_KEYRING', '1')
    (tmp_path / 'home').mkdir()
    return tmp_path


# ------------------------------------------------------------------ after an update: Mona stays for its users
def test_ensure_installs_mona_only_for_those_who_use_it(home, monkeypatch):
    from spm_studio.assistant import mona_module
    calls = []
    monkeypatch.setattr(mona_module, 'install', lambda **k: calls.append(k) or {'version': '9.9.9', 'folder': 'x'})
    monkeypatch.setattr(mona_module, 'candidates', lambda root=None, use_standalone=True: [])
    assert mona_module.ensure()['action'] == 'none' and calls == []           # never used, never chosen
    (home / 'mona-data' / 'hub').mkdir(parents=True)                          # Mona was used (inside SPM 0.0.32)
    assert mona_module.ensure()['action'] == 'installed' and len(calls) == 1
    mona_module.set_enabled(False)                                            # Uninstall Mona: stays out
    assert mona_module.ensure()['action'] == 'none' and len(calls) == 1
    mona_module.set_enabled(True)
    monkeypatch.setattr(mona_module, 'candidates', lambda root=None, use_standalone=True: [{'version': '1'}])
    assert mona_module.ensure()['action'] == 'none' and len(calls) == 1      # already installed


def test_requirements_leave_qt_to_spm_studio(tmp_path):
    import zipfile
    from spm_studio.assistant import mona_module
    wheel = tmp_path / 'agent_hub-1.0.0-py3-none-any.whl'
    with zipfile.ZipFile(wheel, 'w') as z:
        z.writestr('agent_hub-1.0.0.dist-info/METADATA', 'Metadata-Version: 2.1\nName: agent-hub\n'
                   'Requires-Dist: PySide6>=6.6\nRequires-Dist: cryptography>=41\n'
                   "Requires-Dist: tzdata; sys_platform == 'win32'\nRequires-Dist: vosk>=0.3; extra == \"voice\"\n")
    assert mona_module.requirements(wheel) == ['cryptography>=41', "tzdata; sys_platform == 'win32'"]


def test_command_line_status_and_uninstall(home):
    env = {**os.environ, 'PYTHONPATH': str(SRC), 'SPM_STUDIO_NO_STANDALONE_HUB': '1'}
    out = subprocess.run([sys.executable, '-m', 'spm_studio.assistant.mona_module', 'status'], capture_output=True,
                         text=True, env=env, timeout=60)
    assert out.returncode == 0 and json.loads(out.stdout)['choice'] is None
    out = subprocess.run([sys.executable, '-m', 'spm_studio.assistant.mona_module', 'uninstall'], capture_output=True,
                         text=True, env=env, timeout=60)
    assert out.returncode == 0 and 'its data stays in' in out.stdout
    assert json.loads((home / 'config' / 'spm-studio-ai' / 'mona.json').read_text())['enabled'] is False


# ------------------------------------------------------------------ SPM Studio without Mona
# 0.0.36: Mona is a separate app (see test_v0036_mona_app); SPM Studio finds it by its command, which the tests set.
WITHOUT = '''
import sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
from spm_studio.ui.main_window import MainWindow
w = MainWindow()
w.show(); app.processEvents()
print('LOADED', 'agent_hub' in sys.modules, flush=True)
print('DOCK', w.ai_dock is None and w.organizer is None and w.mona is None, flush=True)
print('BUTTONS', w.ai_toolbar_button.isVisible(), w.todo_button.isVisible(), w.calendar_button.isVisible(), flush=True)
print('MENU', w._mona_menu_action.isVisible(), flush=True)
from spm_studio.beta.settings_pages import MonaModuleBox
box = MonaModuleBox(w)
print('UPDATES', box.install_button.isVisibleTo(box), box.open_button.isVisibleTo(box), box.status.text(), flush=True)
w.close(); app.processEvents()
'''


def test_spm_studio_without_mona_shows_nothing_of_it(home):
    pytest.importorskip('PySide6')
    env = {**os.environ, 'QT_QPA_PLATFORM': os.environ.get('QT_QPA_PLATFORM', 'offscreen'), 'PYTHONPATH': str(SRC),
           'SPM_STUDIO_NO_STANDALONE_HUB': '1', 'SPM_MONA_COMMAND': 'none'}
    out = subprocess.run([sys.executable, '-c', WITHOUT], capture_output=True, text=True, env=env, timeout=240).stdout
    assert 'LOADED False' in out and 'DOCK True' in out, out
    assert 'BUTTONS False False False' in out and 'MENU False' in out, out
    assert 'UPDATES True False Mona is not installed.' in out, out


# ------------------------------------------------------------------ with Mona
def test_with_mona_the_updates_page_offers_to_open_it_and_the_theme_reaches_old_pages(home, tmp_path, monkeypatch):
    pytest.importorskip('PySide6')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    fake = tmp_path / 'agent-hub'
    fake.write_text('#!/bin/sh\necho \'{"mode": "local", "running": false}\'\n')
    fake.chmod(0o755)
    monkeypatch.setenv('SPM_MONA_COMMAND', str(fake))
    from PySide6.QtWidgets import QApplication, QWidget
    QApplication.instance() or QApplication([])
    from spm_studio.ui.main_window import MainWindow
    win = MainWindow()
    assert win.mona_available and win.mona is not None and win.ai_dock is None
    assert not win.ai_toolbar_button.isHidden()
    from spm_studio.beta.settings_pages import MonaModuleBox
    box = MonaModuleBox(win)
    assert box.open_button.isVisibleTo(box) and not box.install_button.isVisibleTo(box)
    assert 'Mona is installed' in box.status.text()
    # pages of Mona shown by an older copy still get SPM Studio's new colours when the theme changes
    pushed = []
    page_type = type('HubWebView', (QWidget,), {'__module__': 'agent_hub.shell',
                                                 'push_theme': lambda self: pushed.append(1)})
    page = page_type()
    win._restyle_agent_hub()
    assert pushed == [1]
    page.deleteLater()
    box.deleteLater()
    win.close()
