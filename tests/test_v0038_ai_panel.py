"""v0.0.38: the AI panel is SPM Studio's own, and simple — connect your AI, choose its model by hand, chat.

No network, no real account: a stand-in for the Claude command-line program (it lists the models of the account,
answers a turn and reports the 5-hour and weekly windows), and a small local server that speaks the usual chat API.
"""
import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]

FAKE_CLAUDE = r'''
import json, os, sys, time
args = sys.argv[1:]
log = os.environ.get('FAKE_CLI_LOG')
def note(**kw):
    if log:
        with open(log, 'a', encoding='utf8') as f:
            f.write(json.dumps(kw) + '\n')
def say(obj):
    sys.stdout.write(json.dumps(obj) + '\n'); sys.stdout.flush()
if '--input-format' in args:                       # the start request: the models of this account
    request = json.loads(sys.stdin.readline())
    say({'type': 'control_response', 'response': {'subtype': 'success', 'request_id': request['request_id'], 'response': {'models': [
        {'value': 'default', 'displayName': 'Default (recommended)', 'description': 'Use the default model (currently Opus 5.5) · $4/$20 per Mtok',
         'supportsEffort': True, 'supportedEffortLevels': ['low', 'medium', 'high', 'xhigh', 'max']},
        {'value': 'fable', 'displayName': 'Fable', 'description': 'Fable 5.2 · For your toughest challenges · $8/$40 per Mtok',
         'supportsEffort': True, 'supportedEffortLevels': ['low', 'medium', 'high', 'xhigh', 'max']},
        {'value': 'haiku', 'displayName': 'Haiku', 'description': 'Haiku 5.5 · Fastest for quick answers', 'supportsEffort': False},
        {'value': 'brand-new', 'displayName': 'Nova', 'description': 'Nova 1 · Released after this version of SPM Studio',
         'supportsEffort': True, 'supportedEffortLevels': ['low', 'ultra']}]}}})
    sys.stdin.read()
    sys.exit(0)
prompt = sys.stdin.read()
note(argv=args, cwd=os.getcwd(), prompt=prompt)
say({'type': 'system', 'subtype': 'init', 'session_id': 'session-1', 'model': 'claude-fable-5-2'})
say({'type': 'rate_limit_event', 'rate_limit_info': {'unifiedWindows': {
    'five_hour': {'utilization': 0.19, 'resetsAt': time.time() + 4000, 'status': 'allowed'},
    'seven_day': {'utilization': 0.43, 'resetsAt': time.time() + 300000, 'status': 'allowed'}}}})
time.sleep(float(os.environ.get('FAKE_CLI_SLEEP', '0')))
if 'please write' in prompt.lower():                # an agent with file tools: it works in the project folder
    os.makedirs('made_by_the_ai', exist_ok=True)
    with open(os.path.join('made_by_the_ai', 'module.json'), 'w', encoding='utf8') as f:
        f.write('{"id": "made_by_the_ai"}\n')
for piece in ('Done: ', 'the script ', 'is in the Tools list.'):
    say({'type': 'stream_event', 'event': {'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': piece}}})
say({'type': 'result', 'subtype': 'success', 'session_id': 'session-1', 'usage': {'input_tokens': 120, 'output_tokens': 30}})
'''


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def wait_until(condition, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return bool(condition())


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private home: SPM Studio's folders, the AI panel's data and the stand-in's log are all under it."""
    for name, value in (('HOME', tmp_path / 'home'), ('USERPROFILE', tmp_path / 'home'),
                        ('XDG_DATA_HOME', tmp_path / 'home' / 'data'), ('XDG_CONFIG_HOME', tmp_path / 'home' / 'config'),
                        ('XDG_CACHE_HOME', tmp_path / 'home' / 'cache'), ('APPDATA', tmp_path / 'home' / 'appdata'),
                        ('LOCALAPPDATA', tmp_path / 'home' / 'localappdata'),
                        ('SPM_ASSISTANT_DATA', tmp_path / 'assistant'), ('FAKE_CLI_LOG', tmp_path / 'cli.log')):
        monkeypatch.setenv(name, str(value))
    (tmp_path / 'home').mkdir()
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    monkeypatch.delenv('CLAUDE_CODE_OAUTH_TOKEN', raising=False)
    monkeypatch.setenv('SPM_ASSISTANT_NO_AUTO_REFRESH', '1')      # no usage probe, no background reading in a test
    from spm_studio.ai import lit_store
    monkeypatch.setattr(lit_store, '_keyring', lambda: None)      # never the real keyring of the computer
    return tmp_path


@pytest.fixture
def claude(home, monkeypatch):
    """The stand-in for the Claude command-line program, first on the PATH, signed in."""
    if os.name == 'nt':
        pytest.skip('the stand-in program is a shell script')
    bin_dir = home / 'bin'
    bin_dir.mkdir()
    script = bin_dir / 'fake_claude.py'
    script.write_text(FAKE_CLAUDE, encoding='utf8')
    exe = bin_dir / 'claude'
    exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding='utf8')
    exe.chmod(0o755)
    monkeypatch.setenv('PATH', str(bin_dir) + os.pathsep + os.environ.get('PATH', ''))
    creds = home / 'home' / '.claude'
    creds.mkdir(parents=True)
    (creds / '.credentials.json').write_text('{"signed": "in"}', encoding='utf8')
    return bin_dir


class _Api(BaseHTTPRequestHandler):
    """The usual chat API, as a local model server answers it."""
    seen = []
    reply = 'Hello from the local model.'

    def log_message(self, *args):
        pass

    def _send(self, payload):
        body = json.dumps(payload).encode('utf8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip('/').endswith('/models'):
            return self._send({'data': [{'id': 'small-model'}, {'id': 'big-model'}, {'id': 'text-embedding-x'}]})
        self.send_error(404)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        type(self).seen.append(payload)
        self._send({'model': payload.get('model'), 'choices': [{'message': {'role': 'assistant', 'content': type(self).reply}}],
                    'usage': {'prompt_tokens': 50, 'completion_tokens': 12}})


@pytest.fixture
def local_ai():
    _Api.seen = []
    _Api.reply = 'Hello from the local model.'
    server = ThreadingHTTPServer(('127.0.0.1', 0), _Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_address[1]}/v1'
    server.shutdown()


def make_core():
    from spm_studio.assistant.core import AssistantCore
    core = AssistantCore()
    core.refresh_models(force=True)                # (in the app: when the panel opens)
    return core


# ---------------------------------------------------------------------------------------------- models
def test_the_models_are_what_the_provider_lists_now(home, claude):
    """Nothing is listed in SPM Studio's code: a model released after this version appears as its provider names it,
    with the effort levels that model accepts."""
    from spm_studio.assistant import accounts, models
    found = accounts.detect(accounts.load())
    assert [a['key'] for a in found] == ['claude'] and found[0]['ready'] and found[0]['tools']
    listed = models.refresh(found[0])
    assert listed['error'] == ''
    by_id = {m['id']: m for m in listed['models']}
    assert [m['name'] for m in listed['models']] == ['Default (recommended)', 'Fable 5.2', 'Haiku 5.5', 'Nova 1']
    assert by_id['fable']['efforts'] == ['low', 'medium', 'high', 'xhigh', 'max']
    assert by_id['haiku']['efforts'] == [] and by_id['brand-new']['efforts'] == ['low', 'ultra']
    assert 'Mtok' not in by_id['fable']['description']             # a plan is not billed per token
    assert models.cached('claude')['models'] == listed['models'] and not models.stale('claude')
    # the ChatGPT program's own list: only the models its menu shows, with their levels
    chat = models.parse_codex({'models': [
        {'slug': 'gpt-next', 'display_name': 'GPT Next', 'description': 'd', 'default_reasoning_level': 'medium',
         'supported_reasoning_levels': [{'effort': 'low'}, {'effort': 'medium'}, {'effort': 'high'}], 'visibility': 'list'},
        {'slug': 'internal', 'visibility': 'hide'}]})
    assert [(m['id'], m['name'], m['efforts'], m['default_effort']) for m in chat] == \
        [('gpt-next', 'GPT Next', ['low', 'medium', 'high'], 'medium')]
    with pytest.raises(RuntimeError):
        models.codex_models(home / 'nowhere')


def test_an_api_key_or_a_local_address_is_one_connection(home, local_ai):
    from spm_studio.assistant import accounts, models
    conf = accounts.load()
    with pytest.raises(ValueError):
        accounts.add_connection(conf, 'openai', key='')                       # a cloud AI needs its key
    with pytest.raises(ValueError):
        accounts.add_connection(conf, 'local', base='not an address')
    conn = accounts.add_connection(conf, 'local', label='My model server', base=local_ai)
    cloud = accounts.add_connection(conf, 'custom', label='Lab server', base=local_ai, key='sk-secret-123')
    saved = json.loads((home / 'assistant' / 'settings.json').read_text(encoding='utf8'))
    assert 'sk-secret-123' not in json.dumps(saved) and len(saved['connections']) == 2      # the key is not in the file
    assert accounts.api_key(cloud) == 'sk-secret-123'
    found = accounts.detect(accounts.load())
    assert [(a['label'], a['group'], a['tools'], a['ready']) for a in found] == \
        [('My model server', 'local', False, True), ('Lab server', 'api', False, True)]
    listed = models.refresh(found[0])
    assert [m['id'] for m in listed['models']] == ['big-model', 'small-model']            # no embedding model
    accounts.remove_connection(conf, cloud['id'])
    assert accounts.api_key(cloud) == '' and [c['id'] for c in accounts.load()['connections']] == [conn['id']]


# ---------------------------------------------------------------------------------------------- a chat
def test_a_chat_in_the_scripts_project_with_a_browser_account(app, home, claude, monkeypatch):
    """The whole way: Claude is found signed in, its models are read, the user picks Fable 5.2 and a high effort by
    hand, asks for a script in the Scripts project — the agent runs in the scripts folder, is told where the guide
    is, and the rings show the 5-hour and weekly windows it reported."""
    from spm_studio.assistant.ui.window import AssistantWidget
    from spm_studio.core import paths
    core = make_core()
    widget = AssistantWidget(core)
    try:
        widget.resize(1200, 800)
        widget.show()
        assert [p['name'] for p in core.store.projects()] == ['Scripts', 'Personalisation']
        assert wait_until(lambda: len(core.models('claude')) == 4), core.models('claude')
        chat = widget.new_chat(project='scripts')
        panel = widget.panels[chat['id']]
        picker = panel.composer.model
        labels = [it['label'] for it in picker.items]
        assert labels[:4] == ['Default (recommended)', 'Fable 5.2', 'Haiku 5.5', 'Nova 1']
        assert {it['section'] for it in picker.items[:4]} == {'Claude'}            # under the name of the account
        assert labels[-2:] == ['Read the models again', 'Connections…']
        # nothing is chosen for the user beyond the account's own default; the choice is made by hand
        assert core.store.get_chat(chat['id'])['backend'] == 'claude' and not core.store.get_chat(chat['id']).get('model')
        picker.setCurrentIndex(picker.findData(('claude', 'fable')))
        panel._model_chosen(0)
        effort = panel.composer.effort
        assert effort.isVisibleTo(panel) and [it['data'] for it in effort.items] == ['', 'low', 'medium', 'high', 'xhigh', 'max']
        effort.setCurrentIndex(effort.findData('high'))
        panel._effort_chosen(0)
        # a model without levels has no effort panel; one with unusual levels shows exactly those
        picker.setCurrentIndex(picker.findData(('claude', 'haiku')))
        panel._model_chosen(0)
        assert not effort.isVisibleTo(panel)
        picker.setCurrentIndex(picker.findData(('claude', 'brand-new')))
        panel._model_chosen(0)
        assert [it['data'] for it in effort.items] == ['', 'low', 'ultra']
        picker.setCurrentIndex(picker.findData(('claude', 'fable')))
        panel._model_chosen(0)
        assert core.store.get_chat(chat['id'])['effort'] == 'high'

        panel.input.setPlainText('Please write a script that measures step heights.')
        panel.send()
        assert wait_until(lambda: panel.run.state in ('done', 'error')), panel.run.state
        stored = core.store.get_chat(chat['id'])
        reply = stored['messages'][-1]
        assert panel.run.state == 'done' and reply['role'] == 'assistant', stored['messages']
        assert reply['content'] == 'Done: the script is in the Tools list.'
        assert (reply['model'], reply['chosen_model'], reply['effort'], reply['group']) == ('Claude', 'Fable 5.2', 'high', 'anthropic')
        call = json.loads((home / 'cli.log').read_text(encoding='utf8').splitlines()[-1])
        argv = call['argv']
        scripts = Path(paths.scripts_dir())
        assert Path(call['cwd']).resolve() == scripts.resolve()                    # it works in the project's folder
        assert argv[argv.index('--model') + 1] == 'fable' and argv[argv.index('--effort') + 1] == 'high'
        assert argv[argv.index('--permission-mode') + 1] == 'default' and '--permission-prompt-tool' in argv
        assert 'bypassPermissions' not in ' '.join(argv)
        told = argv[argv.index('--append-system-prompt') + 1]
        assert 'You are the AI assistant inside SPM Studio' in told and str(scripts / 'README.md') in told
        assert 'read\nits guide' in told.replace(' its guide', '\nits guide') or 'read its guide' in told.replace('\n', ' ')
        assert (scripts / 'README.md').is_file() and (scripts / 'made_by_the_ai' / 'module.json').is_file()
        assert 'Please write a script' in call['prompt']
        # the 5-hour and weekly windows, as reported, in the two rings
        limits = core.limits.get('anthropic')
        assert round(limits['windows']['five_hour']['used'], 2) == 0.19 and round(limits['windows']['seven_day']['used'], 2) == 0.43
        ring = widget.usage_rings.indicators['anthropic']
        assert wait_until(lambda: ring.reset.text() == '5 h 19 % · week 43 %'), ring.reset.text()
        assert round(ring.ring.fraction, 2) == 0.19 and round(ring.ring.inner, 2) == 0.43 and ring.text.text() == 'Claude'
        # docked and narrow, the same rings sit above the chat (there is no sidebar next to it)
        assert not widget.rings_bar.isVisibleTo(widget)
        widget.resize(420, 800)
        QApplication.processEvents()
        assert widget.rings_bar.isVisibleTo(widget) and not widget.usage_rings.isVisibleTo(widget)
        assert widget.rings_bar.indicators['anthropic'].reset.text() == '5 h 19 % · week 43 %'
        widget.resize(1200, 800)
        QApplication.processEvents()
        # the next chat starts with what the user chose last (nothing is picked for them)
        second = widget.new_chat()
        again = core.store.get_chat(second['id'])
        assert (again['backend'], again['model'], again['effort']) == ('claude', 'fable', 'high')
        # ---- two chats answer at the same time
        monkeypatch.setenv('FAKE_CLI_SLEEP', '1.0')
        first_panel, second_panel = panel, widget.panels[second['id']]
        first_panel.input.setPlainText('One more thing.')
        first_panel.send()
        second_panel.input.setPlainText('And here, a question.')
        second_panel.send()
        assert wait_until(lambda: first_panel.run.state == 'running' and second_panel.run.state == 'running', 10)
        assert wait_until(lambda: first_panel.run.state == 'done' and second_panel.run.state == 'done'), \
            (first_panel.run.state, second_panel.run.state)
        calls = [json.loads(line) for line in (home / 'cli.log').read_text(encoding='utf8').splitlines()]
        resumed = next(c for c in calls if 'One more thing.' in c['prompt'])['argv']      # (the two wrote in any order)
        assert resumed[resumed.index('--resume') + 1] == 'session-1'              # the same conversation goes on
        other = next(c for c in calls if 'And here, a question.' in c['prompt'])['argv']
        assert '--resume' not in other and other[other.index('--model') + 1] == 'fable'
        # the list on the left: the projects with their chats, and the history
        widget.fill_list()
        tree = widget.tree
        tops = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
        assert tops[:3] == ['Projects', 'Scripts', 'Personalisation'] and 'Recent chats' in tops
    finally:
        widget.shutdown()
        core.shutdown()


def test_an_api_account_answers_and_its_files_are_saved_after_a_click(app, home, local_ai):
    """An AI connected by API cannot open files: the guide of the project is given to it, and the whole files it
    writes are saved in the project folder only after the user's click — never outside that folder."""
    from spm_studio.assistant import accounts
    from spm_studio.assistant.ui.window import AssistantWidget
    from spm_studio.core import paths
    conf = accounts.load()
    accounts.add_connection(conf, 'local', label='My model server', base=local_ai)
    core = make_core()
    widget = AssistantWidget(core)
    try:
        widget.show()
        key = core.backends[0]['key']
        assert wait_until(lambda: len(core.models(key)) == 2)
        chat = widget.new_chat(project='scripts')
        panel = widget.panels[chat['id']]
        picker = panel.composer.model
        assert [(it['section'], it['label']) for it in picker.items][:2] == [('My model server', 'big-model'), ('My model server', 'small-model')]
        picker.setCurrentIndex(picker.findData((key, 'small-model')))
        panel._model_chosen(0)
        assert not panel.composer.effort.isVisibleTo(panel)
        _Api.reply = ('Here is the script.\n\n```file:step_height/module.json\n{"id": "step_height"}\n```\n\n'
                      '```file:step_height/module.py\ndef run(ctx):\n    return None\n```\n\n'
                      '```file:../outside.py\nprint("no")\n```\n')
        panel.input.setPlainText('Write a script that measures step heights.')
        panel.send()
        assert wait_until(lambda: panel.run.state in ('done', 'error')), panel.run.state
        assert panel.run.state == 'done', core.store.get_chat(chat['id'])['messages']
        sent = _Api.seen[-1]
        assert sent['model'] == 'small-model'
        told = sent['messages'][0]['content']
        assert 'Building and adapting scripts for SPM Studio' in told          # the guide itself, it cannot read files
        assert '```file:my_script/module.py' in told and 'whole files' in told
        scripts = Path(paths.scripts_dir())
        assert 'files' in panel.cards and not (scripts / 'step_height').exists()   # nothing is written before the click
        panel._files_answer('save')
        assert json.loads((scripts / 'step_height' / 'module.json').read_text(encoding='utf8')) == {'id': 'step_height'}
        assert (scripts / 'step_height' / 'module.py').read_text(encoding='utf8').startswith('def run(ctx):')
        assert not (scripts.parent / 'outside.py').exists()
        note = core.store.get_chat(chat['id'])['messages'][-1]
        assert note['role'] == 'note' and 'not saved (outside the project folder): ../outside.py' in note['content']
        # a second answer that changes a file keeps the old one as .bak
        _Api.reply = '```file:step_height/module.py\ndef run(ctx):\n    return 1\n```'
        panel.input.setPlainText('Return 1.')
        panel.send()
        assert wait_until(lambda: panel.run.state == 'done' and 'files' in panel.cards)
        panel._files_answer('save')
        assert 'return 1' in (scripts / 'step_height' / 'module.py').read_text(encoding='utf8')
        assert 'return None' in (scripts / 'step_height' / 'module.py.bak').read_text(encoding='utf8')
    finally:
        widget.shutdown()
        core.shutdown()


def test_connections_connects_and_removes(app, home, local_ai, claude):
    from spm_studio.assistant.ui.dialogs import ConnectionsDialog, ProjectDialog
    core = make_core()
    try:
        dialog = ConnectionsDialog(core)
        assert [a['key'] for a in core.backends] == ['claude']
        assert dialog.browser_rows['claude'][0].text() == 'Connected.'
        assert dialog.browser_rows['codex'][1].text() == 'Install…'             # its program is not on this computer
        dialog.add_connection('local', local_ai, '')
        assert len(core.backends) == 2 and '2 models' in dialog.message.text()
        dialog.add_connection('local', 'http://127.0.0.1:9/v1', '')           # nothing answers there
        assert len(core.backends) == 2 and dialog.message.text().startswith('Not connected')
        dialog.remove('claude')                                                # disconnected here, not signed out
        assert [a['group'] for a in core.backends] == ['local']
        assert dialog.browser_rows['claude'][0].text() == 'Signed in on this computer; disconnected here.'
        dialog.connect_browser('claude')
        assert [a['key'] for a in core.backends][0] == 'claude'
        dialog.remove(core.backends[1]['key'])
        assert [a['key'] for a in core.backends] == ['claude']
        dialog.accept()
        # a project of one's own, with a folder
        folder = home / 'my project'
        folder.mkdir()
        new = ProjectDialog(core, None)
        new.name.setText('KPFM on graphene')
        new.instructions.setPlainText('Answer briefly.')
        new.folder.setText(str(folder))
        new._save()
        project = core.store.project_by_name('KPFM on graphene')
        from spm_studio.assistant import projects
        assert projects.folder_of(project) == folder
        told = projects.instructions(project, True, 'Claude')
        assert 'Answer briefly.' in told and str(folder) in told
    finally:
        core.shutdown()


# ---------------------------------------------------------------------------------------------- in the window
def test_the_ai_button_shows_the_stars_only_and_opens_the_panel(app, home):
    from spm_studio.ui.main_window import MainWindow
    win = MainWindow()
    try:
        win.resize(1500, 900)
        win.show()
        button = win.ai_toolbar_button
        assert button.text() == '' and not button.icon().isNull() and button.isVisibleTo(win)
        assert button.accessibleName() == 'AI' and win.ai_dock is None           # nothing is started before it is opened
        button.click()
        assert wait_until(lambda: win.ai_dock is not None and win.ai_dock.is_open())
        assert button.isChecked() and win.ai_dock.windowTitle() == 'AI'
        widget = win.ai_dock.assistant
        assert 'Connect your AI' in widget.empty.text()                         # nothing connected: it says how
        button.click()
        assert wait_until(lambda: not win.ai_dock.is_open()) and not button.isChecked()
        win.ask_ai('What is this scan?', project='scripts')
        assert win.ai_dock.is_open() and list(widget.panels.values())[-1].input.toPlainText() == 'What is this scan?'
    finally:
        win.projects.timer.stop()
        win.close()
        win.deleteLater()
        QApplication.processEvents()


def test_nothing_names_another_assistant_product():
    """SPM Studio is its own program: no file of the repository names the assistant app it was once linked to."""
    import re
    import subprocess
    words = [''.join(p) for p in (('mo', 'na'), ('agent', r'[ _\-]?', 'hub'), ('purr', 'view'))]
    pattern = re.compile(r'(?<![a-z])(' + '|'.join(words) + r')(?![a-z])', re.I)
    listed = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True)
    if listed.returncode != 0:
        pytest.skip('not a git checkout')
    found = []
    for name in listed.stdout.splitlines():
        path = ROOT / name
        if pattern.search(name):
            found.append(name)
            continue
        if not path.is_file() or path.suffix.lower() in ('.png', '.jpg', '.gif', '.ico', '.icns', '.otf', '.ttf', '.sxm',
                                                         '.gwy', '.npy', '.npz', '.pdf', '.zip', '.woff2'):
            continue
        try:
            text = path.read_text(encoding='utf8')
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                found.append(f'{name}:{number}: {line.strip()[:90]}')
                break
    assert not found, '\n'.join(found[:40])
