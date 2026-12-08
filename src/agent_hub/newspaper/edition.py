"""Stage 4 and the edition itself: slots, reading time, and the stored edition.

Slots — the user's subject, but not only that subject:

* **Core**: new papers closest to the current focus (after MMR).
* **Background**: an older work needed to understand a new one: cited by several of today's candidates, or by the
  chosen core paper, and never shown before. Labelled "Background: helps to understand <title of the new paper>".
* **Exploration**: outside the focus but close in method, technique or physics; its "Why this could matter to you"
  paragraph is marked as the assistant's own reasoning.

Reading time: about 200 words a minute for technical text. Articles start in their long version; over the budget,
the lowest-priority article switches to its short version, then the next …, and when every article is short and it
is still too long, articles are left out from the end (exploration first, then background), never the first one.
"""
from __future__ import annotations

import datetime as dt
from collections import Counter

from .sources import key as paper_key

WORDS_PER_MINUTE = 200
SLOT_LABELS = {'core': 'New', 'background': 'Background', 'exploration': 'Exploration'}
PRIORITY = {'core': 0, 'background': 1, 'exploration': 2}


def slot_counts(conf: dict) -> dict:
    n = int(conf.get('papers', 3))
    exploration = min(int(conf.get('exploration_max', 1)), 1 if conf.get('exploration_slot', True) else 0) \
        if n >= 2 else 0
    background = 1 if conf.get('background_slot', True) and n - exploration >= 2 else 0
    return {'core': max(1, n - exploration - background), 'background': background, 'exploration': exploration}


def older(ref: dict, today: dt.date, years: int = 2) -> bool:
    try:
        return int(str(ref.get('date') or '0')[:4]) <= today.year - years
    except ValueError:
        return False


def find_background(core: list[dict], candidates: list[dict], shown: set, today: dt.date) -> tuple[dict, dict] | None:
    """(older work, the new paper it helps to understand): cited by several candidates or by a core paper."""
    counts: Counter = Counter()
    refs: dict[str, dict] = {}
    citing: dict[str, list[dict]] = {}
    for c in candidates:
        for r in c.get('s2_references') or []:
            k = paper_key(r)
            if not r.get('title') or k in shown or not older(r, today):
                continue
            counts[k] += 1
            refs.setdefault(k, r)
            citing.setdefault(k, []).append(c)
    core_ids = {p['id'] for p in core}
    best = None
    for k, n in counts.items():
        by_core = [c for c in citing[k] if c['id'] in core_ids]
        if n < 2 and not by_core:
            continue
        rank = (bool(by_core), n)
        if best is None or rank > best[0]:
            best = (rank, refs[k], (by_core or citing[k])[0])
    if best is None:
        return None
    return dict(best[1]), best[2]


def choose(ranked: list[dict], conf: dict, profile, embedder, shown: set, today: dt.date | None = None,
           exploration_pool: list[dict] | None = None) -> list[dict]:
    """The papers of the edition with their slot, label and one-line reason, in reading order."""
    from .rank import exploration_scores, mmr
    today = today or dt.date.today()
    counts = slot_counts(conf)
    fresh = [p for p in ranked if p['id'] not in shown and not p.get('retracted')]
    core = mmr(fresh, counts['core']) if fresh else []
    chosen = [dict(p, slot='core', slot_label=SLOT_LABELS['core'],
                   reason=p.get('reason') or reason_for(p, profile)) for p in core]
    taken = {p['id'] for p in chosen}
    if counts['background']:
        found = find_background(core, fresh[:40], shown | taken, today)
        if found:
            old, new = found
            chosen.append(dict(old, slot='background', slot_label=SLOT_LABELS['background'],
                               helps=new.get('title', ''), reason=f"Background: helps to understand {new.get('title', '')}"))
            taken.add(old['id'])
    if counts['exploration']:
        pool = [p for p in (exploration_pool or fresh) if p['id'] not in taken]
        for _s, p in exploration_scores(pool, profile, embedder)[:counts['exploration']]:
            chosen.append(dict(p, slot='exploration', slot_label=SLOT_LABELS['exploration'],
                               reason='Exploration: close in method, outside your current focus'))
            taken.add(p['id'])
    return chosen


def reason_for(p: dict, profile) -> str:
    words = [w for w in (profile.conf.get('keywords') or []) if w.lower() in (p.get('title', '') + ' ' +
                                                                               p.get('abstract', '')).lower()]
    if words:
        return 'Matches your focus: ' + ', '.join(words[:3])
    if profile.followed(p):
        return 'By an author you follow'
    return 'Close to your interests'


# ---------------------------------------------------------------- reading time
def words(article: dict, version: str) -> int:
    t = article.get('text') or {}
    n = 0
    for name in ('tldr', 'question', 'approach', 'why_it_matters', 'key_figure'):
        if t.get(name):
            n += len(str(t[name].get(version, '')).split())
    for name in ('results', 'limitations', 'glossary', 'read_next'):
        for item in t.get(name) or []:
            n += len(str(item.get(version, '')).split()) + len(str(item.get('term', '')).split())
    if not t:
        n += len(str(article.get('abstract', '')).split())
    return n + len(str(article.get('title', '')).split())


def fit_reading_time(articles: list[dict], minutes: int) -> tuple[list[dict], float]:
    """Sets each article's ``version`` (long / short) and leaves articles out to fit ``minutes``."""
    budget = minutes * WORDS_PER_MINUTE
    arts = sorted(articles, key=lambda a: PRIORITY.get(a.get('slot'), 9))
    for a in arts:
        a['version'] = 'long'

    def total():
        return sum(words(a, a['version']) for a in arts)
    for a in reversed(arts):
        if total() <= budget:
            break
        a['version'] = 'short'
    while total() > budget and len(arts) > 1:
        arts.pop()                                       # the lowest priority goes
    return arts, round(total() / WORDS_PER_MINUTE, 1)


def new_edition(date: dt.date, number: int, suffix: str = '') -> dict:
    return {'id': date.isoformat() + suffix, 'date': date.isoformat(), 'number': number, 'status': 'preparing',
            'created': dt.datetime.now().isoformat(timespec='seconds'), 'articles': [], 'sources': [],
            'usage': {'input_tokens': 0, 'output_tokens': 0, 'cost_usd': None, 'rows': []}, 'notes': [],
            'progress': {'stage': 'collect', 'done': 0}}


def sources_list(articles: list[dict]) -> list[dict]:
    """Every paper and every link used, with DOI."""
    out, seen = [], set()
    for a in articles:
        if a['id'] in seen:
            continue
        seen.add(a['id'])
        out.append({'title': a.get('title', ''), 'doi': a.get('doi', ''), 'arxiv': a.get('arxiv', ''),
                    'authors': (a.get('authors') or [])[:6], 'venue': a.get('venue', ''),
                    'links': {k: v for k, v in (a.get('links') or {}).items() if v},
                    'fulltext': a.get('fulltext_url', '')})
        for r in (a.get('text') or {}).get('read_next') or []:
            k = 'doi:' + r['doi'] if r.get('doi') else 'title:' + r.get('title', '')
            if k not in seen:
                seen.add(k)
                out.append({'title': r.get('title', ''), 'doi': r.get('doi', ''), 'arxiv': '', 'authors': [],
                            'venue': '', 'links': {'doi': 'https://doi.org/' + r['doi']} if r.get('doi') else {},
                            'fulltext': ''})
    return out
