"""A titled section that opens and closes (line chevron icon), for "Advanced" parts of the settings.

Collapsed by default. ``isChecked()`` / ``setChecked()`` / ``toggled`` work like a checkable group box, so code
written for one keeps working. The title is shown as plain text (an ``&`` is never a keyboard mnemonic).
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .svg_icons import icon as line_icon


def mnemonic_safe(text: str) -> str:
    """Text for a button, check box, tab or group title: a literal ``&`` (Qt reads one as a shortcut marker)."""
    return str(text or '').replace('&&', '\0').replace('&', '&&').replace('\0', '&&')


class Collapsible(QWidget):
    toggled = Signal(bool)

    def __init__(self, title: str, parent=None, opened: bool = False):
        super().__init__(parent)
        self.setObjectName('hubCollapsible')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.header = QToolButton()
        self.header.setObjectName('hubCollapsibleHeader')
        self.header.setText(mnemonic_safe(title))
        self.header.setCheckable(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setIconSize(QSize(16, 16))
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setAccessibleName(title)
        self.header.toggled.connect(self._toggled)
        lay.addWidget(self.header)
        self.body = QWidget()
        self.body.setObjectName('hubCollapsibleBody')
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
        self.header.setIcon(line_icon('chevron-down' if on else 'chevron-right'))
        self.body.setVisible(bool(on))
        self.toggled.emit(bool(on))
