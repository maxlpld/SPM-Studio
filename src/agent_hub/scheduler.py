"""Which model answers, and when (Qt-free).

* ``detect_backends()`` lists what is usable on this computer: SPM Studio's Pi (with its Fast/Smart router and
  local Judge, unchanged), a personal Pi, Claude Code, Codex, local Ollama models, direct API connections.
* Each backend belongs to an *account group* (Claude subscription, ChatGPT subscription, local, API …). A
  Pro / Plus subscription handles one long agent run at a time comfortably, so by default each group runs
  one request at a time (Settings › Parallel work).
* ``plan()`` decides for a new request: run it now, offer another free model (ask), switch automatically,
  or wait in the queue.
"""
from __future__ import annotations

import re

LABELS = {'pi': 'Pi', 'claude-code': 'Claude Code', 'codex': 'Codex (ChatGPT)', 'ollama': 'Local',
          'api': 'API'}
GROUP_LABELS = {'anthropic': 'Claude subscription', 'openai': 'ChatGPT subscription', 'pi': 'Pi accounts',
                'local': 'this computer', 'api': 'API keys'}


def detect_backends(conf=None, ollama_timeout: float = 1.5, host=None) -> list[dict]:
    """Every backend usable here. Never raises; missing parts are simply absent."""
    from .host import current
    host = host or current()
    out = []
    try:
        conf = conf if conf is not None else host.ai_config()
    except Exception:
        conf = {}
    # --- Pi: the host's managed Pi keeps its own router (Fast/Smart tiers, local Judge, subagents)
    try:
        managed = host.managed_pi()
        if managed:
            out.append({'key': 'pi', 'kind': 'pi', 'label': managed.get('label', 'Pi (managed)'),
                        'group': managed.get('group', 'pi'), 'tools': True, 'managed': True,
                        'executable': managed['executable'], 'env': managed.get('env', {}),
                        'note': managed.get('note', '')})
        else:
            import shutil
            personal = conf.get('pi_executable') or shutil.which('pi') or ''
            if personal:
                out.append({'key': 'pi', 'kind': 'pi', 'label': 'Pi (your own setup)', 'group': 'pi',
                            'tools': True, 'managed': False, 'executable': personal, 'env': {},
                            'note': 'your own Pi configuration (~/.pi, unchanged)'})
    except Exception:
        pass
    # --- Claude Code / Codex (their own sign-in)
    try:
        from .agents.cli_events import detect
        for key, group in (('claude-code', 'anthropic'), ('codex', 'openai')):
            exe = (conf.get('agent_executable') if conf.get('backend') == key else '') or detect(key)
            if exe:
                out.append({'key': key, 'kind': key, 'label': LABELS[key], 'group': group, 'tools': True,
                            'executable': exe, 'note': 'uses its own sign-in'})
    except Exception:
        pass
    # --- local models (Ollama), chat only
    try:
        from .agents import ollama
        base = conf.get('judge_url') or ollama.OLLAMA_URL
        if ollama.running(base, timeout=ollama_timeout):
            for m in ollama.installed(base):
                name = m.get('name', '')
                if not name or 'embed' in name:
                    continue
                out.append({'key': 'ollama:' + name, 'kind': 'ollama', 'label': 'Local · ' + name,
                            'group': 'local', 'tools': False, 'model': name, 'base': base,
                            'size': int(m.get('size') or 0), 'note': 'free, runs on this computer'})
    except Exception:
        pass
    # --- direct connections (API keys, LM Studio, llama.cpp, custom endpoints), chat only
    try:
        from . import settings_store as ss
        for c in conf.get('connections') or []:
            meta = ss.PROVIDERS.get(c.get('provider'), {})
            if not meta or not c.get('model') or c.get('provider') == 'ollama':
                continue
            local = meta['kind'] == 'local' or str(c.get('base', '')).startswith(('http://127.', 'http://localhost'))
            if meta['kind'] == 'api' and not ss.api_key(c):
                continue
            out.append({'key': f"api:{c['id']}", 'kind': 'api', 'label': f"{c.get('label') or meta['label']} · {c['model']}",
                        'group': 'local' if local else 'api', 'tools': False, 'provider': c['provider'],
                        'wire': meta['wire'], 'model': c['model'], 'base': c.get('base', ''), 'connection': c,
                        'account': c.get('label', ''), 'note': 'runs on this computer' if local else 'billed per token'})
        # a host's single legacy connection (e.g. SPM Studio's "Direct API" provider + model)
        if conf.get('provider') and conf.get('model') and conf.get('provider') != 'ollama':
            from .agents.security import CredentialStore
            if CredentialStore().get(conf['provider']):
                provider = conf['provider']
                out.append({'key': f"api:{provider}/{conf['model']}", 'kind': 'api',
                            'label': f"API · {provider}/{conf['model']}", 'group': 'api', 'tools': False,
                            'provider': provider, 'wire': ss.wire(provider) if provider in ss.PROVIDERS else 'openai',
                            'model': conf['model'], 'base': conf.get('api_base', ''),
                            'connection': {'id': '', 'provider': provider}, 'account': provider,
                            'note': 'billed per token'})
    except Exception:
        pass
    for b in out:                                # 0.10: is it signed in? (Auto only picks agents that can answer)
        b.setdefault('ready', True)
        if b['kind'] in ('pi', 'claude-code', 'codex') and not b.get('managed'):
            ready, why = signed_in(b['kind'])
            b['ready'] = ready
            if not ready:
                b['ready_note'] = why
    from .textsafe import plain
    for b in out:                                # labels may come from a host, Ollama or a user's connection
        b['label'] = plain(b['label'], 80) or LABELS.get(b['kind'], b['kind'])
        describe(b)
    return out


PROVIDER_KEYS = ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'OPENROUTER_API_KEY',
                 'MISTRAL_API_KEY', 'GROQ_API_KEY', 'XAI_API_KEY', 'DEEPSEEK_API_KEY')


def signed_in(kind: str, home=None) -> tuple[bool, str]:
    """Can this agent answer without a sign-in first? (0.10) Looks only at whether its own credential files or
    keys exist — never at their content. Unknown cases count as signed in."""
    import os
    import sys
    from pathlib import Path
    home = Path(home or Path.home())

    def has(*names):
        return any((home / n).is_file() and (home / n).stat().st_size > 2 for n in names)
    if kind == 'claude-code':
        if os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('CLAUDE_CODE_OAUTH_TOKEN') or sys.platform == 'darwin':
            return True, ''                        # macOS keeps the sign-in in the Keychain
        if has('.claude/.credentials.json'):
            return True, ''
        try:
            import json
            data = json.loads((home / '.claude.json').read_text(encoding='utf8'))
            if data.get('oauthAccount') or data.get('primaryApiKey'):
                return True, ''
        except (OSError, ValueError):
            pass
        return False, 'Claude Code is not signed in (run "claude", then /login)'
    if kind == 'codex':
        if os.environ.get('OPENAI_API_KEY') or os.environ.get('CODEX_API_KEY') or has('.codex/auth.json'):
            return True, ''
        return False, 'Codex is not signed in (run "codex login")'
    if kind == 'pi':
        if any(os.environ.get(k) for k in PROVIDER_KEYS):
            return True, ''
        base = Path(os.environ.get('PI_CODING_AGENT_DIR') or home / '.pi' / 'agent')
        for name in ('auth.json', 'models.json'):
            try:
                import json
                data = json.loads((base / name).read_text(encoding='utf8'))
                if data and (data.get('providers') if name == 'models.json' else True):
                    return True, ''
            except (OSError, ValueError, AttributeError):
                pass
        return False, 'Pi has no account or API key (run "pi", then /login)'
    return True, ''


SECTIONS = (('agents', 'Agents'), ('cloud', 'Cloud models'), ('local', 'Local models'))


def describe(b: dict) -> dict:
    """Adds what the model picker shows: ``short`` (pill text), ``section`` and a one-line ``description``."""
    kind, group = b.get('kind', ''), b.get('group', '')
    if b.get('tools'):
        section = 'agents'
    else:
        section = 'local' if group == 'local' else 'cloud'
    if kind == 'pi':
        short = 'Pi'
        desc = (b.get('note') or 'routes each request to the accounts signed in to Pi') if b.get('managed') else \
            'Agent with your own Pi setup; routes to the accounts signed in to Pi'
    elif kind == 'claude-code':
        short, desc = 'Claude Code', 'Agent; uses your Claude sign-in (subscription or key)'
    elif kind == 'codex':
        short, desc = 'Codex', 'Agent; uses your ChatGPT / OpenAI sign-in'
    elif kind == 'ollama':
        short = str(b.get('model') or b['label']).replace(':', ' ')
        desc = 'Runs on this computer, free; chat only'
    elif kind == 'api':
        model = str(b.get('model') or '')
        short = model.split('/')[-1][:28] or b['label']
        desc = ('Runs on this computer; chat only' if group == 'local' else
                f"{(b.get('connection') or {}).get('label') or b.get('provider', 'API')} key, billed per token; "
                'chat only')
    else:
        short, desc = b['label'], b.get('note', '')
    b.setdefault('short', short)
    b.setdefault('section', section)
    b.setdefault('description', desc)
    return b


def find(backends: list[dict], key: str) -> dict | None:
    return next((b for b in backends if b['key'] == key), None)


# ------------------------------------------------------------------ task size
_LARGE = re.compile(r'\b(implement|refactor|debug|patch|build (?:an?|the|my|this)\s+\w+|write a (script|tool|module|plugin|'
                    r'program|function|class|test)|multi[- ]file|architecture|release|migrate|unit tests?|'
                    r'(?:write|add|run|fix) (?:the |some |unit )?tests|test suite|pytest|github|pull request|'
                    r'repository|repo|stack ?trace|traceback|compile|crée|créer|implémente|développe|script|module|'
                    r'plugin|code|bug|function|class)\b', re.I)
_FIX_CODE = re.compile(r'\b(fix|corrige)\b.{0,40}\b(bug|error|crash|code|test|build|script|function|app)\b', re.I | re.S)
_SMALL = re.compile(r'\b(what is|what\'s|define|translate|summari[sz]e|reply|rewrite|reformulate|explain|'
                    r'qu\'est-ce|traduis|résume|reformule|réponds|corrige ce texte|e-?mail|mail|which|how|why|who|'
                    r'when|where|tell me|test)\b', re.I)


def task_size(text: str, conf=None) -> tuple[str, str]:
    """('small' | 'large', why). Uses the local Judge when one is configured, else simple rules."""
    text = str(text or '')
    try:
        conf = conf or {}
        if conf.get('judge') == 'local' and conf.get('judge_model'):
            from .agents import ollama
            d = ollama.classify(text, conf['judge_model'], conf.get('judge_url') or ollama.OLLAMA_URL, timeout=8)
            return ('large' if d['tier'] == 'Smart' else 'small'), f"local Judge: {d['tier']} ({d['reason']})"
    except Exception:
        pass
    if _LARGE.search(text) or _FIX_CODE.search(text) or len(text) > 1200 or '```' in text:
        return 'large', 'rules: development task'
    if _SMALL.search(text) or len(text) < 160:
        return 'small', 'rules: short request'
    return 'large', 'rules: long request'


# ------------------------------------------------------------------ capacity
def capacity(backend: dict, running: dict, conf: dict) -> int:
    """Free slots in the backend's account group (``running``: {group: count})."""
    group = backend.get('group', 'api')
    limit = int((conf.get('limits') or {}).get(group, 1))
    return limit - int(running.get(group, 0))


def _ordered(backends: list[dict], size: str, need_tools: bool, conf: dict) -> list[dict]:
    pref = list(conf.get('preference') or ['pi', 'claude-code', 'codex'])
    agents = sorted([b for b in backends if b['tools']],
                    key=lambda b: pref.index(b['key']) if b['key'] in pref else len(pref))
    local = sorted([b for b in backends if b['kind'] == 'ollama'], key=lambda b: b.get('size', 0))
    api = [b for b in backends if b['kind'] == 'api']
    if need_tools:
        return agents
    if size == 'small' and conf.get('local_for_small', True):
        # mid-size local model first: the smallest one is usually the Judge
        if len(local) > 1:
            local = local[1:] + local[:1]
        return local + agents + api
    return agents + api + local


def plan(requested: str, backends: list[dict], running: dict, conf: dict, size: str = 'large',
         need_tools: bool = True, busy_names: dict | None = None, explicit: bool = False) -> dict:
    """Decide how to run a request.

    Returns ``{'action': 'run' | 'ask' | 'queue', 'backend': key or '', 'alternative': key or '',
    'reason': text}``. ``requested`` is ``'auto'`` or a backend key. ``explicit``: the user named the backend for
    this message (``@claude`` …): it is never replaced by another model — when busy the message waits for it.
    """
    busy_names = busy_names or {}
    profile = conf.get('routing_profile', 'balanced')
    if profile == 'local':                       # never the cloud, not even as a fallback
        backends = [b for b in backends if b.get('group') == 'local']
        if not backends:
            return {'action': 'queue', 'backend': '', 'alternative': '',
                    'reason': 'Local only: no local model is available (start Ollama or a local server).'}
    elif profile == 'eco' and not need_tools:
        size = 'small'
    elif profile == 'performance':
        conf = {**conf, 'local_for_small': False}
    if profile == 'manual':
        conf = {**conf, 'when_busy': 'queue'}    # no automatic switching
    if not backends:
        return {'action': 'queue', 'backend': '', 'alternative': '',
                'reason': 'No model is set up yet: open Settings › AI assistant… first.'}
    if explicit and requested != 'auto':
        chosen = find(backends, requested)
        if chosen is None:
            return {'action': 'queue', 'backend': '', 'alternative': '',
                    'reason': f'{requested} is not available here' + (f' (routing profile “{profile}”)'
                                                                      if profile == 'local' else '') + '.'}
        if capacity(chosen, running, conf) > 0:
            return {'action': 'run', 'backend': chosen['key'], 'alternative': '', 'reason': ''}
        busy = busy_names.get(chosen['group'], '')
        return {'action': 'queue', 'backend': chosen['key'], 'alternative': '',
                'reason': f"{chosen['label']} is already working" + (f' on “{busy}”' if busy else '') +
                '; your message waits for it.'}
    if requested == 'auto' and conf.get('auto_engine') == 'pi' and profile not in ('local', 'manual'):
        # 0.12: Auto hands the message to Pi, whose own router picks the model (Settings › Routing › Auto decides)
        pi = next((b for b in backends if b.get('kind') == 'pi' and b.get('ready', True)), None)
        if pi is not None and capacity(pi, running, conf) > 0:
            return {'action': 'run', 'backend': pi['key'], 'alternative': '', 'tier': '',
                    'reason': "Auto: Pi's router picks the model"}
    if requested == 'auto' or (not find(backends, requested) and profile != 'local'):
        usable = [b for b in backends if b.get('ready', True)] or backends     # 0.10: signed-in agents first
        order = _ordered(usable, size, need_tools, conf) or usable
        for b in order:
            if capacity(b, running, conf) > 0:
                why = ('short request → ' if size == 'small' else 'development task → ') + b['label']
                return {'action': 'run', 'backend': b['key'], 'alternative': '', 'reason': why,
                        'tier': 'fast' if size == 'small' else 'smart'}
        return {'action': 'queue', 'backend': order[0]['key'], 'alternative': '',
                'reason': 'Every model is busy; this request starts as soon as one is free.'}
    chosen = find(backends, requested)
    if chosen is None:                           # e.g. a cloud model in local-only mode
        return {'action': 'queue', 'backend': '', 'alternative': '',
                'reason': f'{requested} is not allowed by the routing profile “{profile}”.'}
    if capacity(chosen, running, conf) > 0:
        return {'action': 'run', 'backend': chosen['key'], 'alternative': '', 'reason': ''}
    others = [b for b in _ordered(backends, size, need_tools or chosen['tools'], conf)
              if b['key'] != chosen['key'] and b['group'] != chosen['group'] and capacity(b, running, conf) > 0]
    busy = busy_names.get(chosen['group'], '')
    reason = (f"{chosen['label']} is already working" + (f' on “{busy}”' if busy else '') +
              f" ({GROUP_LABELS.get(chosen['group'], chosen['group'])}: "
              f"{(conf.get('limits') or {}).get(chosen['group'], 1)} at a time).")
    if not others:
        return {'action': 'queue', 'backend': chosen['key'], 'alternative': '', 'reason': reason +
                ' No other model is free, so it waits in the queue.'}
    alt = others[0]
    mode = 'auto' if conf.get('full_access') else conf.get('when_busy', 'ask')
    if mode == 'auto':
        return {'action': 'run', 'backend': alt['key'], 'alternative': chosen['key'],
                'reason': reason + f" Switched to {alt['label']}."}
    if mode == 'queue':
        return {'action': 'queue', 'backend': chosen['key'], 'alternative': alt['key'], 'reason': reason}
    return {'action': 'ask', 'backend': chosen['key'], 'alternative': alt['key'], 'reason': reason}
