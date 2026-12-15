"""Putting things on a page: scans, pictures, other figures, colour bars, insets — and keeping a layout tidy when
a preset changes the size of the text.

Everything here works on a document (see :mod:`model`); nothing opens a window.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF

from . import model, paint, presets
from .panels import PanelCache

MM = model.PT_PER_MM
GAP = 8.0                     # millimetres between what is already on the page and what is added
PICTURE_TYPES = ('.svg', '.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff', '.pdf')


# ---------------------------------------------------------------------------------------------- extents
def extent_mm(doc: dict, item: dict, cache: PanelCache) -> tuple:
    """Everything an object draws — ``(x0, y0, x1, y1)`` in millimetres on the page."""
    r = paint.extent(doc, item, cache)
    return r.left() / MM, r.top() / MM, r.right() / MM, r.bottom() / MM


def cluster_extent(doc: dict, item: dict, cache: PanelCache) -> tuple:
    """The extent of a plot together with its colour bars and insets."""
    boxes = [extent_mm(doc, item, cache)]
    for kid in model.descendants(doc, item['id']):
        if kid['type'] in ('plot', 'colorbar') and not kid.get('hidden'):
            boxes.append(extent_mm(doc, kid, cache))
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def content_extent(doc: dict, cache: PanelCache | None = None) -> tuple | None:
    """What is drawn on the whole page, ``(x0, y0, x1, y1)`` in millimetres."""
    cache = cache or PanelCache()
    total = None
    for item in doc['items']:
        if item.get('hidden'):
            continue
        r = paint.extent(doc, item, cache)
        if item.get('rot'):
            from PySide6.QtGui import QTransform
            c = paint.rect_pt(item).center()
            r = QTransform().translate(c.x(), c.y()).rotate(float(item['rot'])).translate(-c.x(), -c.y()).mapRect(r)
        total = r if total is None else total.united(r)
    if total is None:
        return None
    return total.left() / MM, total.top() / MM, total.right() / MM, total.bottom() / MM


def cells(doc: dict, cache: PanelCache) -> dict:
    """``{id: extent}`` of every plot that stands on the page by itself: the room each one takes now."""
    return {i['id']: cluster_extent(doc, i, cache) for i in doc['items']
            if i['type'] == 'plot' and not i.get('parent') and not i.get('hidden')}


def refit(doc: dict, before: dict, cache: PanelCache | None = None, rounds=3):
    """Resize the axes so that every plot takes the room it took ``before`` (see :func:`cells`).

    Larger text makes the labels reach further out; rather than letting them run into the neighbours, the axes
    give the room back. Smaller text does the reverse. What sticks out whatever the size of the axes (a title
    longer than its plot) is left alone, and no plot is made smaller than half of what it was."""
    cache = cache or PanelCache()
    start = {i: model.bounds(model.find(doc, i)) for i in before if model.find(doc, i) is not None}
    frozen = {i: set() for i in start}

    def overflow(item, old):
        now = cluster_extent(doc, item, cache)
        return {'left': old[0] - now[0], 'top': old[1] - now[1], 'right': now[2] - old[2], 'bottom': now[3] - old[3]}

    def resize(item, give):
        """Move the four sides of the axes inwards by ``give`` (outwards when negative)."""
        x, y, w, h = model.bounds(item)
        _x0, _y0, w0, h0 = start[item['id']]
        new_w = max(0.5 * w0, w - give['left'] - give['right'])
        new_h = max(0.5 * h0, h - give['top'] - give['bottom'])
        new_x = x + (give['left'] if w - give['left'] - give['right'] >= 0.5 * w0 else 0.0)
        new_y = y + (give['top'] if h - give['top'] - give['bottom'] >= 0.5 * h0 else 0.0)
        if item.get('aspect') not in (None, 'auto') and w > 0 and h > 0:
            scale = min(new_w / w, new_h / h)
            new_x += (new_w - w * scale) / 2
            new_y += (new_h - h * scale) / 2
            new_w, new_h = w * scale, h * scale
        model.set_bounds(doc, item, new_x, new_y, new_w, new_h)

    for _ in range(rounds):
        moved = False
        for item_id, old in before.items():
            item = model.find(doc, item_id)
            if item is None:
                continue
            out = overflow(item, old)
            give = {side: (0.0 if side in frozen[item_id] else value) for side, value in out.items()}
            if max(abs(v) for v in give.values()) < 0.05:
                continue
            resize(item, give)
            moved = True
            after = overflow(item, old)
            back = {side: 0.0 for side in give}
            for side, value in give.items():
                # a side that sticks out just as much with smaller axes does not depend on them: give the room back
                if value > 0.3 and after[side] > 0.7 * value:
                    back[side] = -value
                    frozen[item_id].add(side)
            if any(back.values()):
                resize(item, back)
        if not moved:
            break


def apply_preset(doc: dict, preset: dict, ids=None, cache: PanelCache | None = None):
    """Give a figure the look of a preset and keep its layout: each plot keeps the room it had."""
    cache = cache or PanelCache()
    before = cells(doc, cache)
    presets.apply(doc, preset, ids)
    refit(doc, before, cache)
    return doc


def fit_page(doc: dict, cache: PanelCache | None = None, margin=4.0):
    """Shrink or grow the page to what is drawn, with a margin all round."""
    box = content_extent(doc, cache)
    if box is None:
        return
    x0, y0, x1, y1 = box
    model.move(doc, [i['id'] for i in doc['items'] if not i.get('parent')], margin - x0, margin - y0)
    doc['page']['w'] = round(max(20.0, x1 - x0 + 2 * margin), 2)
    doc['page']['h'] = round(max(20.0, y1 - y0 + 2 * margin), 2)


def grow_page(doc: dict, cache: PanelCache | None = None, margin=4.0):
    """Make the page large enough for everything on it (never smaller)."""
    box = content_extent(doc, cache)
    if box is None:
        return
    doc['page']['w'] = round(max(doc['page']['w'], box[2] + margin), 2)
    doc['page']['h'] = round(max(doc['page']['h'], box[3] + margin), 2)


def free_spot(doc: dict, width: float, height: float, cache: PanelCache | None = None, margin=6.0) -> tuple:
    """Where a new object of this size goes: beside what is there when the page has room, else below."""
    box = content_extent(doc, cache)
    if box is None:
        return margin, margin
    page = doc['page']
    if box[2] + GAP + width + margin <= page['w']:
        return box[2] + GAP, max(margin, box[1])
    return max(margin, box[0]), box[3] + GAP


def place(doc: dict, ids, cache: PanelCache | None = None, margin=6.0):
    """Move freshly added objects to a free spot and enlarge the page when they do not fit."""
    cache = cache or PanelCache()
    ids = [i for i in ids if model.find(doc, i) is not None]
    if not ids:
        return
    members = set(ids)
    for i in ids:
        members.update(k['id'] for k in model.descendants(doc, i))
    others = {**doc, 'items': [i for i in doc['items'] if i['id'] not in members]}
    mine = {**doc, 'items': [i for i in doc['items'] if i['id'] in members]}
    box = content_extent(mine, cache)
    if box is None:
        return
    x, y = free_spot(others, box[2] - box[0], box[3] - box[1], cache, margin)
    model.move(doc, ids, x - box[0], y - box[1])
    grow_page(doc, cache, margin)


def _panel_box(doc: dict, item: dict, cache: PanelCache) -> tuple:
    return cluster_extent(doc, item, cache) if item['type'] == 'plot' else extent_mm(doc, item, cache)


def reading_order(items) -> list:
    """Left to right, then top to bottom (rows are told apart by more than half a panel height)."""
    items = sorted(items, key=lambda i: model.bounds(i)[1])
    rows, current = [], []
    for item in items:
        y, h = model.bounds(item)[1], model.bounds(item)[3]
        if current and y > model.bounds(current[0])[1] + 0.5 * model.bounds(current[0])[3]:
            rows.append(current)
            current = []
        current.append(item)
    if current:
        rows.append(current)
    return [i for row in rows for i in sorted(row, key=lambda i: model.bounds(i)[0])]


def arrange(doc: dict, ids, columns: int, cache: PanelCache | None = None, *, same_size=False, gap=5.0,
            margin=4.0, order=None, width=None, text='scale', min_text=5.0) -> list:
    """Lay plots, scans and pictures out in rows and columns, like the panels of a paper figure.

    Every panel keeps its size (or, with ``same_size``, all plots take the size of the first one); the axes of a
    column are aligned on their left edge and those of a row on their top edge, the labels never overlap, and
    the page is fitted to the result. With ``width`` (millimetres) the panels are scaled until the page has that
    width: with their text and lines (``text='scale'``, never below ``min_text`` points) or only their boxes
    (``text='keep'``). Returns the ids in the order they were placed."""
    cache = cache or PanelCache()
    if width:
        placed = arrange(doc, ids, columns, cache, same_size=same_size, gap=gap, margin=margin, order=order)
        count = max(1, min(int(columns), len(placed)))
        for _ in range(4):
            if abs(doc['page']['w'] - float(width)) < 0.3:
                break
            if text == 'scale':
                fixed = 2 * margin + (count - 1) * gap          # everything else grows and shrinks together
            else:
                boxes = sum(max(model.bounds(model.find(doc, i))[2] for i in placed[col::count]) for col in range(count))
                fixed = doc['page']['w'] - boxes                # labels keep their size: only the boxes give way
            factor = max(0.1, (float(width) - fixed) / max(1e-6, doc['page']['w'] - fixed))
            for item_id in placed:
                item = model.find(doc, item_id)
                if text == 'scale':
                    scale_panel(doc, item, factor, min_text=min_text)
                else:
                    x, y, w, h = model.bounds(item)
                    model.set_bounds(doc, item, x, y, max(8.0, w * factor), max(8.0, h * factor))
            arrange(doc, ids, columns, cache, gap=gap, margin=margin, order=placed)
        return placed
    items = [model.find(doc, i) for i in (order or ids)]
    items = [i for i in items if i is not None and not i.get('parent') and i['type'] in ('plot', 'scan', 'picture')]
    if not items:
        return []
    if order is None:
        items = reading_order(items)
    columns = max(1, min(int(columns), len(items)))
    if same_size:
        plots = [i for i in items if i['type'] == 'plot']
        if plots:
            w, h = plots[0]['w'], plots[0]['h']
            for item in plots[1:]:
                model.set_bounds(doc, item, item['x'], item['y'], w, h)
    # around each box: how far its labels reach on every side
    reach = []
    for item in items:
        x, y, w, h = model.bounds(item)
        x0, y0, x1, y1 = _panel_box(doc, item, cache)
        reach.append((x - x0, y - y0, x1 - x, y1 - y))          # left, top, right part (box + labels), bottom part
    rows = [list(range(n, min(n + columns, len(items)))) for n in range(0, len(items), columns)]
    lefts = [max(reach[n][0] for row in rows for c, n in enumerate(row) if c == col) for col in range(columns)]
    rights = [max(reach[n][2] for row in rows for c, n in enumerate(row) if c == col) for col in range(columns)]
    y = margin
    for row in rows:
        top = max(reach[n][1] for n in row)
        bottom = max(reach[n][3] for n in row)
        x = margin
        for col, n in enumerate(row):
            item = items[n]
            bx, by, _w, _h = model.bounds(item)
            model.move(doc, [item['id']], x + lefts[col] - bx, y + top - by)
            x += lefts[col] + rights[col] + gap
        y += top + bottom + gap
    letters = [i for i in doc['items'] if i['type'] == 'text' and i.get('role') == 'panel-letter']
    if letters:
        letter_panels(doc, cache, style=_letter_style(letters[0]), size=letters[0].get('size', 11.0),
                      bold=bool(letters[0].get('bold', True)), order=[i['id'] for i in items])
    fit_page(doc, cache, margin)
    return [i['id'] for i in items]


FONT_KEYS = {'plot': ('title.size', 'xaxis.label.size', 'xaxis.ticks.size', 'yaxis.label.size', 'yaxis.ticks.size',
                      'y2axis.label.size', 'y2axis.ticks.size'),
             'colorbar': ('label.size', 'ticks.size'), 'scan': ('font_size',), 'text': ('size',), 'callout': ('size',),
             'marker': ('label_size',)}
_TICK = ('length', 'width', 'pad', 'minor_length', 'minor_width')
STROKE_KEYS = {'plot': tuple(f'{axis}.ticks.{key}' for axis in ('xaxis', 'yaxis', 'y2axis') for key in _TICK) +
               ('xaxis.label.pad', 'yaxis.label.pad', 'y2axis.label.pad', 'title.pad', 'frame.width', 'grid.width'),
               'colorbar': tuple(f'ticks.{key}' for key in _TICK) + ('label.pad', 'outline'), 'scan': ('frame_width',),
               'text': ('edge_width', 'pad', 'radius'), 'callout': ('edge_width', 'pad', 'radius', 'head'),
               'rect': ('edge_width', 'radius'), 'ellipse': ('edge_width',), 'line': ('width', 'head'),
               'curve': ('width', 'head'), 'marker': ('size', 'edge_width')}
SERIES_STROKES = {'line': ('width', 'msize', 'mewidth'), 'errorbar': ('width', 'msize', 'mewidth', 'ewidth', 'capsize'),
                  'scatter': ('ewidth',), 'bar': ('ewidth',), 'fill': ('ewidth',), 'stairs': ('ewidth',)}


def scale_sizes(item: dict, factor: float, min_text=0.0):
    """Multiply the text sizes, line widths and marker sizes of one object (not its box)."""
    def scale(target, path, floor=0.0):
        value = model.getp(target, path)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            model.setp(target, path, round(max(floor, float(value) * factor), 3))
    kind = item['type']
    for path in FONT_KEYS.get(kind, ()):
        if model.getp(item, path.rpartition('.')[0] or path) is not None:
            scale(item, path, min_text)
    for path in STROKE_KEYS.get(kind, ()):
        if model.getp(item, path.rpartition('.')[0] or path) is not None:
            scale(item, path)
    if kind != 'plot':
        return
    for series in item['series']:
        for key in SERIES_STROKES.get(series.get('kind'), ()):
            scale(series, key)
        if series.get('kind') == 'scatter' and isinstance(series.get('size'), (int, float)):
            series['size'] = round(float(series['size']) * factor * factor, 3)
    for legend in item['legends']:
        scale(legend, 'size', min_text)
        scale(legend, 'title_size', min_text)
        scale(legend, 'edge_width')
    for note in item['texts']:
        scale(note, 'size', min_text)
        scale(note, 'edge_width')
        scale(note, 'pad')


def scale_panel(doc: dict, item: dict, factor: float, *, min_text=0.0):
    """Scale an object and everything attached to it as one drawing: boxes, text, lines and markers."""
    x, y, w, h = model.bounds(item)
    targets = [item] + model.descendants(doc, item['id'])
    model.set_bounds(doc, item, x, y, w * factor, h * factor)
    for target in targets:
        scale_sizes(target, factor, min_text)


def _letter_style(letter: dict) -> str:
    text = str(letter.get('text', 'a'))
    return '(a)' if text.startswith('(') else ('a)' if text.endswith(')') else ('A' if text.isupper() else 'a'))


def remove_letters(doc: dict):
    doc['items'] = [i for i in doc['items'] if not (i['type'] == 'text' and i.get('role') == 'panel-letter')]


def letter_panels(doc: dict, cache: PanelCache | None = None, *, style='a', size=11.0, bold=True, order=None) -> list:
    """a, b, c … at the top-left corner of every plot and scan that stands on the page; replaces the letters
    that are there. The letter sits beside the title line, left of the axes, where the script puts it too."""
    cache = cache or PanelCache()
    remove_letters(doc)
    if order is not None:
        panels = [model.find(doc, i) for i in order]
        panels = [i for i in panels if i is not None and i['type'] in ('plot', 'scan')]
    else:
        panels = reading_order([i for i in doc['items'] if i['type'] in ('plot', 'scan') and not i.get('parent')
                                and not i.get('hidden')])
    made = []
    for n, panel in enumerate(panels):
        letter = chr(ord('a') + n % 26)
        text = {'a': letter, 'A': letter.upper(), '(a)': f'({letter})', 'a)': f'{letter})'}.get(style, letter)
        item = model.item_defaults('text')
        item.update(role='panel-letter', name=f'Letter {text}', text=text, bold=bool(bold), size=float(size))
        item['w'], item['h'] = paint.text_size(item)
        x0, y0, _x1, _y1 = _panel_box(doc, panel, cache)
        px, py, _pw, _ph = model.bounds(panel)
        item['x'] = min(x0, px - item['w'] - 1.0) if panel['type'] == 'plot' else px
        item['y'] = py - item['h'] - 0.6
        if panel['type'] == 'scan' and str(panel.get('title') or '').strip() and panel.get('colorbar') == 'none':
            item['x'] = px - item['w'] - 1.0
        model.add(doc, item)
        made.append(item['id'])
    return made


# ---------------------------------------------------------------------------------------------- scans
def add_scan(doc: dict, data, size_nm, *, channel='Z', unit='m', style=None, title='', source='', width=55.0,
             position=None, cache: PanelCache | None = None) -> dict:
    """Add an SPM image: ``data`` is the 2-D array (row 0 at the top), ``size_nm`` its width and height.

    ``style`` is the display of the viewer (an ``ImageStyle`` or a dictionary with colormap, range_mode, low,
    high, gamma); the colour table is stored in the figure, so it looks the same on another computer."""
    array = np.asarray(data, dtype=np.float32)
    if array.ndim != 2 or array.size == 0:
        raise ValueError('A scan must be a 2-D array')
    info = _style_dict(style)
    try:
        ratio = float(size_nm[1]) / float(size_nm[0])
    except (TypeError, ValueError, ZeroDivisionError, IndexError):
        size_nm, ratio = [0.0, 0.0], array.shape[0] / array.shape[1]
    if not np.isfinite(ratio) or ratio <= 0:
        ratio = array.shape[0] / array.shape[1]
    item = model.item_defaults('scan')
    item.update(name=str(channel) or 'Scan', data=model.put_array(doc, array),
                size_nm=[float(size_nm[0]), float(size_nm[1])], channel=str(channel), unit=str(unit or ''),
                source=str(source or ''), style=info, title=str(title or ''), w=float(width), h=float(width) * ratio)
    item['scale_bar'] = bool(getattr(style, 'scale_bar', True)) and float(size_nm[0]) > 0
    if not bool(getattr(style, 'colorbar', True)):
        item['colorbar'] = 'none'
    try:
        from spm_studio.core import display
        item['lut'] = model.put_array(doc, display.lut(info['colormap']))
    except Exception:
        info['colormap'] = 'gray'
    model.add(doc, item)
    if position is None:
        place(doc, [item['id']], cache)
    else:
        model.move(doc, [item['id']], position[0] - item['x'], position[1] - item['y'])
    return item


def _style_dict(style) -> dict:
    if style is None:
        return dict(model.SCAN_DEFAULTS['style'])
    if isinstance(style, dict):
        got = style
    else:
        got = {k: getattr(style, k) for k in ('colormap', 'range_mode', 'low', 'high', 'gamma') if hasattr(style, k)}
    base = dict(model.SCAN_DEFAULTS['style'])
    for key in base:
        if key in got and got[key] is not None:
            base[key] = str(got[key]) if key in ('colormap', 'range_mode') else float(got[key])
    return base


def scan_channels(scan) -> list:
    """``[(label, channel name, trace)]`` of every image of an opened scan file."""
    out = []
    for name, channel in scan.channels.items():
        for trace in channel.traces:
            out.append((f'{name} · {trace}' if len(channel.traces) > 1 else name, name, trace))
    return out


def add_scan_channel(doc: dict, scan, channel: str, trace='forward', *, style=None, cache=None, **options) -> dict:
    """Add one channel of an opened scan file (its raw data, shown with ``style``)."""
    ch = scan.channels[channel]
    if trace not in ch.traces:
        trace = next(iter(ch.traces))
    size = ch.geometry.size_m
    size_nm = [size[0] * 1e9, size[1] * 1e9] if size else [0.0, 0.0]
    return add_scan(doc, ch.traces[trace], size_nm, channel=channel, unit=ch.unit, style=style,
                    source=str(scan.path), cache=cache, **options)


# ---------------------------------------------------------------------------------------------- pictures
def add_picture(doc: dict, path, *, width=None, cache: PanelCache | None = None) -> dict:
    """Add a picture file (SVG, PNG, JPG, TIFF, BMP, or the first page of a PDF) as one object."""
    from PySide6.QtGui import QImage
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in PICTURE_TYPES:
        raise ValueError(f'{path.name}: pictures are SVG, PNG, JPG, TIFF, BMP or PDF files')
    kind = 'svg' if suffix == '.svg' else 'png'
    if suffix == '.svg':
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        payload = path.read_bytes()
        renderer = QSvgRenderer(QByteArray(payload))
        if not renderer.isValid():
            raise ValueError(f'{path.name} is not a readable SVG file')
        size = renderer.defaultSize()
        w_mm, h_mm = size.width() / 96.0 * 25.4, size.height() / 96.0 * 25.4
    else:
        if suffix == '.pdf':
            image = _pdf_page(path)
        else:
            image = QImage(str(path))
        if image.isNull():
            raise ValueError(f'{path.name} could not be read as a picture')
        dpm = image.dotsPerMeterX()
        dpi = dpm * 0.0254 if dpm > 0 else 96.0
        if suffix == '.pdf':
            dpi = 300.0
        elif not 50.0 <= dpi <= 2400.0:
            dpi = 96.0
        w_mm, h_mm = image.width() / dpi * 25.4, image.height() / dpi * 25.4
        if suffix in ('.png', '.jpg', '.jpeg'):
            payload = path.read_bytes()
            kind = 'png' if suffix == '.png' else 'jpg'
        else:
            from PySide6.QtCore import QBuffer, QIODevice
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer, 'PNG')
            payload = bytes(buffer.data())
    if w_mm <= 0 or h_mm <= 0:
        raise ValueError(f'{path.name} has no size')
    limit = float(width) if width else min(max(40.0, doc['page']['w'] * 0.6), 120.0)
    if width or w_mm > limit:
        h_mm *= limit / w_mm
        w_mm = limit
    item = model.item_defaults('picture')
    item.update(name=path.stem[:40], data=model.put_bytes(doc, payload), kind=kind, w=w_mm, h=h_mm, source=str(path))
    model.add(doc, item)
    place(doc, [item['id']], cache)
    return item


def _pdf_page(path: Path):
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage
    try:
        from PySide6.QtPdf import QPdfDocument
    except ImportError as error:                       # pragma: no cover - QtPdf ships with PySide6
        raise ValueError('PDF pictures need the QtPdf module of PySide6') from error
    document = QPdfDocument()
    document.load(str(path))
    if document.pageCount() < 1:
        return QImage()
    points = document.pagePointSize(0)
    size = QSize(max(1, int(points.width() / 72.0 * 300.0)), max(1, int(points.height() / 72.0 * 300.0)))
    image = document.render(0, size)
    if image.isNull():
        return image
    white = QImage(image.size(), QImage.Format.Format_RGB32)
    white.fill(0xffffffff)
    from PySide6.QtGui import QPainter
    p = QPainter(white)
    p.drawImage(0, 0, image)
    p.end()
    white.setDotsPerMeterX(int(300 / 0.0254))
    white.setDotsPerMeterY(int(300 / 0.0254))
    return white


# ---------------------------------------------------------------------------------------------- other figures
def add_figure(doc: dict, other: dict, *, cache: PanelCache | None = None, letters=False) -> list:
    """Bring every object of another figure onto this page (plots stay editable); returns the new top-level ids."""
    keep = [i['id'] for i in other['items'] if letters or not (i['type'] == 'text' and i.get('role') == 'panel-letter')]
    clip = model.copy_items(other, keep)
    made = model.paste_items(doc, clip)
    place(doc, made, cache)
    return made


def add_file(doc: dict, path, *, cache: PanelCache | None = None) -> list:
    """Add a file to the page: a figure (``.spmfig``) with its editable plots, or a picture. Returns new ids."""
    path = Path(path)
    if path.suffix.lower() == model.SUFFIX:
        return add_figure(doc, model.load(path), cache=cache)
    sibling = path.with_suffix(model.SUFFIX)
    if sibling.is_file() and path.suffix.lower() in ('.svg', '.pdf', '.png', '.jpg', '.jpeg'):
        return add_figure(doc, model.load(sibling), cache=cache)
    return [add_picture(doc, path, cache=cache)['id']]


def combine(paths, name='Figure') -> dict:
    """One page with the content of several figure files side by side, each still editable."""
    cache = PanelCache()
    doc = None
    for path in paths:
        path = Path(path)
        if doc is None and path.suffix.lower() == model.SUFFIX:
            doc = model.load(path)
            doc['name'] = name
            continue
        if doc is None:
            doc = model.new_doc(name, 180.0, 120.0)
        add_file(doc, path, cache=cache)
    return doc or model.new_doc(name)


# ---------------------------------------------------------------------------------------------- colour bars, insets
def add_colorbar(doc: dict, plot: dict, series_id: str, *, side='right') -> dict | None:
    """A colour bar for an image or for coloured points, attached to its plot."""
    series = model.find_series(plot, series_id)
    if series is None:
        return None
    for item in doc['items']:
        if item['type'] == 'colorbar' and item.get('parent') == plot['id'] and item.get('series') == series_id:
            item['hidden'] = False
            return item
    x, y, w, h = model.bounds(plot)
    bar = model.item_defaults('colorbar')
    bar.update(series=series_id, family=plot.get('family') or bar['family'])
    bar['ticks']['size'] = plot['xaxis']['ticks']['size']
    bar['label']['size'] = plot['xaxis']['label']['size']
    if side == 'right':
        bar.update(orient='v', x=x + w + 2.5, y=y, w=3.0, h=h)
    else:
        bar.update(orient='h', x=x, y=y + h + 9.0, w=w, h=3.0)
    model.add(doc, bar)
    model.attach(doc, bar, plot['id'])
    return bar


def make_inset(doc: dict, item: dict, host: dict, *, box=(0.52, 0.08, 0.42, 0.40), cache: PanelCache | None = None):
    """Place a plot, a scan or a picture inside another plot (it then follows that plot)."""
    if item['id'] == host['id']:
        raise ValueError('A plot cannot be an inset of itself')
    for kid in model.descendants(doc, item['id']):
        if kid['type'] == 'colorbar':
            kid['hidden'] = True
    model.attach(doc, item, host['id'])
    if item['type'] == 'scan':
        item['colorbar'] = 'none'                      # an inset shows the image; its numbers do not fit
    fx, fy, fw, fh = box
    if item['type'] in ('scan', 'picture') or item.get('aspect') not in (None, 'auto'):
        hx, hy, hw, hh = model.bounds(host)
        ratio = item['h'] / item['w'] if item['w'] else 1.0
        fh = fw * hw * ratio / hh if hh else fh
        if fh > 0.6:
            fw, fh = fw * 0.6 / fh, 0.6
    model.set_relative(doc, item, fx, fy, fw, fh)
    if item['type'] == 'plot':
        _compact(item)
    letters = [i for i in doc['items'] if i['type'] == 'text' and i.get('role') == 'panel-letter']
    if letters:                                        # one panel fewer stands on the page: letter them again
        letter_panels(doc, cache, style=_letter_style(letters[0]), size=letters[0].get('size', 11.0),
                      bold=bool(letters[0].get('bold', True)))


def _compact(plot: dict):
    """Inset text is a little smaller than the text of the plot around it."""
    for axis in ('xaxis', 'yaxis', 'y2axis'):
        spec = plot.get(axis)
        if spec:
            spec['label']['size'] = min(spec['label']['size'], 8.0)
            spec['ticks']['size'] = min(spec['ticks']['size'], 7.0)
            spec['ticks']['count'] = spec['ticks'].get('count') or 4
    plot['title']['size'] = min(plot['title']['size'], 8.5)
    for legend in plot['legends']:
        legend['size'] = min(legend['size'], 7.0)


def release(doc: dict, item: dict):
    """Free an inset or any attached object: it stays where it is and no longer follows its parent."""
    item['parent'] = ''
    for kid in model.descendants(doc, item['id']):
        if kid['type'] == 'colorbar':
            kid['hidden'] = False
