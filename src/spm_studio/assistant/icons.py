"""Status marks for tabs, the chat list and the chat header: calm and monochrome, line icons only.

* idle, or a reply you have read: nothing
* running: a subtle line spinner in the muted text colour
* waiting for you (an approval or a question): the line ``warning`` icon in the accent colour
* error: the line ``warning`` icon in the error colour
* queued: the line ``clock`` icon in the muted colour
* a finished reply you have not read yet: a small accent dot (the only dot)

Drawn as vector shapes from the theme's colours (no font glyphs, no emoji, no filled coloured badges).
"""
from __future__ import annotations

TEXT = {'running': 'Working', 'approval': 'Needs your answer', 'queued': 'Waiting for a free model',
        'done': 'Reply ready', 'error': 'Error', 'idle': 'Idle'}
TOKENS = {'running': 'muted', 'approval': 'accent', 'queued': 'muted', 'done': 'accent', 'error': 'error',
          'idle': 'muted'}
FALLBACK = {'muted': '#6F6A62', 'accent': '#C8673A', 'error': '#C94A3F'}


def state_color(state: str) -> str:
    """The theme colour of a state's mark."""
    token = TOKENS.get(state, 'muted')
    try:
        from .ui import theme
        return str(theme.tokens().get(token) or FALLBACK[token])
    except Exception:
        return FALLBACK[token]


def state_text(state: str) -> str:
    return TEXT.get(state, state)


def shows_mark(state: str, unread: bool = True) -> bool:
    return state in ('running', 'approval', 'error', 'queued') or (state == 'done' and unread)


_cache = {}


def state_icon(state: str, frame: int = 0, unread: bool = True):
    """QIcon for a state (an empty icon when nothing is shown); ``frame`` animates the spinner (0–11)."""
    from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
    color_name = state_color(state)
    key = (state, frame % 12 if state == 'running' else 0, unread, color_name)
    if key in _cache:
        return _cache[key]
    size = 32
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(color_name)
    if state == 'running':                          # subtle line spinner
        pen = QPen(QColor(color.red(), color.green(), color.blue(), 45), 2.4)
        p.setPen(pen)
        rect = QRectF(8, 8, size - 16, size - 16)
        p.drawEllipse(rect)
        pen.setColor(color)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, int(-(frame % 12) * 30 * 16), 100 * 16)
    elif state in ('approval', 'error', 'queued'):  # line icons: warning (accent / error), clock (muted)
        from PySide6.QtSvg import QSvgRenderer
        from .ui.svg_icons import svg
        renderer = QSvgRenderer(QByteArray(svg('clock' if state == 'queued' else 'warning', color_name).encode()))
        renderer.render(p, QRectF(5, 5, size - 10, size - 10))
    elif state == 'done' and unread:                # the only dot: a finished reply not read yet
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(size / 2, size / 2), 4.5, 4.5)
    p.end()
    icon = QIcon(pix)
    _cache[key] = icon
    return icon


def clear_cache():
    _cache.clear()
