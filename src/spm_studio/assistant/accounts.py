"""The AIs you connected (Qt-free). Three ways to connect one, and nothing else:

* **signed in with the browser** — the provider's own command-line agent on this computer (``claude`` for a
  Claude account, ``codex`` for a ChatGPT account). It uses your subscription, and it can read and change files in
  the folder of the project you chat in. SPM Studio never sees the sign-in: the agent keeps it.
* **a cloud AI with an API key** — the key is kept in the system keyring (a private file of your account when
  the computer has none), never in the settings file.
* **a local AI with an API** on this computer (Ollama, LM Studio, a llama.cpp server, any OpenAI-compatible
  address).

Several can be connected at once. Nothing chooses for you: each chat uses the account, the model and the effort
you picked in its message box.
"""
from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

PROVIDERS = {
    'anthropic': {'label': 'Anthropic', 'base': 'https://api.anthropic.com/v1', 'kind': 'api', 'wire': 'anthropic',
                  'key_url': 'https://console.anthropic.com/settings/keys'},
    'openai': {'label': 'OpenAI', 'base': 'https://api.openai.com/v1', 'kind': 'api', 'wire': 'openai',
               'key_url': 'https://platform.openai.com/api-keys'},
    'gemini': {'label': 'Google Gemini', 'base': 'https://generativelanguage.googleapis.com/v1beta', 'kind': 'api',
               'wire': 'gemini', 'key_url': 'https://aistudio.google.com/apikey', 'browser': True},
    'mistral': {'label': 'Mistral', 'base': 'https://api.mistral.ai/v1', 'kind': 'api', 'wire': 'openai',
                'key_url': 'https://console.mistral.ai/api-keys', 'browser': True},
    'github': {'label': 'GitHub Models', 'base': 'https://models.github.ai/inference', 'kind': 'api', 'wire': 'openai',
               'key_url': 'https://github.com/settings/personal-access-tokens/new', 'browser': True,
               'key_hint': 'A fine-grained token with the permission “Models: read” (free with any GitHub account).'},
    'openrouter': {'label': 'OpenRouter', 'base': 'https://openrouter.ai/api/v1', 'kind': 'api', 'wire': 'openai',
                   'key_url': 'https://openrouter.ai/keys', 'browser': True},
    'deepseek': {'label': 'DeepSeek', 'base': 'https://api.deepseek.com/v1', 'kind': 'api', 'wire': 'openai',
                 'key_url': 'https://platform.deepseek.com/api_keys', 'browser': True},
    'xai': {'label': 'xAI Grok', 'base': 'https://api.x.ai/v1', 'kind': 'api', 'wire': 'openai',
            'key_url': 'https://console.x.ai', 'browser': True},
    'groq': {'label': 'Groq', 'base': 'https://api.groq.com/openai/v1', 'kind': 'api', 'wire': 'openai',
             'key_url': 'https://console.groq.com/keys', 'browser': True},
    'custom': {'label': 'Other address (OpenAI-compatible)', 'base': '', 'kind': 'api', 'wire': 'openai'},
    'ollama': {'label': 'Ollama', 'base': 'http://127.0.0.1:11434', 'kind': 'local', 'wire': 'ollama'},
    'lmstudio': {'label': 'LM Studio', 'base': 'http://127.0.0.1:1234/v1', 'kind': 'local', 'wire': 'openai'},
    'llamacpp': {'label': 'llama.cpp server', 'base': 'http://127.0.0.1:8080/v1', 'kind': 'local', 'wire': 'openai'},
    'local': {'label': 'Other local address (OpenAI-compatible)', 'base': 'http://127.0.0.1:8000/v1', 'kind': 'local',
              'wire': 'openai'},
}
# v0.0.41: providers you connect "with the browser" without a program of theirs on this computer: the browser
# opens their page, you sign in there and create a key, and paste it here. No terminal, no command line.
BROWSER_KEY_PROVIDERS = tuple(k for k, v in PROVIDERS.items() if v.get('browser'))

# signed in with the browser: key → the command-line agent (see agents/cli_events.AGENTS)
BROWSER = {
    'claude': {'agent': 'claude-code', 'label': 'Claude', 'group': 'anthropic',
               'what': 'Your Claude account, signed in with the browser.'},
    'codex': {'agent': 'codex', 'label': 'ChatGPT', 'group': 'openai',
              'what': 'Your ChatGPT account, signed in with the browser.'},
}

DEFAULTS = {
    'browser': {},                 # key → True (connected) / False (disconnected by the user); absent: as found
    'connections': [],             # API keys and local addresses: {'id', 'provider', 'label', 'base'}
    'last': {},                    # the account, model and effort of your last message: a new chat starts with them
    'send_with_enter': True,
    'access_mode': 'project',      # an agent changes files only in the chat's project folder; the rest is asked
    'full_access': False,
    'always_rules': [],
    'extra_folders': [],
    'usage_rings': True,
    'usage_auto_refresh': True,
    'voice_backend': 'offline',
    'voice_language': 'en',
    'voice_cloud_consent': False,
    'voice_cloud_connection': '',
    'sidebar': True,
    'layout': 'tabs',
}


def _file() -> Path:
    from .paths import data_dir
    return data_dir() / 'settings.json'


def load() -> dict:
    try:
        found = json.loads(_file().read_text(encoding='utf8'))
        if not isinstance(found, dict):
            found = {}
    except (OSError, ValueError):
        found = {}
    conf = json.loads(json.dumps(DEFAULTS))
    conf.update({k: v for k, v in found.items() if k in DEFAULTS and isinstance(v, type(DEFAULTS[k]))})
    conf['connections'] = [c for c in conf['connections'] if isinstance(c, dict) and c.get('id') and
                           c.get('provider') in PROVIDERS]
    return conf


def save(conf: dict) -> dict:
    from .store import _atomic
    clean = {k: conf[k] for k in DEFAULTS if k in conf}
    _atomic(_file(), clean)
    return clean


# ---------------------------------------------------------------- API keys and local addresses
def _secret(conn_id: str) -> str:
    return 'assistant-key:' + conn_id


def api_key(connection: dict) -> str:
    from spm_studio.ai import lit_store
    try:
        return lit_store.get(_secret(connection['id'])) or ''
    except Exception:
        return ''


def add_connection(conf: dict, provider: str, label: str = '', base: str = '', key: str = '') -> dict:
    """Adds one API or local connection and saves. Raises ValueError with a sentence for the user."""
    meta = PROVIDERS.get(provider)
    if meta is None:
        raise ValueError('Unknown kind of connection')
    base = (base or meta['base']).strip().rstrip('/')
    if not re.match(r'^https?://[^\s/]+', base):
        raise ValueError('Give the address of the API, starting with http:// or https://')
    if meta['kind'] == 'api' and not key.strip():
        raise ValueError('Paste the API key')
    conn = {'id': secrets.token_hex(4), 'provider': provider, 'label': (label or meta['label']).strip()[:40],
            'base': base}
    if key.strip():
        from spm_studio.ai import lit_store
        lit_store.put(_secret(conn['id']), key.strip())
    conf['connections'] = list(conf.get('connections') or []) + [conn]
    save(conf)
    return conn


def remove_connection(conf: dict, conn_id: str):
    conf['connections'] = [c for c in conf.get('connections') or [] if c.get('id') != conn_id]
    try:
        from spm_studio.ai import lit_store
        lit_store.clear(_secret(conn_id))
    except Exception:
        pass
    save(conf)


def connection(conf: dict, conn_id: str) -> dict | None:
    return next((c for c in conf.get('connections') or [] if c.get('id') == conn_id), None)


# ---------------------------------------------------------------- signed in with the browser
def signed_in(agent: str, home=None) -> tuple[bool, str]:
    """Can this agent answer without a sign-in first? Looks only at whether its own credential files or keys exist,
    never at their content. Unknown cases count as signed in."""
    import os
    import sys
    home = Path(home or Path.home())

    def has(*names):
        return any((home / n).is_file() and (home / n).stat().st_size > 2 for n in names)
    if agent == 'claude-code':
        if os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('CLAUDE_CODE_OAUTH_TOKEN') or sys.platform == 'darwin':
            return True, ''                        # macOS keeps the sign-in in the Keychain
        if has('.claude/.credentials.json'):
            return True, ''
        try:
            data = json.loads((home / '.claude.json').read_text(encoding='utf8'))
            if data.get('oauthAccount') or data.get('primaryApiKey'):
                return True, ''
        except (OSError, ValueError):
            pass
        return False, 'Not signed in yet'
    if agent == 'codex':
        if os.environ.get('OPENAI_API_KEY') or os.environ.get('CODEX_API_KEY') or \
                has('.codex/auth.json') or (os.environ.get('CODEX_HOME') and
                                            (Path(os.environ['CODEX_HOME']) / 'auth.json').is_file()):
            return True, ''
        return False, 'Not signed in yet'
    return True, ''


def signin_stamp(agent: str, home=None) -> float:
    """When the agent's own sign-in files last changed (0 when there are none). Only dates are read, never the
    files, so a new sign-in is noticed even when an older one existed (v0.0.41)."""
    import os
    home = Path(home or Path.home())
    names = {'claude-code': ('.claude/.credentials.json', '.claude.json'),
             'codex': ('.codex/auth.json',)}.get(agent, ())
    paths = [home / n for n in names]
    if agent == 'codex' and os.environ.get('CODEX_HOME'):
        paths.append(Path(os.environ['CODEX_HOME']) / 'auth.json')
    stamps = []
    for path in paths:
        try:
            stamps.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(stamps, default=0.0)


def browser_state(key: str) -> dict:
    """{'installed': path or '', 'signed_in': bool, 'note': str} for one browser sign-in (never raises)."""
    meta = BROWSER[key]
    try:
        from .agents.cli_events import detect
        exe = detect(meta['agent'])
    except Exception:
        exe = ''
    if not exe:
        return {'installed': '', 'signed_in': False, 'note': 'Its command-line program is not installed yet'}
    ok, why = signed_in(meta['agent'])
    return {'installed': exe, 'signed_in': ok, 'note': why}


def install_command(key: str) -> str:
    """The provider's own one-line installer of its command-line program, for this operating system."""
    from spm_studio.ai import platform_util as pu
    from .agents.cli_events import AGENTS
    meta = AGENTS[BROWSER[key]['agent']]
    if meta.get('npm'):
        return 'npm install -g ' + meta['npm']
    return meta['install_windows'] if pu.IS_WINDOWS else meta['install_unix']


def signin_argv(key: str, executable: str) -> list[str]:
    """What is started (hidden, v0.0.41) for the sign-in; the agent then opens the browser."""
    from .agents.cli_events import AGENTS
    meta = AGENTS[BROWSER[key]['agent']]
    return [executable, *([] if key == 'claude' else meta.get('login') or []), *(['auth', 'login'] if key == 'claude' else [])]


def open_in_terminal(name: str, argv: list[str], banner: str, shell_line: str = '') -> str:
    """Runs ``argv`` (or the shell line of an installer) in a terminal window. Returns '' or why it could not."""
    from spm_studio.ai import platform_util as pu
    from .paths import data_dir
    folder = data_dir() / 'terminal'
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if shell_line:
            argv = (['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', shell_line] if pu.IS_WINDOWS
                    else ['bash', '-lc', shell_line])
        script = pu.write_terminal_script(folder, name, pu.command_env(), argv, banner)
        return pu.open_terminal(script) or ''
    except Exception as exc:
        return str(exc)[:300]


# ---------------------------------------------------------------- what is connected now
def detect(conf: dict) -> list[dict]:
    """Every connected account, in the order of the message box. Never raises.

    ``{'key', 'kind': 'claude-code' | 'codex' | 'api', 'label', 'group': 'anthropic' | 'openai' | 'api' | 'local',
    'section': 'browser' | 'cloud' | 'local', 'tools': bool, 'ready': bool, 'ready_note', …}``"""
    out = []
    for key, meta in BROWSER.items():
        wanted = (conf.get('browser') or {}).get(key)
        if wanted is False:
            continue
        state = browser_state(key)
        if not state['installed'] or (wanted is None and not state['signed_in']):
            continue
        out.append({'key': key, 'kind': meta['agent'], 'label': meta['label'], 'group': meta['group'],
                    'section': 'browser', 'tools': True, 'executable': state['installed'],
                    'ready': state['signed_in'], 'ready_note': state['note'],
                    'description': meta['what'] + ' It can read and change the files of the chat’s project.'})
    for c in conf.get('connections') or []:
        meta = PROVIDERS.get(c.get('provider'))
        if not meta:
            continue
        local = meta['kind'] == 'local'
        out.append({'key': 'conn:' + c['id'], 'kind': 'api', 'label': c.get('label') or meta['label'],
                    'group': 'local' if local else 'api', 'section': 'local' if local else 'cloud', 'tools': False,
                    'provider': c['provider'], 'wire': meta['wire'], 'base': c.get('base') or meta['base'],
                    'connection': c, 'ready': local or bool(api_key(c)),
                    'ready_note': '' if local or api_key(c) else 'Its API key is missing: connect it again',
                    'description': ('Runs on this computer.' if local else 'Cloud AI with your API key, billed by '
                                    'its provider.') + ' It answers in the chat; files it writes are saved after '
                                    'your click.'})
    return out


def find(accounts: list[dict], key: str) -> dict | None:
    return next((a for a in accounts if a['key'] == key), None)
