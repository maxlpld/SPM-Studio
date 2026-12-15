"""The Figure editor window.

One tab per figure. In the middle the page; on the left the drawing tools and the list of objects; on the right
the properties of what is selected. A figure comes from a script (its ``.spmfig`` file), from a file, or starts
empty; scans, pictures and the plots of other figures are added to it, then it is exported as SVG, PDF, PNG or
JPG — over the result files it came from, or anywhere else.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QPushButton, QRadioButton, QSpinBox, QSplitter, QStackedWidget,
                               QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import layout, model, paint, pipeline, presets
from .inspector import Inspector
from .scene import FigureScene, FigureView

FIGURE_FILTER = 'SPM Studio figure (*.spmfig)'
ADD_FILTER = 'Figures and pictures (*.spmfig *.svg *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.pdf);;All files (*)'
TOOL_BUTTONS = (('select', 'cursor', 'Select and move', 'V'), ('text', 'text', 'Text', 'T'),
                ('line', 'line', 'Line', 'L'), ('arrow', 'arrow-tool', 'Arrow', 'A'),
                ('curve', 'curve-tool', 'Curved line', 'C'), ('rect', 'box', 'Rectangle', 'R'),
                ('ellipse', 'ellipse', 'Ellipse', 'E'), ('callout', 'callout', 'Callout: a note with a pointer', 'K'),
                ('marker', 'marker-pin', 'Marker: a numbered point, e.g. where a spectrum was taken', 'M'))


def _settings() -> QSettings:
    return QSettings('SPM Studio', 'SPM Studio AI 0.7')


def _tool(text, icon_name, tip, **options):
    from spm_studio.shared.appearance import tool_button
    return tool_button(text, icon_name, tip, **options)


def _message():
    from spm_studio.shared.dialogs import MessageDialog
    return MessageDialog


def _separator():
    line = QFrame()
    line.setFrameShape(QFrame.Shape.VLine)
    line.setObjectName('FigureToolbarSeparator')
    line.setFixedHeight(22)
    return line


def _stamp(path):
    try:
        return Path(path).stat().st_mtime_ns if path else None
    except OSError:
        return None


# ---------------------------------------------------------------------------------------------- one figure
class FigureTab(QWidget):
    """A figure being edited: its document, its canvas, the file it is saved in and the pictures it replaces."""

    def __init__(self, doc: dict, path=None, targets=(), parent=None):
        super().__init__(parent)
        self.doc = doc
        self.path = Path(path) if path else None
        self.targets = [Path(t) for t in targets]
        self.stamp = _stamp(self.path)             # to notice that a new run wrote the file again
        self.item_id = None                        # its id in the workspace of the project, when it is kept there
        self.unsaved = False                       # changed since the last automatic save
        self.scene = FigureScene(doc, self)
        self.view = FigureView(self.scene, self)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.view)

    def title(self) -> str:
        name = str(self.doc.get('name') or '').strip() or (self.path.stem if self.path else 'Figure')
        return name + (' •' if self.scene.modified else '')


# ---------------------------------------------------------------------------------------------- objects list
class ObjectsPanel(QWidget):
    """Every object of the page, the one in front first. Tick to show; click to select."""

    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.figure = None
        self._syncing = False
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(6)
        title = QLabel('Objects')
        title.setObjectName('FigureSection')
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        box.addWidget(title)
        self.tree = QTreeWidget()
        self.tree.setObjectName('FigureObjects')
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setIndentation(14)
        self.tree.itemSelectionChanged.connect(self._picked)
        self.tree.itemChanged.connect(self._toggled)
        self.tree.itemDoubleClicked.connect(self._double)
        box.addWidget(self.tree, 1)
        row = QHBoxLayout()
        row.setSpacing(2)
        for icon_name, tip, how in (('front', 'Bring to the front', 'front'), ('chevron-up', 'One step forward', 'up'),
                                    ('chevron-down', 'One step back', 'down'), ('back-layer', 'Send to the back', 'back')):
            b = _tool('', icon_name, tip, icon_only=True)
            b.clicked.connect(lambda _=False, h=how: self.figure and self.figure.restack(h))
            row.addWidget(b)
        row.addStretch(1)
        b = _tool('', 'trash', 'Delete the selected objects', icon_only=True)
        b.clicked.connect(lambda: self.figure and self.figure.delete_selected())
        row.addWidget(b)
        box.addLayout(row)

    def attach(self, figure):
        if self.figure is figure:
            return
        if self.figure is not None:
            for signal, slot in ((self.figure.changed_doc, self.rebuild), (self.figure.selection_changed, self.sync)):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        self.figure = figure
        if figure is not None:
            figure.changed_doc.connect(self.rebuild)
            figure.selection_changed.connect(self.sync)
        self.rebuild()

    def rebuild(self):
        self._syncing = True
        self.tree.clear()
        if self.figure is not None:
            doc = self.figure.doc
            nodes = {}
            for item in reversed(doc['items']):
                node = QTreeWidgetItem([model.describe(item)])
                node.setData(0, Qt.ItemDataRole.UserRole, item['id'])
                node.setFlags(node.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                node.setCheckState(0, Qt.CheckState.Unchecked if item.get('hidden') else Qt.CheckState.Checked)
                node.setToolTip(0, model.TYPE_NAMES.get(item['type'], item['type']) +
                                ('  (locked)' if item.get('locked') else ''))
                nodes[item['id']] = (node, item)
            for item_id, (node, item) in nodes.items():
                parent = nodes.get(item.get('parent', ''))
                if parent is not None:
                    parent[0].addChild(node)
                else:
                    self.tree.addTopLevelItem(node)
            self.tree.expandAll()
        self._syncing = False
        self.sync()

    def _nodes(self):
        out = []

        def walk(node):
            out.append(node)
            for n in range(node.childCount()):
                walk(node.child(n))
        for n in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(n))
        return out

    def sync(self):
        if self.figure is None:
            return
        self._syncing = True
        chosen = set(self.figure.selected)
        for node in self._nodes():
            node.setSelected(node.data(0, Qt.ItemDataRole.UserRole) in chosen)
        self._syncing = False

    def _picked(self):
        if self._syncing or self.figure is None:
            return
        self.figure.select([n.data(0, Qt.ItemDataRole.UserRole) for n in self.tree.selectedItems()])

    def _toggled(self, node, _column):
        if self._syncing or self.figure is None:
            return
        item_id = node.data(0, Qt.ItemDataRole.UserRole)
        hidden = node.checkState(0) != Qt.CheckState.Checked

        def change():
            item = model.find(self.figure.doc, item_id)
            if item is not None:
                item['hidden'] = hidden
        self.figure.edit(change)

    def _double(self, node, _column):
        if self.figure is None:
            return
        item = model.find(self.figure.doc, node.data(0, Qt.ItemDataRole.UserRole))
        if item is not None and item['type'] in ('text', 'callout'):
            self.figure.request_edit(item)


# ---------------------------------------------------------------------------------------------- export dialog
class ExportDialog(QDialog):
    """Where and how a figure is written."""

    def __init__(self, tab: FigureTab, parent=None, folder=None):
        super().__init__(parent)
        self.setWindowTitle('Export the figure')
        self.tab = tab
        store = _settings()
        box = QVBoxLayout(self)
        form = QFormLayout()
        formats = QHBoxLayout()
        formats.setSpacing(16)
        known = pipeline.formats_of(tab.path) if (tab.path and tab.targets) else \
            str(store.value('figures/export_formats', 'svg')).split(',')
        self.formats = {}
        for fmt, label in (('svg', 'SVG'), ('pdf', 'PDF'), ('png', 'PNG'), ('jpg', 'JPG')):
            check = QCheckBox(label)
            check.setChecked(fmt in known)
            formats.addWidget(check)
            self.formats[fmt] = check
        formats.addStretch(1)
        form.addRow('Formats', formats)
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 2400)
        self.dpi.setSingleStep(50)
        self.dpi.setSuffix(' dpi')
        self.dpi.setValue(int(store.value('figures/export_dpi', 600)))
        self.dpi.setToolTip('Resolution of PNG and JPG files, and of the images inside SVG and PDF files')
        form.addRow('Resolution', self.dpi)
        self.crop = QComboBox()
        self.crop.addItem('Crop to what is drawn', True)
        self.crop.addItem('The whole page', False)
        self.crop.setCurrentIndex(0 if str(store.value('figures/export_crop', 'true')).lower() != 'false' else 1)
        form.addRow('Size', self.crop)
        self.transparent = QCheckBox('Transparent background')
        self.transparent.setChecked(paint.is_clear(tab.doc['page'].get('background')) or
                                    str(store.value('figures/export_transparent', 'false')).lower() == 'true')
        self.transparent.setToolTip('PNG, SVG and PDF only; a JPG file always has a background')
        form.addRow('', self.transparent)
        self.text = QComboBox()
        self.text.addItem('Keep text as text (editable in a vector editor)', True)
        self.text.addItem('Turn text into outlines (the same on every computer)', False)
        self.text.setCurrentIndex(0 if str(store.value('figures/export_text', 'true')).lower() != 'false' else 1)
        form.addRow('Text', self.text)
        box.addLayout(form)
        self.replace = QRadioButton('Replace the result files of this figure')
        self.elsewhere = QRadioButton('Save as')
        self.path = QLineEdit()
        browse = QPushButton('Browse…')
        browse.clicked.connect(self._browse)
        if tab.targets:
            names = ', '.join(sorted({t.name for t in tab.targets}))
            self.replace.setToolTip(f'In {tab.targets[0].parent}')
            where = QLabel(f'{tab.targets[0].parent}\n{names}')
            where.setObjectName('hint')
            where.setWordWrap(True)
            where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            box.addWidget(self.replace)
            box.addWidget(where)
            self.replace.setChecked(True)
            start = tab.targets[0].with_suffix('')
        else:
            self.replace.hide()
            self.elsewhere.setChecked(True)
            folder = Path(str(folder or store.value('figures/export_folder', '') or Path.home()))
            name = ''.join(c if c.isalnum() or c in ' ._-' else '_' for c in str(tab.doc.get('name') or '')).strip(' .') or 'figure'
            start = tab.path.with_suffix('') if tab.path else folder / name
        self.path.setText(str(start))
        self.path.setToolTip('Folder and name; the extension of each format is added')
        row = QHBoxLayout()
        row.addWidget(self.elsewhere)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        box.addLayout(row)
        self.path.textEdited.connect(lambda _t: self.elsewhere.setChecked(True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.go = buttons.addButton('Export', QDialogButtonBox.ButtonRole.AcceptRole)
        self.go.setDefault(True)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        try:
            from spm_studio.shared.dialogs import configure_dialog
            configure_dialog(self, minimum_width=520)
        except Exception:
            pass

    def _browse(self):
        name, _ = QFileDialog.getSaveFileName(self, 'Export the figure', self.path.text(),
                                              'Figure files (*.svg *.pdf *.png *.jpg)')
        if name:
            path = Path(name)
            self.path.setText(str(path.with_suffix('') if path.suffix.lower().lstrip('.') in paint.FORMATS else path))
            self.elsewhere.setChecked(True)

    def chosen_formats(self) -> list:
        return [fmt for fmt, check in self.formats.items() if check.isChecked()]

    def _accept(self):
        if not self.chosen_formats():
            _message().information(self, 'Export the figure', 'Tick at least one format.')
            return
        if self.elsewhere.isChecked() and not self.path.text().strip():
            _message().information(self, 'Export the figure', 'Choose where to save the figure.')
            return
        store = _settings()
        store.setValue('figures/export_formats', ','.join(self.chosen_formats()))
        store.setValue('figures/export_dpi', self.dpi.value())
        store.setValue('figures/export_crop', 'true' if self.crop.currentData() else 'false')
        store.setValue('figures/export_transparent', 'true' if self.transparent.isChecked() else 'false')
        store.setValue('figures/export_text', 'true' if self.text.currentData() else 'false')
        if self.elsewhere.isChecked():
            store.setValue('figures/export_folder', str(Path(self.path.text()).expanduser().parent))
        self.accept()

    def options(self) -> dict:
        base = self.tab.targets[0].with_suffix('') if (self.replace.isChecked() and self.tab.targets) else \
            Path(self.path.text().strip()).expanduser()
        return {'base': base, 'formats': self.chosen_formats(), 'dpi': self.dpi.value(),
                'crop': bool(self.crop.currentData()), 'transparent': self.transparent.isChecked(),
                'text_as_text': bool(self.text.currentData()), 'replace': self.replace.isChecked() and bool(self.tab.targets)}


class HistoryDialog(QDialog):
    """Earlier states of one thing (a figure, a table, a scan), newest first. ``versions`` come from the
    workspace: dictionaries with ``time`` (datetime), ``label`` and ``path``; ``describe(version)`` may add a
    line of detail."""

    def __init__(self, versions, parent=None, *, title='History', what='figure', describe=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(460, 420)
        self._versions = list(versions)
        box = QVBoxLayout(self)
        hint = QLabel(f'Earlier states of this {what}, newest first. Going back keeps the present state too: '
                      'it is added to this list.')
        hint.setWordWrap(True)
        hint.setObjectName('hint')
        box.addWidget(hint)
        self.list = QListWidget()
        self.list.setObjectName('HistoryList')
        for version in self._versions:
            when = version['time']
            text = f"{when.strftime('%d %b %Y  %H:%M:%S')}   —   {version.get('label', 'Saved')}"
            if describe is not None:
                try:
                    extra = describe(version)
                except Exception:
                    extra = ''
                if extra:
                    text += f'\n      {extra}'
            self.list.addItem(QListWidgetItem(text))
        if self._versions:
            self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        box.addWidget(self.list, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.restore = buttons.addButton('Go back to this state', QDialogButtonBox.ButtonRole.AcceptRole)
        self.restore.setEnabled(bool(self._versions))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def chosen(self):
        row = self.list.currentRow()
        return self._versions[row] if 0 <= row < len(self._versions) else None


class GridDialog(QDialog):
    """Columns, sizes and letters of a grid of panels."""

    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Arrange in a grid')
        box = QVBoxLayout(self)
        form = QFormLayout()
        self.columns = QSpinBox()
        self.columns.setRange(1, max(1, count))
        self.columns.setValue(min(count, 2 if count <= 4 else 3))
        form.addRow('Columns', self.columns)
        self.same = QCheckBox('Give every plot the size of the first one')
        form.addRow('', self.same)
        self.page_width = QComboBox()
        for label, value in (('Keep the size of the panels', 0.0), ('Single column · 89 mm', 89.0),
                             ('1.5 column · 120 mm', 120.0), ('Double column · 183 mm', 183.0),
                             ('Slide · 254 mm', 254.0)):
            self.page_width.addItem(label, value)
        self.page_width.setToolTip('The panels are scaled until the page has this width')
        form.addRow('Page width', self.page_width)
        self.scaling = QComboBox()
        self.scaling.addItem('Text and lines scale with the panels', 'scale')
        self.scaling.addItem('Text and lines keep their size', 'keep')
        self.scaling.setToolTip('Used with a page width. Scaled text never goes below 5 pt; a preset then gives every '
                             'panel the same text size.')
        form.addRow('', self.scaling)
        self.letters = QComboBox()
        for value, label in (('keep', 'As they are'), ('a', 'a  b  c'), ('A', 'A  B  C'), ('(a)', '(a)  (b)  (c)'),
                             ('a)', 'a)  b)  c)'), ('none', 'No letters')):
            self.letters.addItem(label, value)
        form.addRow('Panel letters', self.letters)
        box.addLayout(form)
        note = QLabel('The panels are placed in reading order. Axes are aligned, labels never overlap, and the '
                      'page is fitted to the result.')
        note.setObjectName('hint')
        note.setWordWrap(True)
        box.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        go = buttons.addButton('Arrange', QDialogButtonBox.ButtonRole.AcceptRole)
        go.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        try:
            from spm_studio.shared.dialogs import configure_dialog
            configure_dialog(self, minimum_width=420)
        except Exception:
            pass


def _letter_size(doc) -> float:
    return float(next((i['size'] for i in doc['items'] if i['type'] == 'text' and i.get('role') == 'panel-letter'), 11.0))


# ---------------------------------------------------------------------------------------------- the window
class FigureStudio(QMainWindow):
    """The Figure editor. ``scan_sources`` (set by the main window) lists the images of the open scan."""
    exported = Signal(list)                # the picture files just written

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Figure editor')
        self.setObjectName('FigureStudio')
        self.resize(1380, 860)
        self.scan_sources = None           # callable -> [(label, callable -> dict of layout.add_scan arguments)]
        self.default_folder = None         # callable -> folder proposed by the file dialogs
        # v0.0.39: with a workspace (set by the main window: callable -> core.workspace.Store) every figure is
        # saved while it is edited, and earlier states are kept. Without one, figures are saved by hand as before.
        self.store = None
        self.table_sources = None          # callable -> [(label, callable -> figure document)]: the data tables
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(1200)
        self._autosave.timeout.connect(self.autosave_now)
        self._untitled = 0
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._build_actions()
        outer.addWidget(self._build_toolbar())
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.objects = ObjectsPanel(self)
        self.objects.setMinimumWidth(170)
        middle = QWidget()
        mid = QHBoxLayout(middle)
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        mid.addWidget(self._build_tools())
        self.stack = QStackedWidget()
        self.tabs = QTabWidget()
        self.tabs.setObjectName('FigureTabs')
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._tab_changed())
        self.stack.addWidget(self._build_empty())
        self.stack.addWidget(self.tabs)
        mid.addWidget(self.stack, 1)
        self.inspector = Inspector(self)
        self.inspector.command.connect(self.run_command)
        self.splitter.addWidget(self.objects)
        self.splitter.addWidget(middle)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([200, 820, 360])
        outer.addWidget(self.splitter, 1)
        self.position = QLabel('')
        self.position.setObjectName('hint')
        self.zoom_label = QLabel('')
        self.zoom_label.setObjectName('hint')
        self.statusBar().addWidget(self.position, 1)
        self.statusBar().addPermanentWidget(self.zoom_label)
        self._tab_changed()

    # ------------------------------------------------------------------ building
    def _action(self, text, slot, shortcut=None, tip=''):
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.setToolTip(tip or text)
        action.triggered.connect(lambda _=False: slot())
        self.addAction(action)
        return action

    def _build_actions(self):
        a = self._action
        self.act_new = a('New figure', self.new_figure, 'Ctrl+N')
        self.act_open = a('Open a figure…', self.open_dialog, 'Ctrl+O')
        self.act_save = a('Save', self.save, 'Ctrl+S', 'Save the editable figure (.spmfig)')
        self.act_history = a('History…', self.show_history, 'Ctrl+H', 'Earlier states of this figure: look at one '
                             'and go back to it')
        self.act_save_as = a('Save as…', self.save_as, 'Ctrl+Shift+S')
        self.act_export = a('Export…', self.export, 'Ctrl+E', 'Write the figure as SVG, PDF, PNG or JPG')
        self.act_undo = a('Undo', lambda: self._figure_call('undo'), 'Ctrl+Z')
        self.act_redo = a('Redo', lambda: self._figure_call('redo'), 'Ctrl+Shift+Z')
        self.act_redo.setShortcuts([QKeySequence('Ctrl+Shift+Z'), QKeySequence('Ctrl+Y')])
        self.act_copy = a('Copy', lambda: self._figure_call('copy'), 'Ctrl+C')
        self.act_cut = a('Cut', lambda: self._figure_call('cut'), 'Ctrl+X')
        self.act_paste = a('Paste', lambda: self._figure_call('paste'), 'Ctrl+V')
        self.act_duplicate = a('Duplicate', lambda: self._figure_call('duplicate'), 'Ctrl+D')
        self.act_all = a('Select all', lambda: self._figure_call('select_all'), 'Ctrl+A')
        self.act_group = a('Group', lambda: self._figure_call('group'), 'Ctrl+G')
        self.act_ungroup = a('Ungroup', lambda: self._figure_call('ungroup'), 'Ctrl+Shift+G')
        self.act_front = a('Bring to the front', lambda: self._figure_call('restack', 'front'), 'Ctrl+Shift+]')
        self.act_up = a('One step forward', lambda: self._figure_call('restack', 'up'), 'Ctrl+]')
        self.act_down = a('One step back', lambda: self._figure_call('restack', 'down'), 'Ctrl+[')
        self.act_back = a('Send to the back', lambda: self._figure_call('restack', 'back'), 'Ctrl+Shift+[')
        self.act_fit = a('Show the whole page', self.zoom_fit, 'Ctrl+0')
        self.act_100 = a('Actual size', lambda: self.zoom_to(96.0 / 72.0), 'Ctrl+1')
        self.act_snap = QAction('Snap to the other objects', self)
        self.act_snap.setCheckable(True)
        self.act_snap.setChecked(True)
        self.act_snap.toggled.connect(self._set_snap)
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for name, _icon, tip, key in TOOL_BUTTONS:
            action = QAction(tip, self)
            action.setCheckable(True)
            action.setShortcut(QKeySequence(key))
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            action.triggered.connect(lambda _=False, n=name: self.set_tool(n))
            self.tool_group.addAction(action)
            self.addAction(action)
            self.tool_actions[name] = action
        self.tool_actions['select'].setChecked(True)

    def _build_toolbar(self):
        bar = QWidget()
        bar.setObjectName('FigureToolbar')
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(4)

        def button(action, icon_name, text=''):
            b = _tool(text, icon_name, action.toolTip() + (f'  ({action.shortcut().toString()})' if not action.shortcut().isEmpty() else ''),
                      icon_only=not text)
            b.clicked.connect(action.trigger)
            row.addWidget(b)
            return b
        button(self.act_new, 'file-plus')
        button(self.act_open, 'open')
        self.btn_save = button(self.act_save, 'save')
        self.btn_history = button(self.act_history, 'history')
        row.addWidget(_separator())
        self.btn_undo = button(self.act_undo, 'undo')
        self.btn_redo = button(self.act_redo, 'redo')
        row.addWidget(_separator())
        self.btn_add = _tool('Add', 'plus', 'Add a scan, a picture, the plots of another figure, a colour bar…')
        self.btn_add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.add_menu = QMenu(self.btn_add)
        self.add_menu.aboutToShow.connect(self._fill_add_menu)
        self.btn_add.setMenu(self.add_menu)
        row.addWidget(self.btn_add)
        self.btn_arrange = _tool('Arrange', 'layers', 'Order, alignment, groups and grids')
        self.btn_arrange.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.arrange_menu = QMenu(self.btn_arrange)
        self._fill_arrange_menu(self.arrange_menu)
        self.btn_arrange.setMenu(self.arrange_menu)
        row.addWidget(self.btn_arrange)
        for icon_name, how, tip in (('obj-left', 'left', 'Align left'), ('obj-hcenter', 'hcenter', 'Centre horizontally'),
                                    ('obj-right', 'right', 'Align right'), ('obj-top', 'top', 'Align top'),
                                    ('obj-vcenter', 'vcenter', 'Centre vertically'), ('obj-bottom', 'bottom', 'Align bottom')):
            b = _tool('', icon_name, tip + ' (one object: on the page)', icon_only=True)
            b.clicked.connect(lambda _=False, h=how: self._figure_call('align', h))
            row.addWidget(b)
        row.addWidget(_separator())
        label = QLabel('Preset')
        label.setObjectName('hint')
        row.addWidget(label)
        self.preset_combo = QComboBox()
        self.preset_combo.setObjectName('FigurePresetCombo')
        self.preset_combo.setMinimumWidth(170)
        self.preset_combo.setToolTip('A saved look: fonts, frame, ticks, line widths, colours, legend')
        row.addWidget(self.preset_combo)
        self.btn_apply = _tool('Apply', 'check', 'Give the figure (or the selected plots) the look of this preset')
        self.btn_apply.clicked.connect(self.apply_preset)
        row.addWidget(self.btn_apply)
        self.btn_preset = _tool('', 'more', 'Save, import and manage presets', icon_only=True)
        self.btn_preset.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.btn_preset)
        menu.addAction('Save the look of the selected plot as a preset…', self.save_preset)
        menu.addAction('Remove this preset…', self.delete_preset)
        menu.addSeparator()
        menu.addAction('Open the presets folder', self.open_presets_folder)
        self.btn_preset.setMenu(menu)
        row.addWidget(self.btn_preset)
        row.addStretch(1)
        b = _tool('', 'zoom-out', 'Zoom out  (Ctrl+-)', icon_only=True)
        b.clicked.connect(lambda: self.zoom_by(1 / 1.25))
        row.addWidget(b)
        b = _tool('', 'zoom-in', 'Zoom in  (Ctrl++)', icon_only=True)
        b.clicked.connect(lambda: self.zoom_by(1.25))
        row.addWidget(b)
        button(self.act_fit, 'fit')
        row.addWidget(_separator())
        self.btn_export = _tool('Export', 'export', 'Write the figure as SVG, PDF, PNG or JPG  (Ctrl+E)', primary=True)
        self.btn_export.clicked.connect(self.export)
        row.addWidget(self.btn_export)
        self.reload_presets()
        return bar

    def _build_tools(self):
        strip = QWidget()
        strip.setObjectName('FigureTools')
        column = QVBoxLayout(strip)
        column.setContentsMargins(6, 8, 6, 8)
        column.setSpacing(4)
        self.tool_buttons = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for name, icon_name, tip, key in TOOL_BUTTONS:
            b = _tool('', icon_name, f'{tip}  ({key})', icon_only=True, checkable=True)
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(lambda _=False, n=name: self.set_tool(n))
            group.addButton(b)
            column.addWidget(b)
            self.tool_buttons[name] = b
        self.tool_buttons['select'].setChecked(True)
        column.addStretch(1)
        return strip

    def _build_empty(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addStretch(1)
        title = QLabel('Figure editor')
        font = title.font()
        font.setPointSizeF(font.pointSizeF() * 1.5)
        font.setBold(True)
        title.setFont(font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text = QLabel('Open a figure made by a script, or start an empty page and add scans, plots and pictures.\n'
                      'Every figure a script saves can be opened here: right-click it in the results, then “Edit figure”.')
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setObjectName('hint')
        text.setWordWrap(True)
        row = QHBoxLayout()
        row.addStretch(1)
        new = QPushButton('New figure')
        new.clicked.connect(self.new_figure)
        opened = QPushButton('Open a figure…')
        opened.clicked.connect(self.open_dialog)
        row.addWidget(new)
        row.addWidget(opened)
        row.addStretch(1)
        box.addWidget(title)
        box.addWidget(text)
        box.addLayout(row)
        box.addStretch(2)
        return page

    def _fill_arrange_menu(self, menu):
        for action in (self.act_front, self.act_up, self.act_down, self.act_back):
            menu.addAction(action)
        menu.addSeparator()
        menu.addAction('Space evenly, left to right', lambda: self._figure_call('align', 'hspace'))
        menu.addAction('Space evenly, top to bottom', lambda: self._figure_call('align', 'vspace'))
        menu.addSeparator()
        menu.addAction(self.act_group)
        menu.addAction(self.act_ungroup)
        menu.addSeparator()
        menu.addAction('Arrange in a grid…', lambda: self.run_command('grid'))
        menu.addAction('Letter the panels (a, b, c)…', lambda: self.run_command('letters'))
        menu.addAction('Fit the page to the content', lambda: self.run_command('fit-page'))
        menu.addSeparator()
        menu.addAction(self.act_snap)

    def _fill_add_menu(self):
        menu = self.add_menu
        menu.clear()
        sources = []
        if callable(self.scan_sources):
            try:
                sources = list(self.scan_sources() or [])
            except Exception:
                sources = []
        if sources:
            sub = menu.addMenu('Image of the open scan')
            for label, loader in sources:
                sub.addAction(label, lambda _l=loader: self.add_scan(_l))
        menu.addAction('Scan from a file…', self.add_scan_file)
        menu.addAction('Picture or figure from a file…', self.add_files_dialog)
        tables = []
        if callable(self.table_sources):
            try:
                tables = list(self.table_sources() or [])
            except Exception:
                tables = []
        if tables:
            sub = menu.addMenu('Plot of a data table')
            for label, loader in tables:
                sub.addAction(label, lambda _l=loader: self.add_document(_l))
        others = [(n, self.tabs.widget(n)) for n in range(self.tabs.count()) if self.tabs.widget(n) is not self.tab()]
        if others:
            sub = menu.addMenu('Content of another open figure')
            for _n, other in others:
                sub.addAction(other.title().rstrip(' •'), lambda _o=other: self.add_from_tab(_o))
        menu.addSeparator()
        menu.addAction('Colour bar for the selected image', lambda: self.run_command('colorbar'))
        menu.addAction('Legend for the selected plot', lambda: self.run_command('legend'))
        menu.addAction('Panel letters (a, b, c)…', lambda: self.run_command('letters'))
        menu.addSeparator()
        for name, _icon, tip, _key in TOOL_BUTTONS[1:]:
            menu.addAction(tip.split(':')[0], lambda n=name: self.set_tool(n))

    # ------------------------------------------------------------------ tabs
    def tab(self) -> FigureTab | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, FigureTab) else None

    def figure(self) -> FigureScene | None:
        tab = self.tab()
        return tab.scene if tab else None

    def _figure_call(self, name, *args):
        figure = self.figure()
        if figure is None:
            return None
        tab = self.tab()
        if tab is not None and tab.view.editing() and name in ('undo', 'redo', 'copy', 'cut', 'paste', 'select_all', 'duplicate'):
            return None                                     # the text being typed keeps these keys
        if name == 'align' and len(figure.selected) == 1:
            ids = list(figure.selected)
            return figure.edit(lambda: model.align(figure.doc, ids, args[0], to_page=True))
        return getattr(figure, name)(*args)

    def add_tab(self, doc: dict, path=None, targets=()) -> FigureTab:
        tab = FigureTab(doc, path, targets, self)
        tab.scene.changed_doc.connect(self._changed)
        tab.scene.changed_doc.connect(lambda _t=tab: self._edited(_t))
        store = self._store()
        if store is not None and path:
            item = store.by_file(path)
            tab.item_id = item['id'] if item else None
        if doc.get('pending_export') and tab.targets:
            tab.scene.modified = True              # changed earlier; its pictures still show the old state
        tab.scene.selection_changed.connect(self._update_actions)
        tab.scene.message.connect(self.position.setText)
        tab.scene.tool_changed.connect(self._tool_changed)
        tab.scene.context_requested.connect(self._context_menu)
        tab.view.zoom_changed.connect(lambda z: self.zoom_label.setText(f'{z * 72.0 / 96.0 * 100:.0f} %'))
        index = self.tabs.addTab(tab, tab.title())
        self.tabs.setTabToolTip(index, str(path) if path else 'Not saved yet')
        self.tabs.setCurrentIndex(index)
        self.stack.setCurrentIndex(1)
        tab.scene.snap = self.act_snap.isChecked()
        return tab

    def find_tab(self, path) -> FigureTab | None:
        path = Path(path).resolve()
        for n in range(self.tabs.count()):
            tab = self.tabs.widget(n)
            if tab.path is not None and tab.path.resolve() == path:
                return tab
        return None

    def new_figure(self, name=None, width=180.0, height=120.0) -> FigureTab:
        self._untitled += 1
        return self.add_tab(model.new_doc(name or f'Figure {self._untitled}', width, height))

    def open_file(self, path, *, preset=None) -> FigureTab | None:
        """Open an editable figure. A picture that a script saved opens its editable figure; any other picture
        opens on a new page, as one object."""
        path = Path(path)
        source = pipeline.figure_of(path)
        try:
            if source is not None:
                found = self.find_tab(source)
                if found is not None and (found.scene.modified or found.stamp == _stamp(source)):
                    self.tabs.setCurrentWidget(found)       # being edited, or unchanged on disk
                    return found
                if found is not None:                       # written again since (a new run): show the new one
                    self.tabs.removeTab(self.tabs.indexOf(found))
                    found.deleteLater()
                doc = model.load(source)
                tab = self.add_tab(doc, source, pipeline.pictures_of(source))
            else:
                doc = model.new_doc(path.stem, 180.0, 120.0)
                layout.add_picture(doc, path)
                layout.fit_page(doc)
                tab = self.add_tab(doc)
        except Exception as error:
            _message().warning(self, 'Figure editor', f'{path.name} could not be opened.\n\n{error}')
            return None
        if preset:
            self._apply(tab, preset, ids=None)
        notes = doc.get('notes') or []
        if doc.get('picture_only'):
            self.statusBar().showMessage('This figure is kept as a picture: it can be placed and annotated, not restyled. '
                                         + ' '.join(str(n) for n in notes[:2]), 15000)
        return tab

    def open_files(self, paths, *, preset=None) -> list:
        """Open several figures, each in its tab (what *Auto off* does after a run)."""
        tabs = [self.open_file(p, preset=preset) for p in paths]
        tabs = [t for t in tabs if t is not None]
        if tabs:
            self.tabs.setCurrentWidget(tabs[0])
        return tabs

    def open_dialog(self):
        names, _ = QFileDialog.getOpenFileNames(self, 'Open a figure', self._folder(),
                                                FIGURE_FILTER + ';;' + ADD_FILTER)
        for name in names:
            self.open_file(name)

    def _folder(self) -> str:
        tab = self.tab()
        if tab is not None and tab.path is not None:
            return str(tab.path.parent)
        if callable(self.default_folder):
            try:
                return str(self.default_folder())
            except Exception:
                pass
        return str(_settings().value('figures/export_folder', '') or Path.home())

    def close_tab(self, index) -> bool:
        tab = self.tabs.widget(index)
        if tab is None:
            return True
        self.autosave_now(tab)
        if tab.scene.modified and not self._confirm_close(tab):
            return False
        self.tabs.removeTab(index)
        tab.deleteLater()
        if self.tabs.count() == 0:
            self.stack.setCurrentIndex(0)
            self._tab_changed()
        return True

    def _confirm_close(self, tab: FigureTab) -> bool:
        self.tabs.setCurrentWidget(tab)
        box = _message()(self)
        box.setWindowTitle('Figure editor')
        box.setIcon(box.Icon.Question)
        name = tab.title().rstrip(' •')
        saved = self._store() is not None and not tab.unsaved       # the changes are already in the figure file
        if tab.targets:
            box.setText(f'“{name}” was changed. Its result files still show the figure as it was.')
            if saved:
                box.setInformativeText('The changes are saved in the editable figure. Export now to update the '
                                       'pictures, or do it later: Resume lists this figure.')
            keep = box.addButton('Export and close', box.ButtonRole.AcceptRole)
        else:
            box.setText(f'“{name}” was changed and is not saved.')
            keep = box.addButton('Save and close', box.ButtonRole.AcceptRole)
        drop = box.addButton('Close, export later' if saved else 'Discard the changes',
                             box.ButtonRole.ActionRole if saved else box.ButtonRole.DestructiveRole)
        cancel = box.addButton(box.StandardButton.Cancel)
        box.setDefaultButton(keep)
        box.setEscapeButton(cancel)
        try:
            box.exec()
            clicked = box.clickedButton()
        finally:
            box.deleteLater()
        if clicked is drop:
            return True
        if clicked is keep:
            return bool(self.export() if tab.targets else self.save())
        return False

    def closeEvent(self, event):
        self.autosave_now()
        for index in reversed(range(self.tabs.count())):
            if not self.close_tab(index):
                event.ignore()
                return
        event.accept()

    def _tab_changed(self):
        figure = self.figure()
        self.inspector.attach(figure)
        self.objects.attach(figure)
        tab = self.tab()
        if tab is not None:
            self.zoom_label.setText(f'{tab.view.zoom() * 72.0 / 96.0 * 100:.0f} %')
            self._tool_changed(figure.tool)
        else:
            self.zoom_label.setText('')
            self.position.setText('')
        self._update_actions()

    def _changed(self):
        for n in range(self.tabs.count()):
            self.tabs.setTabText(n, self.tabs.widget(n).title())
        self._update_actions()

    def _update_actions(self):
        figure = self.figure()
        has = figure is not None
        chosen = len(figure.selected) if has else 0
        for action in (self.act_save, self.act_save_as, self.act_export, self.act_all, self.act_fit, self.act_100):
            action.setEnabled(has)
        self.act_history.setEnabled(has and self._store() is not None)
        self.btn_history.setEnabled(self.act_history.isEnabled())
        self.btn_history.setVisible(self._store() is not None)
        self.act_undo.setEnabled(has and figure.can_undo())
        self.act_redo.setEnabled(has and figure.can_redo())
        self.btn_undo.setEnabled(self.act_undo.isEnabled())
        self.btn_redo.setEnabled(self.act_redo.isEnabled())
        for action in (self.act_copy, self.act_cut, self.act_duplicate, self.act_front, self.act_up, self.act_down,
                       self.act_back, self.act_ungroup):
            action.setEnabled(chosen > 0)
        self.act_group.setEnabled(chosen > 1)
        self.act_paste.setEnabled(has and figure.can_paste())
        for widget in (self.btn_save, self.btn_add, self.btn_arrange, self.btn_apply, self.btn_export):
            widget.setEnabled(has)
        for b in self.tool_buttons.values():
            b.setEnabled(has)

    # ------------------------------------------------------------------ tools and view
    def set_tool(self, name):
        figure = self.figure()
        if figure is not None:
            figure.set_tool(name)
        self._tool_changed(name if figure is not None else 'select')

    def _tool_changed(self, name):
        if name in self.tool_buttons:
            self.tool_buttons[name].setChecked(True)
            self.tool_actions[name].setChecked(True)

    def _set_snap(self, on):
        for n in range(self.tabs.count()):
            self.tabs.widget(n).scene.snap = bool(on)

    def zoom_fit(self):
        tab = self.tab()
        if tab is not None:
            tab.view.keep_fitted = True
            tab.view.fit()

    def zoom_by(self, factor):
        tab = self.tab()
        if tab is not None:
            tab.view.keep_fitted = False
            tab.view.set_zoom(tab.view.zoom() * factor)

    def zoom_to(self, factor):
        tab = self.tab()
        if tab is not None:
            tab.view.keep_fitted = False
            tab.view.set_zoom(factor)

    # ------------------------------------------------------------------ saving and exporting
    def save(self) -> bool:
        tab = self.tab()
        if tab is None:
            return False
        if self._store() is not None:              # kept in the project: there is nothing to choose
            tab.unsaved = True
            self.autosave_now(tab)
            if tab.path is not None:
                self.statusBar().showMessage(f'Saved in the project: {tab.path.name}', 4000)
                return True
        if tab.path is None:
            return self.save_as()
        return self._write(tab, tab.path)

    def save_as(self) -> bool:
        tab = self.tab()
        if tab is None:
            return False
        start = tab.path or Path(self._folder()) / (str(tab.doc.get('name') or 'figure') + model.SUFFIX)
        name, _ = QFileDialog.getSaveFileName(self, 'Save the figure', str(start), FIGURE_FILTER)
        if not name:
            return False
        path = Path(name)
        if path.suffix.lower() != model.SUFFIX:
            path = path.with_name(path.name + model.SUFFIX)
        if tab.path is not None and path.resolve() != tab.path.resolve():
            tab.targets = []                                  # a copy no longer replaces the result files
            tab.doc.pop('pending_export', None)
        if not self._write(tab, path):
            return False
        tab.path = path
        store = self._store()
        item = store.by_file(path) if store is not None else None
        tab.item_id = item['id'] if item else None
        self.tabs.setTabToolTip(self.tabs.indexOf(tab), str(path))
        return True

    def _write(self, tab: FigureTab, path: Path) -> bool:
        try:
            model.save(tab.doc, path)
        except OSError as error:
            _message().warning(self, 'Figure editor', f'The figure could not be saved.\n\n{error}')
            return False
        tab.scene.modified = False
        tab.unsaved = False
        tab.stamp = _stamp(path)
        self._changed()
        self.statusBar().showMessage(f'Saved {path.name}', 4000)
        return True

    # ------------------------------------------------------------------ saved while editing, earlier states
    def _store(self):
        if callable(self.store):
            try:
                return self.store()
            except Exception:
                return None
        return None

    def _edited(self, tab: FigureTab):
        tab.unsaved = True
        if self._store() is not None and not self._autosave.isActive():
            self._autosave.start()                 # at most this long after the first change, even while editing

    def autosave_now(self, tab: FigureTab | None = None):
        """Save every changed figure (or one) where it lives. Does nothing without a workspace."""
        store = self._store()
        if store is None:
            return
        tabs = [tab] if tab is not None else [self.tabs.widget(n) for n in range(self.tabs.count())]
        for one in tabs:
            if not isinstance(one, FigureTab) or not one.unsaved:
                continue
            try:
                self._autosave_tab(one, store)
            except Exception as error:
                self.statusBar().showMessage(f'“{one.title().rstrip(" •")}” could not be saved: {error}', 15000)
        for n in range(self.tabs.count()):
            self.tabs.setTabText(n, self.tabs.widget(n).title())

    def _autosave_tab(self, tab: FigureTab, store):
        doc = tab.doc
        if tab.path is None:
            if not doc.get('items'):
                tab.unsaved = False                # an empty new page: nothing to keep yet
                return
            item = store.add('figure', str(doc.get('name') or 'Figure'), model.dumps(doc))
            tab.item_id, tab.path = item['id'], store.path(item['id'])
            self.tabs.setTabToolTip(self.tabs.indexOf(tab), str(tab.path))
            tab.scene.modified = False
        elif tab.item_id and store.get(tab.item_id) is not None:
            store.write(tab.item_id, model.dumps(doc), name=str(doc.get('name') or '') or None)
            tab.scene.modified = False
        else:
            # a figure file elsewhere: the editable figure of a script result, or a file saved by hand. The state
            # it has on disk is kept first, then it is written; its pictures change only when it is exported.
            store.snapshot_file(tab.path)
            if tab.targets:
                doc['pending_export'] = True
            model.save(doc, tab.path)
            tab.stamp = _stamp(tab.path)
            tab.scene.modified = bool(tab.targets)
        tab.unsaved = False

    def show_history(self):
        """Earlier states of the visible figure; going back to one is a single step that Undo takes back."""
        tab, store = self.tab(), self._store()
        if tab is None or store is None:
            return
        self.autosave_now(tab)
        versions = store.versions(tab.item_id) if tab.item_id else \
            (store.versions_of_file(tab.path) if tab.path is not None else [])
        if not versions:
            _message().information(self, 'History', 'There is no earlier state of this figure yet.\n\nOne is kept '
                                   'when a figure is opened and changed, then every few minutes while you work on it.')
            return
        dialog = HistoryDialog(versions, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.chosen() is None:
                return
            text = store.read_version(dialog.chosen())
        finally:
            dialog.deleteLater()
        try:
            other = model.loads(text or '')
        except Exception as error:
            _message().warning(self, 'History', f'This earlier state could not be read.\n\n{error}')
            return
        state = model.state_of(tab.doc, other)
        tab.scene.edit(lambda: model.restore(tab.doc, state))
        tab.scene.select([])
        self.statusBar().showMessage('The figure is back in the chosen state. Undo (Ctrl+Z) returns to where you were.',
                                     10000)

    def add_document(self, loader):
        """Add the plots of a figure document made on the spot (a plot of a data table)."""
        tab = self._target_tab()
        try:
            other = loader()
        except Exception as error:
            _message().warning(self, 'Figure editor', f'The plot could not be made.\n\n{error}')
            return []
        made = []
        tab.scene.edit(lambda: made.extend(layout.add_figure(tab.doc, other, cache=tab.scene.cache)))
        tab.scene.select(made)
        return made

    def open_document(self, doc: dict, *, name: str = '') -> FigureTab:
        """A new figure from a document made on the spot; kept in the project at once when there is a workspace."""
        if name:
            doc['name'] = name
        tab = self.add_tab(doc)
        tab.unsaved = True
        self.autosave_now(tab)
        return tab

    def export(self) -> bool:
        tab = self.tab()
        if tab is None:
            return False
        dialog = ExportDialog(tab, self, folder=self._folder())
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return False
            options = dialog.options()
        finally:
            dialog.deleteLater()
        return self.export_tab(tab, **options)

    def export_tab(self, tab: FigureTab, *, base, formats, dpi=600, crop=True, transparent=False,
                   text_as_text=True, replace=False) -> bool:
        """Write the pictures of a figure; with ``replace`` also save the editable figure they come from."""
        try:
            written = paint.export_formats(tab.doc, base, formats, dpi=dpi, crop=crop, transparent=transparent,
                                           text_as_text=text_as_text, cache=tab.scene.cache)
        except Exception as error:
            _message().warning(self, 'Export the figure', f'The figure could not be exported.\n\n{error}')
            return False
        if replace and tab.path is not None:
            tab.doc.pop('pending_export', None)
            store = self._store()
            if store is not None and not tab.item_id:
                store.snapshot_file(tab.path)             # the state before this export, if not kept yet
            self._write(tab, tab.path)
            tab.targets = pipeline.pictures_of(tab.path)
            if store is not None and not tab.item_id:
                store.snapshot_file(tab.path, 'export', force=True)
        elif tab.path is None:
            # an exported figure keeps its editable source beside it, so that it can be opened again
            source = Path(str(base) + model.SUFFIX)
            if self._write(tab, source):
                tab.path = source
                tab.targets = list(written)
                self.tabs.setTabToolTip(self.tabs.indexOf(tab), str(source))
        self.statusBar().showMessage('Exported ' + ', '.join(p.name for p in written), 8000)
        self.exported.emit([str(p) for p in written])
        return True

    # ------------------------------------------------------------------ adding things
    def _target_tab(self) -> FigureTab:
        return self.tab() or self.new_figure()

    def add_scan(self, loader):
        """Add an image of the open scan; ``loader()`` gives the arguments of :func:`layout.add_scan`."""
        tab = self._target_tab()
        try:
            arguments = dict(loader())
        except Exception as error:
            _message().warning(self, 'Figure editor', f'The image could not be read.\n\n{error}')
            return None
        made = []
        tab.scene.edit(lambda: made.append(layout.add_scan(tab.doc, cache=tab.scene.cache, **arguments)))
        if made:
            tab.scene.select([made[0]['id']])
        return made[0] if made else None

    def add_scan_file(self):
        name, _ = QFileDialog.getOpenFileName(self, 'Scan file', self._folder(),
                                              'Scan files (*.sxm *.gwy);;All files (*)')
        if not name:
            return
        try:
            from spm_studio.core.io import read_scan
            scan = read_scan(name)
        except Exception as error:
            _message().warning(self, 'Figure editor', f'{Path(name).name} could not be read.\n\n{error}')
            return
        choices = layout.scan_channels(scan)
        labels = [c[0] for c in choices]
        label, ok = QInputDialog.getItem(self, 'Scan file', 'Channel', labels, 0, False)
        if not ok or label not in labels:
            return
        _label, channel, trace = choices[labels.index(label)]
        tab = self._target_tab()
        made = []
        tab.scene.edit(lambda: made.append(layout.add_scan_channel(tab.doc, scan, channel, trace, cache=tab.scene.cache)))
        if made:
            tab.scene.select([made[0]['id']])

    def add_files_dialog(self):
        names, _ = QFileDialog.getOpenFileNames(self, 'Add to the figure', self._folder(), ADD_FILTER)
        if names:
            self.add_files(names)

    def add_files(self, paths) -> list:
        """Add figures (their editable plots) and pictures to the visible figure."""
        tab = self._target_tab()
        made, failed = [], []

        def change():
            for path in paths:
                try:
                    made.extend(layout.add_file(tab.doc, path, cache=tab.scene.cache))
                except Exception as error:
                    failed.append(f'{Path(path).name}: {error}')
        tab.scene.edit(change)
        tab.scene.select(made)
        if failed:
            _message().warning(self, 'Figure editor', 'Not added:\n\n' + '\n'.join(failed))
        self.raise_()
        return made

    def add_from_tab(self, other: FigureTab):
        tab = self.tab()
        if tab is None or other is tab:
            return
        made = []
        tab.scene.edit(lambda: made.extend(layout.add_figure(tab.doc, other.doc, cache=tab.scene.cache)))
        tab.scene.select(made)

    # ------------------------------------------------------------------ presets
    def reload_presets(self, select=None):
        current = select or self.preset_combo.currentData() or pipeline.preset_name() or 'Paper'
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for name in presets.names():
            self.preset_combo.addItem(name, name)
            self.preset_combo.setItemData(self.preset_combo.count() - 1,
                                          str((presets.load(name) or {}).get('description', '')), Qt.ItemDataRole.ToolTipRole)
        index = self.preset_combo.findData(current)
        self.preset_combo.setCurrentIndex(max(0, index))
        self.preset_combo.blockSignals(False)

    def _apply(self, tab: FigureTab, name: str, ids=None) -> bool:
        preset = presets.load(name)
        if preset is None:
            _message().warning(self, 'Figure editor', f'There is no preset called “{name}”.')
            return False
        tab.scene.edit(lambda: layout.apply_preset(tab.doc, preset, ids, cache=tab.scene.cache))
        tab.doc['preset'] = name
        return True

    def apply_preset(self):
        tab = self.tab()
        name = self.preset_combo.currentData()
        if tab is None or not name:
            return
        plots = [i['id'] for i in tab.scene.selected_items() if i['type'] in ('plot', 'colorbar', 'scan')]
        if self._apply(tab, name, plots or None):
            self.statusBar().showMessage(f'“{name}” applied to ' + ('the selected panels' if plots else 'the figure'), 5000)

    def save_preset(self):
        figure = self.figure()
        if figure is None:
            return
        plot = next((i for i in figure.selected_items() if i['type'] == 'plot'), None) or \
            next((i for i in figure.doc['items'] if i['type'] == 'plot'), None)
        if plot is None:
            _message().information(self, 'Presets', 'A preset is the look of a plot: add or select a plot first.')
            return
        from spm_studio.shared.dialogs import TextInputDialog
        name, ok = TextInputDialog.getText(self, 'Save as a preset', 'Name of the preset')
        name = str(name).strip()
        if not ok or not name:
            return
        if name in presets.names() and not presets.is_user(name):
            _message().information(self, 'Presets', f'“{name}” is a built-in preset. Choose another name.')
            return
        if name in presets.names() and not _message().confirm(self, 'Presets', f'Replace your preset “{name}”?', 'Replace'):
            return
        try:
            presets.save(presets.from_plot(figure.doc, plot, name))
        except Exception as error:
            _message().warning(self, 'Presets', f'The preset could not be saved.\n\n{error}')
            return
        self.reload_presets(name)
        self.statusBar().showMessage(f'Preset “{name}” saved', 5000)

    def delete_preset(self):
        name = self.preset_combo.currentData()
        if not name:
            return
        if not presets.is_user(name):
            _message().information(self, 'Presets', f'“{name}” is built in and stays. Only your own presets can be deleted.')
            return
        if _message().confirm(self, 'Presets', f'Remove your preset “{name}”? It can be restored from Settings › Library.', 'Remove'):
            presets.delete(name)
            self.reload_presets()

    def open_presets_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(presets.folder())))

    # ------------------------------------------------------------------ commands of the properties panel and menus
    def run_command(self, command: str):
        figure = self.figure()
        if figure is None:
            return
        doc = figure.doc
        if command.startswith('align-'):
            self._figure_call('align', command[6:])
        elif command == 'group':
            figure.group()
        elif command == 'fit-page':
            figure.edit(lambda: layout.fit_page(doc, figure.cache))
            self.zoom_fit()
        elif command == 'grid':
            chosen = [i['id'] for i in figure.selected_items() if i['type'] in ('plot', 'scan', 'picture')]
            ids = chosen if len(chosen) > 1 else [i['id'] for i in doc['items']
                                                  if i['type'] in ('plot', 'scan', 'picture') and not i.get('parent')]
            if not ids:
                _message().information(self, 'Arrange in a grid', 'There is no plot, scan or picture to arrange yet.')
                return
            dialog = GridDialog(len(ids), self)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
                columns, same, letters = dialog.columns.value(), dialog.same.isChecked(), dialog.letters.currentData()
                width = float(dialog.page_width.currentData() or 0.0)
                text = dialog.scaling.currentData()
            finally:
                dialog.deleteLater()

            def change():
                if letters == 'none':
                    layout.remove_letters(doc)
                layout.arrange(doc, ids, columns, figure.cache, same_size=same, width=width or None, text=text)
                if letters not in ('none', 'keep'):
                    layout.letter_panels(doc, figure.cache, style=letters, size=_letter_size(doc))
                    layout.fit_page(doc, figure.cache)
            figure.edit(change)
            self.zoom_fit()
            if width and text == 'scale':
                self.statusBar().showMessage('The panels were scaled with their text. A preset (Apply) gives every '
                                             'panel the same text size again.', 10000)
        elif command == 'letters':
            styles = [('a', 'a  b  c'), ('A', 'A  B  C'), ('(a)', '(a)  (b)  (c)'), ('a)', 'a)  b)  c)'), ('none', 'No letters')]
            labels = [s[1] for s in styles]
            label, ok = QInputDialog.getItem(self, 'Letter the panels', 'Style', labels, 0, False)
            if ok and label in labels:
                style = styles[labels.index(label)][0]
                if style == 'none':
                    figure.edit(lambda: layout.remove_letters(doc))
                else:
                    figure.edit(lambda: layout.letter_panels(doc, figure.cache, style=style, size=_letter_size(doc)))
        elif command == 'inset':
            item = figure.one()
            if item is None or item['type'] not in ('plot', 'scan', 'picture'):
                _message().information(self, 'Inset', 'Select the plot, scan or picture to place inside another plot.')
                return
            hosts = [i for i in doc['items'] if i['type'] in ('plot', 'scan') and i['id'] != item['id']
                     and i['id'] not in {d['id'] for d in model.descendants(doc, item['id'])}]
            if not hosts:
                _message().information(self, 'Inset', 'There is no other plot on this page to place it in.')
                return
            labels = [f'{model.describe(h)}  ·  {n + 1}' for n, h in enumerate(hosts)]
            label, ok = QInputDialog.getItem(self, 'Make it an inset', 'Inside', labels, 0, False)
            if ok and label in labels:
                host = hosts[labels.index(label)]
                figure.edit(lambda: layout.make_inset(doc, model.find(doc, item['id']), model.find(doc, host['id']), cache=figure.cache))
        elif command == 'release':
            item = figure.one()
            if item is not None and item.get('parent'):
                figure.edit(lambda: layout.release(doc, model.find(doc, item['id'])))
        elif command == 'save-preset':
            self.save_preset()
        elif command.startswith('colorbar'):
            plot = figure.one()
            if plot is None or plot['type'] != 'plot':
                _message().information(self, 'Colour bar', 'Select a plot that shows an image or coloured points.')
                return
            sid = command.partition(':')[2] or next(
                (s['id'] for s in plot['series'] if s['kind'] == 'image' or s.get('values') is not None), '')
            if not sid:
                _message().information(self, 'Colour bar', 'This plot has no image and no coloured points.')
                return
            made = []
            figure.edit(lambda: made.append(layout.add_colorbar(doc, model.find(doc, plot['id']), sid)))
            if made and made[0] is not None:
                figure.select([made[0]['id']])
        elif command == 'legend':
            plot = figure.one()
            if plot is None or plot['type'] != 'plot':
                _message().information(self, 'Legend', 'Select a plot first.')
                return

            def change():
                target = model.find(doc, plot['id'])
                legend = model.legend_defaults()
                legend['id'] = model.new_id(doc, 'g')
                named = [s for s in target['series'] if str(s.get('label') or '').strip() and s.get('kind') != 'image']
                legend['entries'] = [{'series': s['id']} for s in named]
                for s in named:
                    s['legend'] = True
                target['legends'].append(legend)
            figure.edit(change)

    def _context_menu(self, position, item_id):
        figure = self.figure()
        if figure is None:
            return
        menu = QMenu(self)
        item = model.find(figure.doc, item_id) if item_id else None
        if item is not None:
            if item['type'] in ('text', 'callout', 'marker'):
                menu.addAction('Edit the text', lambda: figure.request_edit(item))
            if item['type'] == 'plot':
                sub = figure.sub
                if sub is not None and sub['item'] == item['id'] and sub['kind'] in ('series', 'text', 'legend', 'entry'):
                    names = {'series': 'Delete this curve', 'text': 'Delete this note', 'legend': 'Delete this legend',
                             'entry': 'Hide this legend row'}
                    menu.addAction(names[sub['kind']], figure.delete_selected)
                menu.addAction('Add a legend', lambda: self.run_command('legend'))
                if any(s['kind'] == 'image' or s.get('values') is not None for s in item['series']):
                    menu.addAction('Add a colour bar', lambda: self.run_command('colorbar'))
            if item['type'] in ('plot', 'scan', 'picture'):
                menu.addAction('Make it an inset…', lambda: self.run_command('inset'))
            if item.get('parent'):
                menu.addAction('Release from its parent', lambda: self.run_command('release'))
            menu.addSeparator()
            for action in (self.act_cut, self.act_copy, self.act_duplicate):
                menu.addAction(action)
        menu.addAction(self.act_paste)
        if item is not None:
            menu.addSeparator()
            for action in (self.act_front, self.act_up, self.act_down, self.act_back):
                menu.addAction(action)
            menu.addSeparator()
            menu.addAction(self.act_group)
            menu.addAction(self.act_ungroup)
            locked = bool(item.get('locked'))
            menu.addAction('Unlock' if locked else 'Lock',
                           lambda: figure.edit(lambda: model.find(figure.doc, item_id).__setitem__('locked', not locked)))
            menu.addSeparator()
            menu.addAction('Delete', lambda: (figure.select(model.group_members(figure.doc, item_id)), figure.delete_selected()))
        else:
            menu.addAction(self.act_all)
            menu.addSeparator()
            menu.addAction('Fit the page to the content', lambda: self.run_command('fit-page'))
        self._update_actions()
        menu.exec(position)
        menu.deleteLater()


_INSTANCE = {'window': None}


def studio(parent=None) -> FigureStudio:
    """The one Figure editor window of the application (created when first asked for)."""
    window = _INSTANCE['window']
    try:
        if window is not None:
            window.objectName()
    except RuntimeError:                                   # deleted with its parent
        window = None
    if window is None:
        window = _INSTANCE['window'] = FigureStudio(parent)
        if parent is not None:
            window.setWindowFlag(Qt.WindowType.Window, True)
    return window


def show_studio(parent=None) -> FigureStudio:
    window = studio(parent)
    window.show()
    window.raise_()
    window.activateWindow()
    return window
