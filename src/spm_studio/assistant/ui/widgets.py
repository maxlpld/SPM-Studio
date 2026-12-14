"""Shared widgets of the assistant: request cards, the composer, Markdown rendering, monitor strip, usage list."""
from __future__ import annotations

import html
import re
from collections import deque

from PySide6.QtCore import QPointF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QTextDocument
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme

# ------------------------------------------------------------------ icons (SPM Studio line-icon set)
def icon_button(name: str, tip: str, checkable: bool = False, text: str = '', color_token: str | None = None):
    """Flat tool button with a themed line icon (``svg_icons``) and an optional text label."""
    from PySide6.QtCore import QSize
    from .svg_icons import set_icon
    b = QToolButton()
    b.setObjectName('aiIcon')
    b.setToolTip(tip)
    b.setAccessibleName(tip.split('(')[0].strip())
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setIconSize(QSize(18, 18))
    set_icon(b, name, color_token)
    if text:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    else:
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


# ------------------------------------------------------------------ markdown
_MATH = re.compile(r'(\$\$.+?\$\$|\\\[.+?\\\]|(?<![\\$])\$[^$\n]+?\$)', re.S)


def md_html(text: str) -> str:
    """Markdown → HTML (Qt's CommonMark: headings, lists, tables, code). LaTeX is kept readable as TeX
    in monospace (Qt has no math renderer); nothing is dropped."""
    def keep_math(m):
        return '`' + m.group(0).replace('`', "'") + '`'
    doc = QTextDocument()
    doc.setMarkdown(_MATH.sub(keep_math, text or ''))
    out = doc.toHtml()
    start = out.find('<body')
    start = out.find('>', start) + 1 if start >= 0 else 0
    end = out.rfind('</body>')
    return out[start:end if end > 0 else None]


def code_blocks(text: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r'```[^\n]*\n(.*?)```', text or '', re.S)]


# ------------------------------------------------------------------ cards
class Card(QFrame):
    """A request shown above the message box. ``choices``: [(label, keys, value, primary)]. Keys work while
    the card has focus (Y / A / N, Enter, Esc …); Alt+letter works anywhere in the panel."""
    chosen = Signal(str)

    def __init__(self, kind: str, title: str, detail: str, choices, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setObjectName('aiCard')
        self.setProperty('kind', kind)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        head = QLabel(f'<b>{html.escape(title)}</b>')
        head.setWordWrap(True)
        lay.addWidget(head)
        if detail:
            body = QLabel(html.escape(detail[:1500]).replace('\n', '<br>'))
            body.setWordWrap(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if kind == 'approval':
                body.setStyleSheet('font-family: monospace;')
            lay.addWidget(body)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.keys = {}
        self.buttons = {}
        for label, keys, value, primary in choices:
            b = QPushButton(label)
            if primary:
                b.setObjectName('aiSend')
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, v=value: self.choose(v))
            row.addWidget(b)
            self.buttons[value] = b
            for k in keys:
                self.keys[k] = value
        row.addStretch(1)
        lay.addLayout(row)
        hint = QLabel(' · '.join(f'{"/".join(keys)} {label.replace("&", "")}' for label, keys, _v, _p in choices))
        hint.setObjectName('aiHint')
        hint.setWordWrap(True)
        lay.addWidget(hint)

    def keyPressEvent(self, event):
        name = {Qt.Key.Key_Return: 'Enter', Qt.Key.Key_Enter: 'Enter', Qt.Key.Key_Escape: 'Esc'}.get(
            event.key(), event.text().upper())
        if name in self.keys:
            self.choose(self.keys[name])
            return
        super().keyPressEvent(event)

    def choose(self, value):
        self.chosen.emit(value)


# ------------------------------------------------------------------ composer
class ChatInput(QPlainTextEdit):
    send = Signal()
    files = Signal(list)
    escape = Signal()

    def __init__(self, enter_sends=True, parent=None):
        super().__init__(parent)
        self.enter_sends = enter_sends
        self.setAcceptDrops(True)
        self.textChanged.connect(self._grow)

    def _grow(self):
        lines = max(1, min(10, int(self.document().size().height())))
        h = self.fontMetrics().lineSpacing() * lines + 16
        self.setFixedHeight(max(44, min(220, h)))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = event.modifiers()
            if mods & Qt.KeyboardModifier.ControlModifier or \
                    (self.enter_sends and not mods & (Qt.KeyboardModifier.ShiftModifier |
                                                      Qt.KeyboardModifier.AltModifier)):
                self.send.emit()
                return
        if event.key() == Qt.Key.Key_Escape:
            self.escape.emit()
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.files.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class Composer(QFrame):
    """Rounded message box: text, then a row with attach · open scan · mic … model · effort · send/stop."""
    sendRequested = Signal()
    stopRequested = Signal()

    def __init__(self, enter_sends=True, parent=None):
        super().__init__(parent)
        self.setObjectName('aiComposer')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 8, 6)
        lay.setSpacing(4)
        self.attachments = QLabel('')
        self.attachments.setObjectName('aiHint')
        self.attachments.setWordWrap(True)
        self.attachments.hide()
        lay.addWidget(self.attachments)
        self.input = ChatInput(enter_sends)
        self.input.setPlaceholderText('Message')
        self.input.setFixedHeight(44)
        lay.addWidget(self.input)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.attach = icon_button('attach', 'Attach files (or drop them on the message box)')
        self.context = icon_button('scan', 'Tell the AI about the scan that is open (its name, channel, size and steps; no image data)')
        self.mic = icon_button('mic', 'Voice input: click to record, click again to stop (Esc cancels; hold F11 '
                                      'to talk). The text is inserted for editing, never sent automatically.',
                               checkable=True)
        self.voice_label = QLabel('')
        self.voice_label.setObjectName('aiHint')
        self.voice_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        from .model_picker import ModelPicker
        self.model = ModelPicker()                     # the connected AIs and the models each offers now
        self.effort = ModelPicker('Effort of the model for this chat', 'Effort')   # its own small panel
        self.route = QLabel('')
        self.route.setObjectName('aiMeta')
        self.route.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.stop = icon_button('stop', 'Stop (Ctrl+.)')
        self.stop.hide()
        self.send = QPushButton()
        self.send.setObjectName('aiSend')
        from PySide6.QtCore import QSize
        from .svg_icons import set_icon
        set_icon(self.send, 'send', 'accent_fg')
        self.send.setIconSize(QSize(16, 16))
        self.send.setToolTip('Send (Enter)')
        self.send.setFixedWidth(40)
        for w in (self.attach, self.context, self.mic, self.voice_label):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.route)
        row.addWidget(self.model)
        row.addWidget(self.effort)
        row.addWidget(self.stop)
        row.addWidget(self.send)
        lay.addLayout(row)
        self.send.clicked.connect(self.sendRequested.emit)
        self.input.send.connect(self.sendRequested.emit)
        self.stop.clicked.connect(self.stopRequested.emit)

    def set_busy(self, busy: bool):
        self.stop.setVisible(busy)
        self.send.setVisible(not busy)

    def set_flag(self, name: str, on: bool):
        self.setProperty(name, 'true' if on else 'false')
        self.style().unpolish(self)
        self.style().polish(self)

    def compact(self, narrow: bool):
        """Narrow embedded panel: hide secondary controls."""
        self.route.setVisible(not narrow)
        self.context.setVisible(not narrow)
        self.model.setMinimumContentsLength(6 if narrow else 10)
        self.effort.setMinimumContentsLength(6 if narrow else 10)


# ------------------------------------------------------------------ monitor
