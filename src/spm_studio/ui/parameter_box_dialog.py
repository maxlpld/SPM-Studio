"""Export › Measurement parameters: which acquisition values are written on an image, and where.

The list comes from the scan header (core/scan_parameters.py): general values (bias, setpoint,
feedback, time per line …) and, for a Nanonis Multipass scan, every value of every pass
(P1, P2 …: bias, setpoint, Δz, playback, time per line, speed ratio …).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QComboBox, QCheckBox, QTreeWidget,
                               QTreeWidgetItem, QDialogButtonBox, QLabel, QHBoxLayout, QPushButton, QFontComboBox,
                               QDoubleSpinBox, QPlainTextEdit, QFileDialog, QGroupBox)
from PySide6.QtGui import QFont

from ..core import scan_parameters as sp
from .color_field import ColorField

CORNERS = (('Top left', 'top_left'), ('Top right', 'top_right'),
           ('Bottom left', 'bottom_left'), ('Bottom right', 'bottom_right'))


BACKGROUNDS = (('See-through box', 'translucent'), ('Solid box', 'solid'), ('No box (transparent)', 'none'))


def default_state():
    # v0.0.41: free text, font, size, bold / italic / underline, and the kind of box behind the text
    return {'enabled': False, 'corner': 'top_left', 'keys': None, 'color': '#ffffff', 'background': True,
            'text': '', 'family': '', 'size_pt': 0.0, 'bold': False, 'italic': False, 'underline': False,
            'box': 'translucent', 'bg_color': '#000000'}


def clean_state(value) -> dict:
    """Validated copy of a stored parameter-box state (export profiles, sessions)."""
    state = default_state()
    if not isinstance(value, dict):
        return state
    state['enabled'] = bool(value.get('enabled', False))
    if value.get('corner') in dict((v, k) for k, v in CORNERS):
        state['corner'] = value['corner']
    keys = value.get('keys')
    if isinstance(keys, (list, tuple)):
        state['keys'] = [str(k) for k in keys if isinstance(k, str) and 0 < len(k) < 80][:40]
    color = value.get('color')
    if isinstance(color, str) and 0 < len(color) <= 40:
        state['color'] = color
    state['background'] = bool(value.get('background', True))
    text = value.get('text')
    if isinstance(text, str):
        state['text'] = text[:2000]
    if isinstance(value.get('family'), str) and len(value['family']) <= 80:
        state['family'] = value['family']
    try:
        state['size_pt'] = float(min(72., max(0., float(value.get('size_pt') or 0.))))
    except (TypeError, ValueError):
        pass
    for flag in ('bold', 'italic', 'underline'):
        state[flag] = bool(value.get(flag, False))
    box = value.get('box')
    state['box'] = box if box in dict((v, k) for k, v in BACKGROUNDS) else \
        ('translucent' if state['background'] else 'none')
    if isinstance(value.get('bg_color'), str) and 0 < len(value['bg_color']) <= 40:
        state['bg_color'] = value['bg_color']
    return state


def summary(state, scan, channel) -> str:
    if not state.get('enabled'):
        return 'Off'
    keys = state.get('keys')
    keys = sp.default_selection(scan, channel) if keys is None else keys
    lines = sp.lines_for(scan, keys, channel)
    corner = dict((v, k) for k, v in CORNERS).get(state.get('corner'), 'Top left')
    return f'{corner}: ' + ('; '.join(lines) if lines else 'nothing found in the header')


def box_spec(state, scan, channel) -> dict:
    """What export_publication draws (``spec['parameter_box']``)."""
    keys = state.get('keys')
    keys = sp.default_selection(scan, channel) if keys is None else keys
    state = clean_state(state)
    out = {'enabled': bool(state.get('enabled')), 'corner': state.get('corner', 'top_left'),
           'color': state.get('color', '#ffffff'), 'background': state['box'],
           'keys': list(keys), 'lines': sp.lines_for(scan, keys, channel)}
    if state['text'].strip():
        out['text'] = state['text']
    for key in ('family', 'bold', 'italic', 'underline'):
        if state[key]:
            out[key] = state[key]
    if state['size_pt']:
        out['size_pt'] = state['size_pt']
    if state['box'] == 'solid':
        out['bg_color'] = state['bg_color']
    return out


def export_alone(state, scan, channel, destination, *, dpi=600) -> list:
    """v0.0.41: the parameter box alone, as files to drop into slides (PNG with transparency, SVG, PDF)."""
    from ..core.export_layout import export_parameter_box
    spec = box_spec(state, scan, channel)
    lines = spec['text'].splitlines() if spec.get('text') else spec['lines']
    return export_parameter_box(lines, destination, style=spec, dpi=dpi)


class ParameterBoxDialog(QDialog):
    def __init__(self, scan, channel, state, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Measurement parameters on the image')
        self.scan, self.channel = scan, channel
        state = clean_state(state)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.enabled = QCheckBox('Write the parameters on this image')
        self.enabled.setChecked(state['enabled'] or state['keys'] is None)
        self.corner = QComboBox()
        for label, value in CORNERS:
            self.corner.addItem(label, value)
        self.corner.setCurrentIndex(max(0, self.corner.findData(state['corner'])))
        self.color = ColorField(state['color'], 'Text colour')
        self.background = QCheckBox('Semi-transparent box behind the text')
        self.background.setChecked(state['background'])
        self.background.hide()                    # v0.0.41: replaced by the choice of box below (kept for code)
        # v0.0.41: the look of the text and of its box
        self.box = QComboBox()
        self.box.setObjectName('ParameterBoxBackground')
        for label, value in BACKGROUNDS:
            self.box.addItem(label, value)
        self.box.setCurrentIndex(max(0, self.box.findData(state['box'])))
        self.bg_color = ColorField(state['bg_color'], 'Box colour')
        self.family = QFontComboBox()
        if state['family']:
            self.family.setCurrentFont(QFont(state['family']))
        self.use_family = QCheckBox('Own font')
        self.use_family.setChecked(bool(state['family']))
        self.family.setEnabled(self.use_family.isChecked())
        self.use_family.toggled.connect(self.family.setEnabled)
        self.size = QDoubleSpinBox()
        self.size.setRange(0, 72)
        self.size.setDecimals(1)
        self.size.setSingleStep(0.5)
        self.size.setSuffix(' pt')
        self.size.setSpecialValueText('automatic')
        self.size.setValue(state['size_pt'])
        self.size.setToolTip('Size of the text on the printed page; automatic keeps it small enough for the image')
        style_row = QHBoxLayout()
        self.bold = QCheckBox('Bold')
        self.italic = QCheckBox('Italic')
        self.underline = QCheckBox('Underline')
        for box, key in ((self.bold, 'bold'), (self.italic, 'italic'), (self.underline, 'underline')):
            box.setChecked(state[key])
            style_row.addWidget(box)
        style_row.addStretch(1)
        form.addRow('', self.enabled)
        form.addRow('Corner', self.corner)
        form.addRow('Text colour', self.color)
        font_row = QHBoxLayout()
        font_row.addWidget(self.use_family)
        font_row.addWidget(self.family, 1)
        form.addRow('Font', font_row)
        form.addRow('Size', self.size)
        form.addRow('', style_row)
        form.addRow('Box', self.box)
        form.addRow('Box colour', self.bg_color)
        self.box.currentIndexChanged.connect(lambda *_: self.bg_color.setEnabled(self.box.currentData() == 'solid'))
        self.bg_color.setEnabled(state['box'] == 'solid')
        lay.addLayout(form)
        hint_move = QLabel('Drag the box on the preview of Export to place it anywhere on the page.')
        hint_move.setObjectName('hint')
        hint_move.setWordWrap(True)
        lay.addWidget(hint_move)
        n = sp.pass_of_channel(channel)
        hint = QLabel(f'Channel: {channel}' + (f'  ·  recorded in pass P{n}' if n else '') +
                      '\nTick what to show; the order of the list is the order on the image.')
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Parameter', 'Value'])
        self.tree.setMinimumSize(420, 320)
        lay.addWidget(self.tree, 1)
        params = sp.parameters(scan)
        chosen = set(sp.default_selection(scan, channel) if state['keys'] is None else state['keys'])
        groups = {}
        for p in params:
            if p.group not in groups:
                title = 'Scan' if p.group == 'Scan' else f'Pass {p.group}' + \
                    (' (this channel)' if n is not None and p.group == f'P{n}' else '')
                item = QTreeWidgetItem([title, ''])
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                self.tree.addTopLevelItem(item)
                item.setExpanded(p.group == 'Scan' or n is None or p.group == f'P{n}')
                groups[p.group] = item
            child = QTreeWidgetItem([p.label, p.value])
            child.setData(0, Qt.ItemDataRole.UserRole, p.key)
            child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            child.setCheckState(0, Qt.CheckState.Checked if p.key in chosen else Qt.CheckState.Unchecked)
            groups[p.group].addChild(child)
        self.tree.resizeColumnToContents(0)
        if not params:
            lay.addWidget(QLabel('This scan header has no bias / setpoint / Multipass information.'))
        row = QHBoxLayout()
        for label, keys in (('Default', None), ('Bias of every pass', 'bias'),
                            ('Bias + setpoint + Δz of every pass', 'pass3'), ('None', [])):
            button = QPushButton(label)
            button.clicked.connect(lambda _=False, k=keys: self._preset(k))
            row.addWidget(button)
        lay.addLayout(row)
        # v0.0.41: write your own text (starts from the ticked parameters)
        text_box = QGroupBox('Text on the image')
        text_layout = QVBoxLayout(text_box)
        self.free = QCheckBox('Write my own text (starts from the ticked parameters)')
        self.free.setChecked(bool(state['text'].strip()))
        self.text = QPlainTextEdit(state['text'] or '\n'.join(self._lines()))
        self.text.setMaximumHeight(110)
        self.text.setEnabled(self.free.isChecked())
        self.free.toggled.connect(self._free_toggled)
        text_layout.addWidget(self.free)
        text_layout.addWidget(self.text)
        lay.addWidget(text_box)
        alone = QPushButton('Save the parameters as their own file…')
        alone.setObjectName('ExportParametersAlone')
        alone.setToolTip('PNG (transparent), SVG or PDF of the box alone, to place it in a slide or a poster')
        alone.clicked.connect(self._export_alone)
        lay.addWidget(alone, 0, Qt.AlignmentFlag.AlignLeft)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _lines(self):
        keys = [it.data(0, Qt.ItemDataRole.UserRole) for it in self._items()
                if it.checkState(0) == Qt.CheckState.Checked]
        return sp.lines_for(self.scan, keys, self.channel)

    def _free_toggled(self, on: bool):
        self.text.setEnabled(on)
        if on and not self.text.toPlainText().strip():
            self.text.setPlainText('\n'.join(self._lines()))

    def _export_alone(self):
        name, _ = QFileDialog.getSaveFileName(self, 'Save the scan parameters as their own file',
                                              f'{getattr(self.scan.path, "stem", "scan")}_parameters.png',
                                              'PNG (*.png);;SVG (*.svg);;PDF (*.pdf)')
        if not name:
            return
        state = {**self.state(), 'enabled': True}
        try:
            written = export_alone(state, self.scan, self.channel, name)
        except Exception as exc:
            from spm_studio.shared.dialogs import MessageDialog
            MessageDialog.warning(self, 'Scan parameters', f'The file could not be written.\n\n{exc}')
            return
        self.setWindowTitle(f'Saved {", ".join(p.name for p in written)}')

    def _items(self):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                yield top.child(j)

    def _preset(self, which):
        if which is None:
            wanted = set(sp.default_selection(self.scan, self.channel))
        elif which == 'bias':
            wanted = {k for k in (it.data(0, Qt.ItemDataRole.UserRole) for it in self._items())
                      if k.endswith('.bias')} or {'bias'}
        elif which == 'pass3':
            wanted = {k for k in (it.data(0, Qt.ItemDataRole.UserRole) for it in self._items())
                      if k.split('.')[-1] in ('bias', 'setpoint', 'z_offset') and '.' in k}
        else:
            wanted = set(which)
        for it in self._items():
            it.setCheckState(0, Qt.CheckState.Checked if it.data(0, Qt.ItemDataRole.UserRole) in wanted
                             else Qt.CheckState.Unchecked)
        if wanted:
            self.enabled.setChecked(True)

    def state(self) -> dict:
        keys = [it.data(0, Qt.ItemDataRole.UserRole) for it in self._items()
                if it.checkState(0) == Qt.CheckState.Checked]
        box = self.box.currentData()
        return {'enabled': self.enabled.isChecked(), 'corner': self.corner.currentData(),
                'keys': keys, 'color': self.color.text().strip() or '#ffffff',
                'background': box != 'none', 'box': box, 'bg_color': self.bg_color.text().strip() or '#000000',
                'text': self.text.toPlainText() if self.free.isChecked() else '',
                'family': self.family.currentFont().family() if self.use_family.isChecked() else '',
                'size_pt': float(self.size.value()), 'bold': self.bold.isChecked(),
                'italic': self.italic.isChecked(), 'underline': self.underline.isChecked()}
