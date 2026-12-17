"""The canvas of the Figure editor: the page, its objects, and everything done to them with the mouse.

* click selects (Shift adds); inside a plot the click also says *what* was touched — a curve, a legend entry, the
  title, an axis, a note — so the properties panel can show exactly that;
* drag moves (with guides that snap to the other objects and to the page), the handles resize and rotate, the
  points of a line or a curve are dragged one by one; a legend or a note of a plot is dragged inside its plot;
* the drawing tools create text, lines, arrows, curves, rectangles, ellipses, callouts and markers;
* every change is one step of undo.

Scene coordinates are points (1/72 inch) with the page's top-left corner at the origin.
"""
from __future__ import annotations

import copy
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QCursor, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView, QPlainTextEdit

from . import model, paint
from .panels import PanelCache

MM = model.PT_PER_MM
TOOLS = ('select', 'text', 'line', 'arrow', 'curve', 'rect', 'ellipse', 'callout', 'marker')
HANDLES = ((-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0))
CURSORS = {(-1, -1): Qt.CursorShape.SizeFDiagCursor, (1, 1): Qt.CursorShape.SizeFDiagCursor,
           (1, -1): Qt.CursorShape.SizeBDiagCursor, (-1, 1): Qt.CursorShape.SizeBDiagCursor,
           (0, -1): Qt.CursorShape.SizeVerCursor, (0, 1): Qt.CursorShape.SizeVerCursor,
           (-1, 0): Qt.CursorShape.SizeHorCursor, (1, 0): Qt.CursorShape.SizeHorCursor}
_CLIPBOARD = {'doc': None}
PART_NAMES = {'series': 'Curve', 'legend': 'Legend', 'entry': 'Legend entry', 'title': 'Title', 'xlabel': 'X label',
              'ylabel': 'Y label', 'y2label': 'Right label', 'xaxis': 'X axis', 'yaxis': 'Y axis',
              'y2axis': 'Right axis', 'text': 'Note', 'label': 'Label', 'plot': 'Plot'}


def accent() -> QColor:
    try:
        from spm_studio.shared.appearance import colors
        return QColor(colors().get('accent', '#2f6fde'))
    except Exception:
        return QColor('#2f6fde')


class ItemGfx(QGraphicsItem):
    """One object of the document on the canvas. It only draws: all the mouse work is done by the scene."""

    def __init__(self, figure, item_id):
        super().__init__()
        self.figure = figure
        self.item_id = item_id
        self._rect = QRectF()
        self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)

    def item(self):
        return model.find(self.figure.doc, self.item_id)

    def refresh(self):
        item = self.item()
        if item is None:
            return
        rect = paint.extent(self.figure.doc, item, self.figure.cache)
        rotation = float(item.get('rot', 0.0) or 0.0)
        if rotation:
            centre = paint.rect_pt(item).center()
            rect = QTransform().translate(centre.x(), centre.y()).rotate(rotation).translate(
                -centre.x(), -centre.y()).mapRect(rect)
        rect = rect.adjusted(-2, -2, 2, 2)
        if rect != self._rect:
            self.prepareGeometryChange()
            self._rect = rect
        self.setVisible(not item.get('hidden'))
        self.update()

    def boundingRect(self):
        return self._rect

    def paint(self, painter, option, widget=None):
        item = self.item()
        if item is not None:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            paint.paint_item(painter, self.figure.doc, item, self.figure.cache)


class FigureScene(QGraphicsScene):
    changed_doc = Signal()                 # the document was modified (or undone)
    selection_changed = Signal()
    message = Signal(str)
    edit_requested = Signal(dict)          # double click on a text: {'item': id, 'kind': ..., 'ref': ..., 'index': ...}
    tool_changed = Signal(str)
    context_requested = Signal(object, str)   # global position, item id ('' on the page)

    def __init__(self, doc: dict, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.cache = PanelCache()
        self.gfx = {}
        self.selected = []
        self.sub = None                    # {'item': id, 'kind': ..., 'ref': ..., 'index': ...}
        self.tool = 'select'
        self.snap = True
        self.modified = False
        self._undo, self._redo = [], []
        self._pending = None
        self._merge = (None, 0.0)
        self._mode = None
        self._press = None
        self._drag = {}
        self._guides = []
        self._band = None
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self.sync)
        self.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.sync()

    # ------------------------------------------------------------------ document <-> canvas
    def page_rect(self) -> QRectF:
        return QRectF(0, 0, self.doc['page']['w'] * MM, self.doc['page']['h'] * MM)

    def sync(self):
        """Make the canvas show the document: objects appear, disappear, restack and are drawn again when their
        drawing changed."""
        ids = [i['id'] for i in self.doc['items']]
        for gone in [k for k in self.gfx if k not in ids]:
            self.removeItem(self.gfx.pop(gone))
            self.cache.forget(gone)
        for z, item in enumerate(self.doc['items']):
            g = self.gfx.get(item['id'])
            if g is None:
                g = self.gfx[item['id']] = ItemGfx(self, item['id'])
                self.addItem(g)
            g.setZValue(z)
            g.setPos(0, 0)
            g.refresh()
        page = self.page_rect()
        margin = max(page.width(), page.height()) * 0.6 + 80
        self.setSceneRect(page.adjusted(-margin, -margin, margin, margin))
        before = list(self.selected)
        self.selected = [i for i in self.selected if i in ids]
        if self.sub is not None and (self.sub['item'] not in ids or not self._sub_exists()):
            self.sub = None
        if before != self.selected:
            self.selection_changed.emit()
        self.update()

    def sync_soon(self):
        if not self._sync_timer.isActive():
            self._sync_timer.start(0)

    def _sub_exists(self) -> bool:
        item = model.find(self.doc, self.sub['item'])
        if item is None:
            return False
        kind, ref = self.sub['kind'], self.sub.get('ref', '')
        if kind == 'series':
            return model.find_series(item, ref) is not None
        if kind in ('legend', 'entry'):
            return model.find_sub(item, 'legends', ref) is not None
        if kind == 'text':
            return model.find_sub(item, 'texts', ref) is not None
        return True

    # ------------------------------------------------------------------ undo
    def begin(self):
        if self._pending is None:
            self._pending = model.snapshot(self.doc)

    def commit(self, merge=None):
        """End a change started with :meth:`begin`; consecutive changes with the same ``merge`` key (typing in a
        field, turning a spin box) are one step of undo."""
        before, self._pending = self._pending, None
        if before is None:
            return False
        if before['items'] == self.doc['items'] and before['page'] == self.doc['page'] and \
                before['name'] == self.doc['name']:
            self.sync_soon()
            return False
        now = time.monotonic()
        if not (merge is not None and self._merge[0] == merge and now - self._merge[1] < 1.5 and self._undo):
            self._undo.append(before)
            del self._undo[:-120]
        self._merge = (merge, now)
        self._redo.clear()
        self.modified = True
        self.sync()
        self.changed_doc.emit()
        return True

    def edit(self, change, merge=None):
        """Run ``change()`` as one undoable step."""
        self.begin()
        try:
            change()
        except Exception:
            self.commit(merge)
            raise
        return self.commit(merge)

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        if not self._undo:
            return
        self._redo.append(model.snapshot(self.doc))
        model.restore(self.doc, self._undo.pop())
        self._after_history()

    def redo(self):
        if not self._redo:
            return
        self._undo.append(model.snapshot(self.doc))
        model.restore(self.doc, self._redo.pop())
        self._after_history()

    def _after_history(self):
        self._merge = (None, 0.0)
        self.modified = True
        self.sync()
        self.changed_doc.emit()
        self.selection_changed.emit()

    # ------------------------------------------------------------------ selection
    def select(self, ids, sub=None):
        ids = [i for i in ids if model.find(self.doc, i) is not None]
        if ids != self.selected or sub != self.sub:
            self.selected = ids
            self.sub = sub
            self.selection_changed.emit()
            self.update()

    def select_all(self):
        self.select([i['id'] for i in self.doc['items'] if not i.get('hidden') and not i.get('locked')])

    def selected_items(self) -> list:
        return [i for i in (model.find(self.doc, s) for s in self.selected) if i is not None]

    def one(self):
        items = self.selected_items()
        return items[0] if len(items) == 1 else None

    def set_tool(self, tool: str):
        tool = tool if tool in TOOLS else 'select'
        if tool != self.tool:
            self.tool = tool
            self.tool_changed.emit(tool)
        for view in self.views():
            view.viewport().setCursor(Qt.CursorShape.ArrowCursor if tool == 'select' else Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------ geometry helpers
    def view_scale(self) -> float:
        views = self.views()
        return max(1e-3, views[0].transform().m11()) if views else 1.0

    def to_local(self, item: dict, pos: QPointF) -> QPointF:
        """A point of the page in the frame of an object (its rotation undone)."""
        rotation = float(item.get('rot', 0.0) or 0.0)
        if not rotation:
            return pos
        c = paint.rect_pt(item).center()
        return QTransform().translate(c.x(), c.y()).rotate(-rotation).translate(-c.x(), -c.y()).map(pos)

    def to_page(self, item: dict) -> QTransform:
        rotation = float(item.get('rot', 0.0) or 0.0)
        c = paint.rect_pt(item).center()
        return QTransform().translate(c.x(), c.y()).rotate(rotation).translate(-c.x(), -c.y())

    def item_at(self, pos: QPointF, *, skip=()):
        """``(item, part)`` under a point of the page: the object on top first; ``part`` only for plots."""
        tolerance = 5.0 / self.view_scale()
        for item in reversed(self.doc['items']):
            if item.get('hidden') or item.get('locked') or item['id'] in skip:
                continue
            p = self.to_local(item, pos)
            if item['type'] in ('plot', 'colorbar'):
                rect = paint.rect_pt(item)
                part = self.cache.get(self.doc, item).hit(p.x() - rect.x(), p.y() - rect.y(), max(3.0, tolerance))
                if part is not None:
                    return item, part
            elif paint.hit_shape(self.doc, item, self.cache).contains(p):
                return item, None
        return None, None

    def container_at(self, pos: QPointF):
        """The plot, scan or picture a new annotation at ``pos`` belongs to (``None`` on the bare page)."""
        for item in reversed(self.doc['items']):
            if item.get('hidden') or item['type'] not in ('plot', 'scan', 'picture'):
                continue
            if paint.rect_pt(item).contains(self.to_local(item, pos)):
                return item
        return None

    def handle_rects(self, item: dict) -> list:
        """``[(key, QPointF in page coordinates)]`` of the handles of one selected object."""
        out = []
        t = self.to_page(item)
        if 'pts' in item:
            if item['type'] != 'marker':
                for n, (x, y) in enumerate(item['pts']):
                    out.append((('point', n), t.map(QPointF(x * MM, y * MM))))
            return out
        rect = paint.rect_pt(item)
        cx, cy = rect.center().x(), rect.center().y()
        for hx, hy in HANDLES:
            out.append((('size', hx, hy), t.map(QPointF(cx + hx * rect.width() / 2, cy + hy * rect.height() / 2))))
        out.append((('rotate',), t.map(QPointF(cx, rect.top() - 18.0 / self.view_scale()))))
        if 'tip' in item:
            out.append((('tip',), QPointF(item['tip'][0] * MM, item['tip'][1] * MM)))
        return out

    def handle_at(self, pos: QPointF):
        item = self.one()
        if item is None or item.get('locked'):
            return None
        reach = 6.0 / self.view_scale()
        for key, point in reversed(self.handle_rects(item)):
            if abs(point.x() - pos.x()) <= reach and abs(point.y() - pos.y()) <= reach:
                return key
        return None

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, event):
        pos = event.scenePos()
        if event.button() == Qt.MouseButton.RightButton:
            item, part = self.item_at(pos)
            if item is not None and item['id'] not in self.selected:
                self.select(model.group_members(self.doc, item['id']), self._sub(item, part))
            self.context_requested.emit(event.screenPos(), item['id'] if item else '')
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._press = pos
        self._drag = {}
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self.tool != 'select':
            self._mode = 'create'
            self._band = QRectF(pos, pos)
            event.accept()
            return
        handle = self.handle_at(pos)
        if handle is not None:
            item = self.one()
            self.begin()
            self._mode = handle[0]
            self._drag = {'handle': handle, 'item': item['id'], 'start': copy.deepcopy(item),
                          'kids': {k['id']: copy.deepcopy(k) for k in model.descendants(self.doc, item['id'])}}
            event.accept()
            return
        item, part = self.item_at(pos)
        if item is None:
            self._mode = 'band'
            self._band = QRectF(pos, pos)
            self._drag = {'add': list(self.selected) if shift else []}
            if not shift:
                self.select([])
            event.accept()
            return
        members = model.group_members(self.doc, item['id'])
        sub = self._sub(item, part)
        if shift:
            if item['id'] in self.selected:
                self.select([i for i in self.selected if i not in members])
                self._mode = None
                return
            self.select(self.selected + [m for m in members if m not in self.selected])
        elif item['id'] not in self.selected or sub != self.sub:
            self.select(members if item['id'] not in self.selected else self.selected, sub)
        self._mode = 'move?'
        self._drag = {'item': item['id'], 'part': part, 'sub': sub}
        event.accept()

    def _sub(self, item, part):
        if part is None or part.kind == 'plot':
            return None
        return {'item': item['id'], 'kind': part.kind, 'ref': part.ref, 'index': part.index}

    def mouseMoveEvent(self, event):
        pos = event.scenePos()
        mods = event.modifiers()
        if self._mode is None:
            self._hover(pos)
            return
        delta = pos - self._press
        if self._mode == 'move?':
            if math.hypot(delta.x(), delta.y()) * self.view_scale() < 4.0:
                return
            self._start_move()
        mode = self._mode
        if mode == 'move':
            self._do_move(delta, mods)
        elif mode == 'legend':
            self._do_legend(delta)
        elif mode == 'note':
            self._do_note(pos)
        elif mode == 'size':
            self._do_resize(pos, mods)
        elif mode == 'rotate':
            self._do_rotate(pos, mods)
        elif mode in ('point', 'tip'):
            self._do_point(pos, mods)
        elif mode in ('band', 'create'):
            self._band = QRectF(self._press, pos).normalized()
            if mode == 'create' and self.tool in ('line', 'arrow', 'curve'):
                self._drag['end'] = self._angle_snap(self._press, pos, mods)
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.scenePos()
        mode, self._mode = self._mode, None
        self._guides = []
        if mode == 'move':
            delta = self._drag.get('delta', QPointF(0, 0))
            for g in self.gfx.values():
                g.setPos(0, 0)
            model.move(self.doc, self._drag['ids'], delta.x() / MM, delta.y() / MM)
            self.commit()
        elif mode in ('legend', 'note', 'size', 'rotate', 'point', 'tip'):
            self.commit()
        elif mode == 'band':
            band, self._band = self._band, None
            chosen = list(self._drag.get('add', []))
            if band is not None and (band.width() > 2 or band.height() > 2):
                for item in self.doc['items']:
                    if item.get('hidden') or item.get('locked') or item['id'] in chosen:
                        continue
                    if band.contains(self.to_page(item).mapRect(paint.rect_pt(item))):
                        chosen.append(item['id'])
            self.select(chosen)
        elif mode == 'create':
            band, self._band = self._band, None
            self._create(self._press, pos, band, event.modifiers())
        self._drag = {}
        self.update()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._mode = None
        item, part = self.item_at(event.scenePos())
        if item is None:
            return
        self.request_edit(item, part)
        event.accept()

    def request_edit(self, item, part=None):
        """Ask the view to edit, in place, the text that was double-clicked."""
        kind = item['type']
        if kind in ('text', 'callout'):
            self.edit_requested.emit({'item': item['id'], 'kind': 'item'})
        elif kind == 'marker':
            self.edit_requested.emit({'item': item['id'], 'kind': 'marker'})
        elif kind == 'scan':
            self.edit_requested.emit({'item': item['id'], 'kind': 'scan'})
        elif part is not None and part.kind in ('title', 'xlabel', 'ylabel', 'y2label', 'text', 'entry', 'label'):
            self.edit_requested.emit({'item': item['id'], 'kind': part.kind, 'ref': part.ref, 'index': part.index})
        elif part is not None and part.kind == 'plot' and kind == 'plot' and not str(item['title'].get('text') or '').strip():
            self.edit_requested.emit({'item': item['id'], 'kind': 'title', 'ref': '', 'index': -1})

    def _hover(self, pos):
        cursor = Qt.CursorShape.ArrowCursor
        if self.tool != 'select':
            cursor = Qt.CursorShape.CrossCursor
        else:
            handle = self.handle_at(pos)
            if handle is not None:
                if handle[0] == 'size':
                    cursor = CURSORS[(handle[1], handle[2])]
                elif handle[0] == 'rotate':
                    cursor = Qt.CursorShape.CrossCursor
                else:
                    cursor = Qt.CursorShape.SizeAllCursor
        for view in self.views():
            view.viewport().setCursor(cursor)
        text = f'{pos.x() / MM:.1f}, {pos.y() / MM:.1f} mm'
        host = self.container_at(pos)
        if host is not None and host['type'] == 'plot':
            panel = self.cache.get(self.doc, host)
            if panel.to_data is not None:
                rect = paint.rect_pt(host)
                p = self.to_local(host, pos)
                try:
                    x, y = panel.to_data(p.x() - rect.x(), p.y() - rect.y())
                    text += f'     x = {x:.5g}   y = {y:.5g}'
                except Exception:
                    pass
        elif host is not None and host['type'] == 'scan':
            rect = paint.rect_pt(host)
            p = self.to_local(host, pos)
            size = host.get('size_nm') or [0.0, 0.0]
            if rect.width() and rect.height():
                text += (f'     X = {(p.x() - rect.x()) / rect.width() * size[0]:.4g} nm   '
                         f'Y = {(rect.bottom() - p.y()) / rect.height() * size[1]:.4g} nm')
        self.message.emit(text)

    # ---- moving
    def _start_move(self):
        part = self._drag.get('part')
        item = model.find(self.doc, self._drag['item'])
        self.begin()
        if item is not None and part is not None and part.kind in ('legend', 'entry'):
            legend = model.find_sub(item, 'legends', part.ref)
            panel = self.cache.get(self.doc, item)
            box = (panel.find('legend', part.ref) or part).box
            self._mode = 'legend'
            self._drag.update(legend=legend['id'], box=box, size=panel.size)
            return
        if item is not None and part is not None and part.kind == 'text':
            note = model.find_sub(item, 'texts', part.ref)
            self._mode = 'note'
            self._drag.update(note=note['id'], start=copy.deepcopy(note))
            return
        ids = [i for i in self.selected if not (model.find(self.doc, i) or {}).get('locked')]
        ids = [i for i in ids if (model.find(self.doc, i) or {}).get('parent') not in ids]
        moving = set(ids)
        for i in ids:
            moving.update(k['id'] for k in model.descendants(self.doc, i))
        self._mode = 'move'
        self._drag.update(ids=ids, moving=moving, box=model.union(self.doc, ids), delta=QPointF(0, 0))

    def _do_move(self, delta, mods):
        if mods & Qt.KeyboardModifier.ShiftModifier:            # along one axis
            if abs(delta.x()) > abs(delta.y()):
                delta = QPointF(delta.x(), 0.0)
            else:
                delta = QPointF(0.0, delta.y())
        self._guides = []
        if self.snap and not (mods & Qt.KeyboardModifier.ControlModifier) and self._drag.get('box'):
            delta = self._snap(delta)
        self._drag['delta'] = delta
        for item_id in self._drag['moving']:
            g = self.gfx.get(item_id)
            if g is not None:
                g.setPos(delta)
        self.update()

    def _snap(self, delta: QPointF) -> QPointF:
        """Pull the moved objects onto the edges and centres of the page and of the other objects."""
        x, y, w, h = (v * MM for v in self._drag['box'])
        x += delta.x()
        y += delta.y()
        reach = 6.0 / self.view_scale()
        page = self.page_rect()
        xs = [page.left(), page.center().x(), page.right()]
        ys = [page.top(), page.center().y(), page.bottom()]
        for item in self.doc['items']:
            if item['id'] in self._drag['moving'] or item.get('hidden'):
                continue
            r = self.to_page(item).mapRect(paint.rect_pt(item))
            xs += [r.left(), r.center().x(), r.right()]
            ys += [r.top(), r.center().y(), r.bottom()]

        def best(mine, others):
            found = None
            for m in mine:
                for o in others:
                    d = o - m
                    if abs(d) <= reach and (found is None or abs(d) < abs(found[0])):
                        found = (d, o)
            return found
        fx = best([x, x + w / 2, x + w], xs)
        fy = best([y, y + h / 2, y + h], ys)
        scene = self.sceneRect()
        if fx:
            delta = QPointF(delta.x() + fx[0], delta.y())
            self._guides.append((QPointF(fx[1], scene.top()), QPointF(fx[1], scene.bottom())))
        if fy:
            delta = QPointF(delta.x(), delta.y() + fy[0])
            self._guides.append((QPointF(scene.left(), fy[1]), QPointF(scene.right(), fy[1])))
        return delta

    def _do_legend(self, delta):
        item = model.find(self.doc, self._drag['item'])
        legend = model.find_sub(item, 'legends', self._drag['legend']) if item else None
        if legend is None:
            return
        d = self._rotated_delta(item, delta)
        box, (width, height) = self._drag['box'], self._drag['size']
        legend['loc'] = 'free'
        legend['x'] = (box[0] + d.x()) / width
        legend['y'] = (box[1] + d.y()) / height
        self.sync_soon()

    def _rotated_delta(self, item, delta: QPointF) -> QPointF:
        rotation = float(item.get('rot', 0.0) or 0.0)
        return QTransform().rotate(-rotation).map(delta) if rotation else delta

    def _do_note(self, pos):
        item = model.find(self.doc, self._drag['item'])
        note = model.find_sub(item, 'texts', self._drag['note']) if item else None
        if note is None:
            return
        start = self._drag['start']
        rect = paint.rect_pt(item)
        panel = self.cache.get(self.doc, item)
        a = self.to_local(item, self._press)
        b = self.to_local(item, pos)
        if note.get('coords') == 'axes' or panel.to_data is None:
            note['coords'] = 'axes'
            note['x'] = start['x'] + (b.x() - a.x()) / rect.width()
            note['y'] = start['y'] - (b.y() - a.y()) / rect.height()
        else:
            x0, y0 = panel.to_data(a.x() - rect.x(), a.y() - rect.y())
            x1, y1 = panel.to_data(b.x() - rect.x(), b.y() - rect.y())
            log_x = item['xaxis'].get('scale') == 'log'
            log_y = item['yaxis'].get('scale') == 'log'
            note['x'] = start['x'] * (x1 / x0) if (log_x and x0 > 0 and x1 > 0) else start['x'] + (x1 - x0)
            note['y'] = start['y'] * (y1 / y0) if (log_y and y0 > 0 and y1 > 0) else start['y'] + (y1 - y0)
        self.sync_soon()

    # ---- resizing, rotating, points
    def _do_resize(self, pos, mods):
        item = model.find(self.doc, self._drag['item'])
        start = self._drag['start']
        if item is None:
            return
        _key, hx, hy = self._drag['handle']
        rotation = float(start.get('rot', 0.0) or 0.0)
        old = paint.rect_pt(start)
        centre = old.center()
        back = QTransform().translate(centre.x(), centre.y()).rotate(-rotation).translate(-centre.x(), -centre.y())
        p = back.map(pos)
        left, top, right, bottom = old.left(), old.top(), old.right(), old.bottom()
        least = 2.0 * MM
        if hx < 0:
            left = min(p.x(), right - least)
        elif hx > 0:
            right = max(p.x(), left + least)
        if hy < 0:
            top = min(p.y(), bottom - least)
        elif hy > 0:
            bottom = max(p.y(), top + least)
        keep = item['type'] in ('scan', 'picture') and item.get('keep_aspect', True)
        if bool(mods & Qt.KeyboardModifier.ShiftModifier) != keep and old.height() > 0 and hx and hy:
            ratio = old.width() / old.height()
            w, h = right - left, bottom - top
            if w / h > ratio:
                h = w / ratio
            else:
                w = h * ratio
            if hx < 0:
                left = right - w
            else:
                right = left + w
            if hy < 0:
                top = bottom - h
            else:
                bottom = top + h
        elif keep and (hx == 0 or hy == 0) and old.height() > 0 and old.width() > 0:
            ratio = old.width() / old.height()
            if hx == 0:
                w = (bottom - top) * ratio
                left, right = centre.x() - w / 2, centre.x() + w / 2
            else:
                h = (right - left) / ratio
                top, bottom = centre.y() - h / 2, centre.y() + h / 2
        new = QRectF(QPointF(left, top), QPointF(right, bottom))
        if rotation:
            # the corner that is not dragged must stay where it is on the page
            forward = QTransform().translate(centre.x(), centre.y()).rotate(rotation).translate(-centre.x(), -centre.y())
            where = forward.map(new.center())
            new.moveCenter(where)
        # start again from the object as it was, so that the attached objects follow without drifting
        self._restore_start()
        item = model.find(self.doc, self._drag['item'])
        model.set_bounds(self.doc, item, new.x() / MM, new.y() / MM, new.width() / MM, new.height() / MM)
        if item['type'] == 'text':
            item['wrap'] = True
        self._refresh_moved(item)

    def _restore_start(self):
        item = model.find(self.doc, self._drag['item'])
        item.clear()
        item.update(copy.deepcopy(self._drag['start']))
        for kid_id, kid in self._drag['kids'].items():
            target = model.find(self.doc, kid_id)
            if target is not None:
                target.clear()
                target.update(copy.deepcopy(kid))

    def _refresh_moved(self, item):
        for target in [item] + model.descendants(self.doc, item['id']):
            g = self.gfx.get(target['id'])
            if g is not None:
                g.refresh()
        self.update()

    def _do_rotate(self, pos, mods):
        item = model.find(self.doc, self._drag['item'])
        if item is None:
            return
        centre = paint.rect_pt(item).center()
        angle = math.degrees(math.atan2(pos.x() - centre.x(), -(pos.y() - centre.y())))
        if mods & Qt.KeyboardModifier.ShiftModifier:
            angle = round(angle / 15.0) * 15.0
        elif abs(angle - round(angle / 90.0) * 90.0) < 2.0:
            angle = round(angle / 90.0) * 90.0
        item['rot'] = float(angle) % 360.0 if angle % 360.0 else 0.0
        self._refresh_moved(item)

    def _angle_snap(self, a: QPointF, b: QPointF, mods) -> QPointF:
        if not (mods & Qt.KeyboardModifier.ShiftModifier):
            return b
        length = math.hypot(b.x() - a.x(), b.y() - a.y())
        angle = round(math.atan2(b.y() - a.y(), b.x() - a.x()) / (math.pi / 12)) * (math.pi / 12)
        return QPointF(a.x() + length * math.cos(angle), a.y() + length * math.sin(angle))

    def _do_point(self, pos, mods):
        item = model.find(self.doc, self._drag['item'])
        if item is None:
            return
        handle = self._drag['handle']
        if handle[0] == 'tip':
            item['tip'] = [pos.x() / MM, pos.y() / MM]
        else:
            n = handle[1]
            pts = item['pts']
            if item['type'] == 'line' and len(pts) == 2:
                other = pts[1 - n]
                pos = self._angle_snap(QPointF(other[0] * MM, other[1] * MM), pos, mods)
            pts[n] = [pos.x() / MM, pos.y() / MM]
        self._refresh_moved(item)

    # ---- creating
    def _next_color(self, kinds) -> str:
        """The next default colour for a drawn object: the default palette of the app (else the built-in fading
        colours), counted over the objects of the same kind already on the page."""
        from ..core.palettes import color
        return color(len([i for i in self.doc['items'] if i['type'] in kinds]))

    def _create(self, a: QPointF, b: QPointF, band, mods):
        tool = self.tool
        dragged = band is not None and (band.width() > 3 or band.height() > 3)
        host = self.container_at(a)
        made = None

        def build():
            nonlocal made
            if tool == 'text':
                item = model.item_defaults('text')
                item.update(text='Text', x=a.x() / MM, y=a.y() / MM)
                if dragged and band.width() > 12 * MM:
                    item.update(x=band.x() / MM, y=band.y() / MM, wrap=True)
                    item['w'], item['h'] = band.width() / MM, max(band.height() / MM, paint.text_size(item)[1])
                else:
                    item['w'], item['h'] = paint.text_size(item)
                    item['y'] -= item['h'] / 2
            elif tool in ('line', 'arrow', 'curve'):
                end = self._drag.get('end', b) if dragged else QPointF(a.x() + 25 * MM, a.y())
                item = model.item_defaults('curve' if tool == 'curve' else 'line')
                if tool == 'curve':
                    mid = QPointF((a.x() + end.x()) / 2 - (end.y() - a.y()) * 0.18, (a.y() + end.y()) / 2 + (end.x() - a.x()) * 0.18)
                    item['pts'] = [[a.x() / MM, a.y() / MM], [mid.x() / MM, mid.y() / MM], [end.x() / MM, end.y() / MM]]
                else:
                    item['pts'] = [[a.x() / MM, a.y() / MM], [end.x() / MM, end.y() / MM]]
                if tool == 'arrow':
                    item.update(end='arrow', name='Arrow')
                item['color'] = self._next_color(('line', 'curve'))      # v0.0.41: default colours, in turn
            elif tool in ('rect', 'ellipse'):
                item = model.item_defaults(tool)
                box = band if dragged else QRectF(a.x() - 15 * MM, a.y() - 10 * MM, 30 * MM, 20 * MM)
                if dragged and (mods & Qt.KeyboardModifier.ShiftModifier):
                    side = max(box.width(), box.height())
                    box = QRectF(box.x(), box.y(), side, side)
                item.update(x=box.x() / MM, y=box.y() / MM, w=box.width() / MM, h=box.height() / MM)
                item['edge'] = self._next_color(('rect', 'ellipse'))
            elif tool == 'callout':
                item = model.item_defaults('callout')
                item.update(text='Note', tip=[a.x() / MM, a.y() / MM])
                item['w'], item['h'] = paint.text_size(item)
                where = b if dragged else QPointF(a.x() + 14 * MM, a.y() - 12 * MM)
                item.update(x=where.x() / MM, y=where.y() / MM - item['h'] / 2)
            elif tool == 'marker':
                item = model.item_defaults('marker')
                item['pts'] = [[a.x() / MM, a.y() / MM]]
                count = len([i for i in self.doc['items'] if i['type'] == 'marker' and
                             i.get('parent', '') == (host['id'] if host else '')])
                item['label'] = str(count + 1)
                if host is not None and host['type'] == 'scan':
                    item.update(color='#ffffff', edge='#111111', label_color='#ffffff')
            else:
                return
            made = model.add(self.doc, item)
            if host is not None:
                model.attach(self.doc, made, host['id'])
        self.edit(build)
        self.set_tool('select')
        if made is not None:
            self.select([made['id']])
            if made['type'] in ('text', 'callout'):
                self.edit_requested.emit({'item': made['id'], 'kind': 'item', 'new': True})

    # ------------------------------------------------------------------ text of a part
    def part_text(self, where: dict) -> str:
        item = model.find(self.doc, where['item'])
        if item is None:
            return ''
        kind = where['kind']
        if kind == 'item':
            return str(item.get('text', ''))
        if kind == 'marker':
            return str(item.get('label', ''))
        if kind == 'scan':
            return str(item.get('title', '') or item.get('channel', ''))
        if kind == 'title':
            return str(item['title'].get('text', ''))
        if kind in ('xlabel', 'ylabel', 'y2label'):
            return str(item[{'xlabel': 'xaxis', 'ylabel': 'yaxis', 'y2label': 'y2axis'}[kind]]['label'].get('text', ''))
        if kind == 'label':
            return str(item['label'].get('text', ''))
        if kind == 'text':
            note = model.find_sub(item, 'texts', where.get('ref', ''))
            return str(note.get('text', '')) if note else ''
        if kind == 'entry':
            legend = model.find_sub(item, 'legends', where.get('ref', ''))
            entry = legend['entries'][where['index']] if legend and 0 <= where.get('index', -1) < len(legend['entries']) else None
            if entry is None:
                return ''
            if 'section' in entry:
                return str(entry['section'])
            if 'series' in entry:
                series = model.find_series(item, entry['series'])
                return str(series.get('label', '')) if series else ''
            return str(entry.get('label', ''))
        return ''

    def set_part_text(self, where: dict, text: str):
        """Write a text edited in place (a title, a label, a legend entry — which renames its curve — a note)."""
        def change():
            item = model.find(self.doc, where['item'])
            if item is None:
                return
            kind = where['kind']
            if kind == 'item':
                item['text'] = text
                if not item.get('wrap'):
                    cx = item['x'] + (item['w'] / 2 if item.get('align') == 'center' else (item['w'] if item.get('align') == 'right' else 0.0))
                    item['w'], item['h'] = paint.text_size(item)
                    item['x'] = cx - (item['w'] / 2 if item.get('align') == 'center' else (item['w'] if item.get('align') == 'right' else 0.0))
                else:
                    item['h'] = max(item['h'], paint.text_size(item, item['w'])[1])
                if item['type'] == 'text' and item.get('role') != 'panel-letter':
                    item['name'] = 'Text'
            elif kind == 'marker':
                item['label'] = text
            elif kind == 'scan':
                item['title'] = text
            elif kind == 'title':
                item['title']['text'] = text
            elif kind in ('xlabel', 'ylabel', 'y2label'):
                item[{'xlabel': 'xaxis', 'ylabel': 'yaxis', 'y2label': 'y2axis'}[kind]]['label']['text'] = text
            elif kind == 'label':
                item['label']['text'] = text
            elif kind == 'text':
                note = model.find_sub(item, 'texts', where.get('ref', ''))
                if note is not None:
                    note['text'] = text
            elif kind == 'entry':
                legend = model.find_sub(item, 'legends', where.get('ref', ''))
                if legend is None or not 0 <= where.get('index', -1) < len(legend['entries']):
                    return
                entry = legend['entries'][where['index']]
                if 'section' in entry:
                    entry['section'] = text
                elif 'series' in entry:
                    series = model.find_series(item, entry['series'])
                    if series is not None:
                        series['label'] = text
                else:
                    entry['label'] = text
        self.edit(change)

    def part_rect(self, where: dict) -> QRectF:
        """Where a text edited in place is on the page (its box before rotation)."""
        item = model.find(self.doc, where['item'])
        if item is None:
            return QRectF()
        rect = paint.rect_pt(item)
        kind = where['kind']
        if kind in ('item', 'scan'):
            return rect
        if kind == 'marker':
            x, y = item['pts'][0]
            return QRectF(x * MM + 6, y * MM - 8, 60, 16)
        panel = self.cache.get(self.doc, item)
        part = panel.find(kind, where.get('ref', ''), where.get('index', -1))
        if part is None:
            return QRectF(rect.left(), rect.top() - 18, rect.width(), 16) if kind == 'title' else rect
        return QRectF(rect.x() + part.box[0], rect.y() + part.box[1], part.box[2], part.box[3])

    # ------------------------------------------------------------------ commands
    def delete_selected(self):
        if self.sub is not None and self.sub['kind'] in ('series', 'text', 'legend', 'entry'):
            sub = dict(self.sub)

            def change():
                item = model.find(self.doc, sub['item'])
                if item is None:
                    return
                if sub['kind'] == 'series':
                    item['series'] = [s for s in item['series'] if s['id'] != sub['ref']]
                    for legend in item['legends']:
                        legend['entries'] = [e for e in legend['entries'] if e.get('series') != sub['ref']]
                    self.doc['items'] = [i for i in self.doc['items'] if not (
                        i['type'] == 'colorbar' and i.get('parent') == item['id'] and i.get('series') == sub['ref'])]
                elif sub['kind'] == 'text':
                    item['texts'] = [t for t in item['texts'] if t['id'] != sub['ref']]
                elif sub['kind'] == 'legend':
                    item['legends'] = [g for g in item['legends'] if g['id'] != sub['ref']]
                elif sub['kind'] == 'entry':
                    legend = model.find_sub(item, 'legends', sub['ref'])
                    if legend is not None and 0 <= sub['index'] < len(legend['entries']):
                        entry = legend['entries'][sub['index']]
                        if 'series' in entry:
                            entry['hidden'] = True
                        else:
                            del legend['entries'][sub['index']]
            self.sub = None
            self.edit(change)
            self.selection_changed.emit()
            return
        ids = [i for i in self.selected if not (model.find(self.doc, i) or {}).get('locked')]
        if ids:
            self.edit(lambda: model.remove(self.doc, ids))
            self.select([])

    def nudge(self, dx, dy):
        ids = [i for i in self.selected if (model.find(self.doc, i) or {}).get('parent') not in self.selected]
        if ids:
            self.edit(lambda: model.move(self.doc, ids, dx, dy), merge=('nudge', tuple(ids)))

    def duplicate(self):
        made = []
        self.edit(lambda: made.extend(model.duplicate(self.doc, list(self.selected))))
        self.select(made)

    def copy(self):
        if self.selected:
            _CLIPBOARD['doc'] = model.copy_items(self.doc, self.selected)
        return bool(self.selected)

    def cut(self):
        if self.copy():
            self.delete_selected()

    def can_paste(self):
        return _CLIPBOARD['doc'] is not None

    def paste(self, shift=4.0):
        clip = _CLIPBOARD['doc']
        if clip is None:
            return
        made = []
        self.edit(lambda: made.extend(model.paste_items(self.doc, clip, shift, shift)))
        self.select(made)

    def restack(self, how):
        if self.selected:
            self.edit(lambda: model.restack(self.doc, list(self.selected), how))

    def align(self, how):
        if self.selected:
            self.edit(lambda: model.align(self.doc, list(self.selected), how))

    def group(self):
        if len(self.selected) > 1:
            self.edit(lambda: model.group(self.doc, list(self.selected)))

    def ungroup(self):
        if self.selected:
            self.edit(lambda: model.ungroup(self.doc, list(self.selected)))

    # ------------------------------------------------------------------ what is drawn around the objects
    def drawBackground(self, painter, rect):
        try:
            from spm_studio.shared.appearance import colors
            base = QColor(colors().get('background', '#e9ebee'))
        except Exception:
            base = QColor('#e9ebee')
        dark = base.lightnessF() < 0.5
        painter.fillRect(rect, base.lighter(118) if dark else base.darker(106))
        page = self.page_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawRect(page.translated(2.0, 2.5))
        background = self.doc['page'].get('background', '#ffffff')
        if paint.is_clear(background):
            self._checker(painter, page)
        else:
            painter.setBrush(paint.qcolor(background))
            painter.drawRect(page)
        pen = QPen(QColor(0, 0, 0, 70))
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(page)

    @staticmethod
    def _checker(painter, page):
        step = 8.0
        painter.save()
        painter.setClipRect(page)
        painter.fillRect(page, QColor('#ffffff'))
        painter.setBrush(QColor('#e3e3e3'))
        y, row = page.top(), 0
        while y < page.bottom():
            x = page.left() + (step if row % 2 else 0.0)
            while x < page.right():
                painter.drawRect(QRectF(x, y, step, step))
                x += 2 * step
            y += step
            row += 1
        painter.restore()

    def drawForeground(self, painter, rect):
        scale = self.view_scale()
        colour = accent()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        thin = QPen(colour)
        thin.setCosmetic(True)
        thin.setWidthF(1.2)
        moving = self._mode == 'move'
        delta = self._drag.get('delta', QPointF(0, 0)) if moving else QPointF(0, 0)
        for item in self.selected_items():
            t = self.to_page(item)
            box = paint.rect_pt(item)
            if 'pts' in item and item['type'] != 'marker':
                outline = t.map(paint.line_path(item))
            else:
                if item['type'] == 'marker':
                    size = float(item.get('size', 8.0)) + 6.0
                    c = QPointF(item['pts'][0][0] * MM, item['pts'][0][1] * MM)
                    box = QRectF(c.x() - size / 2, c.y() - size / 2, size, size)
                outline = QPainterPath()
                outline.addPolygon(t.map(QPolygonF(box)))
                outline.closeSubpath()
            painter.setPen(thin)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(outline.translated(delta))
        one = self.one()
        if one is not None and not one.get('locked') and not moving:
            size = 7.0 / scale
            painter.setPen(thin)
            for key, point in self.handle_rects(one):
                painter.setBrush(QColor('#ffffff'))
                if key[0] == 'rotate':
                    top = self.to_page(one).map(QPointF(paint.rect_pt(one).center().x(), paint.rect_pt(one).top()))
                    painter.drawLine(top, point)
                    painter.drawEllipse(point, size * 0.6, size * 0.6)
                elif key[0] in ('point', 'tip'):
                    painter.drawEllipse(point, size * 0.6, size * 0.6)
                else:
                    painter.drawRect(QRectF(point.x() - size / 2, point.y() - size / 2, size, size))
        if self.sub is not None and not moving:
            self._draw_sub(painter, colour, scale)
        if self._guides:
            pen = QPen(QColor('#e0457b'))
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            for a, b in self._guides:
                painter.drawLine(a, b)
        if self._band is not None and self._mode in ('band', 'create'):
            pen = QPen(colour)
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            fill = QColor(colour)
            fill.setAlpha(28)
            if self._mode == 'create' and self.tool in ('line', 'arrow', 'curve'):
                painter.drawLine(self._press, self._drag.get('end', self._band.bottomRight()))
            elif self._mode == 'create' and self.tool == 'ellipse':
                painter.setBrush(fill)
                painter.drawEllipse(self._band)
            elif self._mode == 'band' or self.tool in ('rect', 'text'):
                painter.setBrush(fill)
                painter.drawRect(self._band)

    def _draw_sub(self, painter, colour, scale):
        item = model.find(self.doc, self.sub['item'])
        if item is None or item['type'] not in ('plot', 'colorbar'):
            return
        panel = self.cache.get(self.doc, item)
        part = panel.find(self.sub['kind'], self.sub.get('ref', ''), self.sub.get('index', -1))
        if part is None:
            return
        rect = paint.rect_pt(item)
        t = QTransform(self.to_page(item))
        t = QTransform().translate(rect.x(), rect.y()) * t
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if part.kind == 'series':
            # small handles along the curve: its own colour and width stay visible while they are edited
            import numpy as np
            from .mplqt import polygon
            node = QPen(colour)
            node.setCosmetic(True)
            node.setWidthF(1.3)
            painter.save()
            painter.setClipPath(t.map(_rect_path(QRectF(0, 0, panel.size[0], panel.size[1]).adjusted(-4, -4, 4, 4))))
            painter.setPen(node)
            painter.setBrush(QColor('#ffffff'))
            half = 3.2 / scale
            if part.line is not None:
                good = part.line[np.isfinite(part.line).all(axis=1)]
                inside = good[(good[:, 0] >= 0) & (good[:, 0] <= panel.size[0]) & (good[:, 1] >= 0) & (good[:, 1] <= panel.size[1])]
                good = inside if len(inside) >= 2 else good
                if len(good):
                    step = np.hypot(*np.diff(good, axis=0).T) if len(good) > 1 else np.zeros(0)
                    along = np.concatenate([[0.0], np.cumsum(step)])
                    count = int(min(11, max(2, along[-1] // 28 + 1))) if along[-1] > 0 else 1
                    picks = np.searchsorted(along, np.linspace(0.0, along[-1], count)).clip(0, len(good) - 1)
                    for x, y in good[np.unique(picks)].tolist():
                        c = t.map(QPointF(x, y))
                        painter.drawRect(QRectF(c.x() - half, c.y() - half, 2 * half, 2 * half))
            elif part.points is not None:
                good = part.points[np.isfinite(part.points).all(axis=1)]
                painter.setBrush(Qt.BrushStyle.NoBrush)
                r = (part.radius + 2.5)
                for x, y in good[np.unique(np.linspace(0, len(good) - 1, min(len(good), 14)).astype(int))].tolist() if len(good) else []:
                    c = t.map(QPointF(x, y))
                    painter.drawRect(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r))
            if part.polygon is not None and part.line is None:
                outline = QPen(colour)
                outline.setCosmetic(True)
                outline.setWidthF(1.2)
                outline.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(outline)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                finite = np.isfinite(part.polygon).all(axis=1)
                start = 0
                for stop in list(np.flatnonzero(~finite)) + [len(part.polygon)]:
                    if stop - start >= 3:
                        painter.drawPolygon(t.map(polygon(part.polygon[start:stop])))
                    start = stop + 1
            painter.restore()
        else:
            dash = QPen(colour)
            dash.setCosmetic(True)
            dash.setWidthF(1.4)
            if part.kind in ('xaxis', 'yaxis', 'y2axis'):
                dash.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(dash)
            box = QRectF(part.box[0], part.box[1], part.box[2], part.box[3]).adjusted(-2, -2, 2, 2)
            painter.drawPolygon(t.map(QPolygonF(box)))


def _rect_path(rect: QRectF) -> QPainterPath:
    path = QPainterPath()
    path.addRect(rect)
    return path


class InlineEditor(QPlainTextEdit):
    """The small editor shown on the canvas for a text that was double-clicked."""
    finished = Signal(str, bool)           # text, accepted

    def __init__(self, parent):
        super().__init__(parent)
        self.setFrameShape(QPlainTextEdit.Shape.Box)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setObjectName('FigureInlineEditor')
        self._done = False
        self.multi = True
        self.textChanged.connect(self._fit)

    def _fit(self):
        metrics = self.fontMetrics()
        lines = self.toPlainText().split('\n')
        width = max([metrics.horizontalAdvance(line) for line in lines] + [40]) + 28
        height = metrics.lineSpacing() * max(1, len(lines)) + 14
        self.resize(max(self.minimumWidth(), min(width, 900)), min(height, 500))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._finish(False)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                self.multi and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self._finish(True)
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._finish(True)

    def _finish(self, accepted):
        if self._done:
            return
        self._done = True
        self.finished.emit(self.toPlainText(), accepted)


class FigureView(QGraphicsView):
    """Shows a :class:`FigureScene`: zoom with Ctrl + wheel, pan with the middle button or Space, edit texts in
    place."""
    zoom_changed = Signal(float)

    def __init__(self, scene: FigureScene, parent=None):
        super().__init__(scene, parent)
        self.figure = scene
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing |
                            QPainter.RenderHint.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setObjectName('FigureCanvas')
        self._pan = None
        self._space = False
        self._editor = None
        self._fitted = False
        scene.edit_requested.connect(self.edit_in_place)

    # ---- zoom
    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, factor: float):
        factor = max(0.1, min(32.0, float(factor)))
        self.setTransform(QTransform().scale(factor, factor))
        self.zoom_changed.emit(factor)
        self.figure.update()

    def fit(self):
        page = self.figure.page_rect()
        if page.isEmpty() or self.viewport().width() < 20:
            return
        box = page.adjusted(-18, -18, 18, 18)
        factor = min(self.viewport().width() / box.width(), self.viewport().height() / box.height())
        self.set_zoom(factor)
        self.centerOn(page.center())
        self._fitted = True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._fitted or getattr(self, 'keep_fitted', True):
            self.fit()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.keep_fitted = False
            self.set_zoom(self.zoom() * (1.15 if event.angleDelta().y() > 0 else 1 / 1.15))
            event.accept()
        else:
            super().wheelEvent(event)

    # ---- pan
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton or (self._space and event.button() == Qt.MouseButton.LeftButton):
            self._pan = event.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            d = event.position() - self._pan
            self._pan = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pan is not None:
            self._pan = None
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor if self._space else Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ---- keys
    def keyPressEvent(self, event):
        figure = self.figure
        key, mods = event.key(), event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        step = 5.0 if shift else 0.5
        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            figure.delete_selected()
        elif key == Qt.Key.Key_Escape:
            if figure.tool != 'select':
                figure.set_tool('select')
            else:
                figure.select([])
        elif key == Qt.Key.Key_Left:
            figure.nudge(-step, 0)
        elif key == Qt.Key.Key_Right:
            figure.nudge(step, 0)
        elif key == Qt.Key.Key_Up:
            figure.nudge(0, -step)
        elif key == Qt.Key.Key_Down:
            figure.nudge(0, step)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2) and figure.one() is not None:
            figure.request_edit(figure.one(), None)
        elif ctrl and key == Qt.Key.Key_0:
            self.keep_fitted = True
            self.fit()
        elif ctrl and key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.keep_fitted = False
            self.set_zoom(self.zoom() * 1.25)
        elif ctrl and key == Qt.Key.Key_Minus:
            self.keep_fitted = False
            self.set_zoom(self.zoom() / 1.25)
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = False
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().keyReleaseEvent(event)

    # ---- editing a text in place
    def edit_in_place(self, where: dict):
        if self._editor is not None:
            self._editor._finish(True)
        figure = self.figure
        item = model.find(figure.doc, where['item'])
        if item is None:
            return
        rect = figure.part_rect(where)
        top_left = self.mapFromScene(figure.to_page(item).map(rect.topLeft()))
        editor = InlineEditor(self.viewport())
        editor.multi = where['kind'] in ('item', 'text')
        font = editor.font()
        font.setPointSizeF(max(9.0, min(16.0, font.pointSizeF())))
        editor.setFont(font)
        editor.setMinimumWidth(max(90, int(rect.width() * self.zoom()) + 24))
        editor.setPlainText(figure.part_text(where))
        editor.move(max(0, top_left.x() - 4), max(0, top_left.y() - 4))
        editor._fit()
        editor.show()
        editor.setFocus()
        editor.selectAll()
        self._editor = editor

        def done(text, accepted):
            self._editor = None
            editor.hide()
            editor.deleteLater()
            if accepted and text != figure.part_text(where):
                figure.set_part_text(where, text)
            elif where.get('new') and not accepted:
                figure.edit(lambda: model.remove(figure.doc, [where['item']]))
            self.setFocus()
        editor.finished.connect(done)

    def editing(self) -> bool:
        return self._editor is not None
