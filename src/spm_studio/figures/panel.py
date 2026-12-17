"""The *Figures* row at the top of the script panel: the Auto switch, the preset, the door to the Figure editor."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from . import pipeline, presets

NO_PRESET = 'As the script draws it'


class Switch(QAbstractButton):
    """An on/off switch (a checkable button drawn as a pill with a knob)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(40, 22)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        try:
            from spm_studio.shared.appearance import colors
            tokens = colors()
        except Exception:
            tokens = {}
        on = QColor(tokens.get('accent', '#2f6fde'))
        off = QColor(tokens.get('border_strong', '#9aa3ad'))
        knob = QColor(tokens.get('accent_fg', '#ffffff')) if self.isChecked() else QColor(tokens.get('surface', '#ffffff'))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QRectF(1, 2, self.width() - 2, self.height() - 4)
        p.setPen(Qt.PenStyle.NoPen)
        fill = on if self.isChecked() else off
        if not self.isEnabled():
            fill.setAlpha(110)
        p.setBrush(fill)
        p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        d = track.height() - 4
        x = track.right() - d - 2 if self.isChecked() else track.left() + 2
        p.setBrush(knob)
        p.drawEllipse(QRectF(x, track.top() + 2, d, d))
        if self.hasFocus():
            ring = QColor(on)
            ring.setAlpha(120)
            p.setPen(ring)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track.adjusted(-0.5, -0.5, 0.5, 0.5), track.height() / 2, track.height() / 2)
        p.end()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.toggle()
            self.clicked.emit(self.isChecked())
        else:
            super().keyPressEvent(event)


class FiguresRow(QFrame):
    """Auto on: the figures of a run are exported directly, with the chosen preset. Auto off: they open in the
    Figure editor first. The two choices are kept between sessions."""
    autoChanged = Signal(bool)
    presetChanged = Signal(str)
    editorRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('FiguresRow')
        self.setFrameShape(QFrame.Shape.NoFrame)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.switch = Switch()
        self.switch.setObjectName('FiguresAutoSwitch')
        self.switch.setAccessibleName('Auto: export the figures directly')
        self.switch.setToolTip('On: the figures of a run are exported directly.\n'
                               'Off: they open in the Figure editor first, to be adjusted before export.')
        # v0.0.41: every control says what it is (the editor button had only an icon)
        self.title = QLabel('Figures of the tools')
        title_font = self.title.font()
        title_font.setBold(True)
        self.title.setFont(title_font)
        self.auto_label = QLabel('Export directly')
        self.auto_label.setBuddy(self.switch)
        self.auto_label.setToolTip(self.switch.toolTip())
        look_label = QLabel('Look')
        look_label.setToolTip('The look given to the figures of the tools (a figure preset)')
        self.preset = QComboBox()
        self.preset.setObjectName('FiguresPresetCombo')
        self.preset.setAccessibleName('Figure preset')
        self.preset.setMinimumContentsLength(12)
        self.preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setToolTip('The look given to the figures: fonts, frame, ticks, lines, colours, legend.\n'
                               'Presets are files of the personalisation folder “figure_presets”; the Figure '
                               'editor saves new ones.')
        try:
            from spm_studio.shared.appearance import tool_button
            self.editor = tool_button('Figure editor', 'figure',
                                      'Open the Figure editor: change, arrange and export the figures of the tools, '
                                      'and save looks as presets')
        except Exception:                                   # pragma: no cover - the app always has its icons
            from PySide6.QtWidgets import QToolButton
            self.editor = QToolButton()
            self.editor.setText('Edit')
        self.editor.setObjectName('FiguresEditorButton')
        self.editor.clicked.connect(self.editorRequested)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(self.title, 1)
        head.addWidget(self.editor)
        box.addLayout(head)
        row.addWidget(look_label)
        row.addWidget(self.preset, 1)
        row.addSpacing(10)
        row.addWidget(self.switch)
        row.addWidget(self.auto_label)
        box.addLayout(row)
        self.hint = QLabel('')
        self.hint.setObjectName('hint')
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        self.switch.setChecked(pipeline.auto())
        self.reload(pipeline.preset_name())
        self.switch.toggled.connect(self._auto_toggled)
        self.preset.currentIndexChanged.connect(self._preset_chosen)
        self._describe()

    # ---- state
    def auto(self) -> bool:
        return self.switch.isChecked()

    def preset_name(self) -> str:
        return str(self.preset.currentData() or '')

    def set_auto(self, on: bool):
        self.switch.setChecked(bool(on))

    def set_preset(self, name: str):
        index = self.preset.findData(name or '')
        if index >= 0:
            self.preset.setCurrentIndex(index)

    def reload(self, select=None):
        """Read the presets again (a preset was saved, imported or deleted)."""
        wanted = self.preset_name() if select is None else select
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem(NO_PRESET, '')
        for name in presets.names():
            self.preset.addItem(name, name)
            preset = presets.load(name) or {}
            self.preset.setItemData(self.preset.count() - 1, str(preset.get('description', '')), Qt.ItemDataRole.ToolTipRole)
        index = self.preset.findData(wanted or '')
        self.preset.setCurrentIndex(index if index >= 0 else 0)
        self.preset.blockSignals(False)
        self._describe()

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def _auto_toggled(self, on):
        pipeline.set_auto(on)
        self._describe()
        self.autoChanged.emit(bool(on))

    def _preset_chosen(self, _index):
        pipeline.set_preset_name(self.preset_name())
        self._describe()
        self.presetChanged.emit(self.preset_name())

    def _describe(self):
        name = self.preset_name()
        if self.auto():
            text = (f'Figures are exported directly with the preset “{name}”.' if name
                    else 'Figures are exported directly, as the script draws them.')
        else:
            text = ('After the run, the figures open in the Figure editor' +
                    (f', starting from the preset “{name}”.' if name else '.') + ' Export from there when they are right.')
        self.hint.setText(text)
