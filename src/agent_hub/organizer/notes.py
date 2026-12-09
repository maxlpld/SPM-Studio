"""Notes (0.11): as many notes as you like, each with a title, its text (Markdown), an optional project, tags and a
pin, kept in ``notes.json`` of the organizer folder (Qt-free). Every device edits the same notes on the engine; a
save carries the version the editor started from, so a change made meanwhile elsewhere is never overwritten.

The to-do list's single Notes page (before 0.11) stays as it was; the first time the notes are opened its text
becomes a note of its own ("Notes"), so nothing is lost and nothing is shown twice.
"""
from __future__ import annotations

import hashlib
import re
import threading

from .base import atomic_write, new_id, now_iso, read_json

MAX_NOTES = 5000
MAX_BODY = 1_000_000


def version(note: dict) -> str:
    text = '\x1f'.join(str(note.get(k, '')) for k in ('title', 'body', 'project', 'tags', 'pinned', 'archived', 'color'))
    return hashlib.sha256(text.encode('utf8')).hexdigest()[:16]


class Conflict(Exception):
    def __init__(self, note: dict):
        super().__init__('the note changed on another device')
        self.note = note


def title_of(body: str) -> str:
    for line in str(body or '').splitlines():
        line = re.sub(r'^[#>\-*\s]+', '', line).strip()
        if line:
            return line[:80]
    return 'Untitled'


class NoteStore:
    def __init__(self, root, legacy_text=None):
        self.path = root / 'notes.json'
        self._lock = threading.RLock()
        self._legacy = legacy_text          # callable → the to-do list's single Notes page (migrated once)

    def _load(self) -> dict:
        data = read_json(self.path, {})
        if not isinstance(data, dict) or not isinstance(data.get('notes'), list):
            data = {'schema': 1, 'notes': []}
        if not data.get('migrated') and self._legacy is not None:
            try:
                text = str(self._legacy() or '')
            except Exception:
                text = ''
            if text.strip():
                stamp = now_iso()
                data['notes'].insert(0, {'id': new_id('n'), 'title': 'Notes', 'body': text, 'project': '', 'tags': [],
                                         'pinned': True, 'archived': False, 'color': '', 'created': stamp,
                                         'updated': stamp, 'from': 'to-do notes'})
            data['migrated'] = True
            atomic_write(self.path, data)
        return data

    def _save(self, data: dict):
        atomic_write(self.path, data)

    @staticmethod
    def _public(note: dict, body: bool = True) -> dict:
        out = {k: v for k, v in note.items() if body or k != 'body'}
        out['version'] = version(note)
        if not body:
            out['preview'] = re.sub(r'\s+', ' ', str(note.get('body', '')))[:160]
        return out

    def list(self, project: str | None = None, query: str = '', archived: bool = False, tag: str = '',
             links: dict | None = None) -> list[dict]:
        words = [w for w in str(query or '').lower().split() if w]
        with self._lock:
            notes = self._load()['notes']
        out = []
        for n in notes:
            if bool(n.get('archived')) != bool(archived):
                continue
            if project is not None and (n.get('project') or '') != project:
                continue
            if tag and tag not in (n.get('tags') or []):
                continue
            if links and any((n.get(k) or '') != v for k, v in links.items()):     # the note of a task or event
                continue
            hay = ' '.join([n.get('title', ''), n.get('body', ''), ' '.join(n.get('tags') or [])]).lower()
            if words and not all(w in hay for w in words):
                continue
            out.append(self._public(n, body=False))
        out.sort(key=lambda n: str(n.get('updated', '')), reverse=True)        # newest first …
        out.sort(key=lambda n: not n.get('pinned'))                              # … pinned on top (stable)
        return out

    def get(self, note_id: str) -> dict:
        with self._lock:
            for n in self._load()['notes']:
                if n['id'] == note_id:
                    return self._public(n)
        raise KeyError('no such note')

    @staticmethod
    def _clean(fields: dict) -> dict:
        out = {}
        if 'title' in fields:
            out['title'] = str(fields['title'] or '').replace('\n', ' ').strip()[:200]
        if 'body' in fields:
            out['body'] = str(fields['body'] or '')[:MAX_BODY]
        if 'project' in fields:
            out['project'] = str(fields['project'] or '')[:80]
        if 'tags' in fields:
            tags = fields['tags']
            if isinstance(tags, str):
                tags = re.split(r'[,\s]+', tags)
            out['tags'] = sorted({str(t).strip().lstrip('#').lower()[:40] for t in tags or [] if str(t).strip()})[:20]
        for flag in ('pinned', 'archived'):
            if flag in fields:
                out[flag] = bool(fields[flag])
        if 'color' in fields:
            out['color'] = str(fields['color'] or '') if str(fields['color'] or '') in ('', 'grey', 'warm', 'cool', 'green') else ''
        for link in ('task', 'event', 'chat'):
            if link in fields:
                out[link] = str(fields[link] or '')[:80]
        return out

    def create(self, fields: dict) -> dict:
        clean = self._clean(fields)
        stamp = now_iso()
        note = {'id': new_id('n'), 'title': '', 'body': '', 'project': '', 'tags': [], 'pinned': False,
                'archived': False, 'color': '', 'created': stamp, 'updated': stamp, **clean}
        if not note['title']:
            note['title'] = title_of(note['body']) if note['body'].strip() else 'Untitled'
        with self._lock:
            data = self._load()
            if len(data['notes']) >= MAX_NOTES:
                raise ValueError('too many notes')
            data['notes'].append(note)
            self._save(data)
        return self._public(note)

    def update(self, note_id: str, fields: dict, base: str | None = None) -> dict:
        """Change a note. With ``base`` (the version the editor started from), a change made meanwhile on another
        device raises :class:`Conflict` with the note as it is now."""
        clean = self._clean(fields)
        with self._lock:
            data = self._load()
            for n in data['notes']:
                if n['id'] != note_id:
                    continue
                if base is not None and str(base) != version(n) and any(n.get(k) != v for k, v in clean.items()):
                    raise Conflict(self._public(n))
                n.update(clean)
                n['updated'] = now_iso()
                self._save(data)
                return self._public(n)
        raise KeyError('no such note')

    def delete(self, note_id: str) -> bool:
        with self._lock:
            data = self._load()
            before = len(data['notes'])
            data['notes'] = [n for n in data['notes'] if n['id'] != note_id]
            self._save(data)
            return len(data['notes']) < before

    def tags(self) -> list[str]:
        with self._lock:
            return sorted({t for n in self._load()['notes'] for t in n.get('tags') or []})
