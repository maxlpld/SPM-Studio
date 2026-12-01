"""A titled section that opens and closes, with the line chevron icon (v0.0.24): "Advanced" parts of settings pages.

Collapsed by default. ``isChecked()`` / ``setChecked()`` / ``toggled`` behave like the checkable group box it
replaces, so callers keep working. The title is plain text: an ``&`` is shown, never read as a keyboard shortcut.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget


def mnemonic_safe(text: str) -> str:
    """Text for a button, check box, tab or group title with a literal ``&``."""
    return str(text or '').replace('&&', '\0').replace('&', '&&').replace('\0', '&&')


class Collapsible(QWidget):
    toggled = Signal(bool)

    def __init__(self, title: str, parent=None, opened: bool = False):
        super().__init__(parent)
        self.setObjectName('collapsible')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.header = QToolButton()
        self.header.setObjectName('collapsibleHeader')
        self.header.setText(mnemonic_safe(title))
        self.header.setAccessibleName(title)
        self.header.setCheckable(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setIconSize(QSize(16, 16))
        self.header.setAutoRaise(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.header.setStyleSheet('QToolButton#collapsibleHeader { border: 0; padding: 4px 0; font-weight: 500; }')
        self.header.toggled.connect(self._toggled)
        lay.addWidget(self.header, 0, Qt.AlignmentFlag.AlignLeft)
        self.body = QWidget()
        self.body.setObjectName('collapsibleBody')
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(22, 0, 0, 4)
        self.body_layout.setSpacing(8)
        lay.addWidget(self.body)
        self.header.setChecked(opened)
        self._toggled(opened)

    def title(self) -> str:
        return self.header.accessibleName()

    def addWidget(self, widget):
        self.body_layout.addWidget(widget)

    def addLayout(self, layout):
        self.body_layout.addLayout(layout)

    def isChecked(self) -> bool:
        return self.header.isChecked()

    def setChecked(self, on: bool):
        self.header.setChecked(bool(on))

    def _toggled(self, on: bool):
        try:
            from spm_studio.shared.appearance import icon
            self.header.setIcon(icon('chevron-down' if on else 'chevron-right'))
        except Exception:
            pass
        self.body.setVisible(bool(on))
        self.toggled.emit(bool(on))
