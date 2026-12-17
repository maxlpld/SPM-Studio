"""Behaviour shared by every window of the app (v0.0.42).

* A drop-down list (combo box) changes only when it is clicked: the mouse wheel over a closed list scrolls the
  page under it instead of changing the entry by accident.
* Ctrl+C / Ctrl+V / Ctrl+A act on the lines of the scan wherever the keyboard focus is (a channel list, a
  button …), except in a text field, where they keep copying and pasting text.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtGui import QKeySequence, QWheelEvent
from PySide6.QtWidgets import (QApplication, QComboBox, QAbstractScrollArea, QLineEdit, QTextEdit, QPlainTextEdit,
                               QAbstractSpinBox, QWidget, QAbstractItemView)

_FILTER = None


def _combo_of(widget):
    while widget is not None:
        if isinstance(widget, QComboBox):
            return widget
        if widget.isWindow():
            return None
        widget = widget.parentWidget()
    return None


def _scroll_area_above(widget):
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QAbstractScrollArea):
            return parent
        if parent.isWindow():
            return None
        parent = parent.parentWidget()
    return None


def _typing_in(widget) -> bool:
    """True when the focus is in a place where Ctrl+C / Ctrl+V mean text."""
    if widget is None:
        return False
    if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
        return True
    if isinstance(widget, QComboBox) and widget.isEditable():
        return True
    if isinstance(widget, QAbstractItemView) and widget.state() == QAbstractItemView.State.EditingState:
        return True
    # web views, terminals and other text widgets declare it with this property
    return bool(widget.property('acceptsTextShortcuts'))


class AppBehaviour(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.line_handlers = []          # (window, {'copy': f, 'paste': f, 'select_all': f})

    def register_lines(self, window, copy, paste, select_all=None):
        self.line_handlers = [h for h in self.line_handlers if h[0] is not window]
        self.line_handlers.append((window, {'copy': copy, 'paste': paste, 'select_all': select_all}))

    def _handlers_for(self, widget):
        window = widget.window() if widget is not None else QApplication.activeWindow()
        for owner, handlers in self.line_handlers:
            try:
                if owner is window:
                    return handlers
            except RuntimeError:
                continue
        return None

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Wheel and isinstance(obj, QWidget):
            combo = _combo_of(obj)
            if combo is not None and not combo.view().isVisible():
                area = _scroll_area_above(combo)
                if area is not None:
                    target = area.viewport()
                    pos = target.mapFromGlobal(event.globalPosition().toPoint())
                    forwarded = QWheelEvent(pos.toPointF(), event.globalPosition(), event.pixelDelta(),
                                            event.angleDelta(), event.buttons(), event.modifiers(), event.phase(),
                                            event.inverted())
                    QApplication.sendEvent(target, forwarded)
                event.accept()
                return True
        elif kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and isinstance(obj, QWidget):
            focus = QApplication.focusWidget()
            if obj is not focus or _typing_in(focus):
                return False
            for name, key in (('copy', QKeySequence.StandardKey.Copy), ('paste', QKeySequence.StandardKey.Paste),
                              ('select_all', QKeySequence.StandardKey.SelectAll)):
                if event.matches(key):
                    if name == 'select_all' and isinstance(focus, QAbstractItemView):
                        return False            # a list keeps its own Select all
                    handlers = self._handlers_for(focus)
                    action = handlers.get(name) if handlers else None
                    if action is None:
                        return False
                    if kind == QEvent.Type.ShortcutOverride:
                        event.accept()          # the key reaches us as a KeyPress, not another shortcut
                        return True
                    action()
                    return True
        return False


def install(app=None) -> AppBehaviour:
    """Install once on the application; returns the shared instance."""
    global _FILTER
    app = app or QApplication.instance()
    if _FILTER is None:
        _FILTER = AppBehaviour(app)
        app.installEventFilter(_FILTER)
    return _FILTER
