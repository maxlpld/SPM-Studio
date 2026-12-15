"""What a project holds beside its scans: data tables, plots and figures — imported, saved while edited, resumed.

The main window owns one :class:`Workbench`.  It

* imports files and folders (**Import**): scans go to the scan list, data files become data tables;
* shows a data table in the middle of the window (:class:`~spm_studio.ui.data_view.DataView`) and keeps what is
  changed in the workspace of the project (:mod:`spm_studio.core.workspace`), a moment after each change;
* gives the Figure editor its workspace, so figures are saved while they are edited;
* lists everything that was made or changed (**Resume**) and brings back earlier states (**History**).

Scan handling itself is untouched: this module only adds to the main window.
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
                               QLabel, QMenu, QProgressDialog, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from ..core import datatable, project as proj, workspace
from ..core.datatable import DataTable, TableError
from ..shared.dialogs import MessageDialog as QMessageBox

SCAN_SUFFIXES = ('.sxm', '.gwy')
_DATA_PATTERNS = ' '.join('*' + s for s in datatable.DATA_SUFFIXES)
IMPORT_FILTER = (f'Scans and data ({" ".join("*" + s for s in SCAN_SUFFIXES)} {_DATA_PATTERNS});;'
                 f'SPM scans ({" ".join("*" + s for s in SCAN_SUFFIXES)});;'
                 f'Data tables ({_DATA_PATTERNS});;All files (*)')


def _work_digest(document: dict) -> str:
    """Changes when work is done on a scan (processing, crop, selections, masks) — not when a scan is only looked
    at. An earlier state of the project is kept only for such changes."""
    import hashlib
    state = document.get('state') or {}
    views = {}
    for name, view in (state.get('views') or {}).items():
        if not isinstance(view, dict):
            continue
        rois = view.get('rois') or {}
        kept = {'crop': view.get('crop_region') or None, 'applied': sorted(view.get('crop_applied') or []),
                'rois': [rois.get('roi'), rois.get('extra') or []] if (rois.get('roi') or rois.get('extra')) else None}
        if any(kept.values()):
            views[name] = kept
    pipelines = {k: v for k, v in (state.get('pipelines') or {}).items() if v}
    masks = {k: v for k, v in (state.get('masks') or {}).items() if v}
    text = json.dumps([pipelines, masks, views], sort_keys=True, default=str)
    return hashlib.sha1(text.encode('utf-8', 'replace')).hexdigest()


class DataItem:
    """A data table of the project: the file it came from, and its changed state in the workspace, if any."""
    __slots__ = ('id', 'path', 'name', 'table', 'store_id', 'plot', 'error')

    def __init__(self, path: str = '', name: str = '', *, item_id: str = '', store_id: str = '', plot=None):
        self.id = item_id or uuid.uuid4().hex[:12]
        self.path = path
        self.name = name or (Path(path).stem if path else 'Table')
        self.table: DataTable | None = None
        self.store_id = store_id
        self.plot = dict(plot or {})
        self.error = ''

    @property
    def suffix(self) -> str:
        return Path(self.path).suffix[1:].upper() if self.path else 'TABLE'


class DataCrawler(QThread):
    """Looks for data files below a folder, off the GUI thread."""
    found = Signal(list)

    def __init__(self, folder, generation=0):
        super().__init__()
        self.folder = Path(folder)
        self.generation = generation

    def run(self):
        try:
            files = datatable.find_data_files(self.folder, stop=self.isInterruptionRequested)
        except OSError:
            files = []
        if not self.isInterruptionRequested():
            self.found.emit(files)


def _ago(stamp: float) -> str:
    if not stamp:
        return ''
    when = datetime.fromtimestamp(stamp)
    seconds = max(time.time() - stamp, 0)
    if seconds < 90:
        return 'just now'
    if seconds < 3600:
        return f'{int(seconds // 60)} min ago'
    if when.date() == datetime.now().date():
        return 'today ' + when.strftime('%H:%M')
    return when.strftime('%d %b %Y  %H:%M')


class ResumeDialog(QDialog):
    """Everything made or changed in the project, to open again where it was left."""

    def __init__(self, entries: list, parent=None, *, crashed=False, project=''):
        super().__init__(parent)
        self.setWindowTitle('Resume')
        self.setObjectName('ResumeDialogV0039')
        self.resize(760, 520)
        self._entries = {}
        box = QVBoxLayout(self)
        if crashed:
            notice = QLabel('SPM Studio was not closed normally. Nothing below was lost: every change was saved as '
                            'you made it. Open what you want to continue.')
            notice.setWordWrap(True)
            font = notice.font()
            font.setBold(True)
            notice.setFont(font)
            box.addWidget(notice)
        hint = QLabel((f'Project “{project}”' if project else 'Unsaved session') +
                      ': what you made or changed, as last saved, most recent first.')
        hint.setObjectName('hint')
        box.addWidget(hint)
        self.tree = QTreeWidget()
        self.tree.setObjectName('ResumeList')
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(['Name', 'State', 'Last change'])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        groups = (('figure', 'Figures and plots'), ('table', 'Data tables'), ('scan', 'Scans you worked on'))
        first = None
        for kind, title in groups:
            found = sorted((e for e in entries if e['kind'] == kind), key=lambda e: -float(e.get('when') or 0))
            if not found:
                continue
            top = QTreeWidgetItem([f'{title}  ({len(found)})', '', ''])
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            for entry in found:
                node = QTreeWidgetItem([entry['title'], entry.get('detail', ''), _ago(entry.get('when') or 0)])
                node.setToolTip(0, entry.get('tip', ''))
                top.addChild(node)
                self._entries[id(node)] = entry
                node.setData(0, Qt.ItemDataRole.UserRole, id(node))
                first = first or node
            top.setExpanded(True)
        if first is None:
            empty = QTreeWidgetItem(['Nothing was made or changed in this project yet.', '', ''])
            empty.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(empty)
        else:
            self.tree.setCurrentItem(first)
        self.tree.itemDoubleClicked.connect(lambda _item, _column: self._open())
        self.tree.currentItemChanged.connect(lambda *_: self._update())
        box.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.btn_open = QPushButton('Open')
        self.btn_open.setObjectName('ResumeOpen')
        self.btn_open.setProperty('primary', True)
        self.btn_open.setDefault(True)
        self.btn_open.clicked.connect(self._open)
        self.btn_history = QPushButton('History…')
        self.btn_history.setObjectName('ResumeHistory')
        self.btn_history.setToolTip('Earlier states of the selected line: look, and go back to one')
        self.btn_history.clicked.connect(self._history)
        close = QPushButton('Close')
        close.clicked.connect(self.reject)
        self.btn_archive = QPushButton('Project archive')
        self.btn_archive.setObjectName('ResumeArchive')
        self.btn_archive.setToolTip('The whole project as one file for another computer or a backup: scans, data, '
                                    'figures, tables and results')
        menu = QMenu(self.btn_archive)
        menu.addAction('Export this project as one file…', lambda: self._command('export_archive'))
        menu.addAction('Open a project archive…', lambda: self._command('import_archive'))
        self.btn_archive.setMenu(menu)
        row.addWidget(self.btn_open)
        row.addWidget(self.btn_history)
        row.addStretch(1)
        row.addWidget(self.btn_archive)
        row.addWidget(close)
        box.addLayout(row)
        self.action = None                    # ('open' | 'history', entry) chosen when the dialog closes
        self._update()

    def entry(self):
        node = self.tree.currentItem()
        return self._entries.get(id(node)) if node is not None else None

    def entries(self) -> list:
        return list(self._entries.values())

    def _update(self):
        entry = self.entry()
        self.btn_open.setEnabled(entry is not None)
        self.btn_history.setEnabled(entry is not None and entry.get('history') is not None)

    def _command(self, name: str):
        self.action = (name, None)
        self.accept()

    def _open(self):
        entry = self.entry()
        if entry is not None:
            self.action = ('open', entry)
            self.accept()

    def _history(self):
        entry = self.entry()
        if entry is not None and entry.get('history') is not None:
            self.action = ('history', entry)
            self.accept()


class Workbench(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.items: list[DataItem] = []
        self.current_id: str | None = None
        self.view = None                         # the DataView, made when the first table is shown
        self.showing_data = False
        self.crashed = False                     # set when the last run did not end normally
        self._stores: dict = {}
        self._dirty: set = set()
        self._hidden: list = []
        self._crawlers: list = []
        self._digests: dict = {}                 # project → {stored scan path: digest}
        self._start: dict = {}                   # project → (digests, document) as opened, until a scan changes
        self._kept: dict = {}                    # project → digests of the newest earlier state of the project
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(1000)
        self._save_timer.timeout.connect(self.save_tables)
        browser = window.browser
        browser.dataSelected.connect(self.select_data)
        browser.dataRemoveRequested.connect(self.remove_data)
        browser.files.itemClicked.connect(lambda _item: self.show_scans())
        browser.fileSelected.connect(lambda _path: self.show_scans())

    # ------------------------------------------------------------------ the workspace of the project shown
    def _folder(self):
        projects = getattr(self.w, 'projects', None)
        slot = projects.current() if projects is not None else None
        return slot.folder if slot is not None else None

    def store_for(self, folder) -> workspace.Store:
        root = workspace.root_for(folder)
        key = str(root)
        if key not in self._stores:
            self._stores[key] = workspace.Store(root)
        return self._stores[key]

    def store(self) -> workspace.Store:
        return self.store_for(self._folder())

    def adopt_session(self, folder):
        """The unsaved session became the project in ``folder``: what was made in it comes along."""
        self.save_tables()
        session = self.store_for(None)
        session.move_to(workspace.root_for(folder))
        self._stores.pop(str(workspace.root_for(None)), None)
        self._stores.pop(str(workspace.root_for(folder)), None)

    def discard_session(self):
        """The unsaved session was closed by the user: what was made in it goes with it."""
        self.store_for(None).clear()
        self._stores.pop(str(workspace.root_for(None)), None)

    # ------------------------------------------------------------------ import
    def import_dialog(self):
        selection, _ = QFileDialog.getOpenFileNames(self.w, 'Import into the project — scans and data files',
                                                    str(self.w._dialog_folder), IMPORT_FILTER)
        if selection:
            self.w._dialog_folder = Path(selection[0]).parent
            self.import_paths(selection)

    def import_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self.w, 'Import a folder — its scans and data files',
                                                  str(self.w._dialog_folder))
        if folder:
            self.w._dialog_folder = Path(folder)
            self.import_paths([folder])

    def import_paths(self, paths, *, select=True) -> dict:
        """Add scans and data files (and what folders contain) to the project shown.  Files that are neither
        are named in the log.  Returns ``{'scans', 'tables', 'folders', 'skipped'}``."""
        w = self.w
        if hasattr(w, 'projects'):
            w.projects.ensure_session()
        scans = tables = folders = 0
        skipped, first_table = [], None
        for raw in paths:
            path = Path(str(raw))
            suffix = path.suffix.lower()
            if path.is_dir():
                folders += 1
                self._import_folder(path)
            elif suffix in SCAN_SUFFIXES and path.is_file():
                before = len(w._source_paths)
                try:
                    w._removed_paths.discard(str(path.resolve()))
                except OSError:
                    pass
                w._add_file(path)
                scans += len(w._source_paths) - before
            elif suffix in datatable.DATA_SUFFIXES and path.is_file():
                item, new = self.add_data(path)
                tables += 1 if new else 0
                first_table = first_table or item
            else:
                skipped.append(path.name)
        if scans and w._session_folder is None:
            w._session_folder = w._dialog_folder
        w.browser.update_selection_actions()
        self.refresh_list()
        parts = []
        if scans:
            parts.append(f'{scans} scan' + ('s' if scans != 1 else ''))
        if tables:
            parts.append(f'{tables} data table' + ('s' if tables != 1 else ''))
        if folders:
            parts.append(f'{folders} folder' + ('s' if folders != 1 else '') + ' (being read)')
        if parts:
            w._log('Imported ' + ', '.join(parts))
        if skipped:
            w._log('Not imported (neither a scan nor a data file SPM Studio reads): ' + ', '.join(skipped[:8]) +
                   (' …' if len(skipped) > 8 else ''), important=True)
        if select and first_table is not None and not scans:
            self.select_data(first_table.id)       # only data was imported: show the first table
        return {'scans': scans, 'tables': tables, 'folders': folders, 'skipped': skipped}

    def _import_folder(self, folder: Path):
        w = self.w
        from .main_window import FileCrawler
        generation = w._crawl_generation()
        crawler = FileCrawler(folder, generation)
        crawler.foundMany.connect(w._add_files, Qt.ConnectionType.QueuedConnection)
        w._crawlers.append(crawler)
        crawler.finished.connect(w._crawler_finished, Qt.ConnectionType.QueuedConnection)
        crawler.failed.connect(w._crawler_failed, Qt.ConnectionType.QueuedConnection)
        crawler.start()
        self.find_data(folder)

    def find_data(self, folder):
        """Look for data files below ``folder`` in the background and list them (nothing is read yet)."""
        data = DataCrawler(folder, self.w._crawl_generation())
        data.found.connect(self._data_found, Qt.ConnectionType.QueuedConnection)
        data.finished.connect(lambda _c=data: self._crawlers.remove(_c) if _c in self._crawlers else None,
                              Qt.ConnectionType.QueuedConnection)
        self._crawlers.append(data)
        data.start()

    def _data_found(self, files):
        crawler = self.sender()
        if crawler is not None and getattr(crawler, 'generation', None) not in (None, self.w._crawl_generation()):
            return                              # a folder of a project that is no longer shown
        added = 0
        for path in files:
            _item, new = self.add_data(path, refresh=False)
            added += 1 if new else 0
        if added:
            self.refresh_list()
            self.w._log(f'{added} data file' + ('s' if added != 1 else '') + ' found and listed under Data')

    # ------------------------------------------------------------------ the data tables of the project
    def find(self, item_id) -> DataItem | None:
        for item in self.items:
            if item.id == item_id:
                return item
        return None

    def add_data(self, path, *, refresh=True) -> tuple:
        """List a data file (it is read when it is first shown).  Returns ``(item, is_new)``."""
        try:
            text = str(Path(path).resolve())
        except OSError:
            text = str(path)
        for item in self.items:
            if item.path == text:
                return item, False
        item = DataItem(text)
        self.items.append(item)
        if refresh:
            self.refresh_list()
        return item, True

    def new_table(self):
        """An empty table to type or paste values into; kept in the project at once."""
        if hasattr(self.w, 'projects'):
            self.w.projects.ensure_session()
        names = {i.name for i in self.items}
        name, n = 'Table 1', 1
        while name in names:
            n += 1
            name = f'Table {n}'
        table = DataTable(name)
        table.add_column('A', [float('nan')] * 20)
        table.add_column('B', [float('nan')] * 20)
        item = DataItem('', name)
        item.table = table
        stored = self.store().add('table', name, datatable.dumps(table))
        item.store_id = stored['id']
        self.items.append(item)
        self.select_data(item.id)
        return item

    def refresh_list(self):
        rows = []
        for item in self.items:
            text = f'{item.name}   [{item.suffix}]' + ('   edited' if item.store_id and item.path else '')
            tip = (item.path or 'Made in SPM Studio') + \
                ('\nChanged here: the changed table is kept in the project, the file is as it was.'
                 if item.store_id and item.path else '') + (f'\n{item.error}' if item.error else '')
            rows.append((item.id, text, tip))
        self.w.browser.set_data_items(rows, self.current_id if self.showing_data else None)

    def _load(self, item: DataItem) -> DataTable:
        if item.table is not None:
            return item.table
        table = None
        if item.store_id:
            text = self.store().read(item.store_id)
            if text:
                table = datatable.from_document(json.loads(text))
        if table is None:
            if not item.path:
                raise TableError(f'The table “{item.name}” is not in the project any more.')
            table = datatable.read_table(item.path)
            if item.store_id:
                item.store_id = ''                  # its changed state is gone: the file as it is
        if item.plot:
            table.plot = dict(item.plot)
        if item.path:
            table.name = item.name or table.name
        else:
            item.name = table.name
        item.table, item.error = table, ''
        return table

    def select_data(self, item_id):
        item = self.find(item_id)
        if item is None:
            return
        if self.showing_data and self.current_id == item.id and self.view is not None and \
                self.view.table() is item.table:
            return
        self.save_tables()
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                table = self._load(item)
            finally:
                QApplication.restoreOverrideCursor()
        except (TableError, ValueError, OSError) as error:
            item.error = str(error)
            self.refresh_list()
            QMessageBox.warning(self.w, 'Data table', str(error))
            return
        self.current_id = item.id
        self._show(item, table)

    def _ensure_view(self):
        if self.view is None:
            from .data_view import DataView
            self.view = DataView(self.w.view_area)
            self.view.hide()
            self.w.view_area.layout().addWidget(self.view, 1)
            self.view.changed.connect(self._table_changed)
            self.view.plotChanged.connect(self._plot_changed)
            self.view.openFigure.connect(self.open_plot)
            self.view.addToFigure.connect(self.add_plot)
            self.view.historyRequested.connect(self.table_history)
        return self.view

    def _info(self, item: DataItem) -> str:
        if not item.path:
            return 'made in SPM Studio, saved in the project'
        text = Path(item.path).name
        return text + ('  (changed here; the file is as it was)' if item.store_id else '')

    def _show(self, item: DataItem, table: DataTable):
        w = self.w
        view = self._ensure_view()
        try:
            config = w._plot_profile_for_run()
        except Exception:
            config = None
        view.set_table(table, plot_config=config, info=self._info(item))
        if not self.showing_data:
            layout = w.view_area.layout()
            self._hidden = []
            for i in range(layout.count()):
                widget = layout.itemAt(i).widget()
                if widget is not None and widget is not view and not widget.isHidden():
                    self._hidden.append(widget)
                    widget.hide()
            self._right_visible = not w.right_tabs.isHidden()
            w.right_tabs.hide()
            self.showing_data = True
        view.show()
        blocked = w.browser.files.blockSignals(True)
        try:
            w.browser.files.clearSelection()
        finally:
            w.browser.files.blockSignals(blocked)
        self.refresh_list()

    def show_scans(self):
        """Back to the scan viewer (the table stays loaded and listed)."""
        if not self.showing_data:
            return
        self.save_tables()
        self.showing_data = False
        if self.view is not None:
            self.view.hide()
        for widget in self._hidden:
            try:
                widget.show()
            except RuntimeError:
                pass
        self._hidden = []
        if getattr(self, '_right_visible', True):
            self.w.right_tabs.show()
        self.refresh_list()

    def remove_data(self, ids):
        chosen = [self.find(i) for i in ids]
        chosen = [i for i in chosen if i is not None]
        if not chosen:
            return
        edited = [i for i in chosen if i.store_id]
        text = (f'Remove {len(chosen)} data tables from the project?' if len(chosen) > 1 else
                f'Remove “{chosen[0].name}” from the project?')
        detail = 'The files on disk are not deleted.'
        if edited:
            detail += (' The changes made here to ' + ', '.join(i.name for i in edited[:4]) +
                       (' …' if len(edited) > 4 else '') + ' are taken off the list; their last state stays in the '
                       'History folder of the workspace.')
        if QMessageBox.question(self.w, 'Remove data tables', text + '\n\n' + detail) != \
                QMessageBox.StandardButton.Yes:
            return
        store = self.store()
        for item in chosen:
            self._dirty.discard(item.id)
            if item.store_id:
                store.remove(item.store_id)
            self.items.remove(item)
            if item.id == self.current_id:
                self.current_id = None
        if self.current_id is None and self.showing_data:
            self.show_scans()
        self.refresh_list()

    # ------------------------------------------------------------------ saving tables while they are edited
    def _current(self) -> DataItem | None:
        return self.find(self.current_id) if self.current_id else None

    def _table_changed(self):
        item = self._current()
        if item is None:
            return
        self._dirty.add(item.id)
        self._save_timer.start()

    def _plot_changed(self):
        item = self._current()
        if item is not None and item.table is not None:
            item.plot = dict(item.table.plot or {})

    def save_tables(self):
        """Write every changed table into the workspace now (called a moment after a change, and on leaving)."""
        self._save_timer.stop()
        if not self._dirty:
            return
        store = self.store()
        for item_id in list(self._dirty):
            self._dirty.discard(item_id)
            item = self.find(item_id)
            if item is None or item.table is None:
                continue
            try:
                text = datatable.dumps(item.table)
                if not item.store_id:
                    # the table as it was imported is kept first, so History can always go back to it
                    original = text
                    if item.path:
                        try:
                            original = datatable.dumps(datatable.read_table(item.path))
                        except TableError:
                            original = text
                    stored = store.add('table', item.name, original, source=item.path)
                    item.store_id = stored['id']
                    store.snapshot(item.store_id, 'import')
                    store._last_snapshot[item.store_id] = time.monotonic()
                store.write(item.store_id, text, name=item.name)
            except Exception as error:
                self.w._log(f'The table “{item.name}” could not be saved: {error}', important=True)
        if self.view is not None and self._current() is not None:
            self.view.set_info(self._info(self._current()))
        self.refresh_list()

    def table_history(self):
        item = self._current()
        if item is None or item.table is None:
            return
        self.save_tables()
        versions = self.store().versions(item.store_id) if item.store_id else []
        if not versions:
            QMessageBox.information(self.w, 'History', 'This table is as it was imported: there is no earlier '
                                    'state yet.\n\nOne is kept when you change a table, then every few minutes '
                                    'while you work on it.')
            return
        from ..figures.studio import HistoryDialog

        def describe(version):
            try:
                doc = json.loads(workspace.Store.read_version(version) or '{}')
                columns = doc.get('columns') or []
                rows = max((c['data'].get('n', 0) if isinstance(c.get('data'), dict) else len(c.get('data') or [])
                            for c in columns), default=0)
                return f'{rows:,} rows × {len(columns)} columns'
            except Exception:
                return ''
        dialog = HistoryDialog(versions, self.w, title=f'History — {item.name}', what='table', describe=describe)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.chosen() is None:
                return
            text = workspace.Store.read_version(dialog.chosen())
        finally:
            dialog.deleteLater()
        try:
            old = datatable.from_document(json.loads(text or ''))
        except (TableError, ValueError) as error:
            QMessageBox.warning(self.w, 'History', f'This earlier state could not be read.\n\n{error}')
            return
        view = self._ensure_view()
        view._before()                                   # going back is one step that Undo takes back
        item.table.columns, item.table.notes = old.columns, old.notes
        item.table.recalculate()
        view._after(structure=True)
        self.w.statusBar().showMessage('The table is back in the chosen state. Undo (Ctrl+Z) returns to where '
                                       'you were.', 10000)

    # ------------------------------------------------------------------ plots → figures
    def open_plot(self, doc: dict, name: str):
        window = self.w._figure_studio()
        window.open_document(doc, name=name)

    def add_plot(self, doc: dict):
        window = self.w._figure_studio()
        window.add_document(lambda: doc)

    def table_sources(self) -> list:
        """For *Add › Plot of a data table* in the Figure editor: every table of the project."""
        out = []
        for item in self.items:
            def loader(_item=item):
                from ..figures import dataplot
                table = self._load(_item)
                try:
                    config = self.w._plot_profile_for_run()
                except Exception:
                    config = None
                doc, _messages = dataplot.build(table, _item.plot or None, config)
                return doc
            out.append((item.name, loader))
        return out

    # ------------------------------------------------------------------ project document
    def capture(self, doc: dict, folder) -> dict:
        """Add the data tables (and which scans were worked on, and when) to a project document."""
        entries = []
        for item in self.items:
            if item.table is not None:
                item.plot = dict(item.table.plot or {})
            entries.append({'id': item.id, 'path': proj.to_stored_path(item.path, folder) if item.path else '',
                            'name': item.name, 'store': item.store_id, 'plot': item.plot})
        doc['data'] = entries
        doc['current_data'] = self.current_id if self.showing_data else None
        # which scans changed since the last look: remembered with the time, for Resume
        key = str(folder) if folder is not None else ''
        digests = proj.scan_digests(doc)
        known = self._digests.get(key)
        touched = dict(doc.get('touched') or {})
        if known is not None:
            now = time.time()
            for stored, digest in digests.items():
                if known.get(stored) != digest:
                    touched[stored] = now
        listed = set(doc.get('scans') or [])
        doc['touched'] = {k: v for k, v in touched.items() if k in listed}
        self._digests[key] = digests
        return doc

    def apply(self, doc: dict, folder):
        """Show the data tables of a project document (the window was emptied before)."""
        self.items, self.current_id = [], None
        for entry in doc.get('data') or []:
            if not isinstance(entry, dict):
                continue
            path = proj.from_stored_path(entry['path'], folder) if entry.get('path') else ''
            item = DataItem(path, str(entry.get('name') or ''), item_id=str(entry.get('id') or ''),
                            store_id=str(entry.get('store') or ''), plot=entry.get('plot') or {})
            if item.store_id and self.store_for(folder).get(item.store_id) is None:
                item.store_id = ''
            if not item.path and not item.store_id:
                continue                                    # made here, and its file is gone
            self.items.append(item)
        key = str(folder) if folder is not None else ''
        self._digests[key] = proj.scan_digests(doc)
        # the project as it is opened is the first earlier state — written only once a scan is changed, so that
        # opening a folder of scans leaves nothing behind in it
        self._start[key] = (_work_digest(doc), json.loads(json.dumps(doc, default=str)))
        self._kept.pop(key, None)
        self.refresh_list()
        current = doc.get('current_data')
        if current and self.find(current) is not None:
            QTimer.singleShot(0, lambda: self.select_data(current))

    def reset(self):
        """The window is emptied (another project, or none)."""
        for crawler in list(self._crawlers):
            crawler.requestInterruption()
        self.save_tables()
        self.show_scans()
        self.items, self.current_id = [], None
        self._dirty.clear()
        self.refresh_list()

    def project_saved(self, slot):
        """Called when the project state is written: an earlier state is kept from time to time."""
        key = str(slot.folder) if slot.folder is not None else ''
        try:
            digests = _work_digest(slot.document)
            store = self.store_for(slot.folder)
            start = self._start.get(key)
            if start is not None:
                if digests == start[0]:
                    return                       # no scan was changed since the project was opened
                store.snapshot_project(start[1], 'start', force=True)
                self._start[key] = None
                self._kept[key] = start[0]
            if digests != self._kept.get(key) and store.snapshot_project(slot.document) is not None:
                self._kept[key] = digests
        except Exception:
            pass

    def shutdown(self):
        self.save_tables()
        for crawler in list(self._crawlers):
            crawler.requestInterruption()
            crawler.wait(1500)
        workspace.writer().flush()

    def report_write_errors(self):
        for error in workspace.writer().errors():
            self.w._log(f'A file of the workspace could not be written: {error}', important=True)

    # ------------------------------------------------------------------ resume
    def resume_entries(self) -> list:
        w = self.w
        projects = getattr(w, 'projects', None)
        slot = projects.current() if projects is not None else None
        folder = slot.folder if slot is not None else None
        store = self.store()
        self.save_tables()
        entries = []
        for item in store.items('figure'):
            path = store.root / item['file']
            entries.append({'kind': 'figure', 'title': item['name'], 'detail': 'Figure of the project',
                            'when': item.get('modified'), 'tip': str(path),
                            'open': lambda _p=path: w.open_figure_editor([str(_p)]),
                            'history': (lambda _i=item, _p=path: self._figure_history(_p))})
        for tracked in store.tracked_files():
            path = tracked['path']
            pending = False
            try:
                with path.open('r', encoding='utf-8') as handle:
                    pending = '"pending_export":true' in handle.read(4096).replace(' ', '')
            except OSError:
                continue
            entries.append({'kind': 'figure', 'title': path.stem,
                            'detail': 'Result figure, changed — pictures not exported yet' if pending else
                            'Result figure, changed and exported',
                            'when': tracked.get('modified'), 'tip': str(path),
                            'open': lambda _p=path: w.open_figure_editor([str(_p)]),
                            'history': (lambda _p=path: self._figure_history(_p))})
        stored_items = {i['id']: i for i in store.items('table')}
        for item in self.items:
            kept = stored_items.get(item.store_id) if item.store_id else None
            detail = ('Made here' if not item.path else 'Changed here') if kept else 'As imported'
            if item.plot.get('y'):
                detail += ', with a plot'
            when = kept.get('modified') if kept else 0
            if not when and item.path:
                try:
                    when = Path(item.path).stat().st_mtime
                except OSError:
                    when = 0
            entries.append({'kind': 'table', 'title': item.name, 'detail': detail, 'when': when,
                            'tip': item.path or 'Saved in the project',
                            'open': lambda _i=item.id: self.select_data(_i),
                            'history': (lambda _i=item.id: (self.select_data(_i), self.table_history()))
                            if kept else None})
        if slot is not None and projects is not None:
            try:
                doc = projects.capture(slot)
            except Exception:
                doc = slot.document
            touched = doc.get('touched') or {}
            for stored in doc.get('scans') or []:
                work = proj.scan_work(doc, stored)
                if not work:
                    continue
                path = proj.from_stored_path(stored, folder)
                entries.append({'kind': 'scan', 'title': Path(path).name, 'detail': ', '.join(work),
                                'when': touched.get(stored) or 0, 'tip': path,
                                'open': lambda _p=path: self.open_scan(_p),
                                'history': lambda _p=path: self.scan_history(_p)})
        return entries

    def resume_dialog(self, *, crashed=False):
        projects = getattr(self.w, 'projects', None)
        slot = projects.current() if projects is not None else None
        dialog = ResumeDialog(self.resume_entries(), self.w, crashed=crashed,
                              project=slot.name if slot is not None and slot.folder else '')
        try:
            dialog.exec()
            action = dialog.action
        finally:
            dialog.deleteLater()
        if action is None:
            return
        what, entry = action
        if what == 'export_archive':
            self.export_archive_dialog()
            return
        if what == 'import_archive':
            self.import_archive_dialog()
            return
        try:
            (entry['open'] if what == 'open' else entry['history'])()
        except Exception as error:
            QMessageBox.warning(self.w, 'Resume', f'“{entry["title"]}” could not be opened.\n\n{error}')

    def resume_after_crash(self):
        """After a run that did not end normally: show what was saved, if there is anything to continue."""
        self.crashed = False
        try:
            entries = self.resume_entries()
        except Exception:
            return
        if entries:
            self.resume_dialog(crashed=True)

    def open_scan(self, path):
        self.show_scans()
        files = self.w.browser.files
        for i in range(files.count()):
            if files.item(i).data(Qt.ItemDataRole.UserRole) == str(path):
                if files.currentItem() is files.item(i):
                    files.setCurrentItem(None)
                files.setCurrentItem(files.item(i))
                files.scrollToItem(files.item(i))
                return True
        return False

    def _figure_history(self, path):
        window = self.w.open_figure_editor([str(path)])
        QTimer.singleShot(0, window.show_history)

    # ------------------------------------------------------------------ earlier states of scans
    def scan_versions(self, path) -> tuple:
        """``(versions, stored, current digest)``: the earlier project states in which this scan differs from
        now (each state once)."""
        projects = self.w.projects
        slot = projects.current()
        folder = slot.folder if slot is not None else None
        stored = proj.to_stored_path(str(path), folder)
        doc = projects.capture(slot) if slot is not None else {}
        now = proj.scan_digest(doc, stored)
        seen, out = {now}, []
        for version in self.store().project_versions():
            try:
                old = json.loads(workspace.Store.read_version(version) or '{}')
            except ValueError:
                continue
            digest = proj.scan_digest(old, stored)
            if digest in seen:
                continue
            seen.add(digest)
            work = proj.scan_work(old, stored)
            out.append({**version, 'document': old, 'work': ', '.join(work) if work else 'as loaded, nothing done'})
        return out, stored, now

    def scan_history(self, path):
        versions, stored, _now = self.scan_versions(path)
        name = Path(str(path)).name
        if not versions:
            QMessageBox.information(self.w, 'History', f'There is no earlier state of {name} yet.\n\nThe state of '
                                    'the project is kept when it is opened and every few minutes while you work.')
            return
        from ..figures.studio import HistoryDialog
        dialog = HistoryDialog(versions, self.w, title=f'History — {name}', what='scan (its display, processing, '
                               'crop and selections)', describe=lambda v: v.get('work', ''))
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.chosen() is None:
                return
            chosen = dialog.chosen()
        finally:
            dialog.deleteLater()
        self.restore_scan(path, chosen['document'])

    def restore_scan(self, path, old_document: dict) -> bool:
        """Give one scan the state it has in ``old_document``; the present state of the project is kept first."""
        projects = self.w.projects
        slot = projects.current()
        if slot is None or projects._busy():
            return False
        folder = slot.folder
        stored = proj.to_stored_path(str(path), folder)
        doc = projects.capture(slot)
        key = str(folder) if folder is not None else ''
        start = self._start.get(key)
        if start is not None:
            self.store().snapshot_project(start[1], 'start', force=True)
        self.store().snapshot_project(doc, 'restore', force=True)
        doc = json.loads(json.dumps(doc, default=str))
        proj.set_scan_state(doc, stored, proj.scan_state(old_document, stored))
        doc['current'] = stored
        doc['current_data'] = None
        doc.setdefault('touched', {})[stored] = time.time()
        slot.document = doc
        projects._switching = True
        try:
            projects.generation += 1
            self.w._reset_session()
            projects.apply(slot, index_folder=False)
        finally:
            projects._switching = False
        projects._save(slot, force=True)
        self.w._log(f'{Path(str(path)).name} is back in the chosen earlier state (the state before is in its '
                    'History)', important=True)
        return True

    # ------------------------------------------------------------------ one file for another computer
    def export_archive_dialog(self):
        projects = self.w.projects
        slot = projects.current()
        if slot is None or slot.folder is None:
            QMessageBox.information(self.w, 'Project archive', 'The unsaved session is not a project yet. Use '
                                    'New project first, then export its archive.')
            return None
        start = Path(slot.folder).parent / (workspace._safe_name(slot.name) + workspace.ARCHIVE_SUFFIX)
        name, _ = QFileDialog.getSaveFileName(self.w, 'Export the project as one file', str(start),
                                              f'SPM Studio project archive (*{workspace.ARCHIVE_SUFFIX})')
        if not name:
            return None
        if not name.lower().endswith('.zip'):
            name += workspace.ARCHIVE_SUFFIX
        self.save_tables()
        try:
            from ..figures import studio as figure_studio
            editor = figure_studio._INSTANCE.get('window')
            if editor is not None:
                editor.autosave_now()
        except Exception:
            pass
        doc = projects.capture(slot)
        slot.document = doc
        projects._save(slot, force=True)
        progress = QProgressDialog('Writing the project archive…', None, 0, 0, self.w)
        progress.setWindowTitle('Project archive')
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)

        def step(done, total):
            progress.setMaximum(total)
            progress.setValue(done)
            QApplication.processEvents()
        try:
            result = workspace.export_archive(slot.folder, doc, name, progress=step)
        except (OSError, ValueError) as error:
            progress.close()
            QMessageBox.warning(self.w, 'Project archive', f'The archive could not be written.\n\n{error}')
            return None
        finally:
            progress.close()
            progress.deleteLater()
        text = (f'{result["files"]} files, {result["bytes"] / 1e6:.1f} MB before compression. '
                + (f'{result["external"]} file(s) from outside the project folder were copied in. '
                   if result['external'] else ''))
        if result['missing']:
            text += f'{len(result["missing"])} file(s) of the project were not found and are not in the archive.'
        self.w._log(f'Project archive written: {result["path"]} — {text}', important=True)
        return result

    def import_archive_dialog(self):
        name, _ = QFileDialog.getOpenFileName(self.w, 'Open a project archive', str(self.w._dialog_folder),
                                              f'SPM Studio project archive (*{workspace.ARCHIVE_SUFFIX} *.zip)')
        if not name:
            return None
        folder = QFileDialog.getExistingDirectory(self.w, 'Where to unpack the project (a folder is made inside)',
                                                  str(Path(name).parent))
        if not folder:
            return None
        try:
            project_folder = workspace.import_archive(name, folder)
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self.w, 'Project archive', f'The archive could not be opened.\n\n{error}')
            return None
        if project_folder is None:
            return None
        self.w.projects.open_folder(project_folder)
        return project_folder
