"""The workspace of a project: everything made or changed in it, saved while it is edited.

A project remembers which scans are open and how they are shown (``spm-studio-project.json``).  The *workspace*
keeps the things that are **made** in SPM Studio — figures, data tables, plots — and the earlier states of everything
that is changed, so that a crash, a closed window or a wrong edit never costs more than the last few seconds::

    <project folder>/Workspace/
        index.json                   what is here: id, kind, name, file, where it came from, when it changed
        Figures/<name>.spmfig        figures made in the Figure editor (pages, combined figures, plots of tables)
        Tables/<name>.spmtable       data tables that were changed (the imported file is never touched)
    <project folder>/backup/             (v0.0.41: every backup of the project in one place, see core/backup.py)
        graph/<id>/<time>_<why>.spmfig       earlier states of a figure (and graph/file-<hash>/ of a script figure)
        table/<id>/<time>_<why>.spmtable     earlier states of a data table
        scan/project/<time>_<why>.json       earlier states of the project (scan display, processing, selections)

Without a project (the unsaved session) the same folder lives in the recovery folder of the account, and moves
into the project when the session becomes one.

All files are plain JSON text.  Writing happens on a background thread, the newest text of a file wins, and every
file is replaced atomically (written beside, then renamed): a crash in the middle leaves the previous state.

This module needs neither Qt nor NumPy.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

FOLDER = 'Workspace'
INDEX = 'index.json'
FORMAT = 'spm-studio-workspace'
VERSION = 1
HISTORY = 'History'               # before 0.0.41 the earlier states were in Workspace/History (moved on first use)
PROJECT_HISTORY = 'project'
KINDS = {'figure': ('Figures', '.spmfig'), 'table': ('Tables', '.spmtable')}
REASONS = {'opened': 'When it was opened', 'auto': 'Saved while editing', 'restore': 'Before going back',
           'export': 'When it was exported', 'start': 'At the start of the session', 'made': 'When it was made',
           'import': 'As imported'}
KEEP_VERSIONS = 40                     # per item
KEEP_BYTES = 200 * 1024 * 1024         # per item (large tables keep fewer states)
SNAPSHOT_SECONDS = 300.0               # while something is edited, a new earlier state at most this often
ARCHIVE_SUFFIX = '.spmproject.zip'
_STAMP = re.compile(r'^(\d{8}-\d{6})(?:-(\d+))?_([a-z]+)$')


def root_for(folder) -> Path:
    """The workspace folder of a project folder (``None``: the unsaved session)."""
    if folder is None:
        from .project import recovery_dir
        return recovery_dir() / 'work'
    return Path(folder) / FOLDER


def _safe_name(name: str) -> str:
    name = re.sub(r'[^\w .\-]+', ' ', str(name or ''))          # letters and digits of any language, space . _ -
    name = re.sub(r'\s+', ' ', name).strip().strip('.').strip()
    return name[:80] or 'Untitled'


def _write_atomic(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


class Writer:
    """Writes texts to files on one background thread; of two texts for one file, only the newer is written."""

    def __init__(self):
        self._lock = threading.Condition()
        self._pending: dict = {}
        self._busy = False
        self._stop = False
        self._errors: list = []
        self._thread = None

    def submit(self, path, text: str):
        with self._lock:
            self._pending[str(path)] = text
            if self._thread is None or not self._thread.is_alive():
                self._stop = False
                self._thread = threading.Thread(target=self._run, name='spm-workspace-writer', daemon=True)
                self._thread.start()
            self._lock.notify_all()

    def _run(self):
        while True:
            with self._lock:
                while not self._pending and not self._stop:
                    self._lock.wait(timeout=30.0)
                    if not self._pending:
                        self._thread = None            # idle: the thread ends, the next submit starts one
                        return
                if self._stop and not self._pending:
                    return
                path, text = self._pending.popitem()
                self._busy = True
            try:
                _write_atomic(Path(path), text)
            except OSError as exc:
                with self._lock:
                    self._errors.append(f'{Path(path).name}: {exc}')
            finally:
                with self._lock:
                    self._busy = False
                    self._lock.notify_all()

    def pending(self, path) -> str | None:
        """The text waiting to be written to ``path`` (what a reader must see), or ``None``."""
        with self._lock:
            return self._pending.get(str(path))

    def flush(self, timeout: float = 10.0) -> bool:
        deadline = time.monotonic() + timeout
        with self._lock:
            while self._pending or self._busy:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._lock.wait(timeout=min(left, 0.2))
        return True

    def errors(self) -> list:
        with self._lock:
            out, self._errors = self._errors, []
        return out

    def close(self):
        self.flush()
        with self._lock:
            self._stop = True
            self._lock.notify_all()


_WRITER = Writer()


def writer() -> Writer:
    return _WRITER


# ----------------------------------------------------------------------------------------------------------- store
class Store:
    """The workspace of one project.  Cheap to create: nothing is written until something is added."""

    def __init__(self, root):
        self.root = Path(root)
        self._index = None
        self._last_snapshot: dict = {}             # item id / file key → monotonic time of its newest earlier state

    # ---- index
    def _load(self) -> dict:
        if self._index is None:
            data = None
            for candidate in (self.root / INDEX, self.root / (INDEX + '.bak')):
                try:
                    data = json.loads(candidate.read_text(encoding='utf-8'))
                    if isinstance(data, dict) and data.get('format') == FORMAT:
                        break
                    data = None
                except (OSError, ValueError):
                    data = None
            self._index = data or {'format': FORMAT, 'version': VERSION, 'items': []}
            self._index.setdefault('items', [])
            self._adopt()
        return self._index

    def _adopt(self):
        """Files that are in the folders but not in the index (the index was lost, or a file was copied in) are
        listed again: nothing that was saved is ever forgotten because of one damaged file."""
        known = {item.get('file') for item in self._index['items']}
        for kind, (folder, suffix) in KINDS.items():
            directory = self.root / folder
            if not directory.is_dir():
                continue
            for path in sorted(directory.glob('*' + suffix)):
                rel = f'{folder}/{path.name}'
                if rel in known:
                    continue
                try:
                    stamp = path.stat().st_mtime
                except OSError:
                    continue
                self._index['items'].append({'id': uuid.uuid4().hex[:12], 'kind': kind, 'name': path.stem,
                                             'file': rel, 'source': '', 'created': stamp, 'modified': stamp})

    def _save_index(self):
        if self._index is None:
            return
        _WRITER.submit(self.root / INDEX, json.dumps(self._index, ensure_ascii=False, indent=1))

    def items(self, kind: str | None = None) -> list:
        """The items, most recently changed first.  Items whose file is gone are left out."""
        out = []
        for item in self._load()['items']:
            if kind and item.get('kind') != kind:
                continue
            path = self.root / item['file']
            if _WRITER.pending(path) is not None:
                out.append(dict(item))
            elif path.is_file():
                entry = dict(item)
                try:
                    entry['modified'] = max(float(entry.get('modified') or 0), path.stat().st_mtime)
                except OSError:
                    pass
                out.append(entry)
        return sorted(out, key=lambda i: -float(i.get('modified') or 0))

    def get(self, item_id: str) -> dict | None:
        for item in self._load()['items']:
            if item.get('id') == item_id:
                return item
        return None

    def by_file(self, path) -> dict | None:
        try:
            rel = Path(path).resolve().relative_to(self.root.resolve()).as_posix()
        except (ValueError, OSError):
            return None
        for item in self._load()['items']:
            if item.get('file') == rel:
                return item
        return None

    def path(self, item_id: str) -> Path | None:
        item = self.get(item_id)
        return self.root / item['file'] if item else None

    # ---- items
    def add(self, kind: str, name: str, text: str, *, source: str = '', meta: dict | None = None) -> dict:
        """A new item with this content (written at once, so it exists even if the program stops right now)."""
        folder, suffix = KINDS[kind]
        index = self._load()
        taken = {Path(item['file']).name.lower() for item in index['items']}
        base, candidate, n = _safe_name(name), None, 1
        while True:
            candidate = f'{base}{"" if n == 1 else f" {n}"}{suffix}'
            if candidate.lower() not in taken and not (self.root / folder / candidate).exists():
                break
            n += 1
        now = time.time()
        item = {'id': uuid.uuid4().hex[:12], 'kind': kind, 'name': str(name or base), 'file': f'{folder}/{candidate}',
                'source': str(source or ''), 'created': now, 'modified': now}
        if meta:
            item['meta'] = dict(meta)
        _write_atomic(self.root / item['file'], text)
        index['items'].append(item)
        self._save_index()
        return dict(item)

    def write(self, item_id: str, text: str, *, name: str | None = None, meta: dict | None = None):
        """Save the new content of an item (in the background).  An earlier state is kept from time to time."""
        item = self.get(item_id)
        if item is None:
            return
        path = self.root / item['file']
        last = self._last_snapshot.get(item_id)
        if last is None or time.monotonic() - last >= SNAPSHOT_SECONDS:
            self.snapshot(item_id, 'opened' if last is None else 'auto')
        _WRITER.submit(path, text)
        # v0.0.41: the index is written only when what it says changes (name, details), not at every save: the
        # date of the last change is the date of the file itself
        item['modified'] = time.time()
        changed = False
        if name is not None and str(name) != item.get('name'):
            item['name'] = str(name)
            changed = True
        if meta is not None and {**(item.get('meta') or {}), **meta} != (item.get('meta') or {}):
            item['meta'] = {**(item.get('meta') or {}), **meta}
            changed = True
        if changed:
            self._save_index()

    def read(self, item_id: str) -> str | None:
        path = self.path(item_id)
        if path is None:
            return None
        waiting = _WRITER.pending(path)
        if waiting is not None:
            return waiting
        try:
            return path.read_text(encoding='utf-8')
        except OSError:
            return None

    def rename(self, item_id: str, name: str):
        item = self.get(item_id)
        if item is not None and str(name).strip():
            item['name'] = str(name).strip()
            self._save_index()

    def set_meta(self, item_id: str, **meta):
        item = self.get(item_id)
        if item is not None:
            item['meta'] = {**(item.get('meta') or {}), **meta}
            self._save_index()

    def remove(self, item_id: str):
        """Take an item off the list.  Its file moves into its history, so "removed" can still be undone by hand."""
        item = self.get(item_id)
        if item is None:
            return
        _WRITER.flush()
        path = self.root / item['file']
        if path.is_file():
            self.snapshot(item_id, 'restore')
            try:
                path.unlink()
            except OSError:
                pass
        self._index['items'] = [i for i in self._index['items'] if i.get('id') != item_id]
        self._save_index()

    # ---- earlier states
    def _backup_home(self) -> Path:
        """The working folder whose ``backup/`` holds the earlier states: the project folder (for the unsaved
        session: the recovery folder of the account)."""
        return self.root.parent

    def _category(self, key: str) -> str:
        if key == PROJECT_HISTORY:
            return 'scan'
        if key.startswith('file-'):
            return 'graph'
        known = self.__dict__.setdefault('_categories', {})
        if key in known:
            return known[key]
        item = None
        if self._index is not None or (self.root / INDEX).is_file():
            item = self.get(key)
        if item is None:                         # an item taken off the list: its states stay where they were
            from . import backup
            if (backup.folder(self._backup_home(), 'table') / key).is_dir():
                return 'table'
            return 'graph'
        known[key] = 'table' if item.get('kind') == 'table' else 'graph'
        return known[key]

    def _history_dir(self, key: str) -> Path:
        from . import backup
        self._migrate_history()
        return backup.folder(self._backup_home(), self._category(key)) / key

    def _migrate_history(self):
        """Earlier states written by 0.0.39/0.0.40 in ``Workspace/History`` move to ``backup/`` once."""
        old = self.root / HISTORY
        if getattr(self, '_migrated', False) or not old.is_dir():
            self._migrated = True
            return
        self._migrated = True
        from . import backup
        for entry in list(old.iterdir()):
            if not entry.is_dir():
                continue
            target = backup.ensure(self._backup_home(), self._category(entry.name)) / entry.name
            try:
                if target.exists():
                    for file in entry.iterdir():
                        shutil.move(str(file), str(target / file.name))
                    entry.rmdir()
                else:
                    shutil.move(str(entry), str(target))
            except OSError:
                continue
        try:
            old.rmdir()
        except OSError:
            pass

    @staticmethod
    def file_key(path) -> str:
        """The history folder of a file that is not an item of the store (a figure among the script results)."""
        text = str(Path(path).resolve()) if path else ''
        return 'file-' + hashlib.sha1(text.encode('utf-8', 'replace')).hexdigest()[:16]

    def _keep(self, key: str, suffix: str, text: str, reason: str) -> Path | None:
        directory = self._history_dir(key)
        existing = self._versions(key)
        if existing:
            try:
                if existing[0]['path'].read_text(encoding='utf-8') == text:
                    return None                         # nothing changed since the newest earlier state
            except OSError:
                pass
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        reason = reason if reason in REASONS else 'auto'
        from . import backup
        backup.ensure(self._backup_home(), self._category(key))
        n = max((v['order'][1] for v in existing if v['order'][0] == stamp), default=0) + 1   # order within a second
        target = directory / (f'{stamp}_{reason}{suffix}' if n == 1 else f'{stamp}-{n}_{reason}{suffix}')
        try:
            _write_atomic(target, text)
        except OSError:
            return None
        self._prune(key)
        return target

    def _versions(self, key: str) -> list:
        directory = self._history_dir(key)
        out = []
        if not directory.is_dir():
            return out
        for path in directory.iterdir():
            match = _STAMP.match(path.stem)
            if not match or not path.is_file():
                continue
            try:
                when = datetime.strptime(match.group(1), '%Y%m%d-%H%M%S')
                size = path.stat().st_size
            except (ValueError, OSError):
                continue
            out.append({'path': path, 'time': when, 'order': (match.group(1), int(match.group(2) or 1)),
                        'reason': match.group(3), 'label': REASONS.get(match.group(3), 'Saved'), 'size': size})
        out.sort(key=lambda v: v['order'], reverse=True)
        return out

    def _prune(self, key: str):
        versions = self._versions(key)
        total = 0
        for i, version in enumerate(versions):
            total += version['size']
            if i >= 2 and (i >= KEEP_VERSIONS or total > KEEP_BYTES):
                try:
                    version['path'].unlink()
                except OSError:
                    pass

    def snapshot(self, item_id: str, reason: str = 'auto') -> Path | None:
        """Keep the state of an item as it is saved now.  Returns the file, or ``None`` when nothing changed."""
        item = self.get(item_id)
        if item is None:
            return None
        text = self.read(item_id)
        self._last_snapshot[item_id] = time.monotonic()
        if text is None:
            return None
        return self._keep(item_id, Path(item['file']).suffix, text, reason)

    def versions(self, item_id: str) -> list:
        """Earlier states of an item, newest first: ``{'path', 'time', 'label', 'reason', 'size'}``."""
        return self._versions(item_id)

    def snapshot_file(self, path, reason: str | None = None, *, text: str | None = None, force: bool = False):
        """The same for a file outside the store (a figure among the script results): keep the state it has on
        disk now.  Called before the file is written again.  Without ``reason``: "opened" the first time in a
        session, then "auto" at most every few minutes."""
        key = self.file_key(path)
        last = self._last_snapshot.get(key)
        if not force and last is not None and time.monotonic() - last < SNAPSHOT_SECONDS:
            return None
        self._last_snapshot[key] = time.monotonic()
        if reason is None:
            reason = 'opened' if last is None else 'auto'
        if text is None:
            try:
                text = Path(path).read_text(encoding='utf-8')
            except OSError:
                return None
        index = self._load()
        files = index.setdefault('files', {})
        stored = self._stored(path)
        if files.get(key, {}).get('path') != stored:
            files[key] = {'path': stored}
        files[key]['modified'] = time.time()
        self._save_index()
        return self._keep(key, Path(path).suffix, text, reason)

    def _stored(self, path) -> str:
        """A path as kept in the index: relative to the project folder when it is inside it (the project can
        be moved), absolute otherwise."""
        project = self.root.parent
        try:
            return Path(path).resolve().relative_to(project.resolve()).as_posix()
        except (ValueError, OSError):
            return str(Path(path))

    def tracked_files(self) -> list:
        """Files outside the store that were changed here: ``{'path', 'modified'}``, existing files only."""
        out = []
        for entry in (self._load().get('files') or {}).values():
            text = entry.get('path') or ''
            path = Path(text) if Path(text).is_absolute() else self.root.parent / text
            if path.is_file():
                out.append({'path': path, 'modified': float(entry.get('modified') or 0)})
        return out

    def versions_of_file(self, path) -> list:
        return self._versions(self.file_key(path))

    def snapshot_project(self, document: dict, reason: str = 'auto', *, force: bool = False) -> Path | None:
        """Keep the state of the project (how every scan is shown and processed)."""
        last = self._last_snapshot.get(PROJECT_HISTORY)
        if not force and last is not None and time.monotonic() - last < SNAPSHOT_SECONDS:
            return None
        self._last_snapshot[PROJECT_HISTORY] = time.monotonic()
        stable = {k: v for k, v in document.items() if k != 'saved'}
        return self._keep(PROJECT_HISTORY, '.json', json.dumps(stable, ensure_ascii=False, sort_keys=True,
                                                               default=str), reason)

    def project_versions(self) -> list:
        return self._versions(PROJECT_HISTORY)

    @staticmethod
    def read_version(version) -> str | None:
        try:
            return Path(version['path'] if isinstance(version, dict) else version).read_text(encoding='utf-8')
        except OSError:
            return None

    # ---- the whole folder
    def is_empty(self) -> bool:
        from . import backup
        return not self.items() and not backup.root(self._backup_home()).is_dir()

    def move_to(self, new_root) -> bool:
        """Carry everything into another workspace folder (the unsaved session became a project).  Items already
        there are kept; names that clash get a number."""
        new_root = Path(new_root)
        _WRITER.flush()
        if not self.root.is_dir() or self.root.resolve() == new_root.resolve():
            self.root, self._index = new_root, None
            return False
        target = Store(new_root)
        target._load()
        moved = False
        for item in list(self._load()['items']):
            source = self.root / item['file']
            if not source.is_file():
                continue
            folder, suffix = KINDS.get(item.get('kind'), ('Figures', source.suffix))
            destination, n = new_root / folder / source.name, 1
            while destination.exists():
                n += 1
                destination = new_root / folder / f'{source.stem} {n}{suffix}'
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(source), str(destination))
            except OSError:
                continue
            entry = dict(item)
            entry['file'] = f'{folder}/{destination.name}'
            target._index['items'] = [i for i in target._index['items'] if i.get('file') != entry['file']]
            target._index['items'].append(entry)
            history = self._history_dir(item['id'])
            if history.is_dir():
                from . import backup
                try:
                    destination_history = backup.ensure(new_root.parent, self._category(item['id'])) / item['id']
                    if not destination_history.exists():
                        shutil.move(str(history), str(destination_history))
                except OSError:
                    pass
            moved = True
        target._save_index()
        _WRITER.flush()
        shutil.rmtree(self.root, ignore_errors=True)
        self.root, self._index, self._last_snapshot = new_root, None, {}
        return moved

    def clear(self):
        """Forget everything (a new, empty unsaved session)."""
        _WRITER.flush()
        shutil.rmtree(self.root, ignore_errors=True)
        self._index, self._last_snapshot = None, {}


# --------------------------------------------------------------------------------------------- portable archive
def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except (ValueError, OSError):
        return False


def export_archive(folder, document: dict, destination, *, history: bool = False, results: bool = True,
                   progress=None) -> dict:
    """Write the project as one ``.zip`` that opens on another computer.

    The archive holds the project file, the workspace, the script results, and every scan and data file of the
    project.  Files that lie outside the project folder are copied into ``External files/`` and the project file
    of the archive points to these copies: nothing in it refers to this computer.  The project on disk is not
    changed.  Returns ``{'path', 'files', 'bytes', 'external', 'missing'}``.
    """
    from . import project as proj
    folder = Path(folder)
    destination = Path(destination)
    writer().flush()
    doc = json.loads(json.dumps(document, default=str))
    external, missing, used = {}, [], set()

    def place(stored: str) -> str:
        absolute = Path(proj.from_stored_path(stored, folder))
        if _inside(absolute, folder):
            if not absolute.is_file():
                missing.append(str(absolute))
            return proj.to_stored_path(str(absolute), folder)
        if not absolute.is_file():
            missing.append(str(absolute))
            return stored
        key = str(absolute)
        if key not in external:
            name, n = absolute.name, 1
            while name.lower() in used:
                n += 1
                name = f'{absolute.stem} {n}{absolute.suffix}'
            used.add(name.lower())
            external[key] = f'External files/{name}'
        return external[key]

    def rekey(mapping):
        out = {}
        for text, value in (mapping or {}).items():
            key = proj.key_from_text(text)
            out[proj.key_text((place(key[0]),) + tuple(key[1:]))] = value
        return out

    state = doc.get('state') or {}
    doc['scans'] = [place(t) for t in doc.get('scans', [])]
    doc['removed'] = []
    doc['current'] = place(doc['current']) if doc.get('current') else None
    for entry in doc.get('data') or []:
        if entry.get('path'):
            entry['path'] = place(entry['path'])
    state['views'] = {place(k): v for k, v in (state.get('views') or {}).items()}
    for key in ('styles', 'pipelines', 'masks'):
        state[key] = rekey(state.get(key))
    state['profiles'] = {place(k): v for k, v in (state.get('profiles') or {}).items()}
    state['pending_profiles'] = [place(p) for p in state.get('pending_profiles', [])]
    doc['state'] = state

    files = []
    listed = {Path(proj.from_stored_path(t, folder)) for t in doc['scans']}
    listed |= {Path(proj.from_stored_path(e['path'], folder)) for e in doc.get('data') or [] if e.get('path')}
    for path in sorted(listed):
        if _inside(path, folder) and path.is_file():
            files.append((path, path.resolve().relative_to(folder.resolve()).as_posix()))
    for source, name in external.items():
        files.append((Path(source), name))
    from . import backup as _backup
    skip_history = _backup.root(folder).resolve()
    for top in ([FOLDER] + (['Script results'] if results else []) + ([_backup.FOLDER] if history else [])):
        base = folder / top
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*')):
            if not path.is_file() or path.name.endswith('.tmp'):
                continue
            if not history and _inside(path, skip_history):
                continue
            files.append((path, path.resolve().relative_to(folder.resolve()).as_posix()))
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + '.tmp')
    total, seen = 0, set()
    top_name = _safe_name(doc.get('name') or folder.name)
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr(f'{top_name}/{proj.PROJECT_FILE}', json.dumps(doc, ensure_ascii=False, indent=1))
            for i, (path, name) in enumerate(files):
                if name in seen:
                    continue
                seen.add(name)
                try:
                    archive.write(path, f'{top_name}/{name}')
                    total += path.stat().st_size
                except OSError:
                    missing.append(str(path))
                if progress is not None:
                    progress(i + 1, len(files))
        os.replace(tmp, destination)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return {'path': destination, 'files': len(seen) + 1, 'bytes': total, 'external': len(external),
            'missing': missing}


def import_archive(archive, destination_folder) -> Path:
    """Unpack a project archive into ``destination_folder`` and return the project folder inside it.

    Only regular files that stay inside the destination are written (an archive cannot write elsewhere)."""
    from . import project as proj
    archive, destination_folder = Path(archive), Path(destination_folder)
    destination_folder.mkdir(parents=True, exist_ok=True)
    base = destination_folder.resolve()
    project_folder = None
    with zipfile.ZipFile(archive) as bundle:
        names = [info for info in bundle.infolist() if not info.is_dir()]
        if not any(Path(info.filename).name == proj.PROJECT_FILE for info in names):
            raise ValueError('This archive does not contain an SPM Studio project.')
        if sum(info.file_size for info in names) > 64 * 1024 ** 3:
            raise ValueError('This archive is too large to be a project.')
        for info in names:
            target = (destination_folder / info.filename).resolve()
            try:
                target.relative_to(base)
            except ValueError as exc:
                raise ValueError('This archive contains a file that would be written outside the chosen folder; '
                                 'it was not opened.') from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, target.open('wb') as out:
                shutil.copyfileobj(source, out)
            if target.name == proj.PROJECT_FILE and (project_folder is None or
                                                     len(target.parts) < len((project_folder / 'x').parts)):
                project_folder = target.parent
    return project_folder
