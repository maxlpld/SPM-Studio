"""Colour palettes: saved sets of colours, available in every colour selector of SPM Studio (v0.0.41).

A palette is a small text file of the personalisation folder ``color_palettes/``::

    {"format": "spm-studio-palette", "version": 1, "name": "Group meeting", "colors": ["#1f5fbf", "#c62828"]}

so it can be shared, imported and exported like the other personalisation files (Settings › Library).

**The default colours.** Whatever draws several things in turn — the curves of a plot, the profile lines on a
scan, the lines and shapes drawn in a figure — takes its colours from :func:`default_colors`:

* the palette marked as default (any saved palette can be), or, when none is,
* the built-in fading sequence: **blue, five steps getting lighter**, then the next base colour (red, green,
  orange, purple, teal, brown, slate) with its own five steps, and so on.

So the first five curves are shades of one blue, the sixth starts the red family: related curves stay visibly
related, and a sixth series is clearly a new group.

This module needs neither Qt nor NumPy.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

FORMAT = 'spm-studio-palette'
VERSION = 1
FOLDER = 'color_palettes'
SETTINGS = 'palettes_settings.json'          # inside the folder: {"default": "<file stem>", "recent": [...]}
STEPS = 5
# base colours of the fading sequence, in order (each gives STEPS shades)
BASES = (('Blue', '#1f5fbf'), ('Red', '#c62828'), ('Green', '#2e7d32'), ('Orange', '#e06c00'),
         ('Purple', '#6a1b9a'), ('Teal', '#00838f'), ('Brown', '#6d4c41'), ('Slate', '#455a64'))
FADE = (0.0, 0.2, 0.38, 0.54, 0.68)          # how much white is mixed in, step by step (lighter each time)
FADING_NAME = 'Fading (built-in)'
MAX_COLORS = 64
MAX_RECENT = 12
_HEX = re.compile(r'^#[0-9a-fA-F]{6}$')


class PaletteError(ValueError):
    """A palette that cannot be read or saved; the text is for the user."""


def _mix(color: str, white: float) -> str:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda c: round(c + (255 - c) * white)
    return '#{:02x}{:02x}{:02x}'.format(mix(r), mix(g), mix(b))


def fading_colors() -> list[str]:
    """The built-in sequence: 5 shades of blue (darkest first), then 5 of red, and so on."""
    return [_mix(base, white) for _name, base in BASES for white in FADE[:STEPS]]


def normalize(color) -> str:
    """``#rrggbb`` in lower case; raises :class:`PaletteError` for anything else (``#rgb`` is expanded)."""
    text = str(color or '').strip()
    if re.fullmatch(r'#[0-9a-fA-F]{3}', text):
        text = '#' + ''.join(c * 2 for c in text[1:])
    if not _HEX.match(text):
        raise PaletteError(f'{color!r} is not a colour code like #1f5fbf.')
    return text.lower()


# ------------------------------------------------------------------------------------------------ the files
def folder() -> Path:
    from . import paths
    target = paths.customization_dir() / FOLDER
    target.mkdir(parents=True, exist_ok=True)
    return target


def _slug(name: str) -> str:
    slug = re.sub(r'[^\w\- ]+', ' ', str(name)).strip()
    slug = re.sub(r'\s+', '_', slug)
    return slug[:60] or 'palette'


def validate(data) -> dict:
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise PaletteError('This is not an SPM Studio colour palette.')
    if int(data.get('version', 1)) > VERSION:
        raise PaletteError('This palette was saved by a newer SPM Studio.')
    name = str(data.get('name') or '').strip()[:80]
    if not name:
        raise PaletteError('A palette needs a name.')
    colors = data.get('colors')
    if not isinstance(colors, list) or not colors:
        raise PaletteError('A palette needs at least one colour.')
    if len(colors) > MAX_COLORS:
        raise PaletteError(f'A palette holds at most {MAX_COLORS} colours.')
    return {'format': FORMAT, 'version': VERSION, 'name': name, 'colors': [normalize(c) for c in colors]}


def load_all() -> list[dict]:
    """Every saved palette (with its ``file`` stem), by name. Damaged files are skipped."""
    out = []
    for path in sorted(folder().glob('*.json')):
        if path.name == SETTINGS:
            continue
        try:
            entry = validate(json.loads(path.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            continue
        entry['file'] = path.stem
        out.append(entry)
    return sorted(out, key=lambda p: p['name'].lower())


def get(stem: str) -> dict | None:
    return next((p for p in load_all() if p['file'] == stem), None)


def save(name: str, colors, *, stem: str | None = None) -> dict:
    """Save a palette (a new one, or the one in file ``stem``). Returns it with its ``file``."""
    entry = validate({'format': FORMAT, 'version': VERSION, 'name': name, 'colors': list(colors)})
    if stem is None:
        stem, n = _slug(name), 2
        base = stem
        while (folder() / f'{stem}.json').exists():
            stem, n = f'{base}_{n}', n + 1
    target = folder() / f'{stem}.json'
    _write(target, entry)
    entry['file'] = stem
    return entry


def remove(stem: str):
    target = folder() / f'{stem}.json'
    if target.is_file():
        target.unlink()
    if default_name() == stem:
        set_default('')


def import_file(path) -> dict:
    try:
        data = validate(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, ValueError) as exc:
        raise PaletteError(f'{Path(path).name}: {exc}') from exc
    return save(data['name'], data['colors'])


def export_file(stem: str, path) -> Path:
    entry = get(stem)
    if entry is None:
        raise PaletteError('This palette does not exist any more.')
    target = Path(path)
    _write(target, {k: entry[k] for k in ('format', 'version', 'name', 'colors')})
    return target


def _write(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, indent=1) + '\n', encoding='utf-8')
    os.replace(tmp, path)


# ------------------------------------------------------------------------------------- default and recent
def _settings() -> dict:
    try:
        data = json.loads((folder() / SETTINGS).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_settings(data: dict):
    _write(folder() / SETTINGS, data)


def default_name() -> str:
    """The file stem of the palette marked as default ('' = the built-in fading sequence)."""
    stem = str(_settings().get('default') or '')
    return stem if stem and (folder() / f'{stem}.json').is_file() else ''


def set_default(stem: str):
    data = _settings()
    data['default'] = str(stem or '')
    _save_settings(data)
    _CACHE.clear()


def recent() -> list[str]:
    found = []
    for c in _settings().get('recent') or []:
        try:
            found.append(normalize(c))
        except PaletteError:
            continue
    return found[:MAX_RECENT]


def remember(color):
    """Put a colour first in the list of recently chosen colours (shown in every colour selector)."""
    try:
        color = normalize(color)
    except PaletteError:
        return
    data = _settings()
    data['recent'] = [color] + [c for c in recent() if c != color][:MAX_RECENT - 1]
    _save_settings(data)


_CACHE: dict = {}


def default_colors() -> list[str]:
    """The colours given in turn to curves, profile lines and drawn elements (see the module text)."""
    stem = default_name()
    try:
        stamp = (folder() / f'{stem}.json').stat().st_mtime if stem else 0.0
    except OSError:
        stamp = 0.0
    key = (stem, stamp)
    if _CACHE.get('key') != key:
        entry = get(stem) if stem else None
        _CACHE['key'], _CACHE['colors'] = key, (entry['colors'] if entry else fading_colors())
    return list(_CACHE['colors'])


def color(index: int) -> str:
    """The ``index``-th default colour (the sequence repeats)."""
    colors = default_colors()
    return colors[int(index) % len(colors)]


def describe_default() -> str:
    stem = default_name()
    entry = get(stem) if stem else None
    return entry['name'] if entry else FADING_NAME
