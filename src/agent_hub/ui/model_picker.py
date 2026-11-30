"""The model / backend picker of the message box: a clean pill (line icon + short name, full name and model in the
tooltip) that opens a grouped list (Agents · Cloud models · Local models) with one muted description line per
entry, the provider colour as a small marker and the current choice checked with the line ``check`` icon.

It keeps the small part of the ``QComboBox`` interface the panels use (``addItem``, ``findData``,
``currentData``, ``setCurrentIndex``, ``activated`` …), so the rest of the code did not change.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from . import theme

KIND_ICONS = {'auto': 'compare', 'pi': 'ai', 'claude-code': 'code', 'codex': 'code', 'ollama': 'laptop',
              'api': 'cloud', 'local': 'laptop'}
SECTION_TITLES = {'auto': '', 'agents': 'Agents', 'cloud': 'Cloud models', 'local': 'Local models',
                  'other': 'Other'}


def place_on_screen(popup: QWidget, anchor: QRect, prefer_above: bool = False, gap: int = 6):
    """Moves ``popup`` next to the global rectangle ``anchor`` and keeps it fully inside that screen's available
    area (it flips above / below and slides sideways when needed). Works at any scaling."""
    screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
    area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
    size = popup.sizeHint().expandedTo(popup.minimumSizeHint())
    w, h = min(size.width(), area.width() - 16), min(size.height(), area.height() - 16)
    popup.resize(w, h)
    below = anchor.bottom() + gap
    above = anchor.top() - gap - h
    if prefer_above and above >= area.top() + 8:
        y = above
    elif below + h <= area.bottom() - 8:
        y = below
    elif above >= area.top() + 8:
        y = above
    else:
        y = max(area.top() + 8, area.bottom() - 8 - h)
    x = min(max(anchor.left(), area.left() + 8), area.right() - 8 - w)
    popup.move(QPoint(x, y))


class _Marker(QWidget):
    """The provider colour as a small rounded bar."""

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color = color
        self.setFixedSize(QSize(4, 26))

    def paintEvent(self, _e):
        if not self.color:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(0, 3, 3, self.height() - 6, 1.5, 1.5)
        p.end()


class _Row(QFrame):
    chosen = Signal(int)

    def __init__(self, index: int, item: dict, current: bool, parent=None):
        super().__init__(parent)
        from .svg_icons import pixmap
        self.index = index
        self.setObjectName('hubPickerRow')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty('current', 'true' if current else 'false')
        self.setAccessibleName(item['label'])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 5, 10, 5)
        lay.setSpacing(8)
        lay.addWidget(_Marker(item.get('color', '')))
        ic = QLabel()
        ic.setPixmap(pixmap(item.get('icon', 'ai'), 18, 'muted'))
        ic.setFixedWidth(20)
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.setContentsMargins(0, 0, 0, 0)
        name = QLabel(item['label'])
        name.setObjectName('hubPickerName')
        name.setWordWrap(True)
        col.addWidget(name)
        if item.get('tip'):
            desc = QLabel(item['tip'])
            desc.setObjectName('hubMeta')
            desc.setWordWrap(True)
            col.addWidget(desc)
        lay.addLayout(col, 1)
        check = QLabel()
        check.setFixedWidth(18)
        if current:
            check.setPixmap(pixmap('check', 16, 'accent'))
        lay.addWidget(check, 0, Qt.AlignmentFlag.AlignTop)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.chosen.emit(self.index)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit(self.index)
        else:
            super().keyPressEvent(e)


class PickerPopup(QFrame):
    chosen = Signal(int)

    def __init__(self, items: list[dict], current: int, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName('hubPopover')
        t = theme.tokens()
        self.setStyleSheet(
            f"#hubPopover {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; }}"
            f"#hubPickerRow {{ border-radius: 7px; background: transparent; }}"
            f"#hubPickerRow:hover, #hubPickerRow:focus {{ background: {t['surface_alt']}; }}"
            f"#hubPickerSection {{ color: {t['muted']}; padding: 6px 10px 2px 10px; }}"
            f"QLabel {{ color: {t['text']}; }} QLabel#hubMeta {{ color: {t['muted']}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        self.rows = []
        section = None
        for i, item in enumerate(items):
            sec = item.get('section', 'other')
            if sec != section:
                section = sec
                title = SECTION_TITLES.get(sec, '')
                if title:
                    head = QLabel(title.upper())
                    head.setObjectName('hubPickerSection')
                    f = head.font()
                    f.setPointSizeF(max(7.0, f.pointSizeF() * 0.78))
                    f.setLetterSpacing(f.SpacingType.PercentageSpacing, 108)
                    head.setFont(f)
                    lay.addWidget(head)
            row = _Row(i, item, i == current)
            row.chosen.connect(self._choose)
            lay.addWidget(row)
            self.rows.append(row)
        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        fm = QFontMetrics(self.font())
        widest = max([fm.horizontalAdvance(it['label']) for it in items] + [fm.horizontalAdvance(it.get('tip', ''))
                                                                              * 0.86 for it in items] + [160])
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry().width() if screen else 1024
        self._width = int(max(200, min(420, avail - 40, widest + 80)))
        body.setFixedWidth(self._width)
        body.adjustSize()
        self._height = body.sizeHint().height() + 14
        if 0 <= current < len(self.rows):
            self.rows[current].setFocus()

    def sizeHint(self):
        return QSize(self._width + 14, min(self._height, 560))

    def _choose(self, index):
        self.chosen.emit(index)
        self.close()

    def keyPressEvent(self, e):
        rows = self.rows
        if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and rows:
            focused = next((i for i, r in enumerate(rows) if r.hasFocus()), -1)
            step = 1 if e.key() == Qt.Key.Key_Down else -1
            rows[(focused + step) % len(rows)].setFocus()
            return
        super().keyPressEvent(e)


class ModelPicker(QToolButton):
    """Pill button with a grouped popup; QComboBox-like API (the subset the panels use)."""
    activated = Signal(int)
    currentIndexChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('hubModelPill')
        self.items: list[dict] = []
        self._current = -1
        self._narrow = False
        self.popup = None
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(16, 16))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setAccessibleName('Model for this chat')
        self.clicked.connect(self.showPopup)

    # ---- QComboBox-like API
    def clear(self):
        self.items.clear()
        self._current = -1
        self._sync()

    def addItem(self, *args):
        """addItem(text, data=None) or addItem(icon, text, data=None); extra keys via ``add``."""
        if args and not isinstance(args[0], str):
            args = args[1:]
        text = args[0] if args else ''
        data = args[1] if len(args) > 1 else None
        self.add(text, data)

    def add(self, label: str, data=None, short: str = '', tip: str = '', section: str = 'other',
            icon: str = 'ai', color: str = '', model: str = ''):
        self.items.append({'label': label, 'data': data, 'short': short or label, 'tip': tip, 'section': section,
                           'icon': icon, 'color': color, 'model': model})
        if self._current < 0:
            self._current = 0
        self._sync()

    def setItemData(self, index: int, value, role=None):
        if 0 <= index < len(self.items) and role == Qt.ItemDataRole.ToolTipRole:
            self.items[index]['tip'] = str(value or '')
            self._sync()

    def count(self) -> int:
        return len(self.items)

    def itemData(self, index: int):
        return self.items[index]['data'] if 0 <= index < len(self.items) else None

    def itemText(self, index: int) -> str:
        return self.items[index]['label'] if 0 <= index < len(self.items) else ''

    def findData(self, data) -> int:
        return next((i for i, it in enumerate(self.items) if it['data'] == data), -1)

    def currentIndex(self) -> int:
        return self._current

    def currentData(self):
        return self.itemData(self._current)

    def currentText(self) -> str:
        return self.itemText(self._current)

    def setCurrentIndex(self, index: int):
        if index != self._current and 0 <= index < len(self.items):
            self._current = index
            self._sync()
            if not self.signalsBlocked():
                self.currentIndexChanged.emit(index)

    def setMinimumContentsLength(self, n: int):
        self._narrow = n < 8
        self._sync()

    def setSizeAdjustPolicy(self, *_):
        pass

    def showPopup(self):
        if not self.items:
            return
        self.popup = PickerPopup(self.items, self._current, self.window())
        self.popup.chosen.connect(self._picked)
        place_on_screen(self.popup, QRect(self.mapToGlobal(QPoint(0, 0)), self.size()), prefer_above=True)
        self.popup.show()

    def _picked(self, index: int):
        self.setCurrentIndex(index)
        self.activated.emit(index)

    def _sync(self):
        from .svg_icons import set_icon
        item = self.items[self._current] if 0 <= self._current < len(self.items) else None
        if item is None:
            self.setText('')
            self.setToolTip('Model for this chat (Ctrl+Shift+M)')
            return
        short = item['short']
        fm = QFontMetrics(self.font())
        limit = 90 if self._narrow else 220
        self.setText(fm.elidedText(short, Qt.TextElideMode.ElideRight, limit))
        set_icon(self, item.get('icon', 'ai'), 'muted')
        tip = item['label'] + (f" · {item['model']}" if item.get('model') and item['model'] not in item['label']
                               else '')
        self.setToolTip(f"{tip}\n{item['tip']}\nModel for this chat (Ctrl+Shift+M)" if item.get('tip') else
                        f'{tip}\nModel for this chat (Ctrl+Shift+M)')
