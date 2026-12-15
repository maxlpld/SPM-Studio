"""The data table view: the values of a table, what can be calculated from them, and their plot.

Shown in the middle of the main window when a data table of the project is selected (the scan viewer steps aside).
Left the table — only the visible cells are drawn, so a million rows scroll as easily as ten —, right the plot of
the chosen columns, redrawn as the choices change.  The plot is the figure that *Open in Figure editor* opens.

The widget changes the :class:`~spm_studio.core.datatable.DataTable` it is given and tells its owner
(``changed`` / ``plotChanged``); saving is the owner's business.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea, QSpinBox,
                               QSplitter, QTableView, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout,
                               QWidget)

from ..core import datatable
from ..core.datatable import DataTable, TableError
from ..shared.appearance import tool_button
from ..shared.dialogs import MessageDialog as QMessageBox

UNDO_CELLS = 4_000_000          # undo keeps copies of the table: fewer of them when the table is large


def _format(value: float) -> str:
    if value != value:
        return ''
    if value in (math.inf, -math.inf):
        return 'inf' if value > 0 else '-inf'
    return format(value, '.7g')


class TableModel(QAbstractTableModel):
    """The table as Qt sees it.  Nothing is copied: a cell is read from the column when it is drawn."""
    about_to_edit = Signal()
    edited = Signal()

    def __init__(self, table: DataTable, parent=None):
        super().__init__(parent)
        self.table = table

    def set_table(self, table: DataTable):
        self.beginResetModel()
        self.table = table
        self.endResetModel()

    def refresh(self):
        self.beginResetModel()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.table.rows

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.table.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        column = self.table.columns[index.column()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if index.row() >= len(column):
                return ''
            value = column.values[index.row()]
            return str(value) if column.text else _format(float(value))
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int((Qt.AlignmentFlag.AlignLeft if column.text else Qt.AlignmentFlag.AlignRight)
                       | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole and column.formula:
            return f'Calculated: {column.name} = {column.formula}'
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Vertical:
            return str(section + 1) if role == Qt.ItemDataRole.DisplayRole else None
        if not 0 <= section < len(self.table.columns):
            return None
        column = self.table.columns[section]
        if role == Qt.ItemDataRole.DisplayRole:
            second = column.unit or ('text' if column.text else '')
            if column.formula:
                second = (second + '   ' if second else '') + '= ' + (column.formula if len(column.formula) <= 22
                                                                     else column.formula[:20] + '…')
            return f'{column.name}\n{second}'
        if role == Qt.ItemDataRole.ToolTipRole:
            tip = column.label()
            if column.formula:
                tip += f'\nCalculated: = {column.formula}'
            return tip + '\nRight-click for rename, unit, formula, sort, delete.'
        return None

    def flags(self, index):
        base = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        if index.isValid() and not self.table.columns[index.column()].formula:
            base |= Qt.ItemFlag.ItemIsEditable
        return base

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        column = self.table.columns[index.column()]
        text = '' if value is None else str(value)
        if not column.text and text.strip() and datatable._number(text) != datatable._number(text):
            if text.strip().lower() not in ('nan', 'na'):
                return False                                   # not a number: the cell keeps its value
        old = column.values[index.row()]
        same = (old == text) if column.text else (datatable._number(text) == old or
                                                  (datatable._number(text) != datatable._number(text) and old != old))
        if same:
            return False
        self.about_to_edit.emit()
        try:
            self.table.set_cell(index.row(), index.column(), text)
        except TableError:
            return False
        last = self.index(index.row(), len(self.table.columns) - 1)
        self.dataChanged.emit(self.index(index.row(), 0), last)
        if any(c.formula for c in self.table.columns):         # a formula may use the whole column (max, mean …)
            self.dataChanged.emit(self.index(0, 0), self.index(self.table.rows - 1, len(self.table.columns) - 1))
        self.edited.emit()
        return True


class ColumnDialog(QDialog):
    """Name, unit and formula of a column (new or existing)."""

    def __init__(self, table: DataTable, parent=None, *, column=None):
        super().__init__(parent)
        self.table = table
        self.column = column
        self.setWindowTitle('Column' if column else 'New column')
        self.resize(520, 300)
        form = QFormLayout()
        self.name = QLineEdit(column.name if column else '')
        self.name.setPlaceholderText('Name')
        self.unit = QLineEdit(column.unit if column else '')
        self.unit.setPlaceholderText('Unit (optional), for example nA')
        self.formula = QLineEdit(column.formula if column else '')
        self.formula.setObjectName('ColumnFormula')
        self.formula.setPlaceholderText('Leave empty for a column you type in.  Example: Current / max(Current)')
        form.addRow('Name', self.name)
        form.addRow('Unit', self.unit)
        form.addRow('Formula  =', self.formula)
        self.state = QLabel('')
        self.state.setWordWrap(True)
        self.state.setObjectName('hint')
        help_text = QLabel(datatable.FORMULA_HELP)
        help_text.setWordWrap(True)
        help_text.setObjectName('hint')
        help_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        columns = QLabel('Columns: ' + ',  '.join(n if n.isidentifier() else f'col("{n}")' for n in table.names()))
        columns.setWordWrap(True)
        columns.setObjectName('hint')
        columns.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)
        box = QVBoxLayout(self)
        box.addLayout(form)
        box.addWidget(self.state)
        box.addWidget(columns)
        box.addWidget(help_text)
        box.addStretch(1)
        box.addWidget(self.buttons)
        self.formula.textChanged.connect(self._check)
        self._check()

    def _check(self) -> bool:
        text = self.formula.text().strip()
        if not text:
            self.state.setText('')
            return True
        try:
            values = datatable.evaluate(self.table, text, skip=self.column.name if self.column else '')
        except TableError as error:
            self.state.setText(str(error))
            return False
        shown = ', '.join(_format(float(v)) or 'empty' for v in values[:4])
        self.state.setText(f'First values: {shown}' + (' …' if len(values) > 4 else ''))
        return True

    def _accept(self):
        if not self.name.text().strip():
            self.state.setText('Give the column a name.')
            return
        if self._check():
            self.accept()

    def values(self) -> tuple:
        return self.name.text().strip(), self.unit.text().strip(), self.formula.text().strip()


class DataView(QWidget):
    changed = Signal()                   # the values, the columns or their names changed
    plotChanged = Signal()               # another plot was set up
    openFigure = Signal(dict, str)       # the plot as a figure document, and its name
    addToFigure = Signal(dict)
    historyRequested = Signal()
    revertRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('DataViewV0039')
        self._table = DataTable('Table')
        self._undo, self._redo = [], []
        self._plot_config = None
        self._filling = False
        self._messages = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        outer.addWidget(self._build_bar())
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName('DataSplitter')
        self.splitter.setChildrenCollapsible(False)
        self.model = TableModel(self._table, self)
        self.model.about_to_edit.connect(self._before)
        self.model.edited.connect(self._after_cells)
        self.view = QTableView()
        self.view.setObjectName('DataTableView')
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)   # fast with many rows
        self.view.verticalHeader().setDefaultSectionSize(24)
        self.view.horizontalHeader().setDefaultSectionSize(118)
        self.view.horizontalHeader().setMinimumSectionSize(60)
        self.view.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.horizontalHeader().customContextMenuRequested.connect(self._header_menu)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._cell_menu)
        self.splitter.addWidget(self.view)
        self.splitter.addWidget(self._build_plot_panel())
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([620, 460])
        outer.addWidget(self.splitter, 1)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(180)
        self._preview_timer.timeout.connect(self._draw_preview)
        for keys, slot in ((QKeySequence.StandardKey.Copy, self.copy_cells), (QKeySequence.StandardKey.Paste, self.paste_cells),
                           (QKeySequence.StandardKey.Undo, self.undo), (QKeySequence.StandardKey.Redo, self.redo),
                           (QKeySequence(Qt.Key.Key_Delete), self.clear_cells)):
            shortcut = QShortcut(keys, self.view)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    # ------------------------------------------------------------------ building
    def _build_bar(self):
        bar = QFrame()
        bar.setObjectName('viewToolbar')
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(4)
        self.title = QLabel('')
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        self.info = QLabel('')
        self.info.setObjectName('hint')
        row.addWidget(self.title)
        row.addWidget(self.info, 1)
        self.btn_undo = tool_button('', 'undo', 'Undo the last change of the table (Ctrl+Z)', icon_only=True)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo = tool_button('', 'redo', 'Redo (Ctrl+Shift+Z)', icon_only=True)
        self.btn_redo.clicked.connect(self.redo)
        row.addWidget(self.btn_undo)
        row.addWidget(self.btn_redo)
        self.btn_column = tool_button('Column', 'plus', 'Add a column: typed in, or calculated from the others')
        self.btn_column.clicked.connect(self.new_column)
        row.addWidget(self.btn_column)
        self.btn_analyse = tool_button('Analysis', 'sigma', 'Statistics, smoothing, derivative, integral, normalising')
        self.btn_analyse.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.btn_analyse)
        menu.addAction('Statistics of the columns…', self.show_statistics)
        menu.addSeparator()
        menu.addAction('Smooth a column…', lambda: self.derive('smooth'))
        menu.addAction('Derivative of a column', lambda: self.derive('derivative'))
        menu.addAction('Integral of a column', lambda: self.derive('integral'))
        sub = menu.addMenu('Normalise a column')
        for key, text in (('max', 'To its largest value'), ('range', 'To the range 0 … 1'), ('area', 'To unit sum'),
                          ('zscore', 'To mean 0 and deviation 1')):
            sub.addAction(text, lambda k=key: self.derive('normalise', k))
        menu.addSeparator()
        menu.addAction('Add a row at the end', self.add_row)
        menu.addAction('Delete the selected rows', self.delete_rows)
        self.btn_analyse.setMenu(menu)
        row.addWidget(self.btn_analyse)
        self.btn_export = tool_button('', 'download', 'Save the table as a CSV file…', icon_only=True)
        self.btn_export.clicked.connect(self.export_csv)
        row.addWidget(self.btn_export)
        self.btn_history = tool_button('', 'history', 'History: earlier states of this table, and the file as it was '
                                       'imported', icon_only=True)
        self.btn_history.clicked.connect(self.historyRequested.emit)
        row.addWidget(self.btn_history)
        return bar

    def _build_plot_panel(self):
        panel = QWidget()
        panel.setObjectName('DataPlotPanel')
        panel.setMinimumWidth(300)
        box = QVBoxLayout(panel)
        box.setContentsMargins(8, 0, 0, 0)
        box.setSpacing(6)
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(4)
        from ..figures import dataplot
        self.kind = QComboBox()
        self.kind.setObjectName('PlotKind')
        for key, text in dataplot.KINDS:
            self.kind.addItem(text, key)
        self.x = QComboBox()
        self.x.setObjectName('PlotX')
        self.y = QListWidget()
        self.y.setObjectName('PlotY')
        self.y.setMaximumHeight(118)
        self.y.setToolTip('Tick the columns to draw (one curve each)')
        self.error = QComboBox()
        self.fit = QComboBox()
        self.fit.setObjectName('PlotFit')
        self.fit.addItem('None', '')
        for key, (label, equation, _names) in datatable.FIT_MODELS.items():
            self.fit.addItem(f'{label}   {equation}', key)
        self.fit.setToolTip('Fitted to the first ticked column; the result is written under the plot')
        self.smooth = QSpinBox()
        self.smooth.setRange(0, 9999)
        self.smooth.setSingleStep(2)
        self.smooth.setSpecialValueText('Off')
        self.smooth.setSuffix(' points')
        self.smooth.setToolTip('Moving average of the drawn curves (the table is not changed)')
        self.bins = QSpinBox()
        self.bins.setRange(2, 2000)
        self.bins.setValue(40)
        form.addRow('Plot', self.kind)
        form.addRow('X', self.x)
        form.addRow('Y', self.y)
        form.addRow('Errors', self.error)
        form.addRow('Bins', self.bins)
        form.addRow('Fit', self.fit)
        form.addRow('Smooth', self.smooth)
        self._form = form
        checks = QHBoxLayout()
        checks.setSpacing(10)
        self.logx, self.logy = QCheckBox('Log x'), QCheckBox('Log y')
        self.legend, self.grid = QCheckBox('Legend'), QCheckBox('Grid')
        for check in (self.logx, self.logy, self.legend, self.grid):
            checks.addWidget(check)
        checks.addStretch(1)
        self.plot_title = QLineEdit()
        self.plot_title.setPlaceholderText('Title (optional)')
        self.xlabel = QLineEdit()
        self.xlabel.setPlaceholderText('X label: from the column')
        self.ylabel = QLineEdit()
        self.ylabel.setPlaceholderText('Y label: from the columns')
        labels = QHBoxLayout()
        labels.setSpacing(4)
        labels.addWidget(self.xlabel)
        labels.addWidget(self.ylabel)
        self.preview = QLabel('')
        self.preview.setObjectName('DataPlotPreview')
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(180)
        self.preview.setFrameShape(QFrame.Shape.StyledPanel)
        self.preview.setStyleSheet('QLabel#DataPlotPreview { background: #ffffff; }')
        self.notes = QLabel('')
        self.notes.setObjectName('hint')
        self.notes.setWordWrap(True)
        self.notes.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        buttons = QHBoxLayout()
        self.btn_open = QPushButton('Open in Figure editor')
        self.btn_open.setObjectName('OpenPlotInFigureEditor')
        self.btn_open.setProperty('primary', True)
        self.btn_open.setToolTip('The plot becomes a figure of the project: every element can be changed there, '
                                 'scans and other plots added, and the page exported')
        self.btn_open.clicked.connect(lambda: self._send(self.openFigure))
        self.btn_add = QPushButton('Add to the open figure')
        self.btn_add.setObjectName('AddPlotToFigure')
        self.btn_add.setToolTip('Put this plot on the figure shown in the Figure editor, beside what is there')
        self.btn_add.clicked.connect(lambda: self._send(self.addToFigure))
        buttons.addWidget(self.btn_open)
        buttons.addWidget(self.btn_add)
        box.addLayout(form)
        box.addLayout(checks)
        box.addWidget(self.plot_title)
        box.addLayout(labels)
        box.addWidget(self.preview, 1)
        box.addWidget(self.notes)
        box.addLayout(buttons)
        for combo in (self.kind, self.x, self.error, self.fit):
            combo.currentIndexChanged.connect(self._plot_edited)
        for spin in (self.smooth, self.bins):
            spin.valueChanged.connect(self._plot_edited)
        for check in (self.logx, self.logy, self.legend, self.grid):
            check.toggled.connect(self._plot_edited)
        for edit in (self.plot_title, self.xlabel, self.ylabel):
            edit.editingFinished.connect(self._plot_edited)
        self.y.itemChanged.connect(self._plot_edited)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(320)
        return scroll

    # ------------------------------------------------------------------ the table shown
    def table(self) -> DataTable:
        return self._table

    def set_table(self, table: DataTable, *, plot_config=None, info: str = ''):
        """Show ``table`` (edited in place)."""
        self._table = table
        self._plot_config = plot_config
        self._undo, self._redo = [], []
        self.model.set_table(table)
        self.title.setText(table.name)
        self._source_info = info
        self._fill_plot()
        self._refresh_info()
        self._update_buttons()
        self._preview_timer.start()

    def set_plot_config(self, plot_config):
        self._plot_config = plot_config
        self._preview_timer.start()

    def _refresh_info(self):
        table = self._table
        text = f'{table.rows:,} rows × {len(table.columns)} columns'
        if getattr(self, '_source_info', ''):
            text += '   —   ' + self._source_info
        self.info.setText(text)
        self.info.setToolTip('\n'.join(table.notes[:30]) if table.notes else '')

    def set_info(self, info: str):
        self._source_info = info
        self._refresh_info()

    # ------------------------------------------------------------------ undo
    def _before(self):
        cells = max(self._table.rows * max(len(self._table.columns), 1), 1)
        keep = max(2, min(40, UNDO_CELLS // cells))
        self._undo.append(self._table.copy())
        del self._undo[:-keep]
        self._redo.clear()

    def _swap(self, source: list, target: list):
        if not source:
            return
        target.append(self._table.copy())
        state = source.pop()
        self._table.columns, self._table.plot, self._table.name = state.columns, state.plot, state.name
        self._after(structure=True)

    def undo(self):
        self._swap(self._undo, self._redo)

    def redo(self):
        self._swap(self._redo, self._undo)

    def _update_buttons(self):
        self.btn_undo.setEnabled(bool(self._undo))
        self.btn_redo.setEnabled(bool(self._redo))

    def _after_cells(self):
        self._update_buttons()
        self._refresh_info()
        self._preview_timer.start()
        self.changed.emit()

    def _after(self, *, structure=False):
        """After a change made here: the view, the plot choices and the owner are told."""
        self.model.refresh()
        if structure:
            self._fill_plot()
        self.title.setText(self._table.name)
        self._refresh_info()
        self._update_buttons()
        self._preview_timer.start()
        self.changed.emit()

    def _fail(self, error):
        QMessageBox.warning(self, 'Data table', str(error))

    # ------------------------------------------------------------------ columns and rows
    def new_column(self):
        dialog = ColumnDialog(self._table, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            name, unit, formula = dialog.values()
        finally:
            dialog.deleteLater()
        self._before()
        try:
            column = self._table.add_column(name, unit=unit)
            if formula:
                self._table.set_formula(column.name, formula)
        except TableError as error:
            self._undo.pop()
            self._fail(error)
            return
        self._after(structure=True)
        self.view.scrollTo(self.model.index(0, len(self._table.columns) - 1))

    def edit_column(self, index: int):
        column = self._table.columns[index]
        dialog = ColumnDialog(self._table, self, column=column)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            name, unit, formula = dialog.values()
        finally:
            dialog.deleteLater()
        if (name, unit, formula) == (column.name, column.unit, column.formula):
            return
        self._before()
        try:
            new_name = self._table.rename(column.name, name)
            column.unit = unit
            if formula != column.formula:
                self._table.set_formula(new_name, formula)
        except TableError as error:
            self.undo()
            self._redo.clear()
            self._fail(error)
            return
        self._after(structure=True)

    def sort_by(self, index: int, descending: bool):
        self._before()
        self._table.sort(self._table.columns[index].name, descending)
        self._after()

    def delete_columns(self, indexes):
        names = [self._table.columns[i].name for i in indexes]
        used = [c.name for c in self._table.columns if c.formula and c.name not in names and
                any(n in c.formula for n in names)]
        if used and QMessageBox.question(self, 'Delete column', 'The calculated column(s) ' + ', '.join(used) +
                                         ' use what you delete and will be empty. Delete anyway?') != \
                QMessageBox.StandardButton.Yes:
            return
        self._before()
        self._table.remove_columns(names)
        self._table.recalculate()
        self._after(structure=True)

    def add_row(self):
        self._before()
        self._table.insert_rows(self._table.rows, 1)
        self._after()
        self.view.scrollToBottom()

    def _selected_rows(self) -> list:
        return sorted({i.row() for i in self.view.selectionModel().selectedIndexes()})

    def delete_rows(self):
        rows = self._selected_rows()
        if not rows:
            return
        self._before()
        self._table.remove_rows(rows)
        self._after()

    def clear_cells(self):
        indexes = [i for i in self.view.selectionModel().selectedIndexes()
                   if not self._table.columns[i.column()].formula]
        if not indexes:
            return
        self._before()
        for index in indexes:
            column = self._table.columns[index.column()]
            column.values[index.row()] = '' if column.text else np.nan
        self._table.recalculate()
        self._after()

    def copy_cells(self):
        indexes = self.view.selectionModel().selectedIndexes()
        if not indexes:
            return
        rows = sorted({i.row() for i in indexes})
        columns = sorted({i.column() for i in indexes})
        if len(rows) * len(columns) > 2_000_000:
            self._fail('That is too much for the clipboard; save the table as CSV instead.')
            return
        chosen = {(i.row(), i.column()) for i in indexes}
        lines = ['\t'.join(self.model.data(self.model.index(r, c)) if (r, c) in chosen else '' for c in columns)
                 for r in rows]
        QGuiApplication.clipboard().setText('\n'.join(lines))

    def paste_cells(self):
        text = QGuiApplication.clipboard().text()
        start = self.view.currentIndex()
        if not text.strip() or not start.isValid():
            return
        lines = text.rstrip('\n').split('\n')
        grid = [line.rstrip('\r').split('\t') for line in lines]
        if len(grid) > 5_000_000:
            return
        self._before()
        table = self._table
        need = start.row() + len(grid) - table.rows
        if need > 0:
            table.insert_rows(table.rows, need)
        for r, cells in enumerate(grid):
            for c, cell in enumerate(cells):
                index = start.column() + c
                if index >= len(table.columns) or table.columns[index].formula:
                    continue
                column = table.columns[index]
                column.values[start.row() + r] = cell if column.text else datatable._number(cell)
        table.recalculate()
        self._after()

    def _header_menu(self, position):
        header = self.view.horizontalHeader()
        index = header.logicalIndexAt(position)
        if index < 0:
            return
        menu = QMenu(self)
        menu.addAction('Name, unit, formula…', lambda: self.edit_column(index))
        menu.addSeparator()
        menu.addAction('Sort the table: smallest first', lambda: self.sort_by(index, False))
        menu.addAction('Sort the table: largest first', lambda: self.sort_by(index, True))
        menu.addSeparator()
        menu.addAction('Use as X of the plot', lambda: self._set_x(index))
        menu.addAction('Delete this column', lambda: self.delete_columns([index]))
        menu.exec(header.mapToGlobal(position))

    def _cell_menu(self, position):
        menu = QMenu(self)
        menu.addAction('Copy', self.copy_cells)
        menu.addAction('Paste', self.paste_cells)
        menu.addAction('Empty the selected cells', self.clear_cells)
        menu.addSeparator()
        menu.addAction('Add a row at the end', self.add_row)
        menu.addAction('Delete the selected rows', self.delete_rows)
        menu.exec(self.view.viewport().mapToGlobal(position))

    def _set_x(self, index: int):
        column = self._table.columns[index]
        if column.text:
            return
        at = self.x.findData(column.name)
        if at >= 0:
            self.x.setCurrentIndex(at)

    # ------------------------------------------------------------------ analysis
    def _pick_column(self, title: str) -> str | None:
        names = self._table.numeric_names()
        if not names:
            self._fail('This table has no column of numbers.')
            return None
        current = self._spec().get('y') or names
        first = names.index(current[0]) if current and current[0] in names else 0
        name, ok = QInputDialog.getItem(self, title, 'Column', names, first, False)
        return name if ok and name in names else None

    def derive(self, what: str, mode: str = ''):
        """A new column calculated from one column (and, for derivative and integral, the X of the plot)."""
        name = self._pick_column({'smooth': 'Smooth', 'derivative': 'Derivative', 'integral': 'Integral',
                                  'normalise': 'Normalise'}[what])
        if name is None:
            return
        table = self._table
        y = table.column(name).numbers()
        x_name = self._spec().get('x') or ''
        x = table.column(x_name).numbers() if x_name and x_name != name else np.arange(table.rows, dtype=float)
        unit, x_unit = table.column(name).unit, (table.column(x_name).unit if x_name and x_name != name else '')
        if what == 'smooth':
            window, ok = QInputDialog.getInt(self, 'Smooth', 'Moving average over (points)', 5, 3, 100001, 2)
            if not ok:
                return
            values, new_name, new_unit = datatable.smooth(y, window), f'{name} smoothed', unit
        elif what == 'derivative':
            values, new_name = datatable.derivative(x, y), f'd{name}/d{x_name or "row"}'
            new_unit = f'{unit}/{x_unit}' if unit and x_unit else unit
        elif what == 'integral':
            values, new_name = datatable.integral(x, y), f'Integral of {name}'
            new_unit = f'{unit}·{x_unit}' if unit and x_unit else unit
        else:
            values, new_name, new_unit = datatable.normalise(y, mode or 'max'), f'{name} normalised', ''
        self._before()
        table.add_column(new_name, values, new_unit)
        self._after(structure=True)
        self.view.scrollTo(self.model.index(0, len(table.columns) - 1))

    def show_statistics(self):
        rows = datatable.statistics(self._table)
        if not rows:
            self._fail('This table has no column of numbers.')
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f'Statistics — {self._table.name}')
        dialog.resize(760, 320)
        keys = (('column', 'Column'), ('unit', 'Unit'), ('n', 'N'), ('mean', 'Mean'), ('std', 'Std. deviation'),
                ('min', 'Minimum'), ('median', 'Median'), ('max', 'Maximum'), ('sum', 'Sum'))
        grid = QTableWidget(len(rows), len(keys))
        grid.setObjectName('StatisticsTable')
        grid.setHorizontalHeaderLabels([text for _key, text in keys])
        grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for r, row in enumerate(rows):
            for c, (key, _text) in enumerate(keys):
                value = row[key]
                grid.setItem(r, c, QTableWidgetItem(value if isinstance(value, str) else
                                                    (f'{value:,}' if key == 'n' else _format(float(value)))))
        grid.resizeColumnsToContents()
        copy = QPushButton('Copy')
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(
            '\n'.join(['\t'.join(text for _k, text in keys)] +
                      ['\t'.join(grid.item(r, c).text() for c in range(len(keys))) for r in range(len(rows))])))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.addButton(copy, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(dialog.reject)
        box = QVBoxLayout(dialog)
        box.addWidget(grid)
        box.addWidget(buttons)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def export_csv(self):
        start = (self._table.source.rsplit('.', 1)[0] if self._table.source else self._table.name) + '_table.csv'
        name, _ = QFileDialog.getSaveFileName(self, 'Save the table as CSV', start, 'CSV (*.csv);;Tab separated (*.tsv)')
        if not name:
            return
        try:
            datatable.write_csv(self._table, name, delimiter='\t' if name.lower().endswith('.tsv') else ',')
        except OSError as error:
            self._fail(f'The file could not be written.\n\n{error}')

    # ------------------------------------------------------------------ plot
    def _fill_plot(self):
        from ..figures import dataplot
        self._filling = True
        try:
            table = self._table
            spec = dataplot.spec_of(table)
            numeric = table.numeric_names()
            self.kind.setCurrentIndex(max(self.kind.findData(spec['kind']), 0))
            self.x.clear()
            self.x.addItem('Row number', '')
            for name in numeric:
                self.x.addItem(table.column(name).label(), name)
            self.x.setCurrentIndex(max(self.x.findData(spec['x']), 0))
            self.y.clear()
            for name in numeric:
                item = QListWidgetItem(table.column(name).label())
                item.setData(Qt.ItemDataRole.UserRole, name)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if name in spec['y'] else Qt.CheckState.Unchecked)
                self.y.addItem(item)
            self.error.clear()
            self.error.addItem('None', '')
            for name in numeric:
                self.error.addItem(table.column(name).label(), name)
            self.error.setCurrentIndex(max(self.error.findData(spec['yerr']), 0))
            self.fit.setCurrentIndex(max(self.fit.findData(spec['fit']), 0))
            self.smooth.setValue(spec['smooth'])
            self.bins.setValue(spec['bins'])
            self.logx.setChecked(spec['logx'])
            self.logy.setChecked(spec['logy'])
            self.legend.setChecked(spec['legend'])
            self.grid.setChecked(spec['grid'])
            self.plot_title.setText(spec['title'])
            self.xlabel.setText(spec['xlabel'])
            self.ylabel.setText(spec['ylabel'])
            table.plot = spec
        finally:
            self._filling = False
        self._show_rows()

    def _show_rows(self):
        kind = self.kind.currentData()
        for widget, shown in ((self.error, kind == 'errorbars'), (self.bins, kind == 'histogram'),
                              (self.x, kind != 'histogram'), (self.fit, kind not in ('histogram', 'bars')),
                              (self.smooth, kind in ('line', 'line+points'))):
            self._form.setRowVisible(widget, shown)
        self.logx.setEnabled(kind not in ('histogram', 'bars'))
        self.logy.setEnabled(kind != 'histogram')

    def _spec(self) -> dict:
        from ..figures import dataplot
        previous = self._table.plot or {}
        spec = {'kind': self.kind.currentData(), 'x': self.x.currentData() or '',
                'y': [self.y.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.y.count())
                      if self.y.item(i).checkState() == Qt.CheckState.Checked],
                'yerr': self.error.currentData() or '', 'fit': self.fit.currentData() or '',
                'smooth': self.smooth.value(), 'bins': self.bins.value(), 'logx': self.logx.isChecked(),
                'logy': self.logy.isChecked(), 'legend': self.legend.isChecked(), 'grid': self.grid.isChecked(),
                'title': self.plot_title.text().strip(), 'xlabel': self.xlabel.text().strip(),
                'ylabel': self.ylabel.text().strip(),
                'width_mm': previous.get('width_mm', dataplot.DEFAULTS['width_mm']),
                'height_mm': previous.get('height_mm', dataplot.DEFAULTS['height_mm'])}
        return dataplot.spec_of(self._table, spec)

    def _plot_edited(self, *_):
        if self._filling:
            return
        self._show_rows()
        spec = self._spec()
        if spec != self._table.plot:
            self._table.plot = spec
            self.plotChanged.emit()
        self._preview_timer.start()

    def _draw_preview(self):
        from ..figures import dataplot
        table = self._table
        spec = self._spec()
        self._messages = []
        if not spec['y']:
            self.preview.setPixmap(QPixmap())
            self.preview.setText('Tick the columns to plot.')
            self.notes.setText('')
            self.btn_open.setEnabled(False)
            self.btn_add.setEnabled(False)
            return
        ratio = self.devicePixelRatioF()
        width = max(self.preview.width() - 12, 260)
        height = max(self.preview.height() - 12, 160)
        scale = min(width / (spec['width_mm'] / 25.4), height / (spec['height_mm'] / 25.4))
        try:
            fig, messages = dataplot.figure(table, spec, self._plot_config, dpi=max(scale * ratio, 40.0))
            rgba = np.asarray(fig.canvas.buffer_rgba())
            image = QImage(rgba.data, rgba.shape[1], rgba.shape[0], rgba.strides[0],
                           QImage.Format.Format_RGBA8888).copy()
            image.setDevicePixelRatio(ratio)
        except TableError as error:
            self.preview.setPixmap(QPixmap())
            self.preview.setText(str(error))
            self.notes.setText('')
            self.btn_open.setEnabled(False)
            self.btn_add.setEnabled(False)
            return
        except Exception as error:                       # a plot must never take the table view down
            self.preview.setPixmap(QPixmap())
            self.preview.setText(f'The plot could not be drawn: {type(error).__name__}: {error}')
            self.btn_open.setEnabled(False)
            self.btn_add.setEnabled(False)
            return
        self.preview.setText('')
        self.preview.setPixmap(QPixmap.fromImage(image))
        self._messages = messages
        self.notes.setText('\n'.join(messages))
        self.btn_open.setEnabled(True)
        self.btn_add.setEnabled(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._preview_timer.start()

    def document(self):
        """The plot as a figure document ``(document, messages)``; raises :class:`TableError`."""
        from ..figures import dataplot
        return dataplot.build(self._table, self._spec(), self._plot_config, name=self._plot_name())

    def _plot_name(self) -> str:
        spec = self._spec()
        if spec['title']:
            return spec['title']
        return f"{self._table.name} — {', '.join(spec['y'][:3])}" + (' …' if len(spec['y']) > 3 else '')

    def _send(self, signal):
        try:
            doc, _messages = self.document()
        except TableError as error:
            self._fail(error)
            return
        except Exception as error:
            self._fail(f'The plot could not be made: {type(error).__name__}: {error}')
            return
        if signal is self.openFigure:
            signal.emit(doc, self._plot_name())
        else:
            signal.emit(doc)
