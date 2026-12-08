"""The interest profile: what the ranking compares candidates with (stored in the data folder, never in code).

* the current focus (free text + keywords) weighs 1;
* when the user changes the focus, the previous focus keeps a weight that halves every ``focus_half_life_days``
  instead of vanishing (``profile.json`` keeps the history);
* other interests with their own weights, seed papers (their title and abstract anchor the profile), followed
  authors (a quality signal) and muted topics (never shown);
* optional suggestions from recent chats of chosen projects: shown as cards, applied only when accepted.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from collections import Counter
from pathlib import Path

DAY = 86400.0
STOP = set('''a an and are as at be by for from has have in is it its of on or that the this to was were with we
our their these those which into using use used can may also than then there here such not but more most new
study results paper show shows shown based via between over under within without about after before during per
one two three high low large small very well both each other some any all how what when where who why will would
should could i you me my your please thanks thank hello help need want make like just get got again still
today really maybe think something thing things every while where there their'''.split())


class Profile:
    def __init__(self, conf: dict, state: dict | None = None, now: float | None = None):
        self.conf = conf
        self.state = state or {}
        self.now = now or time.time()

    # ---- anchors: (text, weight)
    def anchors(self) -> list[tuple[str, float]]:
        out = []
        focus = ' '.join([self.conf.get('focus', '')] + list(self.conf.get('keywords') or [])).strip()
        if focus:
            out.append((focus, 1.0))
        half = float(self.conf.get('focus_half_life_days') or 30) * DAY
        for old in self.state.get('focus_history') or []:
            w = 0.5 ** (max(0.0, self.now - float(old.get('until') or self.now)) / half)
            text = ' '.join([old.get('text', '')] + list(old.get('keywords') or [])).strip()
            if text and w >= 0.05:
                out.append((text, round(w, 4)))
        for i in self.conf.get('interests') or []:
            if i.get('text') and i.get('weight', 0) > 0:
                out.append((i['text'], float(i['weight'])))
        for doi in self.conf.get('seed_dois') or []:
            text = (self.state.get('seeds') or {}).get(doi.lower(), '')
            if text:
                out.append((text, 0.8))
        return out

    def queries(self) -> list[str]:
        words = list(self.conf.get('keywords') or [])
        for i in sorted(self.conf.get('interests') or [], key=lambda i: -i.get('weight', 0)):
            words.append(i['text'])
        return [w for w in words if w][:12]

    def muted(self, p: dict) -> bool:
        hay = (p.get('title', '') + ' ' + p.get('abstract', '') + ' ' + ' '.join(p.get('concepts') or [])).lower()
        return any(re.search(r'(?<![a-z0-9])' + re.escape(m.lower()) + r'(?![a-z0-9])', hay)
                   for m in self.conf.get('muted') or [] if m.strip())

    def followed(self, p: dict) -> bool:
        wanted = {author_key(a) for a in self.conf.get('authors') or [] if a.strip()}
        return bool(wanted & {author_key(a) for a in p.get('authors') or []})

    def empty(self) -> bool:
        return not self.anchors()


def author_key(name: str) -> str:
    """'Ada B. Lovelace' and 'Lovelace, Ada' → 'lovelace a'."""
    name = str(name or '').strip()
    if ',' in name:
        last, first = [x.strip() for x in name.split(',', 1)]
    else:
        parts = name.split()
        last, first = (parts[-1], parts[0]) if len(parts) > 1 else (name, '')
    return f'{last.lower()} {first[:1].lower()}'.strip()


# ---------------------------------------------------------------- state: focus history, seed texts
def _state_file(root: Path) -> Path:
    from .settings import folder
    return folder(root) / 'profile.json'


def load_state(root: Path) -> dict:
    try:
        data = json.loads(_state_file(root).read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(root: Path, state: dict):
    from ..agents.security import atomic_json
    atomic_json(_state_file(root), state)


def track_focus(root: Path, conf: dict, now: float | None = None) -> dict:
    """Records a focus change: the previous focus moves to the history (it then fades slowly)."""
    now = now or time.time()
    state = load_state(root)
    current = {'text': conf.get('focus', ''), 'keywords': list(conf.get('keywords') or [])}
    before = state.get('current')
    if before is None:
        state['current'] = dict(current, since=now)
    elif (before.get('text'), before.get('keywords')) != (current['text'], current['keywords']):
        if before.get('text') or before.get('keywords'):
            history = [h for h in state.get('focus_history') or [] if h.get('text') != current['text']]
            history.insert(0, {'text': before.get('text', ''), 'keywords': before.get('keywords') or [],
                               'since': before.get('since', now), 'until': now})
            state['focus_history'] = history[:10]
        state['current'] = dict(current, since=now)
    save_state(root, state)
    return state


def remember_seeds(root: Path, papers: list[dict]):
    state = load_state(root)
    seeds = state.setdefault('seeds', {})
    for p in papers:
        if p.get('doi'):
            seeds[p['doi'].lower()] = (p.get('title', '') + '. ' + p.get('abstract', ''))[:4000]
    save_state(root, state)


# ---------------------------------------------------------------- suggestions from chats (off by default)
def suggest_from_texts(conf: dict, texts: list[str], limit: int = 3) -> list[str]:
    """Words that come up often in recent chats and are not in the profile yet (no model involved)."""
    known = ' '.join([conf.get('focus', '')] + list(conf.get('keywords') or []) +
                     [i['text'] for i in conf.get('interests') or []] + list(conf.get('muted') or [])).lower()
    counts = Counter()
    for t in texts:
        for w in re.findall(r'[A-Za-z][A-Za-z-]{4,}', t):
            lw = w.lower()
            if lw not in STOP and lw not in known:
                counts[lw] += 1
    return [w for w, n in counts.most_common(limit * 3) if n >= 3][:limit]


class Suggestions:
    """Profile suggestions shown as cards; never applied without the user's Accept."""

    def __init__(self, root: Path):
        from .settings import folder
        self.path = folder(root) / 'suggestions.json'

    def items(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
            return [s for s in data if isinstance(s, dict)] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, items):
        from ..agents.security import atomic_json
        atomic_json(self.path, items)        # atomic_json writes any JSON value

    def add(self, keywords: list[str]) -> list[dict]:
        items = self.items()
        seen = {s['keyword'] for s in items}
        for k in keywords:
            if k not in seen:
                items.append({'id': uuid.uuid4().hex[:10], 'keyword': k, 'state': 'open', 'ts': time.time()})
        self._save(items)
        return [s for s in items if s['state'] == 'open']

    def answer(self, sid: str, accept: bool, root: Path) -> dict:
        items = self.items()
        hit = next((s for s in items if s['id'] == sid and s['state'] == 'open'), None)
        if hit is None:
            raise KeyError('no such suggestion')
        hit['state'] = 'accepted' if accept else 'rejected'
        self._save(items)
        if accept:
            from . import settings
            conf = settings.load(root)
            settings.save(root, {'keywords': list(conf['keywords']) + [hit['keyword']]})
        return hit
