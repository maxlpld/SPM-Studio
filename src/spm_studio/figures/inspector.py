"""The properties of what is selected on the canvas.

Every field writes straight into the document (one undo step per field) and the canvas redraws at once. What the
panel shows follows the selection: a click on a curve opens that curve, a click on the legend the legend, a click
on an axis its range and ticks. Nothing selected: the page.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QTabWidget, QToolButton,
                               QVBoxLayout, QWidget, QWidgetAction)

from . import model, paint, presets
from ..shared.color_picker import get_color   # v0.0.41: one colour selector with saved palettes, everywhere

SWATCHES = ['#000000', '#444444', '#9aa6b2', '#ffffff', '#1f4e79', '#4a90c2', '#c8102e', '#d08c00',
            '#2a7f62', '#6b4c9a', '#7f4f24', '#e8eef5', '#0072b2', '#d55e00', '#009e73', '#cc79a7']
LINE_STYLES = [('-', 'Solid'), ('--', 'Dashed'), ('-.', 'Dash-dot'), (':', 'Dotted'), ('none', 'No line')]
MARKERS = [('none', 'None'), ('o', 'Circle'), ('s', 'Square'), ('^', 'Triangle up'), ('v', 'Triangle down'),
           ('D', 'Diamond'), ('+', 'Plus'), ('x', 'Cross'), ('*', 'Star'), ('.', 'Point')]
TICK_DIRS = [('in', 'Inside'), ('out', 'Outside'), ('inout', 'Both sides'), ('none', 'None')]
LEGEND_PLACES = [('best', 'Automatic'), ('upper right', 'Top right'), ('upper left', 'Top left'),
                 ('lower right', 'Bottom right'), ('lower left', 'Bottom left'), ('upper center', 'Top centre'),
                 ('lower center', 'Bottom centre'), ('center left', 'Left'), ('center right', 'Right'),
                 ('center', 'Centre'), ('outside right', 'Outside, right'), ('outside top', 'Outside, above'),
                 ('free', 'Free (drag it)')]
LEGEND_FRAMES = [('custom', 'Custom'), ('box', 'Boxed'), ('none', 'No box')]
LINE_ENDS = [('none', 'Plain'), ('arrow', 'Arrow'), ('open', 'Open arrow'), ('dot', 'Dot'), ('bar', 'Bar')]
MARKER_SHAPES = [('o', 'Disc'), ('ring', 'Ring'), ('s', 'Square'), ('^', 'Triangle'), ('v', 'Triangle down'),
                 ('D', 'Diamond'), ('+', 'Plus'), ('x', 'Cross'), ('*', 'Star'), ('pin', 'Pin')]
PAGE_SIZES = [('Single column · 89 × 60 mm', 89.0, 60.0), ('1.5 column · 120 × 80 mm', 120.0, 80.0),
              ('Double column · 183 × 110 mm', 183.0, 110.0), ('Full page · 183 × 240 mm', 183.0, 240.0),
              ('Slide 16:9 · 254 × 143 mm', 254.0, 142.9), ('A4 landscape · 297 × 210 mm', 297.0, 210.0)]


def F(label, path, kind='text', **options):
    """One field of a form: ``kind`` is text, multiline, num, int, opt (a number or empty = automatic), bool,
    choice, color, font, linestyle or marker. ``get`` / ``set`` replace the plain read and write of ``path``."""
    return label, path, kind, options


# ---------------------------------------------------------------------------------------------- small widgets
def swatch(color: str, size=16) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if paint.is_clear(color):
        p.setPen(QPen(QColor('#888888'), 1))
        p.setBrush(QColor('#ffffff'))
        p.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
        p.setPen(QPen(QColor('#c8102e'), 1.4))
        p.drawLine(3, size - 3, size - 3, 3)
    else:
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        p.setBrush(paint.qcolor(color))
        p.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
    p.end()
    return QIcon(pix)


def line_icon(style: str, color='#333333') -> QIcon:
    pix = QPixmap(44, 14)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if style != 'none':
        p.setPen(paint.pen_for(color, 1.6, style))
        p.drawLine(3, 7, 41, 7)
    p.end()
    return QIcon(pix)


def marker_icon(marker: str, color='#333333') -> QIcon:
    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.transparent)
    if marker not in ('none', ''):
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(8, 8)
        shape = {'.': 'o'}.get(marker, marker)
        path, filled = paint.marker_path(shape, 4.0 if marker == '.' else 10.0)
        if filled:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
        else:
            p.setPen(QPen(QColor(color), 1.6))
        p.drawPath(path)
        p.end()
    return QIcon(pix)


def _foreground() -> str:
    try:
        from spm_studio.shared.appearance import colors
        return colors().get('foreground', '#333333')
    except Exception:
        return '#333333'


class ColorButton(QToolButton):
    """A swatch that opens a palette, the full colour dialog (with opacity) and, when allowed, "none"."""
    picked = Signal(str)

    def __init__(self, allow_none=False, auto_label='', parent=None):
        super().__init__(parent)
        self.allow_none = allow_none
        self.auto_label = auto_label                 # e.g. "Same as the line": stored as ''
        self.value = '#000000'
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(18, 18))
        self.setMinimumWidth(92)
        menu = QMenu(self)
        grid_host = QWidget(menu)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(8, 8, 8, 4)
        grid.setSpacing(4)
        for n, color in enumerate(SWATCHES):
            b = QToolButton(grid_host)
            b.setIcon(swatch(color, 20))
            b.setIconSize(QSize(20, 20))
            b.setAutoRaise(True)
            b.setToolTip(color)
            b.clicked.connect(lambda _=False, c=color: (menu.close(), self._choose(c)))
            grid.addWidget(b, n // 8, n % 8)
        action = QWidgetAction(menu)
        action.setDefaultWidget(grid_host)
        menu.addAction(action)
        menu.addAction('More colours…', self._dialog)
        if auto_label:
            menu.addAction(auto_label, lambda: self._choose(''))
        if allow_none:
            menu.addAction('None (transparent)', lambda: self._choose('none'))
        self.setMenu(menu)
        self.set_value(self.value)

    def set_value(self, value):
        self.value = '' if value in (None, '') else str(value)
        if self.value == '':
            self.setIcon(swatch('none'))
            self.setText(self.auto_label or 'Automatic')
        elif paint.is_clear(self.value):
            self.setIcon(swatch('none'))
            self.setText('None')
        else:
            self.setIcon(swatch(self.value))
            self.setText(self.value[:7])

    def _choose(self, value):
        self.set_value(value)
        self.picked.emit(self.value)

    def _dialog(self):
        start = paint.qcolor(self.value) if self.value and not paint.is_clear(self.value) else QColor('#1f4e79')
        color = get_color(start, self.window(), 'Colour', QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            text = color.name(QColor.NameFormat.HexRgb)
            if color.alpha() < 255:
                text += '{:02x}'.format(color.alpha())
            self._choose(text)


def _combo(pairs, icon=None):
    box = QComboBox()
    for value, label in pairs:
        if icon is not None:
            box.addItem(icon(value), label, value)
        else:
            box.addItem(label, value)
    return box


def _select(box: QComboBox, value):
    index = box.findData(value)
    if index < 0 and value not in (None, ''):
        box.addItem(str(value), value)
        index = box.count() - 1
    box.setCurrentIndex(max(0, index))


def heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName('FigureSection')
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    label.setContentsMargins(0, 8, 0, 2)
    return label


# ---------------------------------------------------------------------------------------------- forms
class Form(QWidget):
    """Fields bound to one object of the document, found again before every read and write (``getter``)."""

    def __init__(self, figure, getter, sections, key='', parent=None):
        super().__init__(parent)
        self.figure = figure
        self.getter = getter
        self.key = key
        self.rows = []                          # (path, kind, options, widget)
        self._loading = False
        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(5)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        for title, fields in sections:
            if title:
                layout.addRow(heading(title))
            for label, path, kind, options in fields:
                widget = self._make(path, kind, options)
                if options.get('tip'):
                    widget.setToolTip(options['tip'])
                if kind == 'bool':
                    layout.addRow(widget)
                else:
                    layout.addRow(label, widget)
                self.rows.append((path, kind, options, widget))
        self.reload()

    # ---- building
    def _make(self, path, kind, o):
        change = lambda value, _p=path, _o=o: self._write(_p, _o, value)
        if kind == 'text':
            w = QLineEdit()
            w.setPlaceholderText(o.get('placeholder', ''))
            w.textEdited.connect(change)
        elif kind == 'multiline':
            w = QPlainTextEdit()
            w.setFixedHeight(66)
            w.setTabChangesFocus(True)
            w.textChanged.connect(lambda _w=w: None if self._loading else change(_w.toPlainText()))
        elif kind in ('num', 'int'):
            w = QDoubleSpinBox() if kind == 'num' else QSpinBox()
            w.setRange(o.get('min', 0), o.get('max', 1000))
            w.setSingleStep(o.get('step', 0.5 if kind == 'num' else 1))
            if kind == 'num':
                w.setDecimals(o.get('decimals', 2))
            if o.get('suffix'):
                w.setSuffix(' ' + o['suffix'])
            if o.get('special'):
                w.setSpecialValueText(o['special'])
            w.setKeyboardTracking(False)
            w.valueChanged.connect(change)
        elif kind == 'opt':
            w = QLineEdit()
            w.setPlaceholderText(o.get('placeholder', 'automatic'))
            w.editingFinished.connect(lambda _w=w: change(_number(_w.text())))
        elif kind == 'bool':
            w = QCheckBox(o.get('text', ''))
            w.toggled.connect(change)
        elif kind == 'choice':
            w = _combo(o['choices'])
            w.activated.connect(lambda _i, _w=w: change(_w.currentData()))
        elif kind == 'linestyle':
            w = _combo(LINE_STYLES, lambda v: line_icon(v, _foreground()))
            w.setIconSize(QSize(44, 14))
            w.activated.connect(lambda _i, _w=w: change(_w.currentData()))
        elif kind == 'marker':
            w = _combo(o.get('choices', MARKERS), lambda v: marker_icon(v, _foreground()))
            w.activated.connect(lambda _i, _w=w: change(_w.currentData()))
        elif kind == 'color':
            w = ColorButton(allow_none=o.get('none', False), auto_label=o.get('auto', ''))
            w.picked.connect(change)
        elif kind == 'font':
            w = QComboBox()
            w.setEditable(False)
            w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(14)
            if o.get('inherit'):
                w.addItem(o['inherit'], '')
            for name in _families():
                w.addItem(name, name)
            w.activated.connect(lambda _i, _w=w: change(_w.currentData()))
        else:
            raise ValueError(kind)
        return w

    def _write(self, path, options, value):
        if self._loading:
            return

        def change():
            target = self.getter()
            if target is None:
                return
            if 'set' in options:
                options['set'](target, value)
            else:
                model.setp(target, path, value)
        self.figure.edit(change, merge=(self.key, path))

    # ---- reading
    def reload(self):
        target = self.getter()
        if target is None:
            return
        self._loading = True
        try:
            for path, kind, options, w in self.rows:
                value = options['get'](target) if 'get' in options else model.getp(target, path)
                if kind == 'text':
                    text = '' if value is None else str(value)
                    if w.text() != text:
                        w.setText(text)
                elif kind == 'multiline':
                    text = '' if value is None else str(value)
                    if w.toPlainText() != text:
                        w.setPlainText(text)
                elif kind in ('num', 'int'):
                    try:
                        w.setValue(float(value) if kind == 'num' else int(value))
                    except (TypeError, ValueError):
                        pass
                elif kind == 'opt':
                    text = '' if value is None else f'{float(value):.6g}'
                    if not w.hasFocus() and w.text() != text:
                        w.setText(text)
                elif kind == 'bool':
                    w.setChecked(bool(value))
                elif kind in ('choice', 'linestyle', 'marker', 'font'):
                    _select(w, value if value is not None else '')
                elif kind == 'color':
                    w.set_value(value)
                if 'enabled' in options:
                    w.setEnabled(bool(options['enabled'](target)))
        finally:
            self._loading = False


def _number(text: str):
    text = str(text).strip().replace(',', '.')
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


_FAMILIES = None


def _families() -> list:
    global _FAMILIES
    if _FAMILIES is None:
        from .mplqt import font_families
        _FAMILIES = font_families()
    return _FAMILIES


# ---------------------------------------------------------------------------------------------- field lists
def text_fields(prefix: str, *, with_text=True, placeholder='') -> list:
    p = prefix + '.' if prefix else ''
    fields = [F('Text', p + 'text', placeholder=placeholder or 'Mathematics between $ … $')] if with_text else []
    return fields + [F('Size', p + 'size', 'num', min=3, max=96, step=0.5, suffix='pt'), F('Colour', p + 'color', 'color'),
                     F('', p + 'bold', 'bool', text='Bold'), F('', p + 'italic', 'bool', text='Italic')]


def geometry_fields(figure, getter) -> list:
    """Position and size (millimetres on the page), for any object."""
    def bound(index):
        return lambda item: round(model.bounds(item)[index], 3)

    def set_bound(index):
        def setter(item, value):
            box = list(model.bounds(item))
            box[index] = float(value)
            model.set_bounds(figure.doc, item, *box)
        return setter
    item = getter()
    fields = [F('X', '', 'num', min=-2000, max=4000, step=0.5, decimals=2, suffix='mm', get=bound(0), set=set_bound(0)),
              F('Y', '', 'num', min=-2000, max=4000, step=0.5, decimals=2, suffix='mm', get=bound(1), set=set_bound(1))]
    if item is not None and not (item['type'] == 'marker'):
        fields += [F('Width', '', 'num', min=0.2, max=4000, step=0.5, decimals=2, suffix='mm', get=bound(2), set=set_bound(2)),
                   F('Height', '', 'num', min=0.2, max=4000, step=0.5, decimals=2, suffix='mm', get=bound(3), set=set_bound(3))]
    if item is not None and 'pts' not in item:
        fields.append(F('Rotation', 'rot', 'num', min=-360, max=360, step=1, decimals=1, suffix='°'))
    return fields


def relative_fields(figure) -> list:
    """Where an attached object (an inset, a colour bar …) sits in its parent, in percent."""
    def rel(index):
        return lambda item: round((model.relative(figure.doc, item) or (0, 0, 0, 0))[index] * 100.0, 2)

    def set_rel(index):
        def setter(item, value):
            box = list(model.relative(figure.doc, item) or (0, 0, 0.3, 0.3))
            box[index] = float(value) / 100.0
            model.set_relative(figure.doc, item, *box)
        return setter
    return [F('From the left', '', 'num', min=-300, max=400, step=1, decimals=1, suffix='%', get=rel(0), set=set_rel(0)),
            F('From the top', '', 'num', min=-300, max=400, step=1, decimals=1, suffix='%', get=rel(1), set=set_rel(1)),
            F('Width', '', 'num', min=1, max=400, step=1, decimals=1, suffix='%', get=rel(2), set=set_rel(2)),
            F('Height', '', 'num', min=1, max=400, step=1, decimals=1, suffix='%', get=rel(3), set=set_rel(3))]


def axis_sections(name: str) -> list:
    p = name + '.'

    def values(axis_obj):
        got = model.getp(axis_obj, p + 'ticks.values')
        return '' if got is None else ', '.join(f'{v:g}' for v in got)

    def set_values(axis_obj, text):
        text = str(text).strip()
        numbers = []
        for piece in text.replace(';', ',').split(','):
            n = _number(piece)
            if n is not None:
                numbers.append(n)
        model.setp(axis_obj, p + 'ticks.values', numbers if text else None)
        if not text:
            model.setp(axis_obj, p + 'ticks.texts', None)

    def texts(axis_obj):
        got = model.getp(axis_obj, p + 'ticks.texts')
        return '' if not got else ', '.join(str(v) for v in got)

    def set_texts(axis_obj, text):
        parts = [t.strip() for t in str(text).split(',')] if str(text).strip() else None
        model.setp(axis_obj, p + 'ticks.texts', parts)

    def set_direction(axis_obj, value):
        model.setp(axis_obj, p + 'ticks.direction', value)
        model.setp(axis_obj, p + 'ticks.show', value != 'none')
    return [
        ('Label', text_fields(p + 'label')),
        ('Range', [F('Minimum', p + 'min', 'opt'), F('Maximum', p + 'max', 'opt'),
                   F('Scale', p + 'scale', 'choice', choices=[('linear', 'Linear'), ('log', 'Logarithmic'),
                                                              ('symlog', 'Symmetric log')]),
                   F('', p + 'invert', 'bool', text='Reversed')]),
        ('Ticks', [F('Direction', p + 'ticks.direction', 'choice', choices=TICK_DIRS, set=set_direction),
                   F('', p + 'ticks.labels', 'bool', text='Show the numbers'),
                   F('', p + 'ticks.minor', 'bool', text='Small ticks between'),
                   F('', p + 'ticks.mirror', 'bool', text='Also on the opposite side'),
                   F('Number size', p + 'ticks.size', 'num', min=3, max=72, step=0.5, suffix='pt'),
                   F('Colour', p + 'ticks.color', 'color'),
                   F('Length', p + 'ticks.length', 'num', min=0, max=30, step=0.5, suffix='pt'),
                   F('Width', p + 'ticks.width', 'num', min=0.1, max=6, step=0.1, suffix='pt'),
                   F('Rotation', p + 'ticks.rotation', 'num', min=-90, max=90, step=5, decimals=0, suffix='°'),
                   F('Step', p + 'ticks.step', 'opt', placeholder='automatic',
                     set=lambda a, v: model.setp(a, p + 'ticks.step', float(v or 0.0)),
                     get=lambda a: (model.getp(a, p + 'ticks.step') or None)),
                   F('At most', p + 'ticks.count', 'int', min=0, max=30, special='automatic',
                     tip='The largest number of intervals between ticks'),
                   F('Format', p + 'ticks.format', 'text', placeholder='automatic — e.g. %.2f'),
                   F('Positions', '', 'text', placeholder='automatic — e.g. 0, 0.5, 1', get=values, set=set_values),
                   F('Their labels', '', 'text', placeholder='e.g. low, mid, high', get=texts, set=set_texts)]),
        ('Axis', [F('', p + 'visible', 'bool', text='Show this axis'),
                  F('Side', p + 'side', 'choice',
                    choices=[('', 'Usual side'), ('top' if name == 'xaxis' else 'right', 'Opposite side')])]),
    ]


def plot_sections() -> list:
    def side(name):
        return F('', 'frame.' + name, 'bool', text=name.capitalize())

    def aspect(item):
        value = item.get('aspect', 'auto')
        return None if value in (None, 'auto') else float(value)
    return [
        ('Title', text_fields('title') + [F('Position', 'title.loc', 'choice',
                                           choices=[('left', 'Left'), ('center', 'Centre'), ('right', 'Right')],
                                           set=lambda i, v: (model.setp(i, 'title.loc', v), model.setp(i, 'title.x', None)))]),
        ('Text', [F('Font', 'family', 'font')]),
        ('Frame', [side('left'), side('bottom'), side('right'), side('top'),
                   F('Line width', 'frame.width', 'num', min=0.1, max=8, step=0.1, suffix='pt'),
                   F('Colour', 'frame.color', 'color'), F('Background', 'background', 'color', none=True)]),
        ('Grid', [F('', 'grid.on', 'bool', text='Show the grid'), F('Colour', 'grid.color', 'color'),
                  F('Width', 'grid.width', 'num', min=0.1, max=6, step=0.1, suffix='pt'),
                  F('Style', 'grid.style', 'linestyle')]),
        ('Shape', [F('Data ratio', '', 'opt', placeholder='free — 1 = same scale on both axes', get=aspect,
                     set=lambda i, v: i.__setitem__('aspect', 'auto' if not v else float(v)))]),
    ]


def series_sections(doc, plot, series) -> list:
    kind = series.get('kind')
    common = [F('Name', 'label', placeholder='Shown in the legend'),
              F('', 'visible', 'bool', text='Show'), F('', 'legend', 'bool', text='List in the legend')]
    extra = []
    if plot.get('y2axis'):
        extra.append(F('Axis', 'axis', 'choice', choices=[('y', 'Left axis'), ('y2', 'Right axis')]))
    extra.append(F('Order', 'z', 'num', min=-50, max=100, step=0.5, decimals=1, tip='Higher is drawn above'))
    opacity = F('Opacity', 'alpha', 'num', min=0, max=1, step=0.05, decimals=2)
    if kind in ('line', 'errorbar'):
        def mode(s):
            has_line, has_marker = s.get('style') != 'none', s.get('marker', 'none') != 'none'
            return 'both' if (has_line and has_marker) else ('markers' if has_marker else 'line')

        def set_mode(s, value):
            if value in ('line', 'both') and s.get('style') == 'none':
                s['style'] = '-'
            if value == 'markers':
                s['style'] = 'none'
            if value in ('markers', 'both') and s.get('marker', 'none') == 'none':
                s['marker'] = 'o'
            if value == 'line':
                s['marker'] = 'none'

        def set_style(s, value):
            s['style'] = value
            s['dashes'] = None
        look = [F('Draw as', '', 'choice', choices=[('line', 'Line'), ('both', 'Line + markers'), ('markers', 'Markers only')],
                  get=mode, set=set_mode),
                F('Colour', 'color', 'color'),
                F('Width', 'width', 'num', min=0.1, max=20, step=0.1, suffix='pt'),
                F('Style', 'style', 'linestyle', set=set_style),
                F('Steps', 'draw', 'choice', choices=[('default', 'Straight segments'), ('steps-post', 'Steps (after)'),
                                                      ('steps-mid', 'Steps (centred)'), ('steps-pre', 'Steps (before)')])]
        markers = [F('Marker', 'marker', 'marker'), F('Size', 'msize', 'num', min=0.5, max=40, step=0.5, suffix='pt'),
                   F('Fill', 'mface', 'color', none=True, auto='Same as the line'),
                   F('Edge', 'medge', 'color', none=True, auto='Same as the line'),
                   F('Edge width', 'mewidth', 'num', min=0, max=8, step=0.1, suffix='pt')]
        sections = [('Curve', common + look), ('Markers', markers)]
        if kind == 'errorbar':
            sections.append(('Error bars', [F('Colour', 'ecolor', 'color', auto='Same as the line'),
                                            F('Width', 'ewidth', 'num', min=0.1, max=8, step=0.1, suffix='pt'),
                                            F('Cap', 'capsize', 'num', min=0, max=20, step=0.5, suffix='pt')]))
        return sections + [('More', extra + [opacity])]
    if kind == 'scatter':
        look = []
        if series.get('values') is None and not isinstance(series.get('color'), dict):
            look.append(F('Colour', 'color', 'color'))
        if not isinstance(series.get('size'), dict):
            look.append(F('Size', 'size', 'num', min=0.5, max=2000, step=2, decimals=1, suffix='pt²'))
        look += [F('Marker', 'marker', 'marker', choices=MARKERS[1:]), F('Edge', 'edge', 'color', none=True),
                 F('Edge width', 'ewidth', 'num', min=0, max=8, step=0.1, suffix='pt')]
        if series.get('values') is not None:
            look += [F('Minimum', 'vmin', 'opt'), F('Maximum', 'vmax', 'opt')]
        return [('Points', common + look), ('More', extra + [opacity])]
    if kind == 'bar':
        look = [F('Colour', 'color', 'color', none=True,
                  set=lambda s, v: (s.__setitem__('color', v), s.__setitem__('colors', None))),
                F('Edge', 'edge', 'color', none=True), F('Edge width', 'ewidth', 'num', min=0, max=8, step=0.1, suffix='pt')]
        if not isinstance(series.get('width'), dict):
            look.append(F('Bar width', 'width', 'num', min=0, max=1e9, step=0.05, decimals=4))
        return [('Bars', common + look), ('More', extra + [opacity])]
    if kind == 'fill':
        return [('Area', common + [F('Fill', 'color', 'color', none=True), F('Edge', 'edge', 'color', none=True),
                                   F('Edge width', 'ewidth', 'num', min=0, max=8, step=0.1, suffix='pt'),
                                   F('Edge style', 'style', 'linestyle')]),
                ('More', extra + [opacity])]
    if kind == 'stairs':
        return [('Steps', common + [F('Line colour', 'edge', 'color', none=True),
                                    F('Width', 'ewidth', 'num', min=0.1, max=20, step=0.1, suffix='pt'),
                                    F('Style', 'style', 'linestyle'), F('', 'fill', 'bool', text='Fill under the steps'),
                                    F('Fill colour', 'color', 'color', none=True)]),
                ('More', extra + [opacity])]
    if kind == 'image':
        fields = [F('', 'visible', 'bool', text='Show')]
        if series.get('lut') is not None:
            fields += [F('Colour map', '', 'choice', choices=colormap_choices(series.get('cmap')),
                         get=lambda s: s.get('cmap'), set=lambda s, v: set_colormap(doc, s, v)),
                       F('Minimum', 'vmin', 'opt'), F('Maximum', 'vmax', 'opt'),
                       F('Scale', 'norm', 'choice', choices=[('linear', 'Linear'), ('log', 'Logarithmic')])]
        fields += [F('Pixels', 'interp', 'choice', choices=[('nearest', 'Sharp'), ('bilinear', 'Smooth'),
                                                            ('bicubic', 'Smoother')]), opacity]
        return [('Image', fields), ('More', extra)]
    return [('Series', common + [opacity])]


def colormap_choices(current=None) -> list:
    try:
        from spm_studio.core.plot_settings import all_colormap_choices
        choices = [(key, label) for label, key in all_colormap_choices()]
    except Exception:
        choices = [('gray', 'gray')]
    if current and current not in [c[0] for c in choices]:
        choices.insert(0, (current, f'{current} (from the script)'))
    return choices


def set_colormap(doc, target, name):
    """Give an image series or a scan a colour map of SPM Studio; its table is stored in the document."""
    from spm_studio.core import display
    try:
        table = display.lut(name)
    except Exception:
        return
    target['lut'] = model.put_array(doc, table)
    if target.get('kind') == 'image':
        target['cmap'] = name
    else:
        target.setdefault('style', {})['colormap'] = name


def legend_sections() -> list:
    def frame_set(legend, value):
        legend['frame'] = value
        if value == 'box':
            legend.update(face='#ffffff', edge='#000000', alpha=1.0)

    def label_mode(legend):
        value = legend.get('text_color', 'auto')
        return value if value in ('auto', 'match') else 'custom'

    def set_label_mode(legend, value):
        legend['text_color'] = '#000000' if value == 'custom' else value
    custom = lambda legend: legend.get('frame') == 'custom'
    free = lambda legend: legend.get('loc') == 'free'
    return [
        ('Legend', [F('', 'visible', 'bool', text='Show this legend'),
                    F('Place', 'loc', 'choice', choices=LEGEND_PLACES),
                    F('From the left', 'x', 'num', min=-2, max=3, step=0.01, decimals=3, enabled=free,
                      tip='Fraction of the plot width (free placement)'),
                    F('From the top', 'y', 'num', min=-2, max=3, step=0.01, decimals=3, enabled=free),
                    F('Columns', 'ncols', 'int', min=1, max=8), F('Title', 'title'),
                    F('', 'title_bold', 'bool', text='Bold title'),
                    F('Text size', 'size', 'num', min=3, max=72, step=0.5, suffix='pt'),
                    F('', 'bold', 'bool', text='Bold labels')]),
        ('Box', [F('Style', 'frame', 'choice', choices=LEGEND_FRAMES, set=frame_set),
                 F('Fill', 'face', 'color', none=True, enabled=custom),
                 F('Border', 'edge', 'color', none=True, enabled=custom),
                 F('Border width', 'edge_width', 'num', min=0, max=6, step=0.1, suffix='pt', enabled=custom),
                 F('Opacity', 'alpha', 'num', min=0, max=1, step=0.05, decimals=2, enabled=custom)]),
        ('Labels', [F('Colour', '', 'choice', choices=[('auto', 'Black'), ('match', 'The colour of each curve'),
                                                      ('custom', 'One colour')], get=label_mode, set=set_label_mode),
                    F('That colour', 'text_color', 'color', enabled=lambda g: label_mode(g) == 'custom',
                      get=lambda g: g.get('text_color') if label_mode(g) == 'custom' else '#000000'),
                    F('Sample length', 'handle_length', 'num', min=0.2, max=8, step=0.1, decimals=1),
                    F('Row spacing', 'spacing', 'num', min=0, max=3, step=0.05, decimals=2)]),
    ]


def note_sections() -> list:
    return [('Note', [F('Text', 'text', 'multiline'), F('Size', 'size', 'num', min=3, max=96, step=0.5, suffix='pt'),
                      F('Colour', 'color', 'color'), F('', 'bold', 'bool', text='Bold'),
                      F('', 'italic', 'bool', text='Italic'),
                      F('Rotation', 'rot', 'num', min=-180, max=180, step=5, decimals=0, suffix='°'),
                      F('', 'visible', 'bool', text='Show')]),
            ('Box', [F('Fill', 'fill', 'color', none=True), F('Border', 'edge', 'color', none=True),
                     F('Border width', 'edge_width', 'num', min=0, max=6, step=0.1, suffix='pt'),
                     F('Padding', 'pad', 'num', min=0, max=30, step=0.5, suffix='pt')])]


def object_sections(figure, item) -> list:
    kind = item['type']
    opacity = F('Opacity', 'alpha', 'num', min=0, max=1, step=0.05, decimals=2)
    if kind in ('text', 'callout'):
        def set_and_fit(key):
            def setter(target, value):
                target[key] = value
                if not target.get('wrap'):
                    target['w'], target['h'] = paint.text_size(target)
                else:
                    target['h'] = max(target['h'], paint.text_size(target, target['w'])[1])
            return setter
        sections = [('Text', [F('Text', 'text', 'multiline', set=set_and_fit('text')),
                              F('Font', 'family', 'font', set=set_and_fit('family')),
                              F('Size', 'size', 'num', min=3, max=200, step=0.5, suffix='pt', set=set_and_fit('size')),
                              F('Colour', 'color', 'color'), F('', 'bold', 'bool', text='Bold', set=set_and_fit('bold')),
                              F('', 'italic', 'bool', text='Italic', set=set_and_fit('italic')),
                              F('Align', 'align', 'choice', choices=[('left', 'Left'), ('center', 'Centre'), ('right', 'Right')]),
                              F('Vertical', 'valign', 'choice', choices=[('top', 'Top'), ('center', 'Middle'), ('bottom', 'Bottom')]),
                              F('', 'wrap', 'bool', text='Wrap the text to the box', set=set_and_fit('wrap'))]),
                    ('Box', [F('Fill', 'fill', 'color', none=True), F('Border', 'edge', 'color', none=True),
                             F('Border width', 'edge_width', 'num', min=0, max=10, step=0.1, suffix='pt'),
                             F('Padding', 'pad', 'num', min=0, max=20, step=0.25, suffix='mm', set=set_and_fit('pad')),
                             F('Round corners', 'radius', 'num', min=0, max=20, step=0.25, suffix='mm'), opacity])]
        if kind == 'callout':
            sections.append(('Pointer', [F('End', 'end', 'choice', choices=LINE_ENDS),
                                         F('End size', 'head', 'num', min=1, max=40, step=0.5, suffix='pt'),
                                         F('Tip X', '', 'num', min=-2000, max=4000, step=0.5, suffix='mm',
                                           get=lambda i: i['tip'][0], set=lambda i, v: i.__setitem__('tip', [float(v), i['tip'][1]])),
                                         F('Tip Y', '', 'num', min=-2000, max=4000, step=0.5, suffix='mm',
                                           get=lambda i: i['tip'][1], set=lambda i, v: i.__setitem__('tip', [i['tip'][0], float(v)]))]))
        return sections
    if kind in ('rect', 'ellipse'):
        fields = [F('Fill', 'fill', 'color', none=True), F('Border', 'edge', 'color', none=True),
                  F('Border width', 'edge_width', 'num', min=0, max=20, step=0.1, suffix='pt'),
                  F('Style', 'style', 'linestyle')]
        if kind == 'rect':
            fields.append(F('Round corners', 'radius', 'num', min=0, max=50, step=0.25, suffix='mm'))
        return [('Shape', fields + [opacity])]
    if kind in ('line', 'curve'):
        return [('Line', [F('Colour', 'color', 'color'), F('Width', 'width', 'num', min=0.1, max=30, step=0.1, suffix='pt'),
                          F('Style', 'style', 'linestyle'), F('Start', 'start', 'choice', choices=LINE_ENDS),
                          F('End', 'end', 'choice', choices=LINE_ENDS),
                          F('End size', 'head', 'num', min=1, max=60, step=0.5, suffix='pt'), opacity])]
    if kind == 'marker':
        sections = [('Marker', [F('Shape', 'shape', 'marker', choices=MARKER_SHAPES),
                                F('Size', 'size', 'num', min=1, max=80, step=0.5, suffix='pt'),
                                F('Colour', 'color', 'color'), F('Outline', 'edge', 'color', none=True),
                                F('Outline width', 'edge_width', 'num', min=0, max=8, step=0.1, suffix='pt'), opacity]),
                    ('Label', [F('Text', 'label'), F('Size', 'label_size', 'num', min=3, max=72, step=0.5, suffix='pt'),
                               F('Colour', 'label_color', 'color', auto='Same as the marker'),
                               F('Side', 'label_side', 'choice', choices=[('right', 'Right'), ('left', 'Left'),
                                                                          ('above', 'Above'), ('below', 'Below')]),
                               F('', 'bold', 'bool', text='Bold')])]
        parent = model.find(figure.doc, item.get('parent', ''))
        if parent is not None and parent['type'] == 'scan':
            def nm(axis):
                def getter(marker):
                    host = model.find(figure.doc, marker.get('parent', ''))
                    if host is None:
                        return 0.0
                    size = host.get('size_nm') or [1.0, 1.0]
                    x, y = marker['pts'][0]
                    if axis == 0:
                        return (x - host['x']) / host['w'] * size[0]
                    return (host['y'] + host['h'] - y) / host['h'] * size[1]
                return getter

            def set_nm(axis):
                def setter(marker, value):
                    host = model.find(figure.doc, marker.get('parent', ''))
                    if host is None:
                        return
                    size = host.get('size_nm') or [1.0, 1.0]
                    x, y = marker['pts'][0]
                    if axis == 0:
                        x = host['x'] + float(value) / size[0] * host['w']
                    else:
                        y = host['y'] + host['h'] - float(value) / size[1] * host['h']
                    marker['pts'] = [[x, y]]
                return setter
            sections.append(('On the scan', [
                F('X', '', 'num', min=-1e6, max=1e6, step=0.1, decimals=3, suffix='nm', get=nm(0), set=set_nm(0),
                  tip='From the left edge of the scan'),
                F('Y', '', 'num', min=-1e6, max=1e6, step=0.1, decimals=3, suffix='nm', get=nm(1), set=set_nm(1),
                  tip='From the bottom edge of the scan')]))
        return sections
    if kind == 'scan':
        def style(key):
            return lambda i: (i.get('style') or {}).get(key)

        def set_style(key):
            return lambda i, v: i.setdefault('style', {}).__setitem__(key, v)
        manual = lambda i: (i.get('style') or {}).get('range_mode') in ('manual',)
        return [('Scan', [F('Title', 'title', placeholder='e.g. $Z$, $\\Delta f$, $V_{exc}$'),
                          F('Colour map', '', 'choice', choices=colormap_choices((item.get('style') or {}).get('colormap')),
                            get=style('colormap'), set=lambda i, v: set_colormap(figure.doc, i, v)),
                          F('Contrast', '', 'choice', choices=[('percentile', 'Percentiles'), ('full', 'Full range'),
                                                               ('sigma', 'Mean ± n σ'), ('mad', 'Median ± n MAD'),
                                                               ('manual', 'Fixed values')],
                            get=style('range_mode'), set=set_style('range_mode')),
                          F('Low', '', 'opt', get=style('low'), set=lambda i, v: set_style('low')(i, float(v or 0.0)),
                            tip='Percentile, number of σ or the value itself, depending on the contrast'),
                          F('High', '', 'opt', get=style('high'), set=lambda i, v: set_style('high')(i, float(v or 0.0))),
                          F('Gamma', '', 'num', min=0.1, max=5, step=0.05, decimals=2, get=style('gamma'), set=set_style('gamma')),
                          F('', 'display_zero', 'bool', text='Numbers start at zero')]),
                ('Colour bar and scale bar', [
                    F('Colour bar', 'colorbar', 'choice', choices=[('below', 'Below'), ('right', 'Right'), ('left', 'Left'),
                                                                   ('none', 'None')]),
                    F('Text size', 'font_size', 'num', min=3, max=40, step=0.5, suffix='pt'),
                    F('', 'scale_bar', 'bool', text='Scale bar'),
                    F('Its colour', 'scale_bar_color', 'color', auto='By channel'),
                    F('Its corner', 'scale_bar_position', 'choice',
                      choices=[('bottom_right', 'Bottom right'), ('bottom_left', 'Bottom left'), ('top_right', 'Top right'),
                               ('top_left', 'Top left')]),
                    F('Frame', 'frame', 'color', none=True),
                    F('Frame width', 'frame_width', 'num', min=0.1, max=8, step=0.1, suffix='pt')])]
    if kind == 'colorbar':
        def set_orient(bar, value):
            if value != bar.get('orient'):
                bar['orient'] = value
                bar['w'], bar['h'] = bar['h'], bar['w']
                bar['side'] = ''
        standalone = lambda bar: not (bar.get('parent') and bar.get('series'))
        return [('Label', text_fields('label')),
                ('Bar', [F('Direction', 'orient', 'choice', choices=[('h', 'Horizontal'), ('v', 'Vertical')], set=set_orient),
                         F('Numbers', 'side', 'choice', choices=[('', 'Usual side'), ('top', 'Above'), ('left', 'Left')]),
                         F('Number size', 'ticks.size', 'num', min=3, max=72, step=0.5, suffix='pt'),
                         F('Colour', 'ticks.color', 'color'),
                         F('At most', 'ticks.count', 'int', min=0, max=20, special='automatic'),
                         F('Format', 'ticks.format', 'text', placeholder='automatic — e.g. %.1f'),
                         F('Ticks', 'ticks.direction', 'choice', choices=TICK_DIRS),
                         F('Outline', 'outline', 'num', min=0, max=6, step=0.1, suffix='pt'),
                         F('Font', 'family', 'font'),
                         F('Minimum', 'vmin', 'opt', enabled=standalone), F('Maximum', 'vmax', 'opt', enabled=standalone)])]
    if kind == 'picture':
        return [('Picture', [opacity, F('', 'keep_aspect', 'bool', text='Keep the proportions')])]
    return []


# ---------------------------------------------------------------------------------------------- the panel
class Inspector(QScrollArea):
    """The properties panel. Call :meth:`attach` with the scene of the visible figure."""
    command = Signal(str)                  # asks the window for an action by name (add a colour bar, an inset …)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.figure = None
        self.forms = []
        self._shape = None
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setObjectName('FigureInspector')
        self.setMinimumWidth(300)

    def attach(self, figure):
        if self.figure is figure:
            return
        if self.figure is not None:
            for signal, slot in ((self.figure.selection_changed, self.rebuild), (self.figure.changed_doc, self.refresh)):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        self.figure = figure
        if figure is not None:
            figure.selection_changed.connect(self.rebuild)
            figure.changed_doc.connect(self.refresh)
        self.rebuild()

    # ---- what the panel must show
    def _shape_now(self):
        figure = self.figure
        if figure is None:
            return None
        items = figure.selected_items()
        if len(items) != 1:
            return ('many', tuple(i['id'] for i in items))
        item = items[0]
        shape = [item['id'], item['type'], bool(item.get('parent'))]
        if item['type'] == 'plot':
            shape += [tuple((s['id'], s['kind'], s.get('values') is None) for s in item['series']),
                      tuple((g['id'], len(g['entries'])) for g in item['legends']), tuple(t['id'] for t in item['texts']),
                      bool(item.get('y2axis'))]
        sub = figure.sub
        shape.append((sub['kind'], sub.get('ref'), sub.get('index')) if sub else None)
        return tuple(shape)

    def refresh(self):
        """After a change of the document: new values in the same fields, or a new panel when the selected
        object gained or lost parts."""
        if self.figure is None:
            return
        if self._shape_now() != self._shape:
            self.rebuild()
            return
        for form in self.forms:
            form.reload()
        for hook in getattr(self, '_reloaders', []):
            hook()

    def rebuild(self):
        self.forms = []
        self._reloaders = []
        self._shape = self._shape_now()
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(10, 8, 10, 12)
        layout.setSpacing(6)
        figure = self.figure
        if figure is None:
            layout.addWidget(QLabel('No figure is open.'))
        else:
            items = figure.selected_items()
            if not items:
                self._page(layout)
            elif len(items) > 1:
                self._many(layout, items)
            else:
                self._one(layout, items[0])
        layout.addStretch(1)
        self.setWidget(host)

    def _form(self, getter, sections, key):
        form = Form(self.figure, getter, sections, key)
        self.forms.append(form)
        return form

    def _button(self, text, command, tip=''):
        button = QPushButton(text)
        button.setToolTip(tip)
        button.clicked.connect(lambda: self.command.emit(command))
        return button

    # ---- nothing selected: the page
    def _page(self, layout):
        figure = self.figure
        title = heading('Page')
        layout.addWidget(title)
        sizes = QComboBox()
        sizes.addItem('Page size…', None)
        for label, w, h in PAGE_SIZES:
            sizes.addItem(label, (w, h))
        # v0.0.41: the journal profiles of Export (same rules: ACS, Nature, Science, Beilstein, Wiley, Small)
        from ..core import journals
        sizes.insertSeparator(sizes.count())
        for key, rules in journals.PUBLISHERS.items():
            for name, layout_key in (('single column', 'single'), ('square', 'square'),
                                     ('scan + plot', 'scan_plot'), ('multi-panel', 'multi')):
                preset = journals.profile(key, layout_key)
                w, h = preset['width_mm'], preset['height_mm']
                sizes.addItem(f'{rules["label"]} · {name} · {w:g} × {h:g} mm', (w, h))
                sizes.setItemData(sizes.count() - 1, rules['note'], Qt.ItemDataRole.ToolTipRole)

        def resize(index):
            data = sizes.itemData(index)
            if data:
                figure.edit(lambda: figure.doc['page'].update(w=data[0], h=data[1]))
            sizes.setCurrentIndex(0)
        sizes.activated.connect(resize)
        layout.addWidget(sizes)
        page = lambda: figure.doc['page']
        layout.addWidget(self._form(page, [('', [
            F('Width', 'w', 'num', min=10, max=2000, step=1, decimals=1, suffix='mm'),
            F('Height', 'h', 'num', min=10, max=2000, step=1, decimals=1, suffix='mm'),
            F('Background', 'background', 'color', none=True)])], 'page'))
        layout.addWidget(self._form(lambda: figure.doc, [('', [F('Name', 'name')])], 'doc'))
        row = QHBoxLayout()
        row.addWidget(self._button('Fit the page to the content', 'fit-page'))
        layout.addLayout(row)
        layout.addWidget(heading('Layout'))
        row = QHBoxLayout()
        row.addWidget(self._button('Arrange in a grid…', 'grid', 'Place the plots and scans in rows and columns'))
        row.addWidget(self._button('Letter the panels', 'letters', 'a, b, c … at the top left of each plot and scan'))
        layout.addLayout(row)
        hint = QLabel('Click an object to edit it. Inside a plot, click a curve, the legend, the title or an axis '
                      'to edit exactly that. Double-click a text to type in place.')
        hint.setWordWrap(True)
        hint.setObjectName('hint')
        layout.addWidget(hint)

    def _many(self, layout, items):
        layout.addWidget(heading(f'{len(items)} objects'))
        grid = QGridLayout()
        for n, (text, command) in enumerate((('Align left', 'align-left'), ('Centre', 'align-hcenter'), ('Align right', 'align-right'),
                                             ('Align top', 'align-top'), ('Middle', 'align-vcenter'), ('Align bottom', 'align-bottom'),
                                             ('Space evenly ↔', 'align-hspace'), ('Space evenly ↕', 'align-vspace'), ('Group', 'group'))):
            grid.addWidget(self._button(text.replace(' ↔', ' (across)').replace(' ↕', ' (down)'), command), n // 3, n % 3)
        layout.addLayout(grid)
        if all(i['type'] in ('plot', 'scan', 'picture') for i in items):
            layout.addWidget(self._button('Arrange in a grid…', 'grid'))

    # ---- one object
    def _one(self, layout, item):
        figure = self.figure
        item_id = item['id']
        getter = lambda: model.find(figure.doc, item_id)
        kind = item['type']
        name = QLabel(model.TYPE_NAMES.get(kind, kind) + ('  ·  attached to ' + model.describe(model.find(figure.doc, item['parent']))
                                                         if model.find(figure.doc, item.get('parent', '')) else ''))
        name.setObjectName('FigureSection')
        font = name.font()
        font.setBold(True)
        name.setFont(font)
        name.setWordWrap(True)
        layout.addWidget(name)
        if kind == 'plot':
            self._plot(layout, item, getter)
        else:
            sections = object_sections(figure, item)
            if sections:
                layout.addWidget(self._form(getter, sections, item_id))
            if kind == 'colorbar' and not (item.get('parent') and item.get('series')):
                pass
        layout.addWidget(heading('Position and size'))
        layout.addWidget(self._form(getter, [('', geometry_fields(figure, getter))], item_id + ':geometry'))
        if item.get('parent') and 'pts' not in item:
            layout.addWidget(heading('In its parent'))
            layout.addWidget(self._form(getter, [('', relative_fields(figure))], item_id + ':relative'))
        layout.addWidget(self._form(getter, [('', [F('Name', 'name'), F('', 'locked', 'bool', text='Locked'),
                                                  F('', 'hidden', 'bool', text='Hidden')])], item_id + ':object'))

    def _plot(self, layout, item, getter):
        figure = self.figure
        item_id = item['id']
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.setObjectName('FigurePlotTabs')
        tabs.setUsesScrollButtons(False)
        tabs.tabBar().setExpanding(False)
        pages = {}

        def page(key, title, widgets):
            host = QWidget()
            box = QVBoxLayout(host)
            box.setContentsMargins(2, 8, 2, 4)
            box.setSpacing(6)
            for w in widgets:
                if isinstance(w, QWidget):
                    box.addWidget(w)
                else:
                    box.addLayout(w)
            box.addStretch(1)
            pages[key] = tabs.addTab(host, title)
        plot_row = QHBoxLayout()
        plot_row.addWidget(self._button('Make it an inset…', 'inset', 'Place this plot inside another plot'))
        plot_row.addWidget(self._button('Save the look…', 'save-preset', 'Keep the look of this plot as a preset'))
        page('plot', 'Plot', [self._form(getter, plot_sections(), item_id), plot_row])
        page('xaxis', 'X', [self._form(getter, axis_sections('xaxis'), item_id)])
        page('yaxis', 'Y', [self._form(getter, axis_sections('yaxis'), item_id)])
        if item.get('y2axis'):
            page('y2axis', 'Y right', [self._form(getter, axis_sections('y2axis'), item_id)])
        curves = CurvesPage(self, item_id)
        page('series', 'Curves', [curves])
        legend = LegendPage(self, item_id)
        page('legend', 'Legend', [legend])
        if item['texts']:
            notes = NotesPage(self, item_id)
            page('text', 'Notes', [notes])
        layout.addWidget(tabs)
        sub = figure.sub
        target = 'plot'
        if sub is not None and sub['item'] == item_id:
            target = {'series': 'series', 'legend': 'legend', 'entry': 'legend', 'title': 'plot', 'xlabel': 'xaxis',
                      'ylabel': 'yaxis', 'y2label': 'y2axis', 'xaxis': 'xaxis', 'yaxis': 'yaxis', 'y2axis': 'y2axis',
                      'text': 'text'}.get(sub['kind'], 'plot')
        elif getattr(self, '_last_tab', {}).get(item_id) in pages:
            target = self._last_tab[item_id]
        tabs.setCurrentIndex(pages.get(target, 0))
        names = {index: key for key, index in pages.items()}
        self._last_tab = getattr(self, '_last_tab', {})
        tabs.currentChanged.connect(lambda index: self._last_tab.__setitem__(item_id, names.get(index, 'plot')))


class CurvesPage(QWidget):
    """The series of a plot: tick to show, click to edit. A curve clicked on the canvas is the one shown here."""

    def __init__(self, inspector: Inspector, item_id: str):
        super().__init__()
        self.inspector = inspector
        self.figure = inspector.figure
        self.item_id = item_id
        self.form = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setObjectName('FigureCurveList')
        self.list.setMaximumHeight(150)
        self.list.setIconSize(QSize(44, 14))
        layout.addWidget(self.list)
        self.holder = QVBoxLayout()
        layout.addLayout(self.holder)
        self._fill()
        self.list.currentRowChanged.connect(self._chosen)
        self.list.itemChanged.connect(self._toggled)
        inspector._reloaders.append(self._relabel)
        sub = self.figure.sub
        wanted = sub.get('ref') if sub and sub['item'] == item_id and sub['kind'] == 'series' else None
        if sub and sub['item'] == item_id and sub['kind'] == 'entry':
            plot = self.plot()
            legend = model.find_sub(plot, 'legends', sub.get('ref', '')) if plot else None
            if legend and 0 <= sub.get('index', -1) < len(legend['entries']):
                wanted = legend['entries'][sub['index']].get('series')
        row = next((n for n in range(self.list.count()) if self.list.item(n).data(Qt.ItemDataRole.UserRole) == wanted), 0)
        self._by_user = False
        self.list.setCurrentRow(row if self.list.count() else -1)
        self._by_user = True

    def plot(self):
        return model.find(self.figure.doc, self.item_id)

    def _text(self, series):
        kinds = {'line': 'Curve', 'scatter': 'Points', 'bar': 'Bars', 'errorbar': 'Points with error bars',
                 'fill': 'Area', 'stairs': 'Steps', 'image': 'Image'}
        label = str(series.get('label') or '').strip()
        if series.get('kind') == 'line' and series.get('coords') in ('xdata', 'ydata'):
            return label or 'Reference line'
        return label or kinds.get(series.get('kind'), 'Series')

    def _icon(self, series):
        kind = series.get('kind')
        if kind in ('line', 'errorbar') and series.get('style') != 'none':
            return line_icon(series.get('style') if series.get('style') in ('-', '--', '-.', ':') else '-',
                             series.get('color', '#333333')[:7] if isinstance(series.get('color'), str) else '#333333')
        color = series.get('edge') if kind == 'stairs' else series.get('color')
        return swatch(color if isinstance(color, str) else '#888888', 14)

    def _fill(self):
        self.list.blockSignals(True)
        self.list.clear()
        plot = self.plot()
        for series in (plot['series'] if plot else []):
            entry = QListWidgetItem(self._icon(series), self._text(series))
            entry.setData(Qt.ItemDataRole.UserRole, series['id'])
            entry.setFlags(entry.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            entry.setCheckState(Qt.CheckState.Checked if series.get('visible', True) else Qt.CheckState.Unchecked)
            self.list.addItem(entry)
        self.list.blockSignals(False)

    def _relabel(self):
        plot = self.plot()
        if plot is None:
            return
        self.list.blockSignals(True)
        for n in range(self.list.count()):
            series = model.find_series(plot, self.list.item(n).data(Qt.ItemDataRole.UserRole))
            if series is not None:
                self.list.item(n).setText(self._text(series))
                self.list.item(n).setIcon(self._icon(series))
                self.list.item(n).setCheckState(Qt.CheckState.Checked if series.get('visible', True) else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)

    def _toggled(self, entry):
        sid = entry.data(Qt.ItemDataRole.UserRole)
        shown = entry.checkState() == Qt.CheckState.Checked

        def change():
            series = model.find_series(self.plot(), sid)
            if series is not None:
                series['visible'] = shown
        self.figure.edit(change)

    def _chosen(self, row):
        while self.holder.count():
            w = self.holder.takeAt(0).widget()
            if w is not None:
                if w in self.inspector.forms:
                    self.inspector.forms.remove(w)
                w.deleteLater()
        if row < 0:
            return
        sid = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        plot = self.plot()
        series = model.find_series(plot, sid) if plot else None
        if series is None:
            return
        getter = lambda: model.find_series(self.plot() or {}, sid) if self.plot() else None
        self.form = self.inspector._form(getter, series_sections(self.figure.doc, plot, series), sid)
        self.holder.addWidget(self.form)
        if series.get('kind') in ('image',) or series.get('values') is not None:
            button = QPushButton('Add a colour bar')
            button.clicked.connect(lambda: self.inspector.command.emit('colorbar:' + sid))
            self.holder.addWidget(button)
        figure = self.figure
        sub = {'item': self.item_id, 'kind': 'series', 'ref': sid, 'index': -1}
        if getattr(self, '_by_user', False) and figure.sub != sub and self.item_id in figure.selected:
            figure.sub = sub
            self.inspector._shape = self.inspector._shape_now()
            figure.update()


class LegendPage(QWidget):
    """A legend and its rows: order them, group them under titles, split some into a second legend."""

    def __init__(self, inspector: Inspector, item_id: str):
        super().__init__()
        self.inspector = inspector
        self.figure = inspector.figure
        self.item_id = item_id
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        plot = self.plot()
        self.which = QComboBox()
        for n, legend in enumerate(plot['legends']):
            self.which.addItem(f'Legend {n + 1}', legend['id'])
        sub = self.figure.sub
        if sub and sub['item'] == item_id and sub['kind'] in ('legend', 'entry'):
            index = self.which.findData(sub.get('ref'))
            if index >= 0:
                self.which.setCurrentIndex(index)
        top = QHBoxLayout()
        top.addWidget(self.which, 1)
        add = QPushButton('New legend')
        add.setToolTip('A legend with every curve that has a name')
        add.clicked.connect(self._add_legend)
        top.addWidget(add)
        layout.addLayout(top)
        self.which.setVisible(len(plot['legends']) > 1)
        self.body = QVBoxLayout()
        layout.addLayout(self.body)
        self.which.currentIndexChanged.connect(lambda _i: self._show())
        self.rows = None
        self._show()
        inspector._reloaders.append(self._reload_rows)

    def plot(self):
        return model.find(self.figure.doc, self.item_id)

    def legend(self):
        plot = self.plot()
        return model.find_sub(plot, 'legends', self.which.currentData()) if plot else None

    def _show(self):
        while self.body.count():
            entry = self.body.takeAt(0)
            w = entry.widget()
            if w is not None:
                if w in self.inspector.forms:
                    self.inspector.forms.remove(w)
                w.deleteLater()
            elif entry.layout() is not None:
                _clear(entry.layout())
        legend = self.legend()
        if legend is None:
            note = QLabel('This plot has no legend.')
            note.setObjectName('hint')
            self.body.addWidget(note)
            self.rows = None
            return
        lid = legend['id']
        self.body.addWidget(self.inspector._form(lambda: model.find_sub(self.plot() or {'legends': []}, 'legends', lid),
                                                 legend_sections(), lid))
        self.body.addWidget(heading('Rows'))
        self.rows = QListWidget()
        self.rows.setObjectName('FigureLegendRows')
        self.rows.setMaximumHeight(170)
        self.rows.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.rows.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.rows.setToolTip('Drag to reorder. Tick to show. Double-click to rename: a curve is renamed everywhere.')
        self.body.addWidget(self.rows)
        self._reload_rows()
        self.rows.itemChanged.connect(self._row_changed)
        self.rows.model().rowsMoved.connect(lambda *_: self._reordered())
        buttons = QGridLayout()
        for n, (text, slot, tip) in enumerate((('Up', lambda: self._shift(-1), ''), ('Down', lambda: self._shift(1), ''),
                                               ('Add a title', self._add_section, 'A bold title that groups the rows below it'),
                                               ('Remove', self._remove_rows, 'A curve is only taken out of this legend'),
                                               ('To a new legend', self._split, 'Move the selected rows to a legend of their own'),
                                               ('Delete legend', self._delete_legend, ''))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            buttons.addWidget(b, n // 3, n % 3)
        self.body.addLayout(buttons)

    def _row_label(self, plot, entry):
        if 'section' in entry:
            return str(entry['section'])
        if 'series' in entry:
            series = model.find_series(plot, entry['series'])
            return str(series.get('label') or '') if series else ''
        return str(entry.get('label') or '')

    def _reload_rows(self):
        if self.rows is None:
            return
        plot, legend = self.plot(), self.legend()
        if plot is None or legend is None:
            return
        chosen = {i.row() for i in self.rows.selectedIndexes()}
        self.rows.blockSignals(True)
        self.rows.clear()
        for n, entry in enumerate(legend['entries']):
            row = QListWidgetItem(self._row_label(plot, entry) or '(no name)')
            row.setData(Qt.ItemDataRole.UserRole, n)
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            shown = not entry.get('hidden')
            if 'series' in entry:
                series = model.find_series(plot, entry['series'])
                shown = shown and bool(series and series.get('legend', True))
                color = series.get('edge') if series and series.get('kind') == 'stairs' else (series or {}).get('color')
                row.setIcon(swatch(color if isinstance(color, str) else '#888888', 14))
            elif 'section' in entry:
                font = row.font()
                font.setBold(True)
                row.setFont(font)
            row.setCheckState(Qt.CheckState.Checked if shown else Qt.CheckState.Unchecked)
            self.rows.addItem(row)
            if n in chosen:
                row.setSelected(True)
        self.rows.blockSignals(False)

    def _row_changed(self, row):
        index = row.data(Qt.ItemDataRole.UserRole)
        text = row.text()
        shown = row.checkState() == Qt.CheckState.Checked

        def change():
            plot, legend = self.plot(), self.legend()
            if plot is None or legend is None or not 0 <= index < len(legend['entries']):
                return
            entry = legend['entries'][index]
            if 'section' in entry:
                entry['section'] = text
                entry['hidden'] = not shown
            elif 'series' in entry:
                series = model.find_series(plot, entry['series'])
                if series is not None:
                    if text != '(no name)':
                        series['label'] = text
                    if shown:
                        series['legend'] = True
                entry['hidden'] = not shown
            else:
                entry['label'] = text
                entry['hidden'] = not shown
        self.figure.edit(change)

    def _order(self):
        return [self.rows.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.rows.count())]

    def _reordered(self, order=None):
        order = order or self._order()

        def change():
            legend = self.legend()
            if legend is not None and sorted(order) == list(range(len(legend['entries']))):
                legend['entries'] = [legend['entries'][n] for n in order]
        self.figure.edit(change)
        self._reload_rows()

    def _shift(self, step):
        rows = sorted({i.row() for i in self.rows.selectedIndexes()}, reverse=step > 0)
        order = list(range(self.rows.count()))
        moved = []
        for row in rows:
            target = row + step
            if 0 <= target < len(order) and target not in moved:
                order[row], order[target] = order[target], order[row]
                moved.append(target)
            else:
                moved.append(row)
        self._reordered(order)
        for row in moved:
            if 0 <= row < self.rows.count():
                self.rows.item(row).setSelected(True)

    def _selected_rows(self):
        return sorted({i.row() for i in self.rows.selectedIndexes()})

    def _add_section(self):
        rows = self._selected_rows()
        at = rows[0] if rows else 0

        def change():
            legend = self.legend()
            if legend is not None:
                legend['entries'].insert(at, {'section': 'Group'})
        self.figure.edit(change)

    def _remove_rows(self):
        rows = self._selected_rows()

        def change():
            legend = self.legend()
            if legend is not None:
                legend['entries'] = [e for n, e in enumerate(legend['entries']) if n not in rows]
        self.figure.edit(change)

    def _split(self):
        rows = self._selected_rows()
        if not rows:
            return

        def change():
            plot, legend = self.plot(), self.legend()
            if plot is None or legend is None:
                return
            moved = [e for n, e in enumerate(legend['entries']) if n in rows]
            legend['entries'] = [e for n, e in enumerate(legend['entries']) if n not in rows]
            new = {**{k: v for k, v in legend.items() if k not in ('entries', 'id')}, 'entries': moved,
                   'id': model.new_id(self.figure.doc, 'g'), 'loc': 'free', 'x': 0.55, 'y': 0.05}
            plot['legends'].append(new)
        self.figure.edit(change)

    def _add_legend(self):
        def change():
            plot = self.plot()
            if plot is None:
                return
            legend = model.legend_defaults()
            legend['id'] = model.new_id(self.figure.doc, 'g')
            used = {e.get('series') for g in plot['legends'] for e in g['entries']}
            named = [s for s in plot['series'] if str(s.get('label') or '').strip() and s.get('kind') != 'image']
            fresh = [s for s in named if s['id'] not in used] or named
            legend['entries'] = [{'series': s['id']} for s in fresh]
            for s in fresh:
                s['legend'] = True
            if plot['legends']:
                legend.update(loc='free', x=0.55, y=0.05)
            plot['legends'].append(legend)
        self.figure.edit(change)

    def _delete_legend(self):
        lid = self.which.currentData()

        def change():
            plot = self.plot()
            if plot is not None:
                plot['legends'] = [g for g in plot['legends'] if g['id'] != lid]
        self.figure.edit(change)


class NotesPage(QWidget):
    """The texts a script wrote inside the axes (notes, arrows with a label)."""

    def __init__(self, inspector: Inspector, item_id: str):
        super().__init__()
        self.inspector = inspector
        self.figure = inspector.figure
        self.item_id = item_id
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.which = QComboBox()
        plot = model.find(self.figure.doc, item_id)
        for note in plot['texts']:
            self.which.addItem(' '.join(str(note.get('text', '')).split())[:40] or '(empty)', note['id'])
        sub = self.figure.sub
        if sub and sub['item'] == item_id and sub['kind'] == 'text':
            self.which.setCurrentIndex(max(0, self.which.findData(sub.get('ref'))))
        layout.addWidget(self.which)
        self.holder = QVBoxLayout()
        layout.addLayout(self.holder)
        self.which.currentIndexChanged.connect(lambda _i: self._show())
        self._show()

    def _show(self):
        while self.holder.count():
            w = self.holder.takeAt(0).widget()
            if w is not None:
                if w in self.inspector.forms:
                    self.inspector.forms.remove(w)
                w.deleteLater()
        tid = self.which.currentData()
        if tid is None:
            return
        getter = lambda: model.find_sub(model.find(self.figure.doc, self.item_id) or {'texts': []}, 'texts', tid)
        self.holder.addWidget(self.inspector._form(getter, note_sections(), tid))


def _clear(layout):
    while layout.count():
        entry = layout.takeAt(0)
        if entry.widget() is not None:
            entry.widget().deleteLater()
        elif entry.layout() is not None:
            _clear(entry.layout())
