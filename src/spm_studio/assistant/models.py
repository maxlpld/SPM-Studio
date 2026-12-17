"""The models each connected account offers **now**, asked from the provider itself (Qt-free).

Nothing is listed in SPM Studio's code: a model released tomorrow appears without an update.

* A Claude account signed in with the browser — its command-line agent is asked (the same list as its own model
  menu: the models of your plan, with their names and the effort levels each one accepts).
* A ChatGPT account signed in with the browser — the list its agent keeps for your account.
* An API key or a local address — the provider's ``/models`` list.

A list is kept for a few hours (``models.json`` next to the settings) so the message box opens at once; it is
refreshed in the background when the panel opens, and at once with *Refresh the models*.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

FRESH_S = 6 * 3600
EFFORT_LABELS = {'none': 'None', 'minimal': 'Minimal', 'low': 'Low', 'medium': 'Medium', 'high': 'High',
                 'xhigh': 'Extra high', 'max': 'Maximum'}
EFFORT_HINTS = {'none': 'no reasoning', 'minimal': 'fastest answers', 'low': 'quick, for simple requests',
                'medium': 'balanced', 'high': 'thorough, for hard problems', 'xhigh': 'deeper reasoning, slower',
                'max': 'the deepest reasoning the model offers'}
OPENAI_EFFORTS = ['low', 'medium', 'high']


def _file() -> Path:
    from .paths import data_dir
    return data_dir() / 'models.json'


def _load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def cached(key: str) -> dict:
    """``{'at': epoch, 'models': [...], 'error': str}`` as last read for this account (empty when never)."""
    entry = _load().get(key)
    return entry if isinstance(entry, dict) and isinstance(entry.get('models'), list) else {}


def stale(key: str, now: float | None = None) -> bool:
    entry = cached(key)
    return not entry or (now or time.time()) - float(entry.get('at') or 0) > FRESH_S


def _remember(key: str, models: list[dict], error: str = ''):
    from .store import _atomic
    data = _load()
    if models or key not in data:
        data[key] = {'at': time.time(), 'models': models, 'error': error}
    else:                                           # the provider did not answer: the last list stays
        data[key] = dict(data[key], error=error)
    try:
        _atomic(_file(), data)
    except OSError:
        pass


def model(model_id: str, name: str = '', description: str = '', efforts=(), default_effort: str = '') -> dict:
    return {'id': str(model_id), 'name': str(name or model_id), 'description': str(description or ''),
            'efforts': [e for e in efforts if isinstance(e, str)], 'default_effort': str(default_effort or '')}


# ---------------------------------------------------------------- Claude, signed in with the browser
def parse_claude(lines) -> list[dict]:
    """The models in the agent's answer to the start request (one JSON object per line)."""
    for line in lines:
        line = line.strip()
        if not line.startswith('{') or '"control_response"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        found = ((event.get('response') or {}).get('response') or {}).get('models') or []
        out = []
        for m in found:
            if not isinstance(m, dict) or not m.get('value'):
                continue
            text = str(m.get('description') or '')
            first, _, rest = text.partition(' · ')
            # "Opus 5.5 · For complex work …": the version is the name people know; the default says which it is
            name = first if m['value'] != 'default' and first and len(first) < 40 else str(m.get('displayName') or m['value'])
            description = rest if name == first else text
            description = ' · '.join(p for p in description.split(' · ') if 'per Mtok' not in p)   # a plan is not billed per token
            out.append(model(m['value'], name, description,
                             m.get('supportedEffortLevels') if m.get('supportsEffort') else ()))
        if out:
            return out
    return []


def claude_models(executable: str, timeout: float = 40.0) -> list[dict]:
    from spm_studio.ai import platform_util as pu
    program, prefix = pu.resolve_command(executable)
    request = json.dumps({'type': 'control_request', 'request_id': 'models',
                          'request': {'subtype': 'initialize', 'hooks': None}}) + '\n'
    proc = subprocess.Popen([program, *prefix, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json',
                             '--verbose', '--no-session-persistence'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding='utf8', errors='replace',
                            env=pu.command_env(), cwd=str(Path.home()), **pu.hidden_window())
    lines = []
    end = time.monotonic() + timeout
    try:
        proc.stdin.write(request)
        proc.stdin.flush()
        import threading

        def read():
            for line in proc.stdout:
                lines.append(line)
                if '"control_response"' in line:
                    break
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        reader.join(max(1.0, end - time.monotonic()))
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
            proc.wait(5)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass
    found = parse_claude(lines)
    if not found:
        raise RuntimeError('Claude did not list its models (is it signed in?)')
    return found


# ---------------------------------------------------------------- ChatGPT, signed in with the browser
def codex_home() -> Path:
    return Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')


def parse_codex(data) -> list[dict]:
    """The list the agent keeps for the account (``models_cache.json``): only the models its own menu shows."""
    found = data.get('models') if isinstance(data, dict) else data
    out = []
    for m in found or []:
        if not isinstance(m, dict):
            continue
        slug = m.get('slug') or m.get('id') or m.get('model')
        if not slug or str(m.get('visibility', 'list')).lower() not in ('list', 'visible', ''):
            continue
        levels = m.get('supported_reasoning_levels') or m.get('supported_reasoning_efforts') or []
        efforts = [str(x.get('effort') if isinstance(x, dict) else x) for x in levels]
        out.append(model(slug, m.get('display_name') or m.get('displayName') or slug, m.get('description') or '',
                         [e for e in efforts if e and e != 'None'],
                         m.get('default_reasoning_level') or m.get('default_reasoning_effort') or ''))
    return out


def codex_models(home: Path | None = None) -> list[dict]:
    path = Path(home or codex_home()) / 'models_cache.json'
    try:
        found = parse_codex(json.loads(path.read_text(encoding='utf8')))
    except (OSError, ValueError):
        found = []
    if not found:
        raise RuntimeError('ChatGPT has not listed its models yet: send one message, then refresh')
    return found


# ---------------------------------------------------------------- API keys and local addresses
def api_models(account: dict, timeout: float = 10.0) -> list[dict]:
    import re
    from urllib.request import Request, urlopen
    from . import accounts
    from .agents.providers import endpoint
    wire = account.get('wire', 'openai')
    base = endpoint('ollama' if wire == 'ollama' else 'openai', account.get('base') or '')
    key = accounts.api_key(account.get('connection') or {})
    github = account.get('provider') == 'github'
    if wire == 'ollama':
        url, headers = base + '/api/tags', {}
    elif github:                                   # v0.0.41: GitHub Models lists its catalogue elsewhere
        url, headers = 'https://models.github.ai/catalog/models', {'Authorization': 'Bearer ' + key,
                                                                   'Accept': 'application/vnd.github+json'}
    elif wire == 'anthropic':
        url, headers = base + '/models?limit=200', {'x-api-key': key, 'anthropic-version': '2023-06-01'}
    elif wire == 'gemini':
        url, headers = base + '/models?pageSize=200', {'x-goog-api-key': key}
    else:
        url, headers = base + '/models', ({'Authorization': 'Bearer ' + key} if key else {})
    with urlopen(Request(url, headers=headers), timeout=timeout) as r:
        data = json.load(r)
    out = []
    if wire == 'ollama':
        for m in data.get('models', []):
            if m.get('name') and 'embed' not in m['name']:
                out.append(model(m['name'], m['name'], 'runs on this computer'))
    elif github:
        for m in data if isinstance(data, list) else data.get('data', []):
            mid = m.get('id', '')
            if mid and 'embedding' not in mid:
                out.append(model(mid, m.get('name') or mid, (m.get('summary') or '')[:120]))
    elif wire == 'gemini':
        for m in data.get('models', []):
            if 'generateContent' in (m.get('supportedGenerationMethods') or ['generateContent']):
                mid = re.sub(r'^models/', '', m.get('name', ''))
                if mid:
                    out.append(model(mid, m.get('displayName') or mid, (m.get('description') or '')[:120]))
    else:
        local = account.get('group') == 'local'
        for m in data.get('data', []):
            mid = m.get('id', '')
            if not mid or any(w in mid for w in ('embedding', 'whisper', 'tts', 'dall-e', 'moderation')):
                continue
            efforts = OPENAI_EFFORTS if (wire == 'openai' and not local and account.get('provider') == 'openai') else ()
            out.append(model(mid, m.get('display_name') or m.get('name') or mid, '', efforts))
        if wire != 'anthropic':
            out.sort(key=lambda m: m['id'])
    if not out:
        raise RuntimeError('The address answered without any model')
    return out


# ---------------------------------------------------------------- one entry point
def fetch(account: dict) -> list[dict]:
    """Asks the provider now. Raises with a sentence for the user."""
    if account['kind'] == 'claude-code':
        return claude_models(account['executable'])
    if account['kind'] == 'codex':
        return codex_models()
    return api_models(account)


def refresh(account: dict) -> dict:
    """Asks the provider and remembers the answer (never raises). ``{'models', 'error', 'at'}``."""
    from .agents.security import redact
    try:
        found = fetch(account)
        _remember(account['key'], found)
    except Exception as exc:
        text = redact(str(exc))[:200] or type(exc).__name__
        _remember(account['key'], [], text)
    return cached(account['key'])


def find(key: str, model_id: str) -> dict | None:
    return next((m for m in cached(key).get('models', []) if m['id'] == model_id), None)


def default_model(key: str) -> str:
    """The first model of the account's own list (its own default), or ''."""
    listed = cached(key).get('models') or []
    return listed[0]['id'] if listed else ''
