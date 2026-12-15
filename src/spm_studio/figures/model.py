"""The figure document: a page, objects from back to front, and the data they show. Plain JSON, Qt-free.

A document is a ``dict``::

    {"format": "spm-studio-figure", "version": 1, "name": "profiles",
     "page": {"w": 180.0, "h": 110.0, "background": "#ffffff"},
     "items": [ {"id": "p1", "type": "plot", "x": 20, "y": 10, "w": 70, "h": 50, ...}, ... ],
     "data": {"d1": {"dtype": "float64", "shape": [400], "z": "<base64 of zlib bytes>"}}}

Object types: ``plot`` (axes with series, legends, texts), ``colorbar``, ``scan`` (a scan channel drawn like
Export), ``picture``, ``text``, ``rect``, ``ellipse``, ``line`` (also arrows), ``curve``, ``callout``,
``marker``. Every object has ``x y w h`` in millimetres (the axes box for a plot, the image for a scan), a
rotation ``rot`` in degrees, and optionally ``parent`` (an inset, a colour bar, a note on a plot: it follows its
parent). Line-like objects keep their points in ``pts``. Arrays are referenced by key (``{"ref": "d1"}``).

Nothing here needs Qt or Matplotlib, so scripts, tests and an AI can read and write these files.
"""
from __future__ import annotations

import base64
import copy
import json
import zlib
from pathlib import Path

import numpy as np

FORMAT = 'spm-studio-figure'
VERSION = 1
SUFFIX = '.spmfig'
PT_PER_MM = 72.0 / 25.4
RECT_TYPES = ('plot', 'colorbar', 'scan', 'picture', 'text', 'rect', 'ellipse', 'callout')
POINT_TYPES = ('line', 'curve', 'marker')
TYPE_NAMES = {'plot': 'Plot', 'colorbar': 'Colour bar', 'scan': 'Scan', 'picture': 'Picture', 'text': 'Text',
              'rect': 'Rectangle', 'ellipse': 'Ellipse', 'line': 'Line', 'curve': 'Curve', 'callout': 'Callout',
              'marker': 'Marker'}


# ---------------------------------------------------------------------------------------------- defaults
def label_defaults(size=10.0):
    return {'text': '', 'size': size, 'color': '#000000', 'bold': False, 'italic': False, 'family': '', 'pad': 4.0}


def axis_defaults():
    return {'label': label_defaults(), 'min': None, 'max': None, 'scale': 'linear', 'invert': False,
            'visible': True, 'side': '', 'offset_side': '',
            'ticks': {'direction': 'in', 'show': True, 'labels': True, 'size': 9.0, 'color': '#000000', 'room': 1.0,
                      'pad': 3.5, 'minor_length': None, 'minor_width': None,
                      'length': 4.0, 'width': 0.8, 'minor': True, 'mirror': True, 'count': 0, 'step': 0.0,
                      'values': None, 'texts': None, 'rotation': 0.0, 'format': '', 'sci_math': True}}


def legend_defaults():
    return {'id': '', 'visible': True, 'entries': [], 'loc': 'best', 'x': 0.02, 'y': 0.98, 'ncols': 1,
            'title': '', 'title_bold': True, 'title_size': None, 'size': 8.0, 'frame': 'custom', 'face': '#ffffff', 'edge': 'none', 'edge_width': 0.8,
            'alpha': 0.9, 'text_color': 'auto', 'handle_length': 2.0, 'spacing': 0.5, 'bold': False,
            'family': ''}


def plot_defaults():
    return {'type': 'plot', 'name': 'Plot', 'x': 20.0, 'y': 15.0, 'w': 80.0, 'h': 60.0, 'rot': 0.0,
            'parent': '', 'group': '', 'hidden': False, 'locked': False, 'family': 'DejaVu Sans',
            'title': {**label_defaults(11.0), 'loc': 'left', 'pad': 5.0, 'x': None},
            'xaxis': axis_defaults(), 'yaxis': axis_defaults(), 'y2axis': None,
            'frame': {'left': True, 'right': True, 'top': True, 'bottom': True, 'width': 0.9, 'color': '#000000'},
            'background': '#ffffff',
            'grid': {'on': False, 'color': '#b0b0b0', 'width': 0.8, 'style': '-', 'alpha': 1.0},
            'aspect': 'auto', 'series': [], 'legends': [], 'texts': []}


SERIES_DEFAULTS = {
    'line': {'x': None, 'y': None, 'coords': 'data', 'color': '#1f4e79', 'width': 1.5, 'style': '-', 'dashes': None,
             'draw': 'default', 'marker': 'none', 'msize': 4.0, 'mface': '', 'medge': '', 'mewidth': 1.0,
             'alpha': 1.0, 'cap': 'projecting'},
    'scatter': {'x': None, 'y': None, 'size': 20.0, 'color': '#1f4e79', 'values': None, 'cmap': None, 'vmin': None,
                'vmax': None, 'marker': 'o', 'edge': 'none', 'ewidth': 1.0, 'alpha': 1.0},
    'bar': {'x': None, 'height': None, 'width': 0.8, 'bottom': 0.0, 'orient': 'v', 'color': '#1f4e79',
            'colors': None, 'edge': 'none', 'ewidth': 1.0, 'alpha': 1.0},
    'errorbar': {'x': None, 'y': None, 'ylo': None, 'yhi': None, 'xlo': None, 'xhi': None, 'color': '#1f4e79',
                 'width': 1.5, 'style': 'none', 'dashes': None, 'draw': 'default', 'marker': 'o', 'msize': 4.0,
                 'mface': '', 'medge': '', 'mewidth': 1.0, 'ecolor': '', 'ewidth': 1.0, 'capsize': 2.0,
                 'alpha': 1.0},
    'fill': {'x': None, 'y': None, 'coords': 'data', 'color': '#e8eef5', 'edge': 'none', 'ewidth': 1.0,
             'style': '-', 'alpha': 1.0},
    'stairs': {'values': None, 'edges': None, 'baseline': 0.0, 'orient': 'v', 'fill': False, 'color': '#1f4e79',
               'edge': '#1f4e79', 'ewidth': 1.5, 'style': '-', 'alpha': 1.0},
    'image': {'data': None, 'lut': None, 'cmap': 'gray', 'vmin': None, 'vmax': None, 'norm': 'linear',
              'extent': None, 'origin': 'upper', 'interp': 'nearest', 'alpha': 1.0},
}
SERIES_COMMON = {'id': '', 'kind': 'line', 'label': '', 'visible': True, 'legend': True, 'axis': 'y', 'z': 2.0}

TEXT_DEFAULTS = {'type': 'text', 'name': 'Text', 'x': 30.0, 'y': 30.0, 'w': 40.0, 'h': 8.0, 'rot': 0.0,
                 'parent': '', 'group': '', 'hidden': False, 'locked': False, 'role': '',
                 'text': 'Text', 'size': 10.0, 'family': 'DejaVu Sans', 'color': '#000000', 'bold': False,
                 'italic': False, 'align': 'left', 'valign': 'top', 'wrap': False,
                 'fill': 'none', 'edge': 'none', 'edge_width': 0.8, 'pad': 1.0, 'radius': 0.0, 'alpha': 1.0}
SHAPE_DEFAULTS = {'x': 30.0, 'y': 30.0, 'w': 30.0, 'h': 20.0, 'rot': 0.0, 'parent': '', 'group': '',
                  'hidden': False, 'locked': False, 'fill': 'none', 'edge': '#000000', 'edge_width': 1.0,
                  'style': '-', 'radius': 0.0, 'alpha': 1.0}
LINE_DEFAULTS = {'type': 'line', 'name': 'Line', 'pts': [[30.0, 30.0], [60.0, 30.0]], 'rot': 0.0, 'parent': '',
                 'group': '', 'hidden': False, 'locked': False, 'color': '#000000', 'width': 1.0, 'style': '-',
                 'start': 'none', 'end': 'none', 'head': 6.0, 'alpha': 1.0}
MARKER_DEFAULTS = {'type': 'marker', 'name': 'Marker', 'pts': [[40.0, 40.0]], 'rot': 0.0, 'parent': '',
                   'group': '', 'hidden': False, 'locked': False, 'shape': 'o', 'size': 8.0, 'color': '#c8102e',
                   'edge': '#ffffff', 'edge_width': 1.0, 'label': '', 'label_size': 9.0, 'label_color': '',
                   'label_side': 'right', 'bold': False, 'family': 'DejaVu Sans', 'alpha': 1.0}
SCAN_DEFAULTS = {'type': 'scan', 'name': 'Scan', 'x': 20.0, 'y': 20.0, 'w': 50.0, 'h': 50.0, 'rot': 0.0,
                 'parent': '', 'group': '', 'hidden': False, 'locked': False,
                 'data': None, 'size_nm': [100.0, 100.0], 'channel': 'Z', 'unit': 'm', 'source': '',
                 'style': {'colormap': 'gray', 'range_mode': 'percentile', 'low': 1.0, 'high': 99.0, 'gamma': 1.0},
                 'lut': None, 'title': '', 'colorbar': 'below', 'scale_bar': True, 'scale_bar_color': '',
                 'scale_bar_position': 'bottom_right', 'font_size': 8.0, 'display_zero': False,
                 'frame': 'none', 'frame_width': 0.8}
COLORBAR_DEFAULTS = {'type': 'colorbar', 'name': 'Colour bar', 'x': 20.0, 'y': 80.0, 'w': 50.0, 'h': 3.0,
                     'rot': 0.0, 'parent': '', 'group': '', 'hidden': False, 'locked': False, 'series': '',
                     'orient': 'h', 'label': label_defaults(), 'side': '', 'family': 'DejaVu Sans',
                     'ticks': {'size': 9.0, 'color': '#000000', 'count': 0, 'direction': 'out', 'length': 3.5, 'room': 1.0,
                               'pad': 3.5, 'minor': False, 'minor_length': None, 'minor_width': None,
                               'width': 0.8, 'format': '', 'sci_math': True},
                     'outline': 0.8, 'outline_color': '#000000',
                     'title': {'text': '', 'size': 9.0, 'color': '#000000', 'bold': False, 'italic': False, 'pad': 6.0},
                     # filled when the bar stands alone (its plot was removed or it was captured without one)
                     'lut': None, 'cmap': 'gray', 'vmin': 0.0, 'vmax': 1.0, 'norm': 'linear'}
PICTURE_DEFAULTS = {'type': 'picture', 'name': 'Picture', 'x': 20.0, 'y': 20.0, 'w': 50.0, 'h': 40.0, 'rot': 0.0,
                    'parent': '', 'group': '', 'hidden': False, 'locked': False, 'data': None, 'kind': 'png',
                    'alpha': 1.0, 'keep_aspect': True}


def item_defaults(kind: str) -> dict:
    """A complete object of one type, with every property at its default."""
    if kind == 'plot':
        return plot_defaults()
    if kind == 'text':
        return copy.deepcopy(TEXT_DEFAULTS)
    if kind in ('rect', 'ellipse'):
        return {'type': kind, 'name': TYPE_NAMES[kind], **copy.deepcopy(SHAPE_DEFAULTS)}
    if kind == 'callout':
        return {**copy.deepcopy(TEXT_DEFAULTS), 'type': 'callout', 'name': 'Callout', 'tip': [20.0, 50.0],
                'fill': '#ffffff', 'edge': '#000000', 'end': 'arrow', 'head': 5.0, 'pad': 1.5}
    if kind == 'line':
        return copy.deepcopy(LINE_DEFAULTS)
    if kind == 'curve':
        return {**copy.deepcopy(LINE_DEFAULTS), 'type': 'curve', 'name': 'Curve',
                'pts': [[30.0, 40.0], [45.0, 25.0], [60.0, 40.0]]}
    if kind == 'marker':
        return copy.deepcopy(MARKER_DEFAULTS)
    if kind == 'scan':
        return copy.deepcopy(SCAN_DEFAULTS)
    if kind == 'colorbar':
        return copy.deepcopy(COLORBAR_DEFAULTS)
    if kind == 'picture':
        return copy.deepcopy(PICTURE_DEFAULTS)
    raise ValueError(f'Unknown object type {kind!r}')


def series_defaults(kind: str) -> dict:
    if kind not in SERIES_DEFAULTS:
        raise ValueError(f'Unknown series kind {kind!r}')
    return {**copy.deepcopy(SERIES_COMMON), 'kind': kind, **copy.deepcopy(SERIES_DEFAULTS[kind])}


def _fill(target: dict, defaults: dict) -> dict:
    """Missing keys of ``target`` take the default (recursively); what is there is kept."""
    for key, value in defaults.items():
        if key not in target:
            target[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(target[key], dict):
            _fill(target[key], value)
    return target


def normalise(doc: dict) -> dict:
    """Complete a document read from a file (or written by hand): every object gets the properties it lacks, so
    the rest of the program never has to guess. Unknown properties are kept."""
    doc.setdefault('format', FORMAT)
    doc.setdefault('version', VERSION)
    doc.setdefault('name', 'Figure')
    _fill(doc.setdefault('page', {}), {'w': 180.0, 'h': 120.0, 'background': '#ffffff'})
    doc.setdefault('preset', '')
    doc.setdefault('data', {})
    items = doc.setdefault('items', [])
    seen = set()
    for item in items:
        kind = item.get('type')
        _fill(item, item_defaults(kind))
        if not item.get('id') or item['id'] in seen:
            item['id'] = new_id(doc, kind[0])
        seen.add(item['id'])
        if kind == 'plot':
            if item.get('y2axis'):
                _fill(item['y2axis'], axis_defaults())
            for s in item['series']:
                _fill(s, series_defaults(s.get('kind', 'line')))
                if not s.get('id'):
                    s['id'] = new_id(doc, 's')
            for legend in item['legends']:
                _fill(legend, legend_defaults())
                if not legend.get('id'):
                    legend['id'] = new_id(doc, 'g')
            for t in item['texts']:
                _fill(t, plot_text_defaults())
                if not t.get('id'):
                    t['id'] = new_id(doc, 't')
    return doc


def plot_text_defaults():
    """A text drawn by the script inside the axes (a note, an annotation with an arrow)."""
    return {'id': '', 'text': '', 'x': 0.5, 'y': 0.5, 'coords': 'data', 'size': 9.0, 'color': '#000000',
            'bold': False, 'italic': False, 'family': '', 'ha': 'left', 'va': 'baseline', 'rot': 0.0,
            'fill': 'none', 'edge': 'none', 'edge_width': 0.8, 'pad': 2.0, 'alpha': 1.0, 'visible': True,
            'arrow': None, 'z': 3.0}


# ---------------------------------------------------------------------------------------------- documents
def new_doc(name='Figure', width=180.0, height=120.0) -> dict:
    return normalise({'name': str(name), 'page': {'w': float(width), 'h': float(height)}})


def new_id(doc: dict, prefix: str) -> str:
    used = doc.setdefault('_ids', None)
    if used is None:
        used = doc['_ids'] = set()
        for item in doc.get('items', []):
            used.add(item.get('id'))
            for key in ('series', 'legends', 'texts'):
                subs = item.get(key)
                for sub in (subs if isinstance(subs, list) else []):
                    used.add(sub.get('id'))
        used |= set(doc.get('data', {}))
    n = len(used) + 1
    while f'{prefix}{n}' in used:
        n += 1
    used.add(f'{prefix}{n}')
    return f'{prefix}{n}'


def put_array(doc: dict, array) -> dict:
    """Store an array in the document; returns its reference ``{"ref": key}``."""
    a = np.ascontiguousarray(array)
    if a.dtype.kind == 'f' and a.dtype.itemsize > 4 and a.ndim >= 2 and a.size > 4096:
        a = a.astype(np.float32)                    # images: single precision is what the detector gives
    if a.dtype.kind not in 'fiub':
        a = a.astype(np.float64)
    key = new_id(doc, 'd')
    doc.setdefault('data', {})[key] = {'dtype': a.dtype.str, 'shape': list(a.shape),
                                       'z': base64.b64encode(zlib.compress(a.tobytes(), 6)).decode('ascii')}
    doc.setdefault('_arrays', {})[key] = a
    return {'ref': key}


def put_bytes(doc: dict, payload: bytes) -> dict:
    return put_array(doc, np.frombuffer(payload, np.uint8))


def get_array(doc: dict, ref):
    """The array behind a reference (``None`` for ``None``); numbers and lists are returned as arrays."""
    if ref is None:
        return None
    if isinstance(ref, dict) and 'ref' in ref:
        key = ref['ref']
        cache = doc.setdefault('_arrays', {})
        if key not in cache:
            entry = doc['data'][key]
            raw = zlib.decompress(base64.b64decode(entry['z']))
            cache[key] = np.frombuffer(raw, np.dtype(entry['dtype'])).reshape(entry['shape'])
        return cache[key]
    return np.asarray(ref)


def get_bytes(doc: dict, ref) -> bytes:
    a = get_array(doc, ref)
    return b'' if a is None else a.tobytes()


def used_refs(value, found=None) -> set:
    found = set() if found is None else found
    if isinstance(value, dict):
        if set(value) == {'ref'}:
            found.add(value['ref'])
        else:
            for v in value.values():
                used_refs(v, found)
    elif isinstance(value, list):
        for v in value:
            used_refs(v, found)
    return found


def public(doc: dict, *, prune=True) -> dict:
    """The document as it is written to a file: no run-time caches, and only the arrays still in use."""
    out = {k: v for k, v in doc.items() if not k.startswith('_')}
    if prune:
        keep = used_refs(out.get('items', []))
        out['data'] = {k: v for k, v in doc.get('data', {}).items() if k in keep}
    return out


def dumps(doc: dict) -> str:
    return json.dumps(public(doc), ensure_ascii=False, separators=(',', ':'), default=_json_default)


def _json_default(value):
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(f'Not JSON: {type(value).__name__}')


def loads(text: str) -> dict:
    doc = json.loads(text)
    if not isinstance(doc, dict) or doc.get('format') != FORMAT:
        raise ValueError('Not an SPM Studio figure')
    if int(doc.get('version', 1)) > VERSION:
        raise ValueError('This figure was made by a newer SPM Studio; update to open it')
    return normalise(doc)


def save(doc: dict, path) -> Path:
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(dumps(doc), encoding='utf-8')
    tmp.replace(path)
    return path


def load(path) -> dict:
    return loads(Path(path).read_text(encoding='utf-8'))


def snapshot(doc: dict) -> dict:
    """What undo keeps: the page and the objects (the arrays are shared, they never change once stored)."""
    return {'page': copy.deepcopy(doc['page']), 'items': copy.deepcopy(doc['items']), 'name': doc['name'],
            'preset': doc.get('preset', '')}


def restore(doc: dict, snap: dict):
    doc['page'] = copy.deepcopy(snap['page'])
    doc['items'] = copy.deepcopy(snap['items'])
    doc['name'] = snap['name']
    doc['preset'] = snap.get('preset', '')


def state_of(doc: dict, other: dict) -> dict:
    """The page and objects of ``other`` (another state of the same figure, read from a file) as something
    :func:`restore` can put into ``doc``.  The arrays ``other`` uses are brought into ``doc``; a reference whose
    name is already used for different data gets a new name."""
    data = doc.setdefault('data', {})
    mapping = {}
    for key, entry in (other.get('data') or {}).items():
        if data.get(key) == entry:
            mapping[key] = key
            continue
        same = next((k for k, v in data.items() if v == entry), None)
        if same is None:
            same = new_id(doc, 'd')
            data[same] = entry
        mapping[key] = same
    items = copy.deepcopy(other.get('items') or [])

    def rename(value):
        if isinstance(value, dict):
            if set(value) == {'ref'}:
                value['ref'] = mapping.get(value['ref'], value['ref'])
            else:
                for v in value.values():
                    rename(v)
        elif isinstance(value, list):
            for v in value:
                rename(v)
    rename(items)
    doc.pop('_ids', None)                       # ids are counted again, with the objects that came back
    return {'page': copy.deepcopy(other['page']), 'items': items, 'name': other.get('name') or doc.get('name'),
            'preset': other.get('preset', '')}


# ---------------------------------------------------------------------------------------------- paths in objects
def getp(obj, path: str, default=None):
    """``getp(plot, 'xaxis.ticks.direction')``."""
    cur = obj
    for part in path.split('.'):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def setp(obj, path: str, value):
    parts = path.split('.')
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = cur[part] = {}
        cur = nxt
    cur[parts[-1]] = value


# ---------------------------------------------------------------------------------------------- objects
def find(doc: dict, item_id: str):
    for item in doc['items']:
        if item['id'] == item_id:
            return item
    return None


def find_series(plot: dict, series_id: str):
    for s in plot.get('series', []):
        if s['id'] == series_id:
            return s
    return None


def find_sub(plot: dict, key: str, sub_id: str):
    for s in plot.get(key, []) or []:
        if s['id'] == sub_id:
            return s
    return None


def children(doc: dict, item_id: str) -> list:
    return [i for i in doc['items'] if i.get('parent') == item_id]


def descendants(doc: dict, item_id: str) -> list:
    out = []
    for child in children(doc, item_id):
        out.append(child)
        out.extend(descendants(doc, child['id']))
    return out


def add(doc: dict, item: dict, index=None) -> dict:
    kind = item['type']
    _fill(item, item_defaults(kind))
    if not item.get('id') or find(doc, item['id']) is not None:
        item['id'] = new_id(doc, kind[0])
    if index is None:
        doc['items'].append(item)
    else:
        doc['items'].insert(index, item)
    return item


def add_series(doc: dict, plot: dict, series: dict) -> dict:
    _fill(series, series_defaults(series.get('kind', 'line')))
    if not series.get('id'):
        series['id'] = new_id(doc, 's')
    plot['series'].append(series)
    return series


def remove(doc: dict, ids) -> list:
    """Remove objects and everything attached to them; returns the removed ids."""
    gone = set()
    for item_id in ids:
        gone.add(item_id)
        gone.update(c['id'] for c in descendants(doc, item_id))
    doc['items'] = [i for i in doc['items'] if i['id'] not in gone]
    return sorted(gone)


def bounds(item: dict) -> tuple:
    """``(x, y, w, h)`` in millimetres: the box of the object, before its rotation."""
    if 'pts' in item:
        pts = np.asarray(item['pts'], float)
        x0, y0 = pts.min(axis=0)
        x1, y1 = pts.max(axis=0)
        return float(x0), float(y0), float(x1 - x0), float(y1 - y0)
    return float(item['x']), float(item['y']), float(item['w']), float(item['h'])


def union(doc: dict, ids) -> tuple | None:
    boxes = [bounds(i) for i in doc['items'] if i['id'] in set(ids)]
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return x0, y0, x1 - x0, y1 - y0


def _map(item: dict, old: tuple, new: tuple):
    """Carry an object from the box ``old`` to the box ``new`` (both ``x, y, w, h``): position and size follow."""
    ox, oy, ow, oh = old
    nx, ny, nw, nh = new
    sx = nw / ow if ow else 1.0
    sy = nh / oh if oh else 1.0
    if 'pts' in item:
        item['pts'] = [[nx + (p[0] - ox) * sx, ny + (p[1] - oy) * sy] for p in item['pts']]
    else:
        item['x'] = nx + (item['x'] - ox) * sx
        item['y'] = ny + (item['y'] - oy) * sy
        item['w'] = max(0.2, item['w'] * sx)
        item['h'] = max(0.2, item['h'] * sy)
    if 'tip' in item:
        item['tip'] = [nx + (item['tip'][0] - ox) * sx, ny + (item['tip'][1] - oy) * sy]


def set_bounds(doc: dict, item: dict, x: float, y: float, w: float, h: float):
    """Give an object a new box; what is attached to it (insets, colour bars, notes, markers) follows."""
    old = bounds(item)
    new = (float(x), float(y), max(0.2, float(w)), max(0.2, float(h)))
    if 'pts' in item and len(item['pts']) == 1:
        new = (new[0], new[1], 0.0, 0.0)
    kids = descendants(doc, item['id'])
    _map(item, old, new)
    for kid in kids:
        _map(kid, old, new)


def move(doc: dict, ids, dx: float, dy: float):
    """Move objects (and what is attached to them) by ``dx, dy`` millimetres."""
    todo = {}
    for item_id in ids:
        item = find(doc, item_id)
        if item is None:
            continue
        todo[item_id] = item
        for kid in descendants(doc, item_id):
            todo[kid['id']] = kid
    for item in todo.values():
        if 'pts' in item:
            item['pts'] = [[p[0] + dx, p[1] + dy] for p in item['pts']]
        else:
            item['x'] += dx
            item['y'] += dy
        if 'tip' in item:
            item['tip'] = [item['tip'][0] + dx, item['tip'][1] + dy]


def restack(doc: dict, ids, how: str):
    """``how``: ``front``, ``back``, ``up`` or ``down``. Attached objects stay above their parent."""
    ids = [i for i in ids if find(doc, i) is not None]
    items = doc['items']
    chosen = [i for i in items if i['id'] in ids]
    rest = [i for i in items if i['id'] not in ids]
    if how == 'front':
        doc['items'] = rest + chosen
    elif how == 'back':
        doc['items'] = chosen + rest
    else:
        order = list(items)
        seq = range(len(order) - 2, -1, -1) if how == 'up' else range(1, len(order))
        for i in seq:
            j = i + 1 if how == 'up' else i - 1
            if order[i]['id'] in ids and order[j]['id'] not in ids:
                order[i], order[j] = order[j], order[i]
        doc['items'] = order
    _children_above(doc)


def _children_above(doc: dict):
    items = doc['items']
    index = {i['id']: n for n, i in enumerate(items)}
    for item in list(items):
        parent = item.get('parent')
        if parent and parent in index and index[item['id']] < index[parent]:
            items.remove(item)
            items.insert(items.index(find(doc, parent)) + 1, item)
            index = {i['id']: n for n, i in enumerate(items)}


def duplicate(doc: dict, ids, dx=4.0, dy=4.0) -> list:
    """Copies of the objects (with what is attached to them), shifted; returns the new top-level ids."""
    new_ids = []
    for item_id in ids:
        src = find(doc, item_id)
        if src is None or src.get('parent') in ids:
            continue
        mapping = {}
        for original in [src] + descendants(doc, item_id):
            clone = copy.deepcopy(original)
            clone['id'] = new_id(doc, clone['type'][0])
            mapping[original['id']] = clone['id']
            if clone['type'] == 'plot':
                renamed = {}
                for s in clone['series']:
                    renamed[s['id']] = s['id'] = new_id(doc, 's')
                for legend in clone['legends']:
                    legend['id'] = new_id(doc, 'g')
                    for entry in legend['entries']:
                        if entry.get('series') in renamed:
                            entry['series'] = renamed[entry['series']]
                for t in clone['texts']:
                    t['id'] = new_id(doc, 't')
                clone['_series_map'] = renamed
            if clone.get('parent') in mapping:
                clone['parent'] = mapping[clone['parent']]
            if clone['type'] == 'colorbar' and clone.get('parent'):
                parent = find(doc, clone['parent'])
                renamed = (parent or {}).get('_series_map', {})
                clone['series'] = renamed.get(clone.get('series'), clone.get('series'))
            doc['items'].append(clone)
        new_ids.append(mapping[item_id])
        move(doc, [mapping[item_id]], dx, dy)
    for item in doc['items']:
        item.pop('_series_map', None)
    return new_ids


def copy_items(doc: dict, ids) -> dict:
    """A small document holding copies of the objects and their arrays: the clipboard, or what another figure
    imports."""
    out = new_doc(doc.get('name', 'Figure'), doc['page']['w'], doc['page']['h'])
    wanted = []
    for item_id in ids:
        item = find(doc, item_id)
        if item is not None and item not in wanted:
            wanted.append(item)
            wanted.extend(k for k in descendants(doc, item_id) if k not in wanted)
    out['items'] = copy.deepcopy([i for i in doc['items'] if i in wanted])
    for key in used_refs(out['items']):
        out['data'][key] = doc['data'][key]
        if key in doc.get('_arrays', {}):
            out.setdefault('_arrays', {})[key] = doc['_arrays'][key]
    for item in out['items']:
        if item.get('parent') and find(out, item['parent']) is None:
            item['parent'] = ''
    return out


def paste_items(doc: dict, clip: dict, dx=0.0, dy=0.0) -> list:
    """Add the objects of ``clip`` (see :func:`copy_items`) to ``doc``; returns the new top-level ids."""
    clip = copy.deepcopy(public(clip, prune=False))
    remap = {}
    for key, entry in clip.get('data', {}).items():
        new_key = new_id(doc, 'd')
        doc['data'][new_key] = entry
        remap[key] = new_key

    def fix(value):
        if isinstance(value, dict):
            if set(value) == {'ref'}:
                value['ref'] = remap.get(value['ref'], value['ref'])
            else:
                for v in value.values():
                    fix(v)
        elif isinstance(value, list):
            for v in value:
                fix(v)
    ids = {}
    tops = []
    for item in clip['items']:
        fix(item)
        old = item['id']
        item['id'] = new_id(doc, item['type'][0])
        ids[old] = item['id']
        if item['type'] == 'plot':
            renamed = {}
            for s in item['series']:
                renamed[s['id']] = s['id'] = new_id(doc, 's')
            for legend in item['legends']:
                legend['id'] = new_id(doc, 'g')
                for entry in legend['entries']:
                    if entry.get('series') in renamed:
                        entry['series'] = renamed[entry['series']]
            for t in item['texts']:
                t['id'] = new_id(doc, 't')
            item['_series_map'] = renamed
    for item in clip['items']:
        if item.get('parent'):
            item['parent'] = ids.get(item['parent'], '')
        if item['type'] == 'colorbar' and item.get('parent'):
            parent = next((p for p in clip['items'] if p['id'] == item['parent']), None)
            item['series'] = (parent or {}).get('_series_map', {}).get(item.get('series'), item.get('series'))
        item['group'] = ''
        doc['items'].append(normalise_item(item))
        if not item.get('parent'):
            tops.append(item['id'])
    for item in doc['items']:
        item.pop('_series_map', None)
    if dx or dy:
        move(doc, tops, dx, dy)
    return tops


def normalise_item(item: dict) -> dict:
    return _fill(item, item_defaults(item['type']))


def group(doc: dict, ids) -> str:
    name = new_id(doc, 'G')
    for item in doc['items']:
        if item['id'] in ids:
            item['group'] = name
    return name


def ungroup(doc: dict, ids):
    groups = {i.get('group') for i in doc['items'] if i['id'] in ids and i.get('group')}
    for item in doc['items']:
        if item.get('group') in groups:
            item['group'] = ''


def group_members(doc: dict, item_id: str) -> list:
    item = find(doc, item_id)
    if item is None or not item.get('group'):
        return [item_id]
    return [i['id'] for i in doc['items'] if i.get('group') == item['group']]


def attach(doc: dict, item: dict, parent_id: str):
    """Attach an object to another (it then moves and scales with it), or free it with ``''``."""
    if parent_id and (parent_id == item['id'] or parent_id in {d['id'] for d in descendants(doc, item['id'])}):
        raise ValueError('An object cannot be attached to itself')
    item['parent'] = parent_id or ''
    if parent_id:
        _children_above(doc)


def relative(doc: dict, item: dict) -> tuple | None:
    """Where an attached object sits in its parent's box, as fractions ``(x, y, w, h)`` from the top left."""
    parent = find(doc, item.get('parent', ''))
    if parent is None:
        return None
    px, py, pw, ph = bounds(parent)
    x, y, w, h = bounds(item)
    return ((x - px) / pw if pw else 0.0, (y - py) / ph if ph else 0.0, w / pw if pw else 0.0, h / ph if ph else 0.0)


def set_relative(doc: dict, item: dict, fx: float, fy: float, fw: float, fh: float):
    parent = find(doc, item.get('parent', ''))
    if parent is None:
        return
    px, py, pw, ph = bounds(parent)
    set_bounds(doc, item, px + fx * pw, py + fy * ph, fw * pw, fh * ph)


def align(doc: dict, ids, how: str, *, to_page=False):
    """``how``: left, hcenter, right, top, vcenter, bottom, hspace (equal gaps left to right), vspace."""
    items = [find(doc, i) for i in ids]
    items = [i for i in items if i is not None and i.get('parent') not in ids]
    if not items:
        return
    boxes = {i['id']: bounds(i) for i in items}
    if to_page or len(items) == 1:
        ref = (0.0, 0.0, doc['page']['w'], doc['page']['h'])
    else:
        ref = union(doc, [i['id'] for i in items])
    if how in ('hspace', 'vspace'):
        if len(items) < 3:
            return
        axis = 0 if how == 'hspace' else 1
        order = sorted(items, key=lambda i: boxes[i['id']][axis])
        first, last = boxes[order[0]['id']], boxes[order[-1]['id']]
        total = sum(boxes[i['id']][axis + 2] for i in order)
        gap = ((last[axis] + last[axis + 2]) - first[axis] - total) / (len(order) - 1)
        cursor = first[axis]
        for item in order:
            box = boxes[item['id']]
            delta = cursor - box[axis]
            move(doc, [item['id']], delta if axis == 0 else 0.0, delta if axis == 1 else 0.0)
            cursor += box[axis + 2] + gap
        return
    for item in items:
        x, y, w, h = boxes[item['id']]
        dx = dy = 0.0
        if how == 'left':
            dx = ref[0] - x
        elif how == 'right':
            dx = ref[0] + ref[2] - (x + w)
        elif how == 'hcenter':
            dx = ref[0] + ref[2] / 2 - (x + w / 2)
        elif how == 'top':
            dy = ref[1] - y
        elif how == 'bottom':
            dy = ref[1] + ref[3] - (y + h)
        elif how == 'vcenter':
            dy = ref[1] + ref[3] / 2 - (y + h / 2)
        move(doc, [item['id']], dx, dy)


def panel_letters(doc: dict, *, style='a', bold=True, size=11.0, restart=True) -> list:
    """Put a letter at the top left of every plot and scan, in reading order; existing letters are replaced."""
    if restart:
        doc['items'] = [i for i in doc['items'] if not (i['type'] == 'text' and i.get('role') == 'panel-letter')]
    panels = [i for i in doc['items'] if i['type'] in ('plot', 'scan') and not i.get('parent') and not i.get('hidden')]
    panels.sort(key=lambda i: (round(i['y'] / 15.0), i['x']))
    made = []
    for n, panel in enumerate(panels):
        letter = chr(ord('a') + n % 26)
        text = {'a': letter, 'A': letter.upper(), '(a)': f'({letter})', 'a)': f'{letter})'}.get(style, letter)
        left = 9.0 if panel['type'] == 'plot' else 0.0
        item = add(doc, {'type': 'text', 'role': 'panel-letter', 'name': f'Letter {text}', 'text': text,
                         'bold': bool(bold), 'size': float(size), 'x': panel['x'] - left,
                         'y': panel['y'] - size * 0.42 - 1.2, 'w': size * 0.9, 'h': size * 0.42})
        made.append(item['id'])
    return made


def describe(item: dict) -> str:
    """A short name for lists: the object's own name, else its type."""
    name = str(item.get('name') or '').strip()
    if item['type'] == 'text' and not name.startswith('Letter'):
        text = ' '.join(str(item.get('text', '')).split())
        if text:
            return text[:28]
    if item['type'] == 'plot':
        title = str(getp(item, 'title.text', '') or '').strip()
        return title[:28] or name or 'Plot'
    return name or TYPE_NAMES.get(item['type'], item['type'])


def color_alpha(value: str, default='#000000') -> tuple:
    """``'#rrggbb'`` or ``'#rrggbbaa'`` → ``(r, g, b, a)`` in 0..1; ``'none'`` or empty → transparent."""
    text = str(value or '').strip().lower()
    if text in ('', 'none', 'transparent'):
        return 0.0, 0.0, 0.0, 0.0
    if not text.startswith('#') or len(text) not in (7, 9):
        text = default
    try:
        r, g, b = (int(text[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        a = int(text[7:9], 16) / 255.0 if len(text) == 9 else 1.0
    except ValueError:
        return 0.0, 0.0, 0.0, 1.0
    return r, g, b, a


def to_hex(rgba) -> str:
    """Matplotlib colour (name, tuple …) → ``'#rrggbb'`` (``'#rrggbbaa'`` when not opaque, ``'none'`` when clear)."""
    try:
        from matplotlib.colors import to_rgba
        r, g, b, a = to_rgba(rgba)
    except Exception:
        return '#000000'
    if a <= 0:
        return 'none'
    text = '#{:02x}{:02x}{:02x}'.format(*(int(round(max(0.0, min(1.0, v)) * 255)) for v in (r, g, b)))
    return text if a >= 0.999 else text + '{:02x}'.format(int(round(a * 255)))
