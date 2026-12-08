"""Settings of the Daily Paper, stored per data folder in ``newspaper/settings.json`` (owner only).

Every default is empty or generic: the user's focus, sources, contact e-mail, library proxy and printer are filled
in through Settings › Daily Paper and never live in the repository. Secrets (the library password and the library
session) are not settings: they go to the keyring or the engine's vault (``secrets_store``). ``public()`` is what a
client may see: the same values, with the secret ones replaced by ``has_…`` flags.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

DEFAULTS = {
    # ---- Schedule
    'enabled': False,                     # prepare an edition every day
    'time': '03:00',                      # in the server's local time
    'days': [0, 1, 2, 3, 4, 5, 6],        # Monday = 0
    'catch_up': True,                     # engine down at the time: run once at the next start (same day)
    # ---- Edition
    'papers': 3,                          # 1–6
    'reading_minutes': 15,
    'background_slot': True,
    'exploration_slot': True,
    'exploration_max': 1,
    'language': 'English',                # language of the presentation
    'retention_days': 14,                 # 1–365; starred articles are kept
    # ---- Interests
    'focus': '',                          # free text
    'keywords': [],
    'interests': [],                      # [{'text': str, 'weight': 0..1}]
    'seed_dois': [],
    'authors': [],                        # followed authors
    'muted': [],                          # muted topics (words or phrases)
    'focus_half_life_days': 30,
    'suggest_from_chats': False,
    'suggest_projects': [],               # project ids whose recent chats may suggest profile updates
    # ---- Sources
    'arxiv_categories': [],               # e.g. ['cond-mat.mes-hall']
    'journals': [],                       # ISSN or name (resolved through OpenAlex)
    'rss_feeds': [],
    'contact_email': '',                  # polite API use and Unpaywall; private, never exported
    'use_openalex': True,
    'use_crossref': True,
    'use_semantic_scholar': True,
    'shortlist_size': 20,                 # K papers read by the local model
    'candidates_max': 300,
    # ---- Writing model & budget
    'writing_backend': '',                # '' = the first API-key backend; a backend key otherwise
    'writing_model': '',                  # '' = the backend's own model
    'shortlist_model': '',                # '' = the local judge model, if any
    'embedding_model': '',                # '' = no local embeddings: TF-IDF
    'daily_token_budget': 60000,          # input + output tokens of one edition
    'cost_cap_usd': 0.0,                  # 0 = no cost cap
    'batch_api': True,                    # use the provider's batch API when it has one
    'guard_percent': 50,                  # a subscription is skipped above this share of its window …
    'guard_hours': 4,                     # … or when its window resets later than this
    'fallback': 'chain',                  # chain (another key → local → abstract only) · abstract
    'token_cap': 8000,                    # extracted text sent per paper
    'notes_every_days': 7,                # writing notes condensed weekly …
    'notes_after_comments': 10,           # … or after this many new comments
    # ---- Library access (institutional proxy)
    'library_enabled': False,
    'library_proxy': '',                  # EZproxy style prefix, e.g. https://library-proxy.example.edu/login?url=
    'library_signin': 'session',          # session (sign in once in a browser window) · password
    'library_username': '',
    'library_daily_max': 5,               # at most 10
    # ---- Printing
    'print_enabled': False,
    'print_time': '05:00',
    'printer': '',
    'copies': 1,
    'duplex': True,
    'paper': 'A4',                        # A4 · Letter
    'max_pages': 2,
    'print_where': 'engine',              # engine · device (a paired desktop prints)
    'print_offline': 'later',             # later (when a device comes online today) · skip
    # ---- Feed & notifications
    'feed_enabled': False,
    'push_ready': True,
    # ---- Research crew (0.9.2): the agents practise on every edition
    'crew_enabled': True,                 # learn from each edition and keep the crew's skills current
    'crew_reflection': True,              # one small weekly call writes practice notes (inside the budget)
    'crew_reflect_days': 7,
    'crew_in_writing': True,              # the Daily Paper's own writing follows what the crew learned
}
SECRET_KEYS = ('library_password', 'library_session', 'feed_token')
LIBRARY_HARD_MAX = 10
TIME = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')


def folder(root: Path) -> Path:
    from ..agents.security import private_dir
    return private_dir(Path(root) / 'newspaper')


def _file(root: Path) -> Path:
    return folder(root) / 'settings.json'


def _clean_list(value, limit=200, length=300) -> list:
    return [str(v).strip()[:length] for v in value if str(v).strip()][:limit] if isinstance(value, list) else []


def validate(found: dict) -> dict:
    out = json.loads(json.dumps(DEFAULTS))
    for key, value in (found or {}).items():
        if key not in DEFAULTS:
            continue
        default = DEFAULTS[key]
        if isinstance(default, bool):
            if isinstance(value, bool):
                out[key] = value
        elif isinstance(default, int):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[key] = int(value)
        elif isinstance(default, float):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[key] = float(value)
        elif isinstance(value, type(default)):
            out[key] = value
    out['time'] = out['time'] if TIME.match(out['time']) else DEFAULTS['time']
    out['print_time'] = out['print_time'] if TIME.match(out['print_time']) else DEFAULTS['print_time']
    out['days'] = sorted({int(d) for d in out['days'] if isinstance(d, int) and 0 <= d <= 6})
    out['papers'] = max(1, min(6, out['papers']))
    out['reading_minutes'] = max(3, min(120, out['reading_minutes']))
    out['exploration_max'] = max(0, min(2, out['exploration_max']))
    out['retention_days'] = max(1, min(365, out['retention_days']))
    out['focus_half_life_days'] = max(1, min(365, out['focus_half_life_days']))
    out['shortlist_size'] = max(1, min(60, out['shortlist_size']))
    out['candidates_max'] = max(20, min(2000, out['candidates_max']))
    out['daily_token_budget'] = max(0, out['daily_token_budget'])
    out['cost_cap_usd'] = max(0.0, out['cost_cap_usd'])
    out['guard_percent'] = max(0, min(100, out['guard_percent']))
    out['guard_hours'] = max(0, min(24 * 7, out['guard_hours']))
    out['token_cap'] = max(1000, min(64000, out['token_cap']))
    out['notes_every_days'] = max(1, min(60, out['notes_every_days']))
    out['notes_after_comments'] = max(1, min(200, out['notes_after_comments']))
    out['library_daily_max'] = max(0, min(LIBRARY_HARD_MAX, out['library_daily_max']))
    out['crew_reflect_days'] = max(1, min(60, out['crew_reflect_days']))
    out['copies'] = max(1, min(10, out['copies']))
    out['max_pages'] = max(1, min(20, out['max_pages']))
    if out['fallback'] not in ('chain', 'abstract'):
        out['fallback'] = 'chain'
    if out['library_signin'] not in ('session', 'password'):
        out['library_signin'] = 'session'
    if out['paper'] not in ('A4', 'Letter'):
        out['paper'] = 'A4'
    if out['print_where'] not in ('engine', 'device'):
        out['print_where'] = 'engine'
    if out['print_offline'] not in ('later', 'skip'):
        out['print_offline'] = 'later'
    for key in ('keywords', 'seed_dois', 'authors', 'muted', 'arxiv_categories', 'journals', 'rss_feeds',
                'suggest_projects'):
        out[key] = _clean_list(out[key])
    out['interests'] = [{'text': str(i.get('text', '')).strip()[:300],
                         'weight': max(0.0, min(1.0, float(i.get('weight', 0.5) or 0)))}
                        for i in out['interests'] if isinstance(i, dict) and str(i.get('text', '')).strip()][:50]
    out['focus'] = str(out['focus'])[:2000]
    out['contact_email'] = str(out['contact_email']).strip()[:200]
    if out['library_proxy'] and not out['library_proxy'].startswith('https://'):
        out['library_proxy'] = ''                                   # never send a session over plain HTTP
    return out


def load(root: Path) -> dict:
    try:
        found = json.loads(_file(root).read_text(encoding='utf8'))
    except (OSError, ValueError):
        found = {}
    return validate(found if isinstance(found, dict) else {})


def save(root: Path, changes: dict) -> dict:
    """Merge ``changes`` (unknown and secret keys are ignored) and store; returns the stored settings."""
    from ..agents.security import atomic_json
    current = load(root)
    for key, value in (changes or {}).items():
        if key in DEFAULTS and key not in SECRET_KEYS:
            current[key] = value
    clean = validate(current)
    atomic_json(_file(root), clean)
    return clean


# ---------------------------------------------------------------- secrets (keyring or vault, never JSON)
SERVICE = 'agent-hub-newspaper'


def secret_get(name: str) -> str:
    from ..agents.security import CredentialStore
    return CredentialStore().get(f'{SERVICE}:{name}') if name in SECRET_KEYS else ''


def secret_set(name: str, value: str) -> str:
    from ..agents.security import CredentialStore
    if name not in SECRET_KEYS:
        raise ValueError('not a secret of the Daily Paper')
    store = CredentialStore()
    if not value:
        store.clear(f'{SERVICE}:{name}')
        return 'cleared'
    return store.put(f'{SERVICE}:{name}', str(value))


def public(conf: dict) -> dict:
    """What clients see: every setting, plus whether each secret is set (never its value)."""
    out = dict(conf)
    out['has_library_password'] = bool(secret_get('library_password'))
    out['has_library_session'] = bool(secret_get('library_session'))
    return out
