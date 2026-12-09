"""Files of the Daily Paper in the data folder (``newspaper/``, owner only).

::

    newspaper/settings.json              the settings (no secrets)
    newspaper/state.json                 last run and print day, edition number, papers already shown, read flags
    newspaper/editions/<date>/edition.json   one edition (articles, sources, tokens, cost)
    newspaper/editions/<date>/print.pdf      its print version (when rendered)
    newspaper/editions/<date>/files/*.pdf    legal full texts used for it (private; deleted with the edition
                                             unless the article is starred)
    newspaper/cache/<key>.json           written presentation and extracted text per paper (DOI / arXiv id):
                                         a paper is never summarised twice; chats reuse it
    newspaper/starred/<key>.json         starred articles, kept after the retention period
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path


def cache_key(paper_id: str) -> str:
    return hashlib.sha256(str(paper_id).encode('utf8')).hexdigest()[:24]


def safe_id(edition_id: str) -> str:
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(-\d+)?', str(edition_id or '')):
        raise KeyError('no such edition')
    return edition_id


class Store:
    def __init__(self, root: Path):
        from .settings import folder
        from ..agents.security import private_dir
        self.root = Path(root)
        self.dir = folder(root)
        self.editions_dir = private_dir(self.dir / 'editions')
        self.cache_dir = private_dir(self.dir / 'cache')
        self.starred_dir = private_dir(self.dir / 'starred')
        self.state_path = self.dir / 'state.json'
        self._lock = threading.RLock()

    # ---- JSON helpers
    @staticmethod
    def _read(path: Path, default):
        try:
            return json.loads(path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(path: Path, data):
        from ..agents.security import atomic_json
        atomic_json(path, data)

    # ---- state
    def state(self) -> dict:
        with self._lock:
            s = self._read(self.state_path, {})
            return s if isinstance(s, dict) else {}

    def update_state(self, **changes) -> dict:
        with self._lock:
            s = self.state()
            s.update(changes)
            self._write(self.state_path, s)
            return s

    def mark_shown(self, ids: list[str]):
        with self._lock:
            s = self.state()
            shown = list(dict.fromkeys((s.get('shown') or []) + list(ids)))[-5000:]
            s['shown'] = shown
            self._write(self.state_path, s)

    def shown(self) -> set:
        return set(self.state().get('shown') or [])

    def library_count(self, day: str) -> int:
        return int((self.state().get('library_used') or {}).get(day, 0))

    def library_add(self, day: str) -> int:
        with self._lock:
            s = self.state()
            used = {k: v for k, v in (s.get('library_used') or {}).items() if k >= day}
            used[day] = int(used.get(day, 0)) + 1
            s['library_used'] = used
            self._write(self.state_path, s)
            return used[day]

    # ---- editions
    def edition_dir(self, edition_id: str) -> Path:
        return self.editions_dir / safe_id(edition_id)

    def save_edition(self, edition: dict) -> dict:
        with self._lock:
            d = self.edition_dir(edition['id'])
            d.mkdir(parents=True, exist_ok=True)
            self._write(d / 'edition.json', edition)
            return edition

    def edition(self, edition_id: str) -> dict:
        # under the lock: on Windows a read while the paper thread replaces the file fails (it read as missing)
        with self._lock:
            data = self._read(self.edition_dir(edition_id) / 'edition.json', None)
        if not isinstance(data, dict):
            raise KeyError('no such edition')
        data['read'] = edition_id in set(self.state().get('read') or [])
        return data

    def editions(self) -> list[dict]:
        """Every edition, newest first (summary fields only)."""
        read = set(self.state().get('read') or [])
        out = []
        for d in sorted(self.editions_dir.iterdir(), reverse=True) if self.editions_dir.is_dir() else []:
            e = self._read(d / 'edition.json', None)
            if isinstance(e, dict):
                out.append({'id': e['id'], 'date': e.get('date'), 'number': e.get('number'), 'status': e.get('status'),
                            'reading_minutes': e.get('reading_minutes'), 'read': e['id'] in read,
                            'titles': [a.get('title', '') for a in e.get('articles') or []],
                            'has_pdf': (d / 'print.pdf').is_file()})
        return out

    def mark_read(self, edition_id: str):
        with self._lock:
            s = self.state()
            s['read'] = list(dict.fromkeys((s.get('read') or []) + [safe_id(edition_id)]))[-400:]
            self._write(self.state_path, s)

    def unread(self) -> int:
        read = set(self.state().get('read') or [])
        return sum(1 for e in self.editions() if e['id'] not in read and e.get('status') == 'ready')

    def files_dir(self, edition_id: str) -> Path:
        from ..agents.security import private_dir
        return private_dir(self.edition_dir(edition_id) / 'files')

    def update_article(self, edition_id: str, article_id: str, **changes) -> dict:
        with self._lock:
            e = self.edition(edition_id)
            e.pop('read', None)
            art = next((a for a in e.get('articles') or [] if a['id'] == article_id), None)
            if art is None:
                raise KeyError('no such article')
            art.update(changes)
            self.save_edition(e)
            if art.get('star'):
                self._write(self.starred_dir / (cache_key(article_id) + '.json'), dict(art, edition=edition_id))
            elif 'star' in changes:
                (self.starred_dir / (cache_key(article_id) + '.json')).unlink(missing_ok=True)
            return art

    def starred(self) -> list[dict]:
        return [x for x in (self._read(p, None) for p in sorted(self.starred_dir.glob('*.json'))) if isinstance(x, dict)]

    # ---- cache: never summarise a paper twice
    def cached(self, paper_id: str) -> dict | None:
        data = self._read(self.cache_dir / (cache_key(paper_id) + '.json'), None)
        return data if isinstance(data, dict) else None

    def cache(self, paper_id: str, **fields) -> dict:
        with self._lock:
            data = self.cached(paper_id) or {'id': paper_id}
            data.update(fields)
            data['updated'] = time.time()
            self._write(self.cache_dir / (cache_key(paper_id) + '.json'), data)
            return data

    # ---- retention
    def prune(self, retention_days: int, today: dt.date | None = None) -> list[str]:
        """Deletes editions older than the retention period with their private files; starred articles (and the
        PDF of a starred article) are moved to ``starred/`` first."""
        today = today or dt.date.today()
        limit = today - dt.timedelta(days=int(retention_days))
        removed = []
        with self._lock:
            for d in sorted(self.editions_dir.iterdir()) if self.editions_dir.is_dir() else []:
                try:
                    day = dt.date.fromisoformat(d.name[:10])
                except ValueError:
                    continue
                if day >= limit:
                    continue
                e = self._read(d / 'edition.json', {}) or {}
                for a in e.get('articles') or []:
                    if a.get('star'):
                        keep = dict(a, edition=d.name)
                        pdf = d / 'files' / (cache_key(a['id']) + '.pdf')
                        if pdf.is_file():
                            target = self.starred_dir / (cache_key(a['id']) + '.pdf')
                            shutil.move(str(pdf), target)
                            keep['pdf'] = target.name
                        self._write(self.starred_dir / (cache_key(a['id']) + '.json'), keep)
                shutil.rmtree(d, ignore_errors=True)
                removed.append(d.name)
        return removed
