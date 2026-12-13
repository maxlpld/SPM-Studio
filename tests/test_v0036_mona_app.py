"""0.0.36: SPM Studio and Mona are two programs that work together. No Mona inside SPM Studio (no docked panel, no
Calendar, To-do, LaTeX or Slides buttons: those are Mona's pages now); the Mona button opens Mona, the app; the link
registers SPM Studio's folders with Mona's engine (on this computer or the user's server), keeps synced copies in
step both ways (a script patched from the phone arrives here), tells Mona what is open and does what Mona asks;
exported figures go into Mona's documents. Without Mona, SPM Studio shows nothing of it."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name, folder in (('XDG_CONFIG_HOME', 'config'), ('XDG_DATA_HOME', 'data'), ('XDG_CACHE_HOME', 'cache')):
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('SPM_STUDIO_BETA_NO_KEYRING', '1')
    monkeypatch.setenv('SPM_STUDIO_BETA_API', 'http://127.0.0.1:9')
    (tmp_path / 'home').mkdir()
    return tmp_path


def _window(home, monkeypatch, mona_command=None):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    monkeypatch.setenv('SPM_STUDIO_NO_UPDATE_CHECK', '1')
    if mona_command:
        monkeypatch.setenv('SPM_MONA_COMMAND', mona_command)
    else:
        monkeypatch.setenv('SPM_MONA_COMMAND', 'none')
    app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(home / 'qt'))
    from spm_studio.ui.main_window import MainWindow
    win = MainWindow()
    win.show()
    app.processEvents()
    return win, app


# ------------------------------------------------------------------ the window
def test_without_mona_nothing_of_it_and_no_moved_buttons(home, monkeypatch):
    win, app = _window(home, monkeypatch)
    try:
        assert not win.mona_available and win.mona is None and win.ai_dock is None and win.organizer is None
        assert not win.ai_toolbar_button.isVisibleTo(win)
        for name in ('latex_button', 'slides_button', 'calendar_button', 'todo_button'):
            assert not getattr(win, name).isVisibleTo(win), name
        win.refresh_document_buttons()
        assert not win.latex_button.isVisibleTo(win)
        assert win.open_mona() is None                     # says where to install it (a log line in tests)
    finally:
        win.close()
        app.processEvents()


def test_with_mona_the_button_opens_the_app_and_the_link_starts(home, monkeypatch, tmp_path):
    fake = tmp_path / 'agent-hub'
    fake.write_text('#!/bin/sh\necho \'{"mode": "local", "running": false}\'\n')
    fake.chmod(0o755)
    from spm_studio.assistant import mona_app
    launched = []
    monkeypatch.setattr(mona_app, 'launch', lambda *a: launched.append(a) or True)
    win, app = _window(home, monkeypatch, str(fake))
    try:
        assert win.mona_available and win.mona is not None and win.ai_dock is None
        assert win.ai_toolbar_button.isVisibleTo(win) and not win.ai_toolbar_button.isCheckable()
        for name in ('latex_button', 'slides_button', 'calendar_button', 'todo_button'):
            assert not getattr(win, name).isVisibleTo(win), name
        win.ai_toolbar_button.click()
        assert launched == [()]
        for opener in (win.open_todo, win.open_calendar, win.open_latex_editor, win.open_slides_editor):
            opener()
        assert len(launched) == 5
        keys = [f['key'] for f in win.mona.folders()]
        assert keys[:2] == ['scripts', 'builtin'] and 'themes' in keys and 'latex_templates' in keys
        cats = {f['key']: f['category'] for f in win.mona.folders()}
        assert cats['scripts'] == 'Scripts' and cats['themes'] == 'Personalisation'
        direct = win.mona.app_description(direct=True)
        assert all(f['mode'] == 'direct' and Path(f['path']).is_dir() for f in direct['folders'])
        synced = win.mona.app_description(direct=False)
        assert all(f['mode'] == 'sync' and 'path' not in f for f in synced['folders'])
        assert synced['tags'] == ['spm-app'] and 'run_script' in synced['instructions']
        builtin = next(f for f in synced['folders'] if f['key'] == 'builtin')
        assert builtin['direction'] == 'push'
    finally:
        win.close()
        app.processEvents()


def test_requests_in_a_reply_are_parsed():
    from spm_studio.assistant.mona_bridge import parse_requests
    text = ('I will run it. <spm-app>{"action": "run_script", "script": "cpd_histogram", "params": {"bins": 80}}'
            '</spm-app>\n<spm-app>{"action": "read"}</spm-app> <spm-app>not json</spm-app>')
    got = parse_requests(text)
    assert [r['action'] for r in got] == ['run_script', 'read'] and got[0]['params'] == {'bins': 80}


# ------------------------------------------------------------------ keeping folders in step
class FakeMona:
    """The sync API of a Mona engine, in memory."""

    def __init__(self):
        self.files: dict[str, bytes] = {}

    def get(self, path, **kw):
        from spm_studio.assistant.mona_app import digest
        if path.endswith('/sync/scripts'):
            return {'files': {k: {'sha': digest(v)} for k, v in self.files.items()}}
        return self.files[self._rel(path)]

    def request(self, method, path, body=None, raw=None, **kw):
        if method == 'PUT':
            self.files[self._rel(path)] = raw
            return {}
        raise AssertionError(method)

    def delete(self, path, **kw):
        self.files.pop(self._rel(path), None)
        return {}

    @staticmethod
    def _rel(path):
        import urllib.parse
        return urllib.parse.parse_qs(path.split('?', 1)[1])['path'][0]


def test_folder_sync_both_ways_never_loses_a_change(tmp_path):
    from spm_studio.assistant.mona_app import FolderSync, CONFLICT_MARK
    here = tmp_path / 'scripts'
    (here / 'cpd').mkdir(parents=True)
    (here / 'cpd' / 'module.py').write_text('v1\n')
    (here / 'README.md').write_text('# guide\n')
    (here / '__pycache__').mkdir()
    (here / '__pycache__' / 'x.pyc').write_bytes(b'\0')
    mona = FakeMona()
    sync = FolderSync('scripts', here, tmp_path / 'state')
    first = sync.sync(mona, 'local:x')
    assert sorted(first['pushed']) == ['README.md', 'cpd/module.py'] and '__pycache__/x.pyc' not in mona.files
    # patched in Mona (from the phone): arrives here
    mona.files['cpd/module.py'] = b'v2 from the phone\n'
    mona.files['new_tool/module.json'] = b'{}'
    second = sync.sync(mona, 'local:x')
    assert sorted(second['pulled']) == ['cpd/module.py', 'new_tool/module.json']
    assert (here / 'cpd' / 'module.py').read_text() == 'v2 from the phone\n'
    # CRLF on one side, LF on the other: the same file
    (here / 'README.md').write_bytes(b'# guide\r\n')
    assert sync.sync(mona, 'local:x')['pushed'] == []
    # deleted in Mona: deleted here; deleted here: deleted there
    del mona.files['new_tool/module.json']
    (here / 'README.md').unlink()
    third = sync.sync(mona, 'local:x')
    assert third['deleted_here'] == ['new_tool/module.json'] and third['deleted_there'] == ['README.md']
    assert 'README.md' not in mona.files and not (here / 'new_tool' / 'module.json').exists()
    # changed on both sides: SPM Studio's stays, Mona's arrives beside it, on both sides
    (here / 'cpd' / 'module.py').write_text('v3 here\n')
    mona.files['cpd/module.py'] = b'v3 in Mona\n'
    fourth = sync.sync(mona, 'local:x')
    copy = f'cpd/module{CONFLICT_MARK}.py'
    assert fourth['conflicts'] == ['cpd/module.py']
    assert (here / 'cpd' / 'module.py').read_text() == 'v3 here\n' and (here / copy).read_text() == 'v3 in Mona\n'
    assert mona.files['cpd/module.py'] == b'v3 here\n' and mona.files[copy] == b'v3 in Mona\n'
    # another engine: starts again without deleting anything
    assert FolderSync('scripts', here, tmp_path / 'state')._base('server:y') == {}


def test_push_folders_mirror_this_side(tmp_path):
    from spm_studio.assistant.mona_app import FolderSync
    here = tmp_path / 'results'
    here.mkdir()
    (here / 'a.svg').write_text('<svg/>')
    mona = FakeMona()
    mona.files['old.svg'] = b'x'
    sync = FolderSync('scripts', here, tmp_path / 'state', direction='push')
    report = sync.sync(mona, 'k')
    assert report['pushed'] == ['a.svg'] and report['deleted_there'] == ['old.svg'] and set(mona.files) == {'a.svg'}


# ------------------------------------------------------------------ figures into Mona's documents
def test_export_dialog_offers_monas_documents_and_delivers_them(home, monkeypatch, tmp_path):
    win, app = _window(home, monkeypatch)
    try:
        from spm_studio.documents.ui.send_dialog import SendDialog
        sent, answered = [], []

        class Bridge:
            live = True
            _pending_export = None
            _pending_slide = None

            def projects(self, kind):
                return [{'name': 'Paper', 'path': '/m/LaTeX/Paper'}] if kind == 'latex' else \
                    [{'name': 'Talk', 'path': '/m/Presentations/Talk/Talk.spmdeck'}]

            def deliver(self, files, kind, target, mode, caption, insert=True, slide=None):
                sent.append((kind, target, mode, insert))
                return f'{kind} ok', 'figures/x.pdf'

            def export_delivered(self, kind, note, figure=''):
                answered.append((kind, note, figure))

            def export_failed(self, kind, error):
                answered.append((kind, 'failed', error))

        win.mona = Bridge()
        dialog = SendDialog(win.documents, win, preset={'latex': ('mona', '/m/LaTeX/Paper')})
        assert dialog.latex_box is not None and dialog.slides_box is not None
        assert dialog.latex_target.currentText() == 'Paper'
        targets = dialog.targets()
        assert targets['latex'] == ('mona', '/m/LaTeX/Paper') and not targets.get('slides')
        dialog.close()
        figure = tmp_path / 'scan.pdf'
        figure.write_bytes(b'%PDF-1.4')
        notes = win.documents.deliver([figure], {'latex': ('mona', '/m/LaTeX/Paper'),
                                                 'slides': ('mona', '/m/Presentations/Talk/Talk.spmdeck'),
                                                 'slides_mode': 'new'})
        assert all('Mona' in n for n in notes)
        end = time.time() + 10
        while len(answered) < 2 and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        assert sorted(sent) == [('latex', '/m/LaTeX/Paper', 'new', True),
                                ('slides', '/m/Presentations/Talk/Talk.spmdeck', 'new', True)]
        win.mona = None
    finally:
        win.close()
        app.processEvents()


# ------------------------------------------------------------------ with a real Mona engine (Mona 0.18+)
def test_linked_with_a_real_mona_engine(home, monkeypatch, tmp_path):
    pytest.importorskip('agent_hub.apps')
    from agent_hub.engine.runner import start
    handle = start(tmp_path / 'mona-data', detect=False, ticker=False)
    win = app = None
    try:
        win, app = _window(home, monkeypatch, str(tmp_path / 'no-such-agent-hub'))
        from spm_studio.assistant.mona_app import Client
        from spm_studio.assistant.mona_bridge import MonaBridge
        bridge = MonaBridge(win)                           # linked by hand: a server engine (synced copies)
        bridge.client = Client(handle.url, handle.token())
        bridge.direct = False
        bridge.engine_key = 'server:' + handle.url
        bridge._snapshot()
        bridge._register()
        bridge._sync_all()
        engine = handle.engine
        listed = [f for f in engine.apps.folders() if f['app_id'] == 'spm-studio']
        assert {f['key'] for f in listed} >= {'scripts', 'builtin', 'themes'}
        scripts_copy = Path(next(f['path'] for f in listed if f['key'] == 'scripts'))
        assert (scripts_copy / 'README.md').is_file()                    # the guide is there for the agents
        assert next(f for f in listed if f['key'] == 'scripts')['guide'].endswith('README.md')
        # Mona's agent patches a script in the copy (SPM Studio closed or open): SPM Studio gets it
        from spm_studio.core import paths
        (scripts_copy / 'from_phone').mkdir()
        (scripts_copy / 'from_phone' / 'note.txt').write_text('made on the phone')
        bridge._sync_all()
        assert (paths.scripts_dir() / 'from_phone' / 'note.txt').read_text() == 'made on the phone'
        # live: what is open, and a request of an agent answered by SPM Studio
        bridge._report()
        assert engine.apps.is_live('spm-studio')
        got = {}
        engine.apps.ask('spm-studio', {'kind': 'reply', 'text': 'Reading. <spm-app>{"action": "read"}</spm-app>'},
                        lambda message, summary='': got.update(message=message, summary=summary))
        items = bridge.client.get('/api/v1/apps/spm-studio/requests' + Client.q(wait=2))['requests']
        bridge._handle(items[0])
        end = time.time() + 10
        while 'message' not in got and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        assert got['message'].startswith('[SPM Studio results') and '"scripts"' in got['message']
        bridge.client.delete('/api/v1/apps/spm-studio/live')
        assert not engine.apps.is_live('spm-studio')
    finally:
        if win is not None:
            win.close()
            app.processEvents()
        handle.stop()


def test_link_command_of_mona_is_used_and_old_mona_is_told_to_update(tmp_path, monkeypatch):
    from spm_studio.assistant import mona_app
    old = tmp_path / 'agent-hub'
    old.write_text('#!/bin/sh\necho "usage: agent-hub [-h]"\nexit 2\n')
    old.chmod(0o755)
    monkeypatch.setenv('SPM_MONA_COMMAND', str(old))
    monkeypatch.setenv('AGENT_HUB_DATA', str(tmp_path / 'no-mona-data'))
    with pytest.raises(mona_app.MonaUnavailable, match='too old'):
        mona_app.link()
    new = tmp_path / 'agent-hub-new'
    new.write_text('#!/bin/sh\ncat >/dev/null\necho \'{"mode": "server", "url": "https://h", "token": "t", '
                   '"running": true}\'\n')
    new.chmod(0o755)
    monkeypatch.setenv('SPM_MONA_COMMAND', str(new))
    assert mona_app.link(register={'id': 'spm-studio'})['mode'] == 'server'
    monkeypatch.setenv('SPM_MONA_COMMAND', 'none')
    assert not mona_app.installed() and not mona_app.launch()


def test_installers_install_the_mona_app_not_a_module():
    for name in ('install_spm_studio_clean.sh', 'install_spm_studio_macos.sh', 'install_spm_studio_windows.ps1'):
        text = (ROOT / name).read_text(encoding='utf8')
        assert 'spm_studio.assistant.mona_app install' in text and 'mona_module install' not in text, name
    fetch = (ROOT / 'tools' / 'fetch_mona.py').read_text(encoding='utf8')
    assert 'install-desktop.sh' in fetch and 'LINK_NEEDS' in fetch


def test_latex_and_slides_editors_left_spm_studio():
    ui = ROOT / 'src' / 'spm_studio' / 'documents' / 'ui'
    for gone in ('latex_editor.py', 'slides_editor.py', 'slide_items.py', 'slideshow.py', 'launcher.py', 'todo_window.py'):
        assert not (ui / gone).exists(), gone
