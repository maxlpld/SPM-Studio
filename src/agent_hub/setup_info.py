"""What Agent Hub knows about its own setup, for the assistant (Qt-free).

Every backend gets a short, current *setup context*: which accounts are connected (Claude subscription,
ChatGPT / Codex, Pi's accounts, API keys, local models), which backend answers this turn, the routing profile,
the permissions mode and the skills. So "Are you connected to my Claude subscription?" gets a correct, specific
answer.

Only names and states go into it: never a key, token, e-mail address, account or organisation id.
Sign-in states come from the tools' own status commands (``claude auth status``, ``codex login status``) and
from the provider *names* in Pi's ``auth.json``; they are cached for a few minutes.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

CACHE_S = 300
_cache: dict = {'at': 0.0, 'value': None}
_lock = threading.Lock()

PI_PROVIDER_NAMES = {'anthropic': 'Claude subscription (Anthropic)', 'openai-codex': 'ChatGPT subscription (Codex)',
                     'openai': 'OpenAI API', 'google': 'Google Gemini', 'gemini': 'Google Gemini',
                     'github-copilot': 'GitHub Copilot', 'openrouter': 'OpenRouter', 'mistral': 'Mistral',
                     'deepseek': 'DeepSeek', 'xai': 'xAI', 'groq': 'Groq', 'ollama': 'Ollama (local)'}
PROFILE_TEXT = {'eco': 'eco (local and small models first)', 'balanced': 'balanced',
                'performance': 'performance (strongest model first)', 'local': 'local only (never the cloud)',
                'manual': 'manual (only the model the user picks)'}


def _run(args: list[str], timeout: float = 6.0) -> tuple[int, str]:
    try:
        from .agents import platform_util as pu
        program, prefix = pu.resolve_command(args[0])
        done = subprocess.run([program, *prefix, *args[1:]], capture_output=True, text=True, timeout=timeout,
                              env=pu.command_env(), stdin=subprocess.DEVNULL, **pu.hidden_window())
        return done.returncode, (done.stdout or '') + (done.stderr or '')
    except (OSError, ValueError, subprocess.SubprocessError):
        return -1, ''


def claude_status(executable: str = '') -> dict:
    """{'installed', 'signed_in', 'method': 'subscription' | 'api key' | 'cloud provider' | '', 'plan'}."""
    exe = executable or shutil.which('claude') or ''
    if not exe:
        return {'installed': False, 'signed_in': False, 'method': '', 'plan': ''}
    code, out = _run([exe, 'auth', 'status'])
    try:
        data = json.loads(out[out.index('{'):out.rindex('}') + 1])
    except ValueError:
        data = {}
    method = str(data.get('authMethod') or '')
    provider = str(data.get('apiProvider') or '')
    kind = ('subscription' if method in ('claude.ai', 'oauth', 'subscription') else
            'cloud provider' if provider and provider not in ('firstParty', '') else
            'api key' if method else '')
    plan = str(data.get('planTier') or data.get('subscriptionType') or '')
    return {'installed': True, 'signed_in': bool(data.get('loggedIn')), 'method': kind,
            'plan': plan if plan.isalnum() else ''}


def codex_status(executable: str = '') -> dict:
    exe = executable or shutil.which('codex') or ''
    if not exe:
        return {'installed': False, 'signed_in': False, 'method': ''}
    code, out = _run([exe, 'login', 'status'])
    low = out.lower()
    signed = code == 0 and 'logged in' in low and 'not logged in' not in low
    return {'installed': True, 'signed_in': signed,
            'method': 'subscription' if 'chatgpt' in low else 'api key' if 'api key' in low else ''}


def pi_status(executable: str = '', home: Path | None = None) -> dict:
    """Pi's own accounts (provider names only, from ``~/.pi/agent/auth.json``) and its default model."""
    exe = executable or shutil.which('pi') or ''
    base = Path(home or Path.home()) / '.pi' / 'agent'
    providers, default, router = [], '', False
    try:
        auth = json.loads((base / 'auth.json').read_text(encoding='utf8'))
        providers = sorted(k for k in auth if isinstance(k, str)) if isinstance(auth, dict) else []
    except (OSError, ValueError):
        pass
    try:
        settings = json.loads((base / 'settings.json').read_text(encoding='utf8'))
        if settings.get('defaultProvider') and settings.get('defaultModel'):
            default = f"{settings['defaultProvider']}/{settings['defaultModel']}"
        router = any('router' in str(p) for p in settings.get('packages') or [])
    except (OSError, ValueError, AttributeError):
        pass
    return {'installed': bool(exe), 'accounts': providers, 'default_model': default, 'router': router}


def accounts(backends: list[dict] | None = None, conf: dict | None = None, refresh: bool = False) -> dict:
    """Connected accounts, cached for ``CACHE_S`` seconds. Never raises, never contains a secret."""
    with _lock:
        if not refresh and _cache['value'] is not None and time.time() - _cache['at'] < CACHE_S:
            return _cache['value']
    backends = list(backends or [])
    exe = {b['key']: b.get('executable', '') for b in backends}
    value = {'claude': {}, 'codex': {}, 'pi': {}, 'api': [], 'local': []}
    try:
        value['claude'] = claude_status(exe.get('claude-code', ''))
    except Exception:
        value['claude'] = {}
    try:
        value['codex'] = codex_status(exe.get('codex', ''))
    except Exception:
        value['codex'] = {}
    try:
        value['pi'] = pi_status(exe.get('pi', '') if not any(b.get('managed') for b in backends) else '')
        managed = next((b for b in backends if b['key'] == 'pi' and b.get('managed')), None)
        if managed:
            value['pi'] = {'installed': True, 'accounts': [], 'default_model': '', 'router': True,
                           'managed': managed.get('label', '')}
    except Exception:
        value['pi'] = {}
    for b in backends:
        if b.get('kind') == 'api':
            value['api' if b.get('group') != 'local' else 'local'].append(
                {'provider': b.get('provider', ''), 'label': b.get('label', ''), 'model': b.get('model', '')})
        elif b.get('kind') == 'ollama':
            value['local'].append({'provider': 'ollama', 'label': b.get('label', ''), 'model': b.get('model', '')})
    with _lock:
        _cache.update(at=time.time(), value=value)
    return value


def cached() -> dict | None:
    with _lock:
        return _cache['value']


def reset_cache():
    with _lock:
        _cache.update(at=0.0, value=None)


def summary_lines(acc: dict) -> list[str]:
    """One plain line per account family (also used by Settings and the API)."""
    lines = []
    c = acc.get('claude') or {}
    if not c.get('installed'):
        lines.append('Claude Code: not installed, so no Claude subscription is used directly.')
    elif c.get('signed_in'):
        how = {'subscription': 'signed in with a Claude subscription' + (f" ({c['plan'].capitalize()} plan)"
                                                                          if c.get('plan') else ''),
               'api key': 'signed in with an Anthropic API key (not a subscription)',
               'cloud provider': 'signed in through a cloud provider'}.get(c.get('method', ''), 'signed in')
        lines.append(f'Claude Code: installed and {how}.')
    else:
        lines.append('Claude Code: installed but not signed in.')
    x = acc.get('codex') or {}
    if not x.get('installed'):
        lines.append('Codex: not installed.')
    elif x.get('signed_in'):
        lines.append('Codex: installed and signed in ' + ('with a ChatGPT subscription.' if x.get('method') ==
                                                           'subscription' else 'with an OpenAI API key.'
                                                           if x.get('method') == 'api key' else '.'))
    else:
        lines.append('Codex: installed but not signed in.')
    p = acc.get('pi') or {}
    if p.get('managed'):
        lines.append(f"Pi: the host's managed Pi ({p['managed']}), with its own router.")
    elif not p.get('installed'):
        lines.append('Pi: not installed.')
    else:
        names = [PI_PROVIDER_NAMES.get(a, a) for a in p.get('accounts') or []]
        lines.append('Pi: installed' + (f"; Pi's own sign-ins: {', '.join(names)}" if names else
                                        '; no account signed in to Pi') +
                     (f"; default model {p['default_model']}" if p.get('default_model') else '') +
                     ('; a router extension picks the model per request' if p.get('router') else '') + '.')
    api = acc.get('api') or []
    lines.append('API keys: ' + (', '.join(sorted({a['label'] for a in api})) if api else 'none configured') + '.')
    local = acc.get('local') or []
    lines.append('Local models: ' + (', '.join(a.get('model') or a['label'] for a in local) if local else
                                     'none running') + '.')
    return lines


def context_text(backends: list[dict], conf: dict, active: dict | None, skills: list[str] | None = None) -> str:
    """The setup context sent with a turn (markdown). ``active``: the backend answering this turn."""
    acc = cached()
    if acc is None:
        acc = accounts(backends, conf)
    active = active or {}
    parts = ['## Mona setup (current, from Mona itself)']
    kind = active.get('kind', '')
    who = active.get('label', '') or kind
    via = {'pi': 'Pi (an agent that routes to the accounts signed in to Pi)', 'claude-code':
           'Claude Code (uses the Claude sign-in shown below)', 'codex': 'Codex (uses the ChatGPT / OpenAI sign-in '
           'shown below)', 'ollama': 'a local model on this computer', 'api': 'an API key account'}.get(kind, who)
    parts.append(f'You are answering through: {who}' + (f' — {via}' if via != who else '') + '.')
    if kind == 'pi':
        parts.append('In this chat the Claude subscription is used only if Pi itself is signed in to Anthropic and '
                     'its router picks a Claude model; Claude Code is a separate agent.')
    lines = summary_lines(acc)
    if kind in ('claude-code', 'codex'):            # 0.12: the agent answering now is signed in, whatever was read
        name = 'Claude Code' if kind == 'claude-code' else 'Codex'
        lines = [f'{name}: installed and signed in (it is answering this message).'
                 if line.startswith(name + ': installed but not signed in') else line for line in lines]
    parts.append('Accounts, agents and models:')
    parts += ['- ' + line for line in lines]
    if active.get('route_note') or active.get('route_args'):
        strength = {'fast': 'the quick setting for short requests', 'smart': 'the strong setting for development '
                    'tasks'}.get(active.get('route_tier', ''), '')
        parts.append('How Mona chose this turn: ' + (active.get('route_note') or 'the user picked this agent') +
                     (f'; strength: {strength}' if strength else '') +
                     (f" ({active['route_args']})" if active.get('route_args') else '') + '.')
    else:
        parts.append('How Mona chose this turn: the user picked this agent in the chat (no automatic choice).')
    available = [b.get('label', b['key']) for b in backends]
    if available:
        parts.append('Agents and models the user can pick in this chat: ' + ', '.join(available) + '.')
    parts.append('The user can hand one message to another agent or model by starting it with @claude, @codex, @pi or '
                 '@local (or "ask Claude …"), or with the commands /claude, /codex, /pi, /local; Mona then sends it '
                 'there and shows who answered. Other commands: /research (the research crew), /quick and /deep '
                 '(strength), /zotero and /consensus (searches), /note and /todo.')
    profile = conf.get('routing_profile', 'balanced')
    if conf.get('auto_engine') == 'pi':
        parts.append("On Auto, Mona hands messages to Pi and Pi's own router picks the model.")
    parts.append(f'Routing profile: {PROFILE_TEXT.get(profile, profile)} (used when the chat is on Auto). '
                 'Permissions: ' +
                 ('full access (file and shell tools run without asking; sending anything still asks)'
                  if conf.get('full_access') else 'approvals (actions outside the allowed folders ask the user)') + '.')
    if skills:
        parts.append('Skills installed: ' + ', '.join(skills[:30]) + '.')
    parts.append('Answer questions about this setup from these facts; if something is not listed, say you cannot '
                 'see it rather than guessing.')
    return '\n'.join(parts)


def skill_names(root: Path) -> list[str]:
    """Enabled skills of the library in the data folder ``root`` (names only)."""
    try:
        index = json.loads((Path(root) / 'skills' / 'skills.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        return []
    return sorted(name for name, meta in index.items() if not isinstance(meta, dict) or meta.get('enabled', True))
