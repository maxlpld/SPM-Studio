"""Draws every object of a figure document with ``QPainter`` and exports documents.

The canvas of the editor and the exported files call the same functions, so a file is what was on the screen.
Painter units are points (1/72 inch), the origin at the top left of the page.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen,
                           QPolygonF)

from . import model
from .panels import PanelCache

MM = model.PT_PER_MM
SCAN_DPI = 600.0                                # scans are drawn in the units of a 600 dpi export, like Export
PEN_STYLES = {'-': Qt.PenStyle.SolidLine, '--': Qt.PenStyle.DashLine, '-.': Qt.PenStyle.DashDotLine,
              ':': Qt.PenStyle.DotLine, 'none': Qt.PenStyle.NoPen}
MARKER_SHAPES = ('o', 's', '^', 'v', 'D', '+', 'x', '*', 'ring', 'pin')
LINE_ENDS = ('none', 'arrow', 'open', 'dot', 'bar')
_IMAGES: dict = {}
_MATH: dict = {}


def qcolor(value, alpha=1.0) -> QColor:
    r, g, b, a = model.color_alpha(value)
    color = QColor()
    color.setRgbF(r, g, b, max(0.0, min(1.0, a * float(alpha))))
    return color


def is_clear(value) -> bool:
    return model.color_alpha(value)[3] <= 0.0


def pen_for(color, width, style='-', alpha=1.0, cap=Qt.PenCapStyle.FlatCap) -> QPen:
    if is_clear(color) or style == 'none' or width <= 0:
        return QPen(Qt.PenStyle.NoPen)
    pen = QPen(qcolor(color, alpha))
    pen.setWidthF(float(width))
    pen.setCapStyle(cap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    if style in ('--', '-.', ':'):
        pen.setDashPattern({'--': [3.7, 1.6], '-.': [6.4, 1.6, 1.0, 1.6], ':': [1.0, 1.65]}[style])
    return pen


def rect_pt(item: dict) -> QRectF:
    x, y, w, h = model.bounds(item)
    return QRectF(x * MM, y * MM, w * MM, h * MM)


def has_math(text) -> bool:
    t = str(text or '')
    return t.count('$') >= 2 and t.count('$') % 2 == 0


# ---------------------------------------------------------------------------------------------- text
def _math_path(text: str, size: float, family: str, bold: bool, italic: bool):
    """``(QPainterPath, width, ascent, descent)`` of one line typeset by Matplotlib (mathematics between $ $)."""
    key = (text, round(size, 2), family, bold, italic)
    if key in _MATH:
        return _MATH[key]
    result = None
    try:
        from matplotlib.font_manager import FontProperties
        from matplotlib.path import Path as MPath
        from matplotlib.textpath import TextPath, text_to_path
        prop = FontProperties(family=[family or 'DejaVu Sans', 'DejaVu Sans'], weight='bold' if bold else 'normal',
                              style='italic' if italic else 'normal', size=size)
        tp = TextPath((0, 0), text, size=size, prop=prop)
        width, height, descent = text_to_path.get_text_width_height_descent(text, prop, ismath=True)
        path = QPainterPath()
        for verts, code in tp.iter_segments(curves=True, simplify=False):
            v = list(verts)
            if code == MPath.MOVETO:
                path.moveTo(v[0], -v[1])
            elif code == MPath.LINETO:
                path.lineTo(v[0], -v[1])
            elif code == MPath.CURVE3:
                path.quadTo(v[0], -v[1], v[2], -v[3])
            elif code == MPath.CURVE4:
                path.cubicTo(v[0], -v[1], v[2], -v[3], v[4], -v[5])
            elif code == MPath.CLOSEPOLY:
                path.closeSubpath()
        box = path.boundingRect()
        result = (path, max(box.right(), float(width) * size / max(1e-9, prop.get_size_in_points())), max(-box.top(), size * 0.72),
                  max(box.bottom(), 0.0))
    except Exception:
        result = None
    _MATH[key] = result
    return result


class Face:
    """A font at any size. Qt fonts have whole pixel sizes; the face is drawn at the nearest one and scaled, so
    that 7.5 pt is 7.5 pt (the plots draw their text the same way)."""

    def __init__(self, family, size, bold=False, italic=False):
        from .mplqt import qfont
        size = max(0.5, float(size))
        whole = max(1, int(round(size)))
        self.font = qfont(family or 'DejaVu Sans', whole, bold, italic)
        self.k = size / whole
        self._metrics = QFontMetricsF(self.font)
        self.ascent = self._metrics.ascent() * self.k
        self.descent = self._metrics.descent() * self.k
        self.leading = self._metrics.leading() * self.k
        self.spacing = self._metrics.lineSpacing() * self.k

    @classmethod
    def of(cls, item: dict, size_key='size'):
        return cls(item.get('family') or 'DejaVu Sans', float(item.get(size_key, 10.0)), item.get('bold'),
                   item.get('italic') if size_key == 'size' else False)

    def advance(self, text: str) -> float:
        return self._metrics.horizontalAdvance(text) * self.k

    def draw(self, p: QPainter, pos: QPointF, text: str, color, outlines=False):
        """One line of text with its baseline starting at ``pos``: as text (it stays editable in a vector file)
        or as its outlines (the same on every computer)."""
        p.save()
        p.translate(pos)
        if abs(self.k - 1.0) > 1e-4:
            p.scale(self.k, self.k)
        if outlines:
            path = QPainterPath()
            path.addText(QPointF(0.0, 0.0), self.font, text)
            p.setPen(Qt.PenStyle.NoPen)
            p.fillPath(path, color)
        else:
            p.setFont(self.font)
            p.setPen(QPen(color))
            p.drawText(QPointF(0.0, 0.0), text)
        p.restore()


def text_lines(item: dict, width_pt=None) -> list:
    """The lines of a text object as ``(text, width, math path or None)``, wrapped to ``width_pt`` when asked."""
    size = float(item.get('size', 10.0))
    family = item.get('family') or 'DejaVu Sans'
    face = Face.of(item)
    out = []
    for raw in str(item.get('text', '')).split('\n'):
        if has_math(raw):
            got = _math_path(raw, size, family, bool(item.get('bold')), bool(item.get('italic')))
            if got is not None:
                out.append((raw, got[1], got))
                continue
            raw = raw.replace('$', '')
        if item.get('wrap') and width_pt and face.advance(raw) > width_pt and ' ' in raw:
            current = ''
            for word in raw.split(' '):
                trial = (current + ' ' + word).strip()
                if current and face.advance(trial) > width_pt:
                    out.append((current, face.advance(current), None))
                    current = word
                else:
                    current = trial
            out.append((current, face.advance(current), None))
        else:
            out.append((raw, face.advance(raw), None))
    return out


def text_size(item: dict, width_mm=None) -> tuple:
    """``(w, h)`` in millimetres of a text object fitted to its text (with its padding)."""
    face = Face.of(item)
    pad = float(item.get('pad', 1.0)) * MM
    inner = (width_mm * MM - 2 * pad) if (width_mm and item.get('wrap')) else None
    lines = text_lines(item, inner)
    width = max([w for _t, w, _m in lines] or [0.0])
    height = face.spacing * max(1, len(lines)) - face.leading
    w = (width_mm * MM) if inner is not None else width + 2 * pad + 0.6
    return max(1.0, w / MM), max(1.0, (height + 2 * pad) / MM)


def draw_text_box(p: QPainter, rect: QRectF, item: dict, outlines=False):
    alpha = float(item.get('alpha', 1.0))
    fill, edge = item.get('fill', 'none'), item.get('edge', 'none')
    if not is_clear(fill) or not is_clear(edge):
        p.setPen(pen_for(edge, float(item.get('edge_width', 0.8)), '-', alpha))
        p.setBrush(QBrush(qcolor(fill, alpha)) if not is_clear(fill) else Qt.BrushStyle.NoBrush)
        radius = float(item.get('radius', 0.0)) * MM
        if radius > 0:
            p.drawRoundedRect(rect, radius, radius)
        else:
            p.drawRect(rect)
    face = Face.of(item)
    pad = float(item.get('pad', 1.0)) * MM
    inner = rect.adjusted(pad, pad, -pad, -pad)
    lines = text_lines(item, inner.width())
    step = face.spacing
    total = step * len(lines) - face.leading
    valign = item.get('valign', 'top')
    top = inner.top() if valign == 'top' else (inner.bottom() - total if valign == 'bottom' else inner.center().y() - total / 2)
    align = item.get('align', 'left')
    color = qcolor(item.get('color', '#000000'), alpha)
    for n, (text, width, math_path) in enumerate(lines):
        x = inner.left() if align == 'left' else (inner.right() - width if align == 'right' else inner.center().x() - width / 2)
        baseline = top + n * step + face.ascent
        if math_path is not None:
            p.save()
            p.translate(x, baseline)
            p.setPen(Qt.PenStyle.NoPen)
            p.fillPath(math_path[0], color)
            p.restore()
        else:
            face.draw(p, QPointF(x, baseline), text, color, outlines)


# ---------------------------------------------------------------------------------------------- lines and shapes
def _head(p: QPainter, tip: QPointF, back: QPointF, kind: str, size: float, pen: QPen):
    """An end of a line at ``tip`` (the line comes from ``back``)."""
    if kind in ('none', '', None):
        return
    angle = math.atan2(tip.y() - back.y(), tip.x() - back.x())
    color = pen.color()
    p.save()
    p.translate(tip)
    p.rotate(math.degrees(angle))
    solid = QPen(pen)
    solid.setStyle(Qt.PenStyle.SolidLine)
    solid.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    if kind == 'arrow':
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(0, 0), QPointF(-size, size * 0.36), QPointF(-size * 0.78, 0),
                                 QPointF(-size, -size * 0.36)]))
    elif kind == 'open':
        p.setPen(solid)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(-size, size * 0.4), QPointF(0, 0), QPointF(-size, -size * 0.4)]))
    elif kind == 'dot':
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(0, 0), size * 0.3, size * 0.3)
    elif kind == 'bar':
        p.setPen(solid)
        p.drawLine(QPointF(0, -size * 0.45), QPointF(0, size * 0.45))
    p.restore()


def _shorten(a: QPointF, b: QPointF, by: float) -> QPointF:
    """``b`` moved towards ``a`` by ``by`` (so that a filled arrow head ends the line cleanly)."""
    dx, dy = b.x() - a.x(), b.y() - a.y()
    length = math.hypot(dx, dy)
    if length <= by or length == 0:
        return b
    return QPointF(b.x() - dx / length * by, b.y() - dy / length * by)


def line_path(item: dict) -> QPainterPath:
    pts = [QPointF(x * MM, y * MM) for x, y in item['pts']]
    path = QPainterPath(pts[0])
    if item['type'] == 'curve' and len(pts) >= 3:
        # the middle handle lies on the curve: a quadratic through the three points
        a, m, b = pts[0], pts[1], pts[-1]
        control = QPointF(2 * m.x() - (a.x() + b.x()) / 2, 2 * m.y() - (a.y() + b.y()) / 2)
        path.quadTo(control, b)
    else:
        for point in pts[1:]:
            path.lineTo(point)
    return path


def draw_line(p: QPainter, item: dict):
    pts = [QPointF(x * MM, y * MM) for x, y in item['pts']]
    if len(pts) < 2:
        return
    alpha = float(item.get('alpha', 1.0))
    pen = pen_for(item.get('color', '#000000'), float(item.get('width', 1.0)), item.get('style', '-'), alpha)
    head = float(item.get('head', 6.0))
    start, end = item.get('start', 'none'), item.get('end', 'none')
    path = line_path(item)
    first_dir = path.pointAtPercent(0.02) if item['type'] == 'curve' else pts[1]
    last_dir = path.pointAtPercent(0.98) if item['type'] == 'curve' else pts[-2]
    if item['type'] != 'curve':
        trimmed = list(pts)
        if start == 'arrow':
            trimmed[0] = _shorten(pts[1], pts[0], head * 0.7)
        if end == 'arrow':
            trimmed[-1] = _shorten(pts[-2], pts[-1], head * 0.7)
        path = QPainterPath(trimmed[0])
        for point in trimmed[1:]:
            path.lineTo(point)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    head_pen = pen_for(item.get('color', '#000000'), float(item.get('width', 1.0)), '-', alpha)
    _head(p, pts[0], first_dir, start, head, head_pen)
    _head(p, pts[-1], last_dir, end, head, head_pen)


def draw_shape(p: QPainter, rect: QRectF, item: dict):
    alpha = float(item.get('alpha', 1.0))
    p.setPen(pen_for(item.get('edge', '#000000'), float(item.get('edge_width', 1.0)), item.get('style', '-'), alpha))
    fill = item.get('fill', 'none')
    p.setBrush(QBrush(qcolor(fill, alpha)) if not is_clear(fill) else Qt.BrushStyle.NoBrush)
    if item['type'] == 'ellipse':
        p.drawEllipse(rect)
    else:
        radius = float(item.get('radius', 0.0)) * MM
        if radius > 0:
            p.drawRoundedRect(rect, radius, radius)
        else:
            p.drawRect(rect)


def draw_callout(p: QPainter, rect: QRectF, item: dict, outlines=False):
    tip = QPointF(item['tip'][0] * MM, item['tip'][1] * MM)
    if not rect.contains(tip):
        centre = rect.center()
        # leave the box at the edge that faces the tip
        dx, dy = tip.x() - centre.x(), tip.y() - centre.y()
        sx = (rect.width() / 2) / abs(dx) if dx else float('inf')
        sy = (rect.height() / 2) / abs(dy) if dy else float('inf')
        s = min(sx, sy)
        start = QPointF(centre.x() + dx * s, centre.y() + dy * s)
        alpha = float(item.get('alpha', 1.0))
        color = item.get('edge', '#000000') if not is_clear(item.get('edge')) else item.get('color', '#000000')
        pen = pen_for(color, max(0.3, float(item.get('edge_width', 0.8))), '-', alpha)
        head = float(item.get('head', 5.0))
        kind = item.get('end', 'arrow')
        p.setPen(pen)
        p.drawLine(start, _shorten(start, tip, head * 0.7) if kind == 'arrow' else tip)
        _head(p, tip, start, kind, head, pen)
    draw_text_box(p, rect, item, outlines)


def marker_path(shape: str, size: float) -> tuple:
    """``(path, filled)`` of a marker of ``size`` points centred on the origin."""
    r = size / 2.0
    path = QPainterPath()
    filled = True
    if shape == 's':
        path.addRect(QRectF(-r, -r, size, size))
    elif shape == '^':
        path.addPolygon(QPolygonF([QPointF(0, -r), QPointF(r, r * 0.8), QPointF(-r, r * 0.8)]))
        path.closeSubpath()
    elif shape == 'v':
        path.addPolygon(QPolygonF([QPointF(0, r), QPointF(r, -r * 0.8), QPointF(-r, -r * 0.8)]))
        path.closeSubpath()
    elif shape == 'D':
        path.addPolygon(QPolygonF([QPointF(0, -r), QPointF(r, 0), QPointF(0, r), QPointF(-r, 0)]))
        path.closeSubpath()
    elif shape == '+':
        path.moveTo(-r, 0); path.lineTo(r, 0); path.moveTo(0, -r); path.lineTo(0, r)
        filled = False
    elif shape == 'x':
        d = r * 0.75
        path.moveTo(-d, -d); path.lineTo(d, d); path.moveTo(-d, d); path.lineTo(d, -d)
        filled = False
    elif shape == '*':
        points = []
        for k in range(10):
            radius = r * 1.3 if k % 2 == 0 else r * 0.55
            angle = -math.pi / 2 + k * math.pi / 5
            points.append(QPointF(radius * math.cos(angle), radius * math.sin(angle)))
        path.addPolygon(QPolygonF(points))
        path.closeSubpath()
    elif shape == 'ring':
        path.addEllipse(QPointF(0, 0), r, r)
        filled = False
    elif shape == 'pin':
        path.moveTo(0, 0)
        path.cubicTo(-r * 1.1, -r * 1.2, -r * 0.9, -r * 2.4, 0, -r * 2.4)
        path.cubicTo(r * 0.9, -r * 2.4, r * 1.1, -r * 1.2, 0, 0)
    else:
        path.addEllipse(QPointF(0, 0), r, r)
    return path, filled


def draw_marker(p: QPainter, item: dict, outlines=False):
    x, y = item['pts'][0]
    centre = QPointF(x * MM, y * MM)
    size = float(item.get('size', 8.0))
    alpha = float(item.get('alpha', 1.0))
    path, filled = marker_path(item.get('shape', 'o'), size)
    p.save()
    p.translate(centre)
    if filled:
        p.setPen(pen_for(item.get('edge', '#ffffff'), float(item.get('edge_width', 1.0)), '-', alpha))
        p.setBrush(qcolor(item.get('color', '#c8102e'), alpha))
    else:
        width = max(0.8, float(item.get('edge_width', 1.0)) * 1.4, size * 0.16)
        if not is_clear(item.get('edge')) and item.get('shape') != 'ring':
            halo = pen_for(item.get('edge'), width + 1.2, '-', alpha, Qt.PenCapStyle.RoundCap)
            p.setPen(halo)
            p.drawPath(path)
        p.setPen(pen_for(item.get('color', '#c8102e'), width, '-', alpha, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.restore()
    label = str(item.get('label') or '').strip()
    if label:
        face = Face.of(item, 'label_size')
        width = face.advance(label)
        gap = size / 2 + 2.0
        top = -size * 1.2 if item.get('shape') == 'pin' else 0.0
        side = item.get('label_side', 'right')
        if side == 'left':
            pos = QPointF(centre.x() - gap - width, centre.y() + top + face.ascent / 2 - face.descent / 2)
        elif side == 'above':
            pos = QPointF(centre.x() - width / 2, centre.y() + (top * 2 if top else 0.0) - gap - face.descent)
        elif side == 'below':
            pos = QPointF(centre.x() - width / 2, centre.y() + gap + face.ascent)
        else:
            pos = QPointF(centre.x() + gap, centre.y() + top + face.ascent / 2 - face.descent / 2)
        face.draw(p, pos, label, qcolor(item.get('label_color') or item.get('color', '#c8102e'), alpha), outlines)


# ---------------------------------------------------------------------------------------------- scans and pictures
def scan_style(doc: dict, item: dict):
    from spm_studio.core.script_figures import style_from_dict
    info = dict(item.get('style') or {})
    info.setdefault('scale_bar', bool(item.get('scale_bar', True)))
    info['colorbar'] = item.get('colorbar', 'below') != 'none'
    table = model.get_array(doc, item.get('lut'))
    if table is not None:
        info['lut'] = np.asarray(table, float)[:, :3].tolist()
    return style_from_dict(info)


def scan_image(doc: dict, item: dict) -> tuple:
    """``(QImage, lo, hi, style)`` of a scan object, kept until its data or display changes."""
    from spm_studio.core.display import bounds, render_rgb
    from spm_studio.core.models import ImageStyle
    from spm_studio.core.painting import qimage_rgb
    key = (id(doc.get('data')), (item.get('data') or {}).get('ref'), str(item.get('style')), (item.get('lut') or {}).get('ref'))
    found = _IMAGES.get(item['id'])
    if found is None or found[0] != key:
        data = np.asarray(model.get_array(doc, item.get('data')), float)
        style = scan_style(doc, item) or ImageStyle()
        lo, hi = bounds(data, style)
        found = (key, (qimage_rgb(render_rgb(data, style)), float(lo), float(hi), style))
        if len(_IMAGES) > 64:
            _IMAGES.clear()
        _IMAGES[item['id']] = found
    return found[1]


def scan_extent(item: dict) -> QRectF:
    """Everything a scan object draws (image, colour bar, numbers), in points, on the page."""
    rect = rect_pt(item)
    font = float(item.get('font_size', 8.0))
    side = item.get('colorbar', 'below')
    if side == 'below':
        rect = rect.adjusted(0, 0, 0, max(4.0 * 72 / SCAN_DPI, font * 0.28) + max(17.0 * 72 / SCAN_DPI, font * 1.48) + 1.0)
    elif side == 'right':
        rect = rect.adjusted(0, 0, font * 0.4 + font * 1.48 + 32 * 72 / SCAN_DPI + font * 1.2, 0)
    elif side == 'left':
        rect = rect.adjusted(-(font * 0.4 + font * 1.48 + 32 * 72 / SCAN_DPI + font * 1.2), 0, 0, 0)
    if str(item.get('title') or '').strip() and side == 'none':
        rect = rect.adjusted(0, -font * 1.7, 0, 0)
    return rect


def draw_scan(p: QPainter, doc: dict, item: dict):
    from spm_studio.core.export_layout import _colorbar, _draw_scale_bar
    from spm_studio.core.plot_settings import default_scale_bar_color
    if item.get('data') is None:
        return
    image, lo, hi, style = scan_image(doc, item)
    k = SCAN_DPI / 72.0
    rect = rect_pt(item)
    p.save()
    p.scale(1.0 / k, 1.0 / k)
    big = QRectF(rect.x() * k, rect.y() * k, rect.width() * k, rect.height() * k)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.drawImage(big, image)
    font = float(item.get('font_size', 8.0)) * k
    size_nm = item.get('size_nm') or [0.0, 0.0]
    if item.get('scale_bar', True) and size_nm[0] > 0:
        color = item.get('scale_bar_color') or default_scale_bar_color(item.get('channel', 'Z'))
        _draw_scale_bar(p, big, float(size_nm[0]) * 1e-9, font, color, item.get('scale_bar_position', 'bottom_right'))
    frame = item.get('frame', 'none')
    if not is_clear(frame):
        p.setPen(pen_for(frame, float(item.get('frame_width', 0.8)) * k))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(big)
    side = item.get('colorbar', 'below')
    title = str(item.get('title') or '').strip() or str(item.get('channel') or '')
    if side != 'none':
        _colorbar(p, big, style, lo, hi, '', title, side, font, zero_reference=bool(item.get('display_zero')),
                  base_unit=str(item.get('unit') or ''))
    elif str(item.get('title') or '').strip():
        from spm_studio.core.painting import draw_label
        draw_label(p, QRectF(big.left(), big.top() - font * 1.7, big.width(), font * 1.6), title, '#111111',
                   font * 1.15, fit=True)
    p.restore()


def picture_image(doc: dict, item: dict):
    """A ``QImage`` (bitmap) or ``QSvgRenderer`` (vector) for a picture object."""
    key = ((item.get('data') or {}).get('ref'), item.get('kind'))
    found = _IMAGES.get('pic:' + item['id'])
    if found is None or found[0] != key:
        payload = model.get_bytes(doc, item.get('data'))
        if item.get('kind') == 'svg':
            from PySide6.QtCore import QByteArray
            from PySide6.QtSvg import QSvgRenderer
            source = QSvgRenderer(QByteArray(payload))
        else:
            source = QImage.fromData(payload)
        found = (key, source)
        _IMAGES['pic:' + item['id']] = found
    return found[1]


def draw_picture(p: QPainter, doc: dict, item: dict):
    rect = rect_pt(item)
    source = picture_image(doc, item)
    p.save()
    p.setOpacity(p.opacity() * float(item.get('alpha', 1.0)))
    if isinstance(source, QImage):
        if not source.isNull():
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(rect, source)
    elif source.isValid():
        source.render(p, rect)
    p.restore()


# ---------------------------------------------------------------------------------------------- objects and pages
def extent(doc: dict, item: dict, cache: PanelCache | None = None) -> QRectF:
    """Everything the object draws, in points on the page, before its rotation."""
    kind = item['type']
    rect = rect_pt(item)
    if kind in ('plot', 'colorbar') and cache is not None:
        box = cache.get(doc, item).box
        return QRectF(rect.x() + box[0], rect.y() + box[1], box[2], box[3])
    if kind == 'scan':
        return scan_extent(item)
    if kind in ('line', 'curve'):
        margin = max(float(item.get('head', 6.0)), float(item.get('width', 1.0))) + 1.0
        return line_path(item).boundingRect().adjusted(-margin, -margin, margin, margin)
    if kind == 'marker':
        size = float(item.get('size', 8.0))
        reach = size * 1.4 + 2.0
        label = str(item.get('label') or '')
        extra = len(label) * float(item.get('label_size', 9.0)) * 0.7 + size if label else 0.0
        centre = QPointF(item['pts'][0][0] * MM, item['pts'][0][1] * MM)
        return QRectF(centre.x() - reach - extra, centre.y() - reach * 2 - float(item.get('label_size', 9.0)) * 1.6,
                      2 * (reach + extra), reach * 3 + float(item.get('label_size', 9.0)) * 3.2)
    if kind == 'callout':
        tip = QPointF(item['tip'][0] * MM, item['tip'][1] * MM)
        head = float(item.get('head', 5.0)) + 1.0
        return rect.united(QRectF(tip.x() - head, tip.y() - head, 2 * head, 2 * head))
    width = float(item.get('edge_width', 0.0) or 0.0)
    return rect.adjusted(-width, -width, width, width)


def centre_pt(item: dict) -> QPointF:
    return rect_pt(item).center()


def _replay(p: QPainter, picture):
    """Draw a recorded picture at the scale of the painter, whatever the resolution of the device.

    Qt enlarges a picture by the resolution of the device it is replayed on (a 600-dpi file would get it six
    times too large, on top of the scale of the painter). The picture is in points: that enlargement is undone."""
    device = p.device()
    try:
        sx = picture.logicalDpiX() / float(device.logicalDpiX())
        sy = picture.logicalDpiY() / float(device.logicalDpiY())
    except (AttributeError, ZeroDivisionError):
        sx = sy = 1.0
    if abs(sx - 1.0) > 1e-6 or abs(sy - 1.0) > 1e-6:
        p.save()
        p.scale(sx, sy)
        p.drawPicture(QPointF(0.0, 0.0), picture)
        p.restore()
    else:
        p.drawPicture(QPointF(0.0, 0.0), picture)


def paint_item(p: QPainter, doc: dict, item: dict, cache: PanelCache, **options):
    """Draw one object at its place on the page (painter in points, page origin)."""
    if item.get('hidden'):
        return
    kind = item['type']
    rect = rect_pt(item)
    outlines = not options.get('text_as_text', True)
    p.save()
    rotation = float(item.get('rot', 0.0) or 0.0)
    if rotation:
        c = rect.center()
        p.translate(c)
        p.rotate(rotation)
        p.translate(-c)
    try:
        if kind in ('plot', 'colorbar'):
            panel = cache.get(doc, item, **options)
            p.translate(rect.topLeft())
            _replay(p, panel.picture)
        elif kind == 'scan':
            draw_scan(p, doc, item)
        elif kind == 'picture':
            draw_picture(p, doc, item)
        elif kind == 'text':
            draw_text_box(p, rect, item, outlines)
        elif kind in ('rect', 'ellipse'):
            draw_shape(p, rect, item)
        elif kind in ('line', 'curve'):
            draw_line(p, item)
        elif kind == 'callout':
            draw_callout(p, rect, item, outlines)
        elif kind == 'marker':
            draw_marker(p, item, outlines)
    finally:
        p.restore()


def paint_page(p: QPainter, doc: dict, cache: PanelCache, *, background=False, **options):
    if background and not is_clear(doc['page'].get('background', '#ffffff')):
        p.fillRect(QRectF(0, 0, doc['page']['w'] * MM, doc['page']['h'] * MM), qcolor(doc['page']['background']))
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    for item in doc['items']:
        paint_item(p, doc, item, cache, **options)


def hit_shape(doc: dict, item: dict, cache: PanelCache | None = None) -> QPainterPath:
    """Where a click selects the object (points on the page, before rotation)."""
    kind = item['type']
    path = QPainterPath()
    if kind in ('line', 'curve'):
        stroker = QPainterPathStroker()
        stroker.setWidth(max(6.0, float(item.get('width', 1.0)) + 5.0))
        return stroker.createStroke(line_path(item))
    if kind == 'marker':
        size = max(8.0, float(item.get('size', 8.0)) + 4.0)
        centre = QPointF(item['pts'][0][0] * MM, item['pts'][0][1] * MM)
        top = size * 1.3 if item.get('shape') == 'pin' else size / 2
        path.addRect(QRectF(centre.x() - size / 2, centre.y() - top, size, top + size / 2))
        return path
    rect = rect_pt(item)
    if kind in ('rect', 'ellipse') and is_clear(item.get('fill')):
        stroker = QPainterPathStroker()
        stroker.setWidth(max(6.0, float(item.get('edge_width', 1.0)) + 5.0))
        outline = QPainterPath()
        (outline.addEllipse if kind == 'ellipse' else outline.addRect)(rect)
        return stroker.createStroke(outline)
    if kind in ('plot', 'colorbar', 'scan', 'callout'):
        path.addRect(extent(doc, item, cache))
        return path
    path.addRect(rect.adjusted(-1.5, -1.5, 1.5, 1.5))
    return path


# ---------------------------------------------------------------------------------------------- export
FORMATS = ('svg', 'pdf', 'png', 'jpg')


def export(doc: dict, destination, *, dpi=600, transparent=False, crop=True, cache: PanelCache | None = None,
           text_as_text=True) -> dict:
    """Write a document as one file (the format is its extension: ``.svg``, ``.pdf``, ``.png`` or ``.jpg``).

    The file is cropped to what is drawn unless ``crop`` is false (then it is the whole page). ``transparent``
    leaves the page unpainted (PNG, SVG, PDF)."""
    from spm_studio.core.export import render_tight
    dest = Path(destination)
    if dest.suffix.lower().lstrip('.') not in FORMATS + ('jpeg',):
        raise ValueError(f'Unsupported figure format {dest.suffix}')
    cache = cache or PanelCache()
    scale = float(dpi) / 72.0
    width = max(8, int(round(doc['page']['w'] / 25.4 * dpi)))
    height = max(8, int(round(doc['page']['h'] / 25.4 * dpi)))

    def draw(painter):
        painter.save()
        painter.scale(scale, scale)
        paint_page(painter, doc, cache, background=False, text_as_text=text_as_text)
        painter.restore()
    background = doc['page'].get('background', '#ffffff')
    clear = bool(transparent) or is_clear(background)
    info = render_tight(dest, draw, width, height, int(dpi), transparent=clear,
                        background=background if not is_clear(background) else '#ffffff', crop=crop)
    info['file'] = str(dest)
    return info


def export_formats(doc: dict, base, formats=('svg',), **options) -> list:
    """``base.svg``, ``base.pdf`` … for every format; existing files are replaced. Returns the written paths."""
    base = Path(base)
    if base.suffix.lower().lstrip('.') in FORMATS:
        base = base.with_suffix('')
    cache = options.pop('cache', None) or PanelCache()
    written = []
    for fmt in formats:
        fmt = str(fmt).lower().lstrip('.')
        if fmt not in FORMATS:
            raise ValueError(f'Unsupported figure format {fmt}')
        target = Path(str(base) + '.' + fmt)
        from spm_studio.core.export import check_writable
        check_writable(target)
        export(doc, target, cache=cache, **options)
        written.append(target)
    return written


def render_image(doc: dict, *, dpi=150, cache: PanelCache | None = None, transparent=False) -> QImage:
    """The whole page as a bitmap (previews, thumbnails, tests)."""
    scale = float(dpi) / 72.0
    width = max(8, int(round(doc['page']['w'] * MM * scale)))
    height = max(8, int(round(doc['page']['h'] * MM * scale)))
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0) if transparent else QColor('#ffffff'))
    p = QPainter(image)
    p.scale(scale, scale)
    paint_page(p, doc, cache or PanelCache(), background=not transparent)
    p.end()
    return image
