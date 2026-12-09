"""Pi's router (pi-shift-router): check the setup and propose one that works (Qt-free, 0.12).

Pi picks a model for each message with the ``pi-shift-router`` package, configured in
``<Pi agent folder>/pi-shift-router.json`` (``$PI_CODING_AGENT_DIR``, else ``~/.pi/agent``): a *Fast* and a
*Smart* tier (each a chain of provider/model pairs) and a *judge* that sorts each message into a tier.

Mona never changes this file on its own. Settings › Agents › Pi's router shows:

* ``check()`` — what is wrong with the current file: a judge that points to a local model that is not running
  (Pi then waits for it and the reply stays empty), models that are not in Pi's list or whose provider is not
  signed in, a missing file or a router that is off;
* ``recommend()`` — a setup built from the accounts signed in to Pi and the models Pi lists: a small, cheap model
  for Fast, the strongest models for Smart, the judge on the Fast tier (cloud) unless a local model is running.
  The economics follow Mona's routing profile (Eco → eco, Balanced → default, Performance → sport);
* ``apply()`` — writes it after the user clicked *Use this setup*; the previous file is kept next to it as
  ``pi-shift-router.json.bak-<date>``.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

FILE = 'pi-shift-router.json'
PACKAGE = 'pi-shift-router'
ECONOMICS = {'eco': 'eco', 'balanced': 'default', 'performance': 'sport', 'manual': 'default', 'local': 'eco'}
SMALL_WORDS = ('mini', 'nano', 'small', 'flash', 'haiku', 'lite', 'luna', 'fast')
LOCAL_PROVIDERS = ('ollama', 'spm-local', 'lmstudio', 'llama.cpp', 'local')
# Providers whose sign-in is a subscription (no per-token bill) come first.
SUBSCRIPTION_PROVIDERS = ('openai-codex', 'github-copilot', 'anthropic', 'openai', 'google-gemini-cli')


def agent_dir(env: dict | None = None) -> Path:
    env = env or {}
    folder = env.get('PI_CODING_AGENT_DIR') or os.environ.get('PI_CODING_AGENT_DIR')
    return Path(folder).expanduser() if folder else Path.home() / '.pi' / 'agent'


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def read(folder: Path | None = None) -> dict:
    folder = Path(folder or agent_dir())
    path = folder / FILE
    return {'path': str(path), 'exists': path.is_file(), 'config': _read_json(path)}


def package_installed(folder: Path | None = None) -> bool:
    settings = _read_json(Path(folder or agent_dir()) / 'settings.json')
    packages = settings.get('packages') or []
    names = [p if isinstance(p, str) else (p.get('source') or p.get('name') or '') for p in packages
             if isinstance(p, (str, dict))]
    return any(PACKAGE in str(n) for n in names)


def accounts(folder: Path | None = None) -> dict[str, str]:
    """{provider: 'oauth' | 'api_key'} from Pi's ``auth.json`` (secrets are not read out)."""
    data = _read_json(Path(folder or agent_dir()) / 'auth.json')
    out = {}
    for provider, entry in data.items():
        if isinstance(entry, dict):
            kind = str(entry.get('type') or '')
            out[str(provider)] = 'oauth' if kind == 'oauth' or entry.get('refresh') or entry.get('access') else 'api_key'
        elif entry:
            out[str(provider)] = 'api_key'
    return out


def parse_list_models(text: str) -> list[dict]:
    """``pi --list-models`` (a table: provider, model, context …) → [{'provider', 'id'}]."""
    models, seen = [], set()
    for line in (text or '').splitlines():
        parts = [p.strip('│|') for p in line.split()]
        parts = [p for p in parts if p]
        if len(parts) < 2 or parts[0].lower() in ('provider', 'no', 'warning:', 'error:') \
                or set(parts[0]) <= set('-─═|+'):
            continue
        provider, model = parts[0], parts[1]
        if not re.fullmatch(r'[A-Za-z0-9][\w.\-]*', provider) or not model or (provider, model) in seen:
            continue
        seen.add((provider, model))
        models.append({'provider': provider, 'id': model})
    return models


def list_models(executable: str, env: dict | None = None, timeout: float = 60) -> list[dict]:
    from .agents import platform_util as pu
    program, prefix = pu.resolve_command(executable)
    r = subprocess.run([program, *prefix, '--list-models'], capture_output=True, text=True, encoding='utf8',
                       errors='replace', timeout=timeout, env=pu.command_env(env or {}), stdin=subprocess.DEVNULL,
                       **pu.hidden_window())
    return parse_list_models(r.stdout)


def _entries(config: dict, tier: str) -> list[dict]:
    return [m for m in ((config.get('tiers') or {}).get(tier) or {}).get('models') or [] if isinstance(m, dict)]


def summary(config: dict) -> dict:
    judge = (config.get('routing') or {}).get('judge') or {}
    names = lambda items: [f"{m.get('provider')}/{m.get('model')}" for m in items]   # noqa: E731
    return {'enabled': bool(config.get('enabled', True)) if config else False,
            'fast': names(_entries(config, 'fast')), 'smart': names(_entries(config, 'smart')),
            'judge': names(judge.get('models') or []) or ['the Fast tier (cloud)'],
            'judge_mode': judge.get('mode', 'fast-chain'),
            'economics': ((config.get('routing') or {}).get('economics') or {}).get('mode', 'default'),
            'orchestration': (config.get('orchestration') or {}).get('mode', 'off')}


def check(config: dict, *, exists: bool = True, models: list[dict] | None = None,
          auth: dict | None = None, local_running: bool = False, package: bool = True) -> list[dict]:
    """Problems of a router setup: [{'level': 'error' | 'warning', 'text'}] (empty: it looks right)."""
    problems = []
    if not exists or not config:
        return [{'level': 'warning', 'text': "Pi's router has no setup yet: Pi always uses its default model."}]
    if not package:
        problems.append({'level': 'warning', 'text': 'The pi-shift-router package does not seem to be installed '
                         'in Pi (run: pi install npm:pi-shift-router).'})
    if not config.get('enabled', True):
        problems.append({'level': 'warning', 'text': "Pi's router is turned off in its setup."})
    judge = (config.get('routing') or {}).get('judge') or {}
    for m in judge.get('models') or []:
        if isinstance(m, dict) and str(m.get('provider', '')).lower() in LOCAL_PROVIDERS and not local_running:
            problems.append({'level': 'error', 'text': f"The judge is the local model {m.get('model')}, but no "
                             'local model server is running: Pi waits for it on every message (the reply can stay '
                             'empty).'})
    known = {(m['provider'], m['id']) for m in models or []}
    auth = auth if auth is not None else {}
    for tier in ('fast', 'smart'):
        items = _entries(config, tier)
        if not items:
            problems.append({'level': 'error', 'text': f'The {tier.capitalize()} tier has no model.'})
        for m in items:
            provider, model = str(m.get('provider', '')), str(m.get('model', ''))
            local = provider.lower() in LOCAL_PROVIDERS
            if local and not local_running:
                problems.append({'level': 'error', 'text': f'{provider}/{model} ({tier}) is a local model, but no '
                                 'local model server is running.'})
            elif known and (provider, model) not in known:
                problems.append({'level': 'error', 'text': f'{provider}/{model} ({tier}) is not in the models Pi '
                                 'lists for your accounts.'})
            elif auth and not local and provider not in auth:
                problems.append({'level': 'warning', 'text': f'{provider}/{model} ({tier}): Pi is not signed in to '
                                 f'{provider}.'})
    return problems


def _version(name: str) -> tuple:
    nums = [int(n) for n in re.findall(r'\d+', name)[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def recommend(models: list[dict], auth: dict, *, profile: str = 'balanced', local_judge: tuple = ()) -> dict:
    """A router setup from what Pi lists and the accounts it is signed in to (raises ValueError when no model fits).

    Fast: a small model of the first subscription account (else the first API account); Smart: the strongest model
    of up to two accounts. The judge runs on the Fast tier unless ``local_judge`` is a running local model that Pi
    lists, as (provider, model)."""
    usable = [m for m in models if m['provider'] in auth or m['provider'].split('-')[0] in auth]
    if not usable:
        raise ValueError('Pi lists no model for the accounts it is signed in to (run "pi", then /login).')

    def account_rank(provider):
        kind = auth.get(provider) or auth.get(provider.split('-')[0], '')
        return (0 if kind == 'oauth' else 1,
                SUBSCRIPTION_PROVIDERS.index(provider) if provider in SUBSCRIPTION_PROVIDERS else 99, provider)
    providers = sorted({m['provider'] for m in usable}, key=account_rank)

    def strongest(provider):
        names = [m['id'] for m in usable if m['provider'] == provider and not any(w in m['id'].lower()
                                                                                   for w in SMALL_WORDS)]
        names = names or [m['id'] for m in usable if m['provider'] == provider]
        return sorted(names, key=lambda n: (_version(n), 'pro' in n.lower() or 'opus' in n.lower(),
                                            'sonnet' in n.lower()), reverse=True)[0]

    def smallest(provider):
        names = [m['id'] for m in usable if m['provider'] == provider and any(w in m['id'].lower()
                                                                               for w in SMALL_WORDS)]
        return sorted(names, key=_version, reverse=True)[0] if names else ''

    fast, smart = [], []
    for provider in providers:
        small = smallest(provider)
        if small and len(fast) < 2:
            fast.append((provider, small))
        if len(smart) < 2:
            smart.append((provider, strongest(provider)))
    if not fast:
        fast = [smart[0]]

    def chain(items):
        return [{'provider': p, 'model': m, 'priority': i + 1} for i, (p, m) in enumerate(items)]
    judge = {'mode': 'fast-chain', 'models': []}
    if local_judge:
        judge = {'mode': 'custom', 'models': [{'provider': local_judge[0], 'model': local_judge[1], 'priority': 1}]}
    return {
        'enabled': True,
        'tiers': {'fast': {'label': 'Fast', 'models': chain(fast),
                           'description': 'Short questions, everyday tasks, following patterns'},
                  'smart': {'label': 'Smart', 'models': chain(smart),
                            'description': 'Architecture, planning, code review, hard problems'}},
        'routing': {'mode': 'auto', 'judgeTimeout': 12000 if local_judge else 5000, 'judge': judge,
                    'window': {'size': 5, 'minConfidence': 0.5},
                    'economics': {'mode': ECONOMICS.get(profile, 'default'), 'reworkPenalty': 3,
                                  'downgradeMemory': 2},
                    'cacheAware': {'enabled': True, 'sameFamilyPenalty': 1.5, 'idleBoundaryMs': 300000}},
        'ux': {'quietMode': False, 'statusBar': True, 'inlineToast': True, 'routerLogVerbose': False},
        'orchestration': {'mode': 'auto', 'maxRounds': 2, 'escalationThreshold': 1, 'requireSmartModel': True,
                          'audit': {'enabled': True, 'timeoutMs': 5000}},
    }


def apply(config: dict, folder: Path | None = None) -> dict:
    """Write the setup (the previous file is kept as a dated backup). Returns {'path', 'backup'}."""
    if not isinstance(config, dict) or not _entries(config, 'fast') or not _entries(config, 'smart'):
        raise ValueError('A router setup needs at least one Fast and one Smart model.')
    folder = Path(folder or agent_dir())
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FILE
    backup = ''
    if path.is_file():
        target = path.with_name(f"{FILE}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        target.write_bytes(path.read_bytes())
        backup = str(target)
    tmp = path.with_name(FILE + '.tmp')
    tmp.write_text(json.dumps(config, indent=2) + '\n', encoding='utf8')
    os.replace(tmp, path)
    return {'path': str(path), 'backup': backup}


def status(executable: str = '', env: dict | None = None, profile: str = 'balanced',
           local_models: list[str] | None = None) -> dict:
    """Everything Settings › Agents › Pi's router shows."""
    folder = agent_dir(env)
    current = read(folder)
    auth = accounts(folder)
    models, models_error = [], ''
    if executable:
        try:
            models = list_models(executable, env)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            models_error = str(exc)[:200]
    local_models = list(local_models or [])
    problems = check(current['config'], exists=current['exists'], models=models, auth=auth,
                     local_running=bool(local_models), package=package_installed(folder) or not current['exists'])
    proposal, proposal_error = None, ''
    try:
        # local_models: running local models, smallest first; the judge only when Pi lists it too
        listed = [(m['provider'], m['id']) for name in local_models for m in models
                  if m['provider'].lower() in LOCAL_PROVIDERS and m['id'] == name]
        proposal = recommend(models, auth, profile=profile, local_judge=listed[0] if listed else ()) \
            if models else None
    except ValueError as exc:
        proposal_error = str(exc)
    return {'path': current['path'], 'exists': current['exists'], 'current': summary(current['config']),
            'problems': problems, 'accounts': sorted(auth), 'models': len(models), 'models_error': models_error,
            'proposal': proposal, 'proposal_summary': summary(proposal) if proposal else None,
            'proposal_error': proposal_error}
