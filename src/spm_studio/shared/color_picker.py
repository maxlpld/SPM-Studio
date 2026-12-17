"""The colour selector of SPM Studio (v0.0.41): the same window wherever a colour can be chosen.

Top: the colours of a saved palette (choose which in the list; the default palette is shown first), and the
colours chosen recently. Below: the full colour selector (any colour, by eye or by code).

From this window a palette can be created from the chosen colours, a colour added to a palette, any palette
marked as the default of the whole app (it then colours curves, profile lines and drawn elements in turn), and a
palette renamed, imported, exported or deleted.

``get_color(start, parent, title, alpha=False)`` returns a ``QColor`` like ``QColorDialog.getColor`` (invalid
when cancelled), so it replaces it one for one.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from ..core import palettes


class Swatch(QToolButton):
    picked = Signal(str)

    def __init__(self, color: str, parent=None, *, size=22):
        super().__init__(parent)
        self.color = color
        self.setFixedSize(QSize(size, size))
        self.setToolTip(color)
        self.setAccessibleName(f'Colour {color}')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f'QToolButton {{ background:{color}; border:1px solid rgba(127,127,127,0.65); '
                           f'border-radius:3px; }} QToolButton:hover {{ border:2px solid palette(highlight); }}')
        self.clicked.connect(lambda: self.picked.emit(self.color))


class SwatchRow(QWidget):
    """Colours in rows of ``per_row`` (a palette, or the recent colours), packed to the left."""
    picked = Signal(str)

    def __init__(self, parent=None, per_row=10):
        super().__init__(parent)
        self.per_row = per_row
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.inner = None

    def set_colors(self, colors):
        if self.inner is not None:                    # a fresh grid each time: no rows left over
            self.inner.hide()
            self.inner.setParent(None)
            self.inner.deleteLater()
        self.inner = QWidget(self)
        grid = QGridLayout(self.inner)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        for i, color in enumerate(colors):
            swatch = Swatch(color, self.inner)
            swatch.picked.connect(self.picked)
            grid.addWidget(swatch, i // self.per_row, i % self.per_row)
        self.box.addWidget(self.inner)


class ColorPicker(QDialog):
    def __init__(self, start=None, parent=None, title='Choose a colour', *, alpha=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setObjectName('ColorPickerV0041')
        self._alpha = alpha
        box = QVBoxLayout(self)
        box.setSpacing(8)
        # ---- palettes
        head = QHBoxLayout()
        head.addWidget(QLabel('Palette'))
        self.palette_list = QComboBox()
        self.palette_list.setObjectName('ColorPickerPalette')
        self.palette_list.setToolTip('Saved palettes. ★ marks the default palette of the app')
        self.palette_list.currentIndexChanged.connect(self._show_palette)
        head.addWidget(self.palette_list, 1)
        self.manage = QToolButton()
        self.manage.setText('Palette')
        self.manage.setObjectName('ColorPickerManage')
        self.manage.setToolTip('Create, change, share or delete palettes; choose the default palette of the app')
        self.manage.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.manage.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        menu = QMenu(self.manage)
        self.act_add = menu.addAction('Add this colour to the palette', self.add_to_palette)
        menu.addAction('New palette…', self.new_palette)
        menu.addSeparator()
        self.act_default = menu.addAction('Use this palette as the default of the app', self.make_default)
        menu.addAction('Use the built-in fading colours as default', lambda: self._set_default(''))
        menu.addSeparator()
        self.act_rename = menu.addAction('Rename…', self.rename_palette)
        self.act_remove_color = menu.addAction('Remove this colour from the palette', self.remove_color)
        self.act_delete = menu.addAction('Delete the palette…', self.delete_palette)
        menu.addSeparator()
        menu.addAction('Import a palette…', self.import_palette)
        self.act_export = menu.addAction('Export the palette…', self.export_palette)
        self.manage.setMenu(menu)
        menu.aboutToShow.connect(self._update_menu)
        head.addWidget(self.manage)
        box.addLayout(head)
        self.swatches = SwatchRow(self)
        self.swatches.picked.connect(self._pick)
        box.addWidget(self.swatches)
        self.default_note = QLabel('')
        self.default_note.setObjectName('hint')
        self.default_note.setWordWrap(True)
        box.addWidget(self.default_note)
        self.recent_title = QLabel('Recent')
        self.recent_title.setObjectName('hint')
        box.addWidget(self.recent_title)
        self.recent = SwatchRow(self, per_row=12)
        self.recent.picked.connect(self._pick)
        box.addWidget(self.recent)
        # ---- any colour
        self.dialog = QColorDialog(self)
        options = QColorDialog.ColorDialogOption.NoButtons | QColorDialog.ColorDialogOption.DontUseNativeDialog
        if alpha:
            options |= QColorDialog.ColorDialogOption.ShowAlphaChannel
        self.dialog.setOptions(options)
        self.dialog.setWindowFlags(Qt.WindowType.Widget)
        start = QColor(start) if start is not None else QColor('#1f5fbf')
        if start.isValid():
            self.dialog.setCurrentColor(start)
        box.addWidget(self.dialog)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self._fill(palettes.default_name())

    # ---- palettes in the list
    def _fill(self, select: str | None = None):
        default = palettes.default_name()
        blocked = self.palette_list.blockSignals(True)
        self.palette_list.clear()
        self.palette_list.addItem(('★ ' if not default else '') + palettes.FADING_NAME, '')
        for entry in palettes.load_all():
            self.palette_list.addItem(('★ ' if entry['file'] == default else '') + entry['name'], entry['file'])
        index = self.palette_list.findData(select if select is not None else default)
        self.palette_list.setCurrentIndex(max(index, 0))
        self.palette_list.blockSignals(blocked)
        self._show_palette()
        colors = palettes.recent()
        self.recent.set_colors(colors)
        self.recent_title.setVisible(bool(colors))
        self.recent.setVisible(bool(colors))

    def _stem(self) -> str:
        return str(self.palette_list.currentData() or '')

    def _colors(self) -> list[str]:
        stem = self._stem()
        entry = palettes.get(stem) if stem else None
        return entry['colors'] if entry else palettes.fading_colors()

    def _show_palette(self, *_):
        self.swatches.set_colors(self._colors())
        stem = self._stem()
        is_default = stem == palettes.default_name()
        self.default_note.setText('Default of the app: curves, profile lines and drawn elements take these colours '
                                  'in turn.' if is_default else
                                  'Not the default palette. “Palette ▸ Use this palette as the default” makes it so.')

    def _update_menu(self):
        own = bool(self._stem())
        for action in (self.act_add, self.act_rename, self.act_remove_color, self.act_delete, self.act_export):
            action.setEnabled(own)
        self.act_default.setEnabled(self._stem() != palettes.default_name())

    def _pick(self, color: str):
        qcolor = QColor(color)
        if self._alpha:
            qcolor.setAlpha(self.dialog.currentColor().alpha())
        self.dialog.setCurrentColor(qcolor)

    def _current_hex(self) -> str:
        return self.dialog.currentColor().name()

    # ---- palette actions
    def _ask_name(self, title: str, text: str = '') -> str:
        name, ok = QInputDialog.getText(self, title, 'Name of the palette', text=text)
        return name.strip() if ok else ''

    def _fail(self, error):
        QMessageBox.warning(self, 'Palette', str(error))

    def new_palette(self):
        name = self._ask_name('New palette')
        if not name:
            return
        colors = [self._current_hex()] + [c for c in palettes.recent() if c != self._current_hex()][:7]
        try:
            entry = palettes.save(name, colors)
        except palettes.PaletteError as error:
            self._fail(error)
            return
        self._fill(entry['file'])

    def add_to_palette(self):
        stem = self._stem()
        entry = palettes.get(stem) if stem else None
        if entry is None:
            return
        color = self._current_hex()
        if color in entry['colors']:
            return
        try:
            palettes.save(entry['name'], entry['colors'] + [color], stem=stem)
        except palettes.PaletteError as error:
            self._fail(error)
            return
        self._fill(stem)

    def remove_color(self):
        stem = self._stem()
        entry = palettes.get(stem) if stem else None
        color = self._current_hex()
        if entry is None or color not in entry['colors'] or len(entry['colors']) < 2:
            return
        palettes.save(entry['name'], [c for c in entry['colors'] if c != color], stem=stem)
        self._fill(stem)

    def rename_palette(self):
        stem = self._stem()
        entry = palettes.get(stem) if stem else None
        if entry is None:
            return
        name = self._ask_name('Rename the palette', entry['name'])
        if name:
            palettes.save(name, entry['colors'], stem=stem)
            self._fill(stem)

    def delete_palette(self):
        stem = self._stem()
        entry = palettes.get(stem) if stem else None
        if entry is None:
            return
        if QMessageBox.question(self, 'Delete the palette', f'Delete the palette “{entry["name"]}”?') != \
                QMessageBox.StandardButton.Yes:
            return
        palettes.remove(stem)
        self._fill('')

    def make_default(self):
        self._set_default(self._stem())

    def _set_default(self, stem: str):
        palettes.set_default(stem)
        self._fill(stem)

    def import_palette(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import a palette', '', 'Palette (*.json)')
        if not path:
            return
        try:
            entry = palettes.import_file(path)
        except palettes.PaletteError as error:
            self._fail(error)
            return
        self._fill(entry['file'])

    def export_palette(self):
        stem = self._stem()
        entry = palettes.get(stem) if stem else None
        if entry is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export the palette', entry['file'] + '.json', 'Palette (*.json)')
        if path:
            try:
                palettes.export_file(stem, path)
            except (OSError, palettes.PaletteError) as error:
                self._fail(error)

    # ---- result
    def color(self) -> QColor:
        return self.dialog.currentColor()

    def accept(self):
        palettes.remember(self._current_hex())
        super().accept()


def get_color(start=None, parent=None, title='Choose a colour', options=None, *, alpha=None) -> QColor:
    """Drop-in for ``QColorDialog.getColor``: the chosen colour, or an invalid ``QColor`` when cancelled."""
    if alpha is None:
        alpha = bool(options is not None and options & QColorDialog.ColorDialogOption.ShowAlphaChannel)
    dialog = ColorPicker(start, parent, title, alpha=alpha)
    try:
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return QColor(dialog.color())
        return QColor()
    finally:
        dialog.deleteLater()
