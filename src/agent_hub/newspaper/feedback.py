"""Feedback that improves the next editions (no model, except one small weekly call for the writing notes).

* Per article: two ratings (1–5) — quality of the presentation and relevance to me —, quick tags and comments.
* Ratings and tags move the ranking weights (topic, source, venue, slot type) with a simple update rule:
  ``weight += rate × signal`` where the signal is (relevance − 3) / 2 plus the tags' signals; rating an article
  again replaces its earlier contribution instead of adding to it. Weights stay within [−1, 1].
* Comments are kept as written. Once a week (or after N new comments) one small call condenses all of them into
  the "writing notes" (300 words at most) that go into the cached part of the writing prompt. The user can read and
  edit the notes, and regenerate them from the raw comments.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

TAGS = {'Too long': {'style': 'shorter'}, 'Too technical': {'style': 'simpler'},
        'Unclear figure explanation': {'style': 'figure'}, 'Great pick': {'relevance': 1.0},
        'Not my field': {'relevance': -1.0}}
RATE = 0.15
NOTES_WORDS = 300
NOTES_PROMPT = ('Below are a reader\'s comments about the presentations of scientific papers in their daily '
                'newspaper. Condense them into writing notes for the writer: short imperative bullet points about '
                'style, length, level of explanation and figures. Do not mention specific papers. At most 300 words.'
                '\n\nComments:\n{comments}\n\nWriting notes:')


class Feedback:
    def __init__(self, root: Path):
        from .settings import folder
        self.dir = folder(root)
        self.path = self.dir / 'feedback.json'
        self.notes_path = self.dir / 'writing-notes.md'
        self._lock = threading.RLock()

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
            if isinstance(data, dict):
                data.setdefault('articles', {})
                data.setdefault('weights', {})
                return data
        except (OSError, ValueError):
            pass
        return {'articles': {}, 'weights': {}, 'new_comments': 0, 'notes_at': 0}

    def _save(self, data: dict):
        from ..agents.security import atomic_json
        atomic_json(self.path, data)

    def weights(self) -> dict:
        with self._lock:
            return self._load().get('weights', {})

    def get(self, article_id: str) -> dict:
        with self._lock:
            return dict(self._load()['articles'].get(article_id) or {})

    @staticmethod
    def _signal(entry: dict) -> tuple[float, float]:
        """(relevance signal, quality signal) in about [−1.5, 1.5]."""
        rel = ((entry.get('relevance') or 3) - 3) / 2 if entry.get('relevance') else 0.0
        qual = ((entry.get('quality') or 3) - 3) / 2 if entry.get('quality') else 0.0
        for t in entry.get('tags') or []:
            rel += TAGS.get(t, {}).get('relevance', 0.0)
        return rel, qual

    def _apply(self, data: dict, article: dict, entry: dict):
        """Undo the article's previous contribution, then apply the current one."""
        w = data['weights']
        for dim, k, v in entry.get('applied') or []:
            w.setdefault(dim, {})[k] = round(w.get(dim, {}).get(k, 0.0) - v, 6)
        rel, qual = self._signal(entry)
        applied = []
        targets = [('topic', c.lower()) for c in (article.get('concepts') or [])[:5]] + \
                  [('source', s) for s in article.get('sources') or []] + \
                  ([('venue', article['venue'].lower())] if article.get('venue') else [])
        for dim, k in targets:
            delta = RATE * rel
            if delta:
                before = w.setdefault(dim, {}).get(k, 0.0)
                after = max(-1.0, min(1.0, before + delta))
                w[dim][k] = round(after, 6)
                applied.append((dim, k, round(after - before, 6)))
        if article.get('slot'):
            delta = RATE * (rel + qual) / 2
            if delta:
                before = w.setdefault('slot', {}).get(article['slot'], 0.0)
                after = max(-1.0, min(1.0, before + delta))
                w['slot'][article['slot']] = round(after, 6)
                applied.append(('slot', article['slot'], round(after - before, 6)))
        entry['applied'] = applied

    def rate(self, article: dict, quality: int | None = None, relevance: int | None = None,
             tags: list[str] | None = None, comment: str | None = None, star: bool | None = None) -> dict:
        aid = article['id']
        with self._lock:
            data = self._load()
            entry = data['articles'].setdefault(aid, {'comments': [], 'tags': []})
            if quality is not None:
                entry['quality'] = max(1, min(5, int(quality)))
            if relevance is not None:
                entry['relevance'] = max(1, min(5, int(relevance)))
            if tags is not None:
                entry['tags'] = [t for t in tags if t in TAGS]
            if comment:
                entry.setdefault('comments', []).append({'text': str(comment)[:4000], 'ts': time.time()})
                data['new_comments'] = int(data.get('new_comments') or 0) + 1
            if star is not None:
                entry['star'] = bool(star)
            entry['paper'] = {k: article.get(k) for k in ('title', 'venue', 'concepts', 'sources', 'slot')}
            if quality is not None or relevance is not None or tags is not None:
                self._apply(data, article, entry)
            self._save(data)
            return {k: v for k, v in entry.items() if k != 'applied'}

    def comments(self) -> list[dict]:
        with self._lock:
            return [dict(c, article=aid) for aid, e in self._load()['articles'].items() for c in e.get('comments') or []]

    def ratings(self) -> list[dict]:
        """Each rated article's two ratings (for the research crew's lessons)."""
        with self._lock:
            return [{'article': aid, 'quality': e.get('quality'), 'relevance': e.get('relevance')}
                    for aid, e in self._load()['articles'].items() if e.get('quality') or e.get('relevance')]

    def style_tags(self) -> dict:
        counts = {}
        with self._lock:
            for e in self._load()['articles'].values():
                for t in e.get('tags') or []:
                    if 'style' in TAGS.get(t, {}):
                        counts[t] = counts.get(t, 0) + 1
        return counts

    # ---- writing notes
    def notes(self) -> str:
        try:
            return self.notes_path.read_text(encoding='utf8')
        except OSError:
            return ''

    def set_notes(self, text: str) -> str:
        words = str(text or '').split()
        clipped = ' '.join(words[:NOTES_WORDS]) if len(words) > NOTES_WORDS else str(text or '').strip()
        self.notes_path.write_text(clipped + ('\n' if clipped else ''), encoding='utf8')
        try:
            self.notes_path.chmod(0o600)
        except OSError:
            pass
        return clipped

    def notes_due(self, conf: dict, now: float | None = None) -> bool:
        now = now or time.time()
        with self._lock:
            data = self._load()
        if not any(e.get('comments') for e in data['articles'].values()):
            return False
        new = int(data.get('new_comments') or 0)
        if new >= int(conf.get('notes_after_comments') or 10):
            return True
        return new > 0 and now - float(data.get('notes_at') or 0) >= float(conf.get('notes_every_days') or 7) * 86400

    def regenerate_notes(self, call) -> str:
        """``call(prompt) -> (text, usage)``: one small model call over all comments."""
        comments = self.comments()
        if not comments:
            return self.notes()
        text = '\n'.join('- ' + c['text'].replace('\n', ' ')[:600] for c in comments[-200:])
        out, _usage = call(NOTES_PROMPT.format(comments=text))
        notes = self.set_notes(out)
        with self._lock:
            data = self._load()
            data['new_comments'] = 0
            data['notes_at'] = time.time()
            self._save(data)
        return notes
