"""Keep the built-in scripts up to date without ever losing a user's edits (v0.0.35) — Qt-free.

Built-in scripts are ordinary folders copied into the user's scripts folder (Settings › Library, Tools › Open
Scripts folder): people may edit, rename, export, delete or replace them. At each start, for every built-in script
that is still installed:

* identical to this release → nothing to do;
* every file is a version SPM Studio once shipped (``scripts/factory_history.json``, or what this computer last
  installed) → the folder is replaced by this release's, after a backup in ``.factory_backups/``. Files the user
  added to the folder are kept;
* any file edited by the user → the folder is left alone and one line says so (Tools › Restore built-in tools
  replaces it, backup first).

A built-in script the user deleted stays deleted. Scripts the user added are never touched.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path

STATE = '.factory_state.json'
BACKUPS = '.factory_backups'
IGNORE = shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store')


def digest(data: bytes) -> str:
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def _files(folder: Path) -> dict[str, Path]:
    out = {}
    for p in folder.rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc' and p.name != '.DS_Store':
            out[p.relative_to(folder).as_posix()] = p
    return out


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _legacy_known() -> dict[str, dict[str, set[str]]]:
    """Hashes kept by the per-version upgrades of earlier releases (paths.py), so their installs count as unedited."""
    known: dict[str, dict[str, set[str]]] = {}
    try:
        from . import paths
        for name in dir(paths):
            table = getattr(paths, name)
            if not (name.endswith('_SHA256') and isinstance(table, dict)):
                continue
            for module, files in table.items():
                if isinstance(files, dict):
                    for rel, value in files.items():
                        if isinstance(value, str):
                            known.setdefault(module, {}).setdefault(rel, set()).add(value)
    except Exception:
        pass
    return known


def known_versions(bundled_root: Path) -> dict[str, dict[str, set[str]]]:
    data = _read_json(Path(bundled_root) / 'factory_history.json').get('modules', {})
    known = {m: {f: set(v) for f, v in files.items()} for m, files in data.items() if isinstance(files, dict)}
    for module, files in _legacy_known().items():
        for rel, values in files.items():
            known.setdefault(module, {}).setdefault(rel, set()).update(values)
    return known


def _plain_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _version(folder: Path) -> str:
    return str(_read_json(folder / 'module.json').get('version', ''))


def sync(bundled_root: Path, installed_root: Path, *, force: bool = False, only: tuple[str, ...] = ()) -> list[str]:
    """Bring installed built-in scripts to this release's versions. Returns one line per change for the log."""
    bundled_root, installed_root = Path(bundled_root), Path(installed_root)
    if not bundled_root.is_dir() or not installed_root.is_dir():
        return []
    state_path = installed_root / STATE
    state = _read_json(state_path)
    known = known_versions(bundled_root)
    notes: list[str] = []
    changed_state = False
    for source in sorted(p for p in bundled_root.iterdir() if (p / 'module.json').is_file()):
        name = source.name
        if only and name not in only:
            continue
        target = installed_root / name
        if not (target / 'module.json').is_file():
            continue                                   # removed by the user (or never installed): stays so
        new = _files(source)
        new_digest = {rel: digest(p.read_bytes()) for rel, p in new.items()}
        have = _files(target)
        have_digest = {rel: digest(p.read_bytes()) for rel, p in have.items()}
        if all(have_digest.get(rel) == d for rel, d in new_digest.items()) and \
                not any(rel in known.get(name, {}) and rel not in new for rel in have):
            if state.get(name, {}).get('files') != new_digest:
                state[name] = {'version': _version(source), 'files': new_digest}
                changed_state = True
            continue
        shipped = known.get(name, {})
        baseline = state.get(name, {}).get('files', {})
        edited = []
        for rel, d in have_digest.items():
            was_shipped = rel in shipped or rel in baseline or rel in new
            if not was_shipped:
                continue                               # the user's own extra file: kept as it is
            ok = (d == new_digest.get(rel) or d in shipped.get(rel, ()) or d == baseline.get(rel)
                  or _plain_sha256(have[rel].read_bytes()) in shipped.get(rel, ()))
            if not ok:
                edited.append(rel)
        if edited and not force:
            notes.append(f'{name}: your edited copy was kept ({", ".join(sorted(edited)[:4])}'
                         f'{" …" if len(edited) > 4 else ""}); Tools › Restore built-in tools installs '
                         f'{_version(source) or "the new version"} (a backup is kept).')
            continue
        old_version = _version(target) or 'old'
        stamp = time.strftime('%Y%m%d-%H%M%S')
        backup = installed_root / BACKUPS / f'{name}-{old_version}-{stamp}-{uuid.uuid4().hex[:4]}'
        stage = installed_root / f'.{name}-stage-{uuid.uuid4().hex[:6]}'
        old = installed_root / f'.{name}-old-{uuid.uuid4().hex[:6]}'
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(target, backup, ignore=IGNORE)
            shutil.copytree(source, stage, ignore=IGNORE)
            for rel, p in have.items():               # keep files the user added to the folder
                if rel not in shipped and rel not in baseline and rel not in new:
                    dest = stage / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest)
            target.rename(old)
            try:
                stage.rename(target)
            except OSError:
                old.rename(target)
                raise
            shutil.rmtree(old, ignore_errors=True)
        except OSError as exc:
            notes.append(f'{name}: update skipped ({exc}); the installed copy is unchanged.')
            continue
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
        state[name] = {'version': _version(source), 'files': new_digest}
        changed_state = True
        notes.append(f'{name}: updated {old_version} → {_version(source)}'
                     + (' (your edits are in the backup)' if edited else '') + '.')
    if changed_state:
        try:
            state_path.write_text(json.dumps(state, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        except OSError:
            pass
    return notes
