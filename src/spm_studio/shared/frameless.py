"""Windows drawn by the app itself, without the system title bar (v0.0.42).

Every window and pop-up of SPM Studio gets its title and its buttons (minimise, maximise, close) inside it, on
Linux, Windows and macOS alike. Drag the title bar to move the window, double-click it to maximise, drag an edge or
a corner to resize.

* The main window puts its window buttons at the right end of its own top bar (:class:`WindowButtons`).
* Other windows get a slim title bar on top of their content (:func:`frame_window`), added when they are first
  shown, so no window needs to know about it.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QToolButton, QVBoxLayout,
                               QWidget)

EDGE = 6                    # px of the window border that resizes it
TITLE_HEIGHT = 38


def frameless_enabled() -> bool:
    """Off only when SPM_STUDIO_SYSTEM_FRAMES=1 (a window manager that cannot move or resize frameless windows)."""
    import os
    return os.environ.get('SPM_STUDIO_SYSTEM_FRAMES', '') not in ('1', 'true', 'yes')


def _button(icon_name, tip, name):
    from .appearance import set_icon
    b = QToolButton()
    b.setObjectName(name)
    b.setProperty('windowControl', True)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setIconSize(QSize(14, 14))
    b.setFixedSize(QSize(34, 28))
    set_icon(b, icon_name)
    return b


class WindowButtons(QWidget):
    """Minimise, maximise / restore and close of a window, drawn by the app."""

    def __init__(self, window, *, minimise=True, maximise=True, parent=None):
        super().__init__(parent)
        self.setObjectName('WindowButtonsV0042')
        self.window_ = window
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.minimise = _button('win-min', 'Minimise', 'WindowMinimiseV0042')
        self.maximise = _button('win-max', 'Maximise', 'WindowMaximiseV0042')
        self.close = _button('close', 'Close', 'WindowCloseV0042')
        self.minimise.clicked.connect(window.showMinimized)
        self.maximise.clicked.connect(lambda: toggle_maximised(window))
        self.close.clicked.connect(window.close)
        for b, shown in ((self.minimise, minimise), (self.maximise, maximise), (self.close, True)):
            lay.addWidget(b)
            b.setVisible(shown)

    def sync(self):
        from .appearance import set_icon
        maxed = self.window_.isMaximized() or self.window_.isFullScreen()
        set_icon(self.maximise, 'win-restore' if maxed else 'win-max')
        self.maximise.setToolTip('Restore' if maxed else 'Maximise')


def toggle_maximised(window):
    if window.isMaximized():
        window.showNormal()
    else:
        window.showMaximized()


def start_move(window):
    handle = window.windowHandle()
    if handle is not None:
        handle.startSystemMove()


def _edges_at(window, pos: QPoint):
    if window.isMaximized() or window.isFullScreen():
        return Qt.Edge(0)
    r = window.rect()
    edges = Qt.Edge(0)
    if pos.x() <= EDGE:
        edges |= Qt.Edge.LeftEdge
    if pos.x() >= r.width() - EDGE:
        edges |= Qt.Edge.RightEdge
    if pos.y() <= EDGE:
        edges |= Qt.Edge.TopEdge
    if pos.y() >= r.height() - EDGE:
        edges |= Qt.Edge.BottomEdge
    return edges


def _cursor_for(edges):
    L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
    if (edges & L and edges & T) or (edges & R and edges & B):
        return Qt.CursorShape.SizeFDiagCursor
    if (edges & R and edges & T) or (edges & L and edges & B):
        return Qt.CursorShape.SizeBDiagCursor
    if edges & (L | R):
        return Qt.CursorShape.SizeHorCursor
    if edges & (T | B):
        return Qt.CursorShape.SizeVerCursor
    return None


class _Grips(QObject):
    """Resizing by the border of a frameless window; moving by its title bar."""

    def eventFilter(self, obj, event):
        kind = event.type()
        if not isinstance(obj, QWidget):
            return False
        if obj.property('spmDragArea'):
            window = obj.window()
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                if obj.childAt(event.position().toPoint()) in (None,) or \
                        isinstance(obj.childAt(event.position().toPoint()), QLabel):
                    start_move(window)
                    return True
            elif kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                child = obj.childAt(event.position().toPoint())
                if child is None or isinstance(child, QLabel):
                    if window.property('spmCanMaximise') is not False:
                        toggle_maximised(window)
                    return True
            return False
        if not (obj.isWindow() and obj.property('spmFrameless')):
            return False
        if kind == QEvent.Type.MouseMove and not event.buttons():
            shape = _cursor_for(_edges_at(obj, event.position().toPoint()))
            if shape is None:
                obj.unsetCursor()
            else:
                obj.setCursor(shape)
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            edges = _edges_at(obj, event.position().toPoint())
            if edges != Qt.Edge(0) and obj.windowHandle() is not None:
                obj.windowHandle().startSystemResize(edges)
                return True
        elif kind == QEvent.Type.Leave:
            obj.unsetCursor()
        elif kind == QEvent.Type.WindowStateChange:
            for buttons in obj.findChildren(WindowButtons):
                if buttons.window_ is obj:
                    buttons.sync()
            margins = obj.property('spmMargins')
            layout = obj.layout() if not isinstance(obj, QMainWindow) else None
            if isinstance(obj, QMainWindow) and obj.centralWidget() is not None:
                layout = obj.centralWidget().layout()
            if layout is not None and margins is not None:
                m = 0 if (obj.isMaximized() or obj.isFullScreen()) else int(margins)
                layout.setContentsMargins(m, m, m, m)
        elif kind == QEvent.Type.WindowTitleChange:
            label = obj.findChild(QLabel, 'WindowTitleV0042')
            if label is not None:
                label.setText(obj.windowTitle())
        return False


_GRIPS = None


def grips():
    global _GRIPS
    if _GRIPS is None:
        _GRIPS = _Grips(QApplication.instance())
    return _GRIPS


def make_frameless(window, *, margin=EDGE // 2 + 1):
    """Remove the system frame of ``window`` (before it is first shown) and let its border resize it."""
    window.setProperty('spmFrameless', True)
    window.setProperty('spmMargins', margin)
    window.setWindowFlags(window.windowFlags() | Qt.WindowType.FramelessWindowHint)
    window.setMouseTracking(True)
    window.installEventFilter(grips())


def drag_area(widget, window=None):
    """Dragging ``widget`` (where it shows no button) moves the window; a double-click maximises it."""
    widget.setProperty('spmDragArea', True)
    widget.installEventFilter(grips())


def wants_frame(widget) -> bool:
    """A top-level window or dialog that still has the system frame and can take the app's own."""
    from PySide6.QtWidgets import QFileDialog, QColorDialog, QMessageBox, QInputDialog, QProgressDialog, QDockWidget
    if not frameless_enabled() or not widget.isWindow() or widget.property('spmFrameless') \
            or widget.property('spmOwnTitleBar') or widget.property('spmRounded') is not None:
        return False
    if isinstance(widget, (QFileDialog, QColorDialog, QMessageBox, QInputDialog, QProgressDialog, QDockWidget)):
        return False
    flags = widget.windowFlags()
    if flags & Qt.WindowType.FramelessWindowHint:
        return False
    kind = widget.windowType()
    if kind not in (Qt.WindowType.Window, Qt.WindowType.Dialog):
        return False
    if isinstance(widget, QMainWindow):
        return widget.centralWidget() is not None
    return widget.layout() is not None


def frame_window(widget) -> bool:
    """Give a window the app's own title bar (title, minimise / maximise / close) in place of the system one.

    Its content moves, unchanged, into a body under the title bar. Called once, before the first show."""
    if not wants_frame(widget):
        return False
    from PySide6.QtWidgets import QDialog
    title_bar = QFrame()
    title_bar.setObjectName('WindowTitleBarV0042')
    title_bar.setFixedHeight(TITLE_HEIGHT)
    bar = QHBoxLayout(title_bar)
    bar.setContentsMargins(14, 0, 6, 0)
    bar.setSpacing(6)
    title = QLabel(widget.windowTitle())
    title.setObjectName('WindowTitleV0042')
    bar.addWidget(title, 1)
    dialog = isinstance(widget, QDialog)
    resizable = not (widget.minimumSize() == widget.maximumSize() and widget.minimumWidth() > 0)
    buttons = WindowButtons(widget, minimise=not dialog, maximise=resizable)
    widget.setProperty('spmCanMaximise', resizable)
    bar.addWidget(buttons)
    drag_area(title_bar)
    if isinstance(widget, QMainWindow):
        content = widget.takeCentralWidget()
        holder = QWidget()
        outer = QVBoxLayout(holder)
        outer.addWidget(title_bar)
        outer.addWidget(content, 1)
        widget.setCentralWidget(holder)
    else:
        old = widget.layout()
        body = QWidget(widget)
        body.setObjectName('WindowBodyV0042')
        body.setLayout(old)                          # Qt moves the layout and its widgets into the body
        outer = QVBoxLayout(widget)
        outer.addWidget(title_bar)
        outer.addWidget(body, 1)
        widget.setProperty('spmBody', True)
    outer.setSpacing(0)
    m = EDGE // 2 + 1
    outer.setContentsMargins(m, m, m, m)
    make_frameless(widget, margin=m)
    buttons.sync()
    return True


def content_layout(widget):
    """The layout of a window's own content (inside the app's title bar, when it has one)."""
    if widget.property('spmBody'):
        body = widget.findChild(QWidget, 'WindowBodyV0042')
        if body is not None and body.layout() is not None:
            return body.layout()
    return widget.layout()
