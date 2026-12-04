"""Which scans the calibration uses (Tool settings › Scans).

* This scan only: the active scan.
* Several scans › All scans in the project: the active scan and every .sxm / .gwy scan of the project.
* Several scans › Choose scans: the scans ticked in "Choose scans…" (with or without the active scan).

The active scan, when it is used, always comes first.
"""
from __future__ import annotations

import json
from pathlib import Path

SCAN_SUFFIXES = ('.sxm', '.gwy')
SCOPE_CHOICES = ('Several scans', 'This scan only')
SEVERAL_CHOICES = ('All scans in the project', 'Choose scans')


def _key(path) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def project_paths(ctx) -> list[Path]:
    current = Path(ctx.scan_path)
    out, seen = [current], {_key(current)}
    for p in getattr(ctx, 'source_paths', None) or []:
        p = Path(p)
        if p.suffix.lower() in SCAN_SUFFIXES and _key(p) not in seen:
            out.append(p)
            seen.add(_key(p))
    return out


def _chosen(text) -> list[str]:
    text = str(text or '').strip()
    if not text:
        return []
    try:
        items = json.loads(text)
    except ValueError:
        items = [x for x in text.split(';')]
    if isinstance(items, str):
        items = [items]
    return [str(x).strip() for x in items if str(x).strip()]


def selected_paths(ctx) -> list[Path]:
    p = ctx.parameters
    scope = str(p.get('scans_used', SCOPE_CHOICES[0]) or SCOPE_CHOICES[0])
    current = Path(ctx.scan_path)
    if scope.lower().startswith('this'):
        return [current]
    available = project_paths(ctx)
    which = str(p.get('several_scans', SEVERAL_CHOICES[0]) or SEVERAL_CHOICES[0])
    if not which.lower().startswith('choose'):
        return available
    chosen = _chosen(p.get('selected_scans', ''))
    if not chosen:
        raise ValueError('Tool settings › Scans: no scan chosen. Click “Choose scans…” and tick the scans to use, '
                         'or choose “All scans in the project”.')
    by_key = {_key(a): a for a in available}
    by_name: dict[str, list[Path]] = {}
    for a in available:
        by_name.setdefault(a.name, []).append(a)
    out, seen, missing = [], set(), []
    for item in chosen:
        path = by_key.get(_key(item))
        if path is None and len(by_name.get(Path(item).name, [])) == 1:
            path = by_name[Path(item).name][0]
        if path is None and Path(item).is_file():
            path = Path(item)
        if path is None:
            missing.append(item)
            continue
        if _key(path) not in seen:
            out.append(path)
            seen.add(_key(path))
    if missing:
        raise ValueError('These chosen scans are no longer in the project: ' + ', '.join(Path(m).name for m in missing)
                         + '. Choose the scans again.')
    out.sort(key=lambda q: _key(q) != _key(current))      # the active scan first, the rest in the chosen order
    return out
