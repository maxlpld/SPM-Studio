"""Live preview of a publication figure, where elements are moved with the mouse (v0.0.41).

The figure is rendered exactly as it will be exported (same renderer, lower resolution). The renderer reports the
rectangle of every element it drew (whole images, scale bars, colour bars, scan parameters, titles, panel letters);
hovering one outlines it, dragging it moves it, and the move is kept in millimetres on the page so it stays the
same at any resolution and in the saved export profile.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QImage, QBrush
from PySide6.QtWidgets import QWidget

# Small elements first: they sit on top of their image.
_PRIORITY = {'scalebar': 0, 'params': 0, 'letter': 0, 'title': 1, 'colorbar': 1}


class ExportPreview(QWidget):
    moved = Signal(str, float, float)       # element id, dx mm, dy mm
    picked = Signal(str)                    # element id (double click: edit its text)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('ExportPreviewV0041')
        self.setMouseTracking(True)
        self.setMinimumSize(360, 300)
        self.image = None
        self.elements = []
        self.crop = (0., 0., 1., 1.)
        self.dpi = 100.
        self.message = 'The preview appears here.'
        self._hover = None
        self._drag = None                   # (element, start point)
        self._delta = QPointF()
        self.transparent = False

    # ---- data
    def set_figure(self, image: QImage, report: list, transparent=False):
        self.image = image if image is not None and not image.isNull() else None
        self.elements = []
        self.transparent = bool(transparent)
        crop = report[0] if report and report[0].get('id') == 'crop' else None
        if crop:
            x0, y0, x1, y1 = crop['rect']
            self.crop = (float(x0), float(y0), float(x1), float(y1))
            self.dpi = float(crop.get('dpi') or 100.)
        elif self.image is not None:
            self.crop = (0., 0., float(self.image.width()), float(self.image.height()))
        self.elements = [e for e in (report or []) if e.get('id') != 'crop']
        self.message = ''
        self._hover = None
        self.update()

    def set_message(self, text: str):
        self.message = str(text or '')
        self.image = None
        self.elements = []
        self.update()

    # ---- geometry
    def _view(self):
        """Scale and top-left of the drawn figure in the widget."""
        if self.image is None:
            return 1., QPointF()
        w, h = self.image.width(), self.image.height()
        scale = min((self.width() - 16) / max(1, w), (self.height() - 16) / max(1, h))
        scale = max(0.05, scale)
        return scale, QPointF((self.width() - w * scale) / 2, (self.height() - h * scale) / 2)

    def _to_widget(self, rect) -> QRectF:
        scale, origin = self._view()
        x, y, w, h = rect
        # Page pixels → pixels of the cropped image: the crop and the image may differ in size by rounding.
        cx0, cy0, cx1, cy1 = self.crop
        sx = self.image.width() / max(1., cx1 - cx0) if self.image is not None else 1.
        sy = self.image.height() / max(1., cy1 - cy0) if self.image is not None else 1.
        return QRectF(origin.x() + (x - cx0) * sx * scale, origin.y() + (y - cy0) * sy * scale,
                      w * sx * scale, h * sy * scale)

    def element_at(self, point):
        found = []
        for element in self.elements:
            rect = self._to_widget(element['rect']).adjusted(-3, -3, 3, 3)
            if rect.contains(point):
                kind = element['id'].split('.', 1)[1] if '.' in element['id'] else 'panel'
                found.append((_PRIORITY.get(kind, 2), rect.width() * rect.height(), element))
        return min(found, key=lambda t: (t[0], t[1]))[2] if found else None

    def _mm_per_widget_px(self):
        scale, _ = self._view()
        cx0, _, cx1, _ = self.crop
        sx = self.image.width() / max(1., cx1 - cx0) if self.image is not None else 1.
        return 25.4 / self.dpi / max(1e-9, sx * scale)

    # ---- mouse
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            element = self.element_at(event.position())
            if element is not None:
                self._drag = (element, event.position())
                self._delta = QPointF()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            self._delta = event.position() - self._drag[1]
            self.update()
            return
        element = self.element_at(event.position())
        if element is not self._hover:
            self._hover = element
            self.setCursor(Qt.CursorShape.OpenHandCursor if element else Qt.CursorShape.ArrowCursor)
            self.setToolTip(f'{element["label"]}: drag to move it, double-click to change its text'
                            if element else '')
            self.update()

    def mouseReleaseEvent(self, event):
        if self._drag is not None and event.button() == Qt.MouseButton.LeftButton:
            element, _ = self._drag
            delta = event.position() - self._drag[1]
            self._drag = None
            self._delta = QPointF()
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            if abs(delta.x()) + abs(delta.y()) >= 2:
                k = self._mm_per_widget_px()
                self.moved.emit(element['id'], round(delta.x() * k, 2), round(delta.y() * k, 2))
            self.update()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        element = self.element_at(event.position())
        if element is not None:
            self.picked.emit(element['id'])

    def leaveEvent(self, event):
        self._hover = None
        self.update()
        super().leaveEvent(event)

    # ---- drawing
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), self.palette().base())
        if self.image is None:
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(self.rect().adjusted(12, 12, -12, -12),
                             int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), self.message)
            return
        scale, origin = self._view()
        target = QRectF(origin.x(), origin.y(), self.image.width() * scale, self.image.height() * scale)
        if self.transparent:                      # checkerboard: the page is not painted
            size = 8
            painter.save()
            painter.setClipRect(target)
            light, dark = QColor('#ffffff'), QColor('#dcdcdc')
            y = int(target.top())
            while y < target.bottom():
                x = int(target.left())
                while x < target.right():
                    painter.fillRect(x, y, size, size,
                                     light if ((x - int(target.left())) // size + (y - int(target.top())) // size) % 2
                                     else dark)
                    x += size
                y += size
            painter.restore()
        else:
            painter.fillRect(target, QColor('#ffffff'))
        painter.drawImage(target, self.image)
        painter.setPen(QPen(QColor(0, 0, 0, 60), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(target)
        accent = self.palette().highlight().color()
        if self._drag is not None:
            rect = self._to_widget(self._drag[0]['rect']).translated(self._delta)
            fill = QColor(accent)
            fill.setAlpha(40)
            painter.setBrush(QBrush(fill))
            painter.setPen(QPen(accent, 1.5, Qt.PenStyle.DashLine))
            painter.drawRect(rect)
        elif self._hover is not None:
            rect = self._to_widget(self._hover['rect'])
            painter.setPen(QPen(accent, 1.5, Qt.PenStyle.DashLine))
            painter.drawRect(rect)
            painter.setPen(accent)
            label_rect = QRectF(rect.left(), max(0., rect.top() - 16), 220, 14)
            painter.drawText(label_rect, int(Qt.AlignmentFlag.AlignLeft), self._hover['label'])
