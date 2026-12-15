"""Matplotlib drawn with the application's own painter (``QPainter``).

One renderer for everything: the picture on the screen, the SVG, the PDF and the PNG are the same drawing
commands, so what is exported is exactly what was shown. Lines stay vector, plain text stays text (with the very
font file Matplotlib measured it with), mathematics is drawn as outlines, and a scan image keeps its own pixels.
"""
from __future__ import annotations

import ctypes

import numpy as np
from matplotlib import font_manager
from matplotlib.backend_bases import GraphicsContextBase, RendererBase
from matplotlib.path import Path as MPath
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QPen,
                           QPicture, QPolygonF, QTransform)

CAPS = {'butt': Qt.PenCapStyle.FlatCap, 'round': Qt.PenCapStyle.RoundCap, 'projecting': Qt.PenCapStyle.SquareCap}
JOINS = {'miter': Qt.PenJoinStyle.MiterJoin, 'round': Qt.PenJoinStyle.RoundJoin, 'bevel': Qt.PenJoinStyle.BevelJoin}
_FAMILY_OF_FILE: dict = {}
_FILE_OF: dict = {}
_FONT_OF_PROP: dict = {}


def polygon(xy) -> QPolygonF:
    """An n×2 array as a ``QPolygonF`` without a Python loop."""
    xy = np.ascontiguousarray(xy, np.float64)
    n = len(xy)
    poly = QPolygonF()
    if not n:
        return poly
    try:
        import shiboken6
        poly.resize(n)
        address = shiboken6.getCppPointer(poly.data())[0]
        buffer = (ctypes.c_double * (2 * n)).from_address(address)
        np.frombuffer(buffer, np.float64)[:] = xy.ravel()
    except Exception:
        poly = QPolygonF([QPointF(float(x), float(y)) for x, y in xy])
    return poly


def qcolor(rgba, alpha=None) -> QColor:
    a = rgba[3] if len(rgba) > 3 else 1.0
    if alpha is not None:
        a = alpha
    color = QColor()
    color.setRgbF(float(rgba[0]), float(rgba[1]), float(rgba[2]), float(max(0.0, min(1.0, a))))
    return color


def font_file(family: str, bold=False, italic=False) -> str:
    """The font file Matplotlib uses for a family (its own DejaVu Sans when the family is not installed)."""
    key = (family or 'DejaVu Sans', bool(bold), bool(italic))
    if key not in _FILE_OF:
        prop = font_manager.FontProperties(family=[key[0], 'DejaVu Sans'], weight='bold' if bold else 'normal',
                                           style='italic' if italic else 'normal')
        _FILE_OF[key] = font_manager.findfont(prop)
    return _FILE_OF[key]


def qt_family(path: str, fallback='DejaVu Sans') -> str:
    """The Qt family of a font file, loaded into the application when the system does not have it."""
    family = _FAMILY_OF_FILE.get(path)
    if family is None:
        font_id = QFontDatabase.addApplicationFont(path)
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        family = _FAMILY_OF_FILE[path] = families[0] if families else fallback
    return family


def qfont(family: str, pixel_size: float, bold=False, italic=False) -> QFont:
    """The same face Matplotlib would use, as a ``QFont`` of a given height in painter units."""
    font = QFont(qt_family(font_file(family, bold, italic), family or 'DejaVu Sans'))
    font.setPixelSize(max(1, int(round(pixel_size))))
    font.setBold(bool(bold))
    font.setItalic(bool(italic))
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def font_families() -> list:
    """The font families a figure can use (the ones Matplotlib finds on this computer)."""
    try:
        names = sorted(set(font_manager.get_font_names()), key=str.lower)
    except Exception:
        names = ['DejaVu Sans', 'DejaVu Serif', 'DejaVu Sans Mono']
    return names


class QtRenderer(RendererBase):
    """Draws a Matplotlib figure of ``width`` × ``height`` points on ``painter`` (one painter unit = one point,
    the origin at the top left of the figure)."""

    def __init__(self, painter: QPainter, width: float, height: float, *, dpi=72.0, text_as_text=True,
                 image_dpi=300.0):
        super().__init__()
        self.p = painter
        self.width = float(width)
        self.height = float(height)
        self.dpi = float(dpi)
        self.text_as_text = bool(text_as_text)
        self.image_dpi = float(image_dpi)
        self.bounds = None              # [x0, y0, x1, y1] of everything drawn (painter units)
        self.groups = {}                # the same for every artist that was given a gid
        self._open = []

    # ---- what was drawn where (so that nothing has to be measured a second time)
    def open_group(self, s, gid=None):
        self._open.append(gid or None)

    def close_group(self, s):
        if self._open:
            self._open.pop()

    def _mark(self, x0, y0, x1, y1, gc=None, text=False):
        if gc is not None:
            box = gc.get_clip_rectangle()
            if box is not None:
                bx, by, bw, bh = box.bounds
                x0, x1 = max(x0, bx), min(x1, bx + bw)
                y0, y1 = max(y0, self.height - by - bh), min(y1, self.height - by)
        if not (x1 > x0 and y1 > y0) or not (np.isfinite(x0) and np.isfinite(y0) and np.isfinite(x1) and np.isfinite(y1)):
            return
        b = self.bounds
        if b is None:
            self.bounds = [x0, y0, x1, y1]
        else:
            b[0], b[1], b[2], b[3] = min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)
        for gid in self._open:
            if gid is None or (not text and gid in ('xaxis', 'yaxis', 'y2axis')):
                continue                # an axis is where its numbers and its label are, not its ticks and grid
            g = self.groups.get(gid)
            if g is None:
                self.groups[gid] = [x0, y0, x1, y1]
            else:
                g[0], g[1], g[2], g[3] = min(g[0], x0), min(g[1], y0), max(g[2], x1), max(g[3], y1)

    # ---- what Matplotlib asks about the device
    def flipy(self):
        return True

    def get_canvas_width_height(self):
        return self.width, self.height

    def points_to_pixels(self, points):
        return points * self.dpi / 72.0

    def option_image_nocomposite(self):
        return True

    def option_scale_image(self):
        return True

    def get_image_magnification(self):
        return self.image_dpi / self.dpi

    def new_gc(self):
        return GraphicsContextBase()

    # ---- paths
    def qpath(self, path, transform, clip=None, simplify=False) -> QPainterPath:
        cleaned = path.cleaned(transform=transform, remove_nans=True, clip=clip, simplify=simplify, curves=True)
        verts, codes = cleaned.vertices, cleaned.codes
        out = QPainterPath()
        if codes is None:
            codes = np.full(len(verts), MPath.LINETO, np.uint8)
            if len(codes):
                codes[0] = MPath.MOVETO
        keep = codes != MPath.STOP
        verts = verts[keep].copy()
        codes = codes[keep]
        if not len(verts):
            return out
        verts[:, 1] = self.height - verts[:, 1]
        if not np.any((codes == MPath.CURVE3) | (codes == MPath.CURVE4)):
            starts = np.flatnonzero(codes == MPath.MOVETO)
            edges = list(starts) + [len(verts)]
            if not len(starts) or starts[0] != 0:
                edges = [0] + edges
            for a, b in zip(edges[:-1], edges[1:]):
                part = codes[a:b]
                points = verts[a:b][part != MPath.CLOSEPOLY]
                if len(points):
                    out.addPolygon(polygon(points))
                    if (part == MPath.CLOSEPOLY).any():
                        out.closeSubpath()
            return out
        i, n = 0, len(verts)
        while i < n:
            code = codes[i]
            if code == MPath.MOVETO:
                out.moveTo(verts[i, 0], verts[i, 1])
                i += 1
            elif code == MPath.LINETO:
                out.lineTo(verts[i, 0], verts[i, 1])
                i += 1
            elif code == MPath.CURVE3 and i + 1 < n:
                out.quadTo(verts[i, 0], verts[i, 1], verts[i + 1, 0], verts[i + 1, 1])
                i += 2
            elif code == MPath.CURVE4 and i + 2 < n:
                out.cubicTo(verts[i, 0], verts[i, 1], verts[i + 1, 0], verts[i + 1, 1], verts[i + 2, 0],
                            verts[i + 2, 1])
                i += 3
            elif code == MPath.CLOSEPOLY:
                out.closeSubpath()
                i += 1
            else:
                i += 1
        return out

    def _clip(self, gc):
        p = self.p
        box = gc.get_clip_rectangle()
        if box is not None:
            x, y, w, h = box.bounds
            p.setClipRect(QRectF(x, self.height - y - h, w, h), Qt.ClipOperation.IntersectClip)
        path, transform = gc.get_clip_path()
        if path is not None:
            p.setClipPath(self.qpath(path, transform), Qt.ClipOperation.IntersectClip)

    def _pen(self, gc) -> QPen:
        width = self.points_to_pixels(gc.get_linewidth())
        if width <= 0:
            return QPen(Qt.PenStyle.NoPen)
        pen = QPen(qcolor(gc.get_rgb(), gc.get_alpha() if gc.get_forced_alpha() else None))
        pen.setWidthF(width)
        pen.setCapStyle(CAPS.get(gc.get_capstyle(), Qt.PenCapStyle.FlatCap))
        pen.setJoinStyle(JOINS.get(gc.get_joinstyle(), Qt.PenJoinStyle.MiterJoin))
        pen.setMiterLimit(10.0)
        offset, dashes = gc.get_dashes()
        if dashes is not None and len(dashes):
            scale = self.dpi / 72.0 / width
            pattern = [max(1e-3, float(d) * scale) for d in dashes]
            if len(pattern) % 2:
                pattern = pattern * 2
            pen.setDashPattern(pattern)
            pen.setDashOffset(float(offset or 0.0) * scale)
        return pen

    def _brush(self, gc, face):
        if face is None:
            return QBrush(Qt.BrushStyle.NoBrush)
        alpha = gc.get_alpha() if gc.get_forced_alpha() else (face[3] if len(face) > 3 else 1.0)
        return QBrush(qcolor(face, alpha))

    def draw_path(self, gc, path, transform, rgbFace=None):
        p = self.p
        p.save()
        self._clip(gc)
        box = gc.get_clip_rectangle()
        clip = None
        if rgbFace is None and box is not None and gc.get_hatch() is None:
            x0, y0, x1, y1 = box.extents
            clip = (x0 - 20.0, y0 - 20.0, x1 + 20.0, y1 + 20.0)
        shape = self.qpath(path, transform, clip, simplify=bool(path.should_simplify and rgbFace is None))
        pen = self._pen(gc)
        p.setPen(pen)
        p.setBrush(self._brush(gc, rgbFace))
        if not gc.get_antialiased():
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)      # tiles of a colour bar: no seams
        p.drawPath(shape)
        p.restore()
        r = shape.controlPointRect()
        half = pen.widthF() / 2.0 if pen.style() != Qt.PenStyle.NoPen else 0.0
        self._mark(r.left() - half, r.top() - half, r.right() + half, r.bottom() + half, gc,
                   text=bool(getattr(self, '_text_now', False)))

    def draw_markers(self, gc, marker_path, marker_trans, path, trans, rgbFace=None):
        points = path.cleaned(transform=trans, remove_nans=True, simplify=False).vertices
        codes = path.cleaned(transform=trans, remove_nans=True, simplify=False).codes
        if codes is not None:
            points = points[(codes == MPath.MOVETO) | (codes == MPath.LINETO)]
        if not len(points):
            return
        p = self.p
        p.save()
        self._clip(gc)
        box = gc.get_clip_rectangle()
        if box is not None:
            x0, y0, x1, y1 = box.extents
            inside = (points[:, 0] >= x0 - 1) & (points[:, 0] <= x1 + 1) & (points[:, 1] >= y0 - 1) & \
                     (points[:, 1] <= y1 + 1)
            points = points[inside]
        # the marker in painter units, around the origin (y pointing down)
        shape = self.qpath(marker_path, marker_trans)
        shape.translate(0.0, -self.height)
        p.setPen(self._pen(gc))
        brush = self._brush(gc, rgbFace)
        p.setBrush(brush)
        reach = shape.controlPointRect()
        reach = max(reach.width(), reach.height()) / 2.0 + p.pen().widthF()
        self._mark(float(points[:, 0].min()) - reach, float((self.height - points[:, 1]).min()) - reach,
                   float(points[:, 0].max()) + reach, float((self.height - points[:, 1]).max()) + reach, gc) \
            if len(points) else None
        if not len(points):
            p.restore()
            return
        opaque = (brush.style() == Qt.BrushStyle.NoBrush or brush.color().alphaF() >= 0.999) and \
            (p.pen().style() == Qt.PenStyle.NoPen or p.pen().color().alphaF() >= 0.999)
        ys = self.height - points[:, 1]
        if opaque and len(points) > 8:
            together = QPainterPath()
            together.setFillRule(Qt.FillRule.WindingFill)
            for x, y in zip(points[:, 0].tolist(), ys.tolist()):
                together.addPath(shape.translated(x, y))
            p.drawPath(together)
        else:
            for x, y in zip(points[:, 0].tolist(), ys.tolist()):
                p.drawPath(shape.translated(x, y))
        p.restore()

    # ---- images
    def draw_image(self, gc, x, y, im, transform=None):
        p = self.p
        p.save()
        self._clip(gc)
        h, w = im.shape[:2]
        data = np.ascontiguousarray(im[::-1])
        image = QImage(data.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()
        if transform is None:
            m = self.get_image_magnification()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(QRectF(x, self.height - y - h / m, w / m, h / m), image)
            self._mark(x, self.height - y - h / m, x + w / m, self.height - y, gc)
        else:
            a, b, c, d, e, f = transform.frozen().to_values()
            # the unit square (y up) is carried by Matplotlib's matrix to the display (y up); then y is flipped
            p.setTransform(QTransform(a, -b, -c, d, x + e + c, self.height - (y + f) - d), True)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(QRectF(0.0, 0.0, 1.0, 1.0), image)
            xs = [x + e, x + e + a, x + e + c, x + e + a + c]
            ys = [self.height - (y + f), self.height - (y + f + b), self.height - (y + f + d),
                  self.height - (y + f + b + d)]
            self._mark(min(xs), min(ys), max(xs), max(ys), gc)
        p.restore()

    # ---- text
    def draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        if ismath or not self.text_as_text:
            self._text_now = True
            try:
                return super().draw_text(gc, x, y, s, prop, angle, ismath=ismath, mtext=mtext)
            finally:
                self._text_now = False
        size = self.points_to_pixels(prop.get_size_in_points())
        whole = max(1, int(round(size)))
        key = (hash(prop), whole)
        font = _FONT_OF_PROP.get(key)
        if font is None:
            weight = prop.get_weight()
            number = weight if isinstance(weight, (int, float)) else font_manager.weight_dict.get(weight, 400)
            font = QFont(qt_family(font_manager.findfont(prop), prop.get_name()))
            font.setPixelSize(whole)
            font.setWeight(QFont.Weight(int(min(900, max(100, round(number / 100.0) * 100)))))
            font.setItalic(prop.get_style() in ('italic', 'oblique'))
            font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            if len(_FONT_OF_PROP) > 400:
                _FONT_OF_PROP.clear()
            _FONT_OF_PROP[key] = font
        p = self.p
        p.save()
        self._clip(gc)
        p.translate(x, y)
        if angle:
            p.rotate(-angle)
        if abs(size - whole) > 1e-3:
            p.scale(size / whole, size / whole)
        p.setFont(font)
        p.setPen(QPen(qcolor(gc.get_rgb(), gc.get_alpha() if gc.get_forced_alpha() else None)))
        p.drawText(QPointF(0.0, 0.0), s)
        p.restore()
        metrics = QFontMetricsF(font)
        k = size / whole
        w, up, down = metrics.horizontalAdvance(s) * k, metrics.ascent() * k, metrics.descent() * k
        if angle:
            import math
            ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            corners = [(0.0, -up), (w, -up), (w, down), (0.0, down)]
            xs = [x + cx * ca + cy * sa for cx, cy in corners]
            ys = [y - cx * sa + cy * ca for cx, cy in corners]
            self._mark(min(xs), min(ys), max(xs), max(ys), text=True)
        else:
            self._mark(x, y - up, x + w, y + down, text=True)


def draw(fig, painter: QPainter, **options) -> QtRenderer:
    """Draw ``fig`` (72 dpi: its inches × 72 are painter units) on ``painter``; returns the renderer used."""
    fig.set_dpi(72.0)
    width, height = fig.get_size_inches() * 72.0
    renderer = QtRenderer(painter, width, height, **options)
    fig.draw(renderer)
    return renderer


def picture(fig, **options) -> tuple:
    """``(QPicture, renderer)``: the figure recorded once, to be replayed on the screen and in every file."""
    pic = QPicture()
    painter = QPainter(pic)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        renderer = draw(fig, painter, **options)
    finally:
        painter.end()
    return pic, renderer
