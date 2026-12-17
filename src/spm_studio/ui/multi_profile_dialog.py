"""v32 Multi-line profiles: many coloured lines, many channels, many graphs.

Draw lines on the scan with *Line ROI* (tick *Keep lines* to add several), then open
**Line profiles…**.  Each line gets its own colour, a graph number and an optional
inset; the same lines are re-used on every ticked channel at identical physical
coordinates.  Exports: publication graphs (PNG/PDF/SVG), CSV (long + wide) and the
scan with all lines drawn on it.
"""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QFont
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QTableWidget, QTableWidgetItem,
                               QPushButton, QSpinBox, QDoubleSpinBox, QCheckBox, QComboBox, QLineEdit, QLabel, QListWidget,
                               QListWidgetItem, QColorDialog, QFileDialog, QSplitter, QWidget, QGroupBox,
                               QFormLayout, QHeaderView)
from spm_studio.shared.dialogs import MessageDialog as QMessageBox

from ..core.multi_profiles import LineSpec, compute_profiles, build_figure, write_csv, write_wide_csv, line_color
from ..shared.color_picker import get_color   # v0.0.41: one colour selector with saved palettes, everywhere


class MultiProfileDialog(QDialog):
    def __init__(self, main_window, embedded=False):
        super().__init__(main_window)
        self.setObjectName('MultiLineProfilesV32')
        self.setWindowTitle('Multi-line profiles')
        # v0.0.42: shown inside the Image tools panel (plot on top, updated live) instead of its own window
        self.embedded = bool(embedded)
        if self.embedded:
            self.setWindowFlags(Qt.WindowType.Widget)
        else:
            self.resize(1320, 820)
        self.mw = main_window
        self.lines: list[LineSpec] = []
        self._building = False
        self.figure = None
        root = QVBoxLayout(self)
        if self.embedded:
            root.setContentsMargins(0, 0, 0, 0)
        intro = QLabel('Draw lines on the scan: every line is plotted here, live. Shift: along or across the scan '
                       'lines; Ctrl: as long as the last line.')
        intro.setObjectName('hint')
        intro.setWordWrap(True)
        root.addWidget(intro)
        split = QSplitter(Qt.Orientation.Vertical if self.embedded else Qt.Orientation.Horizontal)
        root.addWidget(split, 1)
        left = QWidget(); lv = QVBoxLayout(left); lv.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(['Show', 'Name', 'Colour', 'Scan thickness', 'Graph', 'Inset', 'From → to (px)'])
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._table_changed)
        lv.addWidget(self.table, 2)
        if self.embedded:
            self.table.setMinimumHeight(120)
        row = QHBoxLayout()
        # v0.0.42: lines come in by themselves (live); the remaining actions
        actions = (('Remove selected', self.remove_selected),) if self.embedded else (
            ('Import lines from scan', self.import_from_scan), ('Remove selected', self.remove_selected),
            ('Send colours to scan', self.send_to_scan))
        for text, slot in actions:
            b = QPushButton(text); b.clicked.connect(slot); row.addWidget(b)
        lv.addLayout(row)
        row = QHBoxLayout()
        for text, slot in (('Save line set…', self.save_lines), ('Load line set…', self.load_lines)):
            b = QPushButton(text); b.clicked.connect(slot); row.addWidget(b)
        row.addStretch(1)
        lv.addLayout(row)
        opts = QGroupBox('Channels and graphs'); of = QFormLayout(opts)
        self.channels = QListWidget(); self.channels.setMaximumHeight(150)
        self.channels.itemChanged.connect(lambda *_: self.refresh())
        of.addRow('Channels (same lines on each)', self.channels)
        self.n_graphs = QSpinBox(); self.n_graphs.setRange(1, 12); self.n_graphs.setValue(1)
        self.n_graphs.valueChanged.connect(self._graphs_changed)
        of.addRow('Number of graphs', self.n_graphs)
        self.titles = QLineEdit(); self.titles.setPlaceholderText('Graph titles, comma-separated (optional, LaTeX ok)')
        self.titles.editingFinished.connect(self.refresh)
        of.addRow('Graph titles', self.titles)
        self.normalize = QCheckBox('Normalize 0–1')
        self.normalize.setToolTip('Normalize each curve to 0–1 to compare channels on one axis')
        self.normalize.toggled.connect(self.refresh)
        of.addRow(self.normalize)
        self.inset_pos = QComboBox(); self.inset_pos.addItems(['upper right', 'upper left', 'lower right', 'lower left'])
        self.inset_pos.currentIndexChanged.connect(self.refresh)
        of.addRow('Inset position', self.inset_pos)
        lv.addWidget(opts)
        exp = QGridLayout() if self.embedded else QHBoxLayout()
        for k, (text, slot) in enumerate((('Export graphs…', self.export_graphs), ('Export CSV…', self.export_csv),
                                          ('Export scan with lines…', self.export_scan))):
            b = QPushButton(text); b.clicked.connect(slot)
            if self.embedded:
                exp.addWidget(b, k // 2, k % 2)
            else:
                exp.addWidget(b)
        lv.addLayout(exp)
        right = QWidget(); rv = QVBoxLayout(right); rv.setContentsMargins(0, 0, 0, 0)
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        self.canvas = FigureCanvasQTAgg(Figure(figsize=(6, 4)))
        if self.embedded:
            self.canvas.setMinimumHeight(260)
        rv.addWidget(self.canvas, 1)
        self._plot_layout = rv
        self.status = QLabel(''); self.status.setWordWrap(True)
        self.status.setObjectName('hint')
        rv.addWidget(self.status)
        if self.embedded:                       # the plot first, then the lines and their settings
            split.addWidget(right)
            split.addWidget(left)
            split.setChildrenCollapsible(False)
            split.setSizes([300, 520])
        else:
            split.addWidget(left)
            split.addWidget(right)
            split.setSizes([560, 760])
        self._fill_channels()
        self.import_from_scan()

    # ---------------------------------------------------------------- data
    def _trace(self):
        try:
            return self.mw.inspector.selected_trace()
        except Exception:
            return 'forward'

    def _fill_channels(self):
        scan = self.mw.scan
        self.channels.blockSignals(True)
        self.channels.clear()
        current = self.mw.inspector.channel.currentText()
        for name in (scan.channels if scan else {}):
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if name == current else Qt.CheckState.Unchecked)
            self.channels.addItem(item)
        self.channels.blockSignals(False)

    def _checked_channels(self):
        return [self.channels.item(i).text() for i in range(self.channels.count())
                if self.channels.item(i).checkState() == Qt.CheckState.Checked]

    def _channel_payload(self, name):
        from ..core.processing import apply
        scan = self.mw.scan
        obj = scan.channels[name]
        trace = self._trace()
        if trace not in obj.traces:
            trace = 'forward' if 'forward' in obj.traces else next(iter(obj.traces))
        data = np.asarray(obj.get(trace), dtype=float)
        steps = self.mw.pipelines.get((str(scan.path), name, trace), [])
        try:
            data = apply(data, steps) if steps else data
        except Exception:
            pass
        title = self.mw.channel_title(name)
        return {'name': title, 'channel': name, 'data': data, 'unit': obj.unit, 'size_m': obj.geometry.size_m}

    def import_from_scan(self):
        v = self.mw.viewer
        if v.geometry is None:
            self.status.setText('Open a scan and draw lines first.')
            return
        rois = [r for r in list(v.extra_rois) + ([v.roi] if v.roi is not None else []) if r.kind == 'line']
        known = {tuple(map(tuple, l.points_px)) for l in self.lines}
        shape = tuple(v.geometry.shape)
        current = {tuple(tuple(map(float, p)) for p in r.points_px) for r in rois}
        # A line that was extended (Shift+click) or whose vertex was dragged keeps its
        # name, colour and graph: the stale entry is updated instead of adding a new line.
        here = getattr(self.mw, '_current_channel', '') or ''
        stale = [l for l in self.lines if tuple(map(tuple, l.points_px)) not in current
                 and tuple(l.reference_shape) == shape and getattr(l, 'channel', '') in ('', here)]
        for roi in rois:
            pts = tuple(tuple(map(float, p)) for p in roi.points_px)
            if pts in known:
                continue
            if stale:
                line = stale.pop(0)
                old = tuple(map(tuple, line.points_px))
                style = v.line_styles.pop(old, None)
                line.points_px = pts
                if style is not None:
                    v.line_styles[pts] = style
                continue
            i = len(self.lines)
            colour = v.line_color_of(roi) if hasattr(v, 'line_color_of') else line_color(i)
            self.lines.append(LineSpec(pts, shape, f'L{i + 1}', colour, graph=1))
        self._rebuild_table()
        self.refresh()
        if not rois:
            self.status.setText('No line yet: draw one on the scan.')

    def add_channel_lines(self, payload, pasted, target_channel, choice):
        """v0.0.41: lines copied on one channel and pasted on another. The copied lines are plotted on their channel,
        the pasted ones on theirs; ``choice`` 'same' puts each pasted line in the plot of the line it was copied from,
        'new' puts all of them in a new plot next to it."""
        source = payload.get('channel') or ''
        shape = tuple(payload.get('shape') or self.mw.viewer.geometry.shape)
        target_shape = tuple(self.mw.viewer.geometry.shape)
        for name in (source, target_channel):           # both channels are plotted
            for i in range(self.channels.count()):
                item = self.channels.item(i)
                if item.text() == name:
                    item.setCheckState(Qt.CheckState.Checked)
        copied = []
        for entry in payload.get('items') or []:
            roi = entry.get('roi') or {}
            if roi.get('kind') != 'line':
                continue
            pts = tuple(tuple(map(float, p)) for p in roi.get('points_px') or ())
            found = next((l for l in self.lines if tuple(map(tuple, l.points_px)) == pts), None)
            if found is None:
                found = LineSpec(pts, shape, entry.get('name') or f'L{len(self.lines) + 1}',
                                 entry.get('color') or line_color(len(self.lines)), graph=1)
                self.lines.append(found)
            if not found.channel:
                found.channel = source                   # the copied line stays on its own channel
            copied.append(found)
        new_graph = None
        if choice == 'new':
            new_graph = min(self.n_graphs.value() + 1, self.n_graphs.maximum())
            self.n_graphs.setValue(new_graph)
        for k, roi in enumerate(pasted):
            pts = tuple(tuple(map(float, p)) for p in roi.points_px)
            original = copied[k] if k < len(copied) else None
            graph = new_graph if new_graph else (original.graph if original else 1)
            name = (original.name if original else f'L{len(self.lines) + 1}')
            colour = original.color if original else line_color(len(self.lines))
            label = name
            existing = next((l for l in self.lines if tuple(map(tuple, l.points_px)) == pts and
                             getattr(l, 'channel', '') in ('', target_channel) and l not in copied), None)
            if existing is not None:                     # already imported from the scan: it becomes this line
                existing.name, existing.color, existing.graph, existing.channel = label, colour, graph, target_channel
            else:
                self.lines.append(LineSpec(pts, target_shape, label, colour, graph=graph, channel=target_channel))
        self._rebuild_table()
        self.refresh()

    def _rebuild_table(self):
        self._building = True
        self.table.setRowCount(len(self.lines))
        for r, line in enumerate(self.lines):
            show = QTableWidgetItem(); show.setFlags(show.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            show.setCheckState(Qt.CheckState.Checked if line.visible else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, show)
            self.table.setItem(r, 1, QTableWidgetItem(line.name))
            btn = QPushButton(''); btn.setStyleSheet(f'background:{line.color};border:1px solid #444;')
            btn.clicked.connect(lambda _=False, i=r: self._pick_color(i))
            self.table.setCellWidget(r, 2, btn)
            scan_width = QDoubleSpinBox(); scan_width.setRange(0.5, 12.0); scan_width.setSingleStep(0.5)
            scan_width.setDecimals(1); scan_width.setSuffix(' ×'); scan_width.setValue(line.scan_width)
            scan_width.setToolTip('Thickness multiplier for this line on the exported scan (1.0 = standard)')
            scan_width.valueChanged.connect(lambda v, i=r: self._set(i, 'scan_width', v))
            self.table.setCellWidget(r, 3, scan_width)
            spin = QSpinBox(); spin.setRange(1, self.n_graphs.value()); spin.setValue(min(line.graph, self.n_graphs.value()))
            spin.valueChanged.connect(lambda v, i=r: self._set(i, 'graph', v))
            self.table.setCellWidget(r, 4, spin)
            ins = QCheckBox(); ins.setChecked(line.inset)
            ins.toggled.connect(lambda v, i=r: self._set(i, 'inset', v))
            self.table.setCellWidget(r, 5, ins)
            where = f'[{self.mw.channel_title(line.channel)}]  ' if line.channel else ''
            coord = QTableWidgetItem(where + ' → '.join(f'({c:.0f}, {r:.0f})' for c, r in line.points_px))
            if line.channel:
                coord.setToolTip(f'Plotted on {self.mw.channel_title(line.channel)} only (pasted onto that channel)')
            coord.setFlags(coord.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 6, coord)
        self._building = False

    def _set(self, i, key, value):
        setattr(self.lines[i], key, value)
        self.refresh()

    def _pick_color(self, i):
        c = get_color(QColor(self.lines[i].color), self, f'Colour of {self.lines[i].name}')
        if c.isValid():
            self.lines[i].color = c.name()
            self._rebuild_table(); self.refresh()

    def _table_changed(self, item):
        if self._building:
            return
        r, c = item.row(), item.column()
        if r >= len(self.lines):
            return
        if c == 0:
            self.lines[r].visible = item.checkState() == Qt.CheckState.Checked
        elif c == 1:
            self.lines[r].name = item.text().strip() or f'L{r + 1}'
        self.refresh()

    def _graphs_changed(self, n):
        for line in self.lines:
            line.graph = min(line.graph, n)
        self._rebuild_table(); self.refresh()

    def remove_points(self, key):
        """A line deleted on the scan leaves this list; default names are renumbered,
        custom names and colours are kept (v0.0.11)."""
        import re
        key = tuple(map(tuple, key))
        self.lines = [l for l in self.lines if tuple(map(tuple, l.points_px)) != key]
        for n, line in enumerate(self.lines, 1):
            if re.fullmatch(r'L\d+', line.name or ''):
                line.name = f'L{n}'
        self._rebuild_table()
        self.refresh()

    def remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.lines.pop(r)
        self._rebuild_table(); self.refresh()

    def send_to_scan(self):
        """Push names/colours to the viewer so the scan shows the same colours."""
        here = getattr(self.mw, '_current_channel', '') or ''
        self.mw.viewer.line_styles = {               # v0.0.41: only the lines of the channel shown
            tuple(map(tuple, l.points_px)): (l.color, l.name, float(l.scan_width))
            for l in self.lines if getattr(l, 'channel', '') in ('', here)
        }
        self.mw.viewer.update()

    # ---------------------------------------------------------------- figure
    def _profiles(self):
        names = self._checked_channels()
        if not names or not self.lines:
            return [], []
        payload = [self._channel_payload(n) for n in names]
        return compute_profiles(self.lines, payload), [p['name'] for p in payload]

    def _style(self):
        try:
            return self.mw._plot_profile_for_run()
        except Exception:
            return None

    def _build(self, **kw):
        profiles, chans = self._profiles()
        if not profiles:
            return None, profiles
        titles = [t.strip() for t in self.titles.text().split(',')] if self.titles.text().strip() else None
        fig = build_figure(profiles, n_graphs=self.n_graphs.value(), channels=chans,
                           normalize=self.normalize.isChecked(), plot_style=self._style(),
                           graph_titles=titles, inset_position=self.inset_pos.currentText(), **kw)
        return fig, profiles

    def preview_line(self, roi):
        """Plot a line while it is being drawn (it becomes a real line when the mouse is released)."""
        v = self.mw.viewer
        if v.geometry is None or roi is None or len(roi.points_px) < 2:
            return
        pts = tuple(tuple(map(float, p)) for p in roi.points_px)
        colour = line_color(len([r for r in v.all_rois() if r.kind == 'line']))
        spec = LineSpec(pts, tuple(v.geometry.shape), f'L{len(self.lines) + 1}', colour, graph=1)
        self.lines.append(spec)
        try:
            self.refresh(send=False)
        finally:
            self.lines.remove(spec)

    def channel_switched(self):
        """Another channel (or scan) is shown: its own lines are plotted; pasted lines bound to a channel stay."""
        names = [self.channels.item(i).text() for i in range(self.channels.count())]
        scan = self.mw.scan
        if scan is None or names != list(scan.channels):
            self.lines = []
            self._fill_channels()
        else:
            self.lines = [l for l in self.lines if getattr(l, 'channel', '')]
            current = self.mw.inspector.channel.currentText()
            if current and current not in self._checked_channels():
                for i in range(self.channels.count()):
                    item = self.channels.item(i)
                    if item.text() == current and not self._checked_channels():
                        item.setCheckState(Qt.CheckState.Checked)
            if not self._checked_channels():
                self._fill_channels()
        self.import_from_scan()

    def refresh(self, send=True):
        if send:
            self.send_to_scan()
        try:
            fig, profiles = self._build()
        except Exception as exc:
            self.status.setText(f'Cannot draw profiles: {exc}')
            return
        if fig is None:
            try:
                self.canvas.figure.clf(); self.canvas.draw_idle()
            except Exception:
                pass
            self.status.setText('Tick at least one channel and import at least one line.')
            return
        self.figure = fig
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        new = FigureCanvasQTAgg(fig)
        self._plot_layout.replaceWidget(self.canvas, new)
        self.canvas.setParent(None); self.canvas.deleteLater()
        self.canvas = new
        new.draw_idle()
        self.status.setText(f'{len(self.lines)} line(s) · {len(self._checked_channels())} channel(s) · '
                            f'{self.n_graphs.value()} graph(s) · {len(profiles)} curve(s)')

    # ---------------------------------------------------------------- export
    def _default_dir(self):
        scan = self.mw.scan
        return Path(getattr(self.mw, 'last_export_dir', None) or (scan.path.parent if scan else Path.home()))

    def _stem(self):
        scan = self.mw.scan
        return (scan.path.stem if scan else 'scan') + '_line_profiles'

    def export_graphs(self):
        fn, _ = QFileDialog.getSaveFileName(self, 'Export profile graphs', str(self._default_dir() / (self._stem() + '.svg')),
                                            'SVG (*.svg);;PDF (*.pdf);;PNG 600+ DPI (*.png)')
        if not fn:
            return
        fig, profiles = self._build()
        if fig is None:
            return
        from ..core.plots import savefig_maybe_transparent, publication_dpi
        style = self._style() or {}
        savefig_maybe_transparent(fig, fn, transparent=bool(style.get('transparent_background', False)),
                                  dpi=publication_dpi(style.get('dpi', 600)), bbox_inches='tight', pad_inches=.01)
        Path(fn + '.lines.json').write_text(json.dumps({'kind': 'spm_studio_multi_line_profiles', 'schema_version': 1,
            'scan': str(self.mw.scan.path), 'channels': self._checked_channels(), 'n_graphs': self.n_graphs.value(),
            'normalize': self.normalize.isChecked(), 'lines': [l.to_dict() for l in self.lines]}, indent=2), encoding='utf-8')
        self.status.setText(f'Saved {fn}')

    def export_csv(self):
        fn, _ = QFileDialog.getSaveFileName(self, 'Export profile data (CSV)', str(self._default_dir() / (self._stem() + '.csv')),
                                            'CSV (*.csv)')
        if not fn:
            return
        profiles, _ = self._profiles()
        if not profiles:
            return
        write_csv(profiles, fn)
        wide = str(Path(fn).with_name(Path(fn).stem + '_wide.csv'))
        write_wide_csv(profiles, wide)
        self.status.setText(f'Saved {fn} (one row per sample) and {wide} (columns per line)')

    def export_scan(self):
        """Open Studio's standard scan-export dialog, including its usual options."""
        if self.mw.viewer.image is None or self.mw.viewer.geometry is None:
            return
        # Use the normal publication exporter so preset/layout, formats, DPI,
        # transparency, and channel/trace choices remain available. The main
        # exporter includes all current line ROIs as scan overlays.
        self.mw.export_current()

    # ---------------------------------------------------------------- reuse
    def save_lines(self):
        fn, _ = QFileDialog.getSaveFileName(self, 'Save line set', str(self._default_dir() / (self._stem() + '.lines.json')),
                                            'Line set (*.json)')
        if fn:
            Path(fn).write_text(json.dumps({'kind': 'spm_studio_line_set', 'schema_version': 1,
                                            'lines': [l.to_dict() for l in self.lines]}, indent=2), encoding='utf-8')

    def load_lines(self):
        fn, _ = QFileDialog.getOpenFileName(self, 'Load line set', str(self._default_dir()), 'Line set (*.json)')
        if not fn:
            return
        try:
            d = json.loads(Path(fn).read_text(encoding='utf-8'))
            self.lines = [LineSpec.from_dict(x) for x in d['lines']]
        except Exception as exc:
            QMessageBox.warning(self, 'Load line set', f'Cannot read line set: {exc}')
            return
        # put them on the scan too, so they can be edited with the Line ROI tool
        from ..core.models import ROI
        from ..core.multi_profiles import map_points
        v = self.mw.viewer
        if v.geometry is not None:
            for l in self.lines:
                pts = map_points(l.points_px, l.reference_shape, tuple(v.geometry.shape))
                v.extra_rois.append(ROI('line', pts))
            v.update()
        self.n_graphs.setValue(max([1] + [l.graph for l in self.lines]))
        self._rebuild_table(); self.refresh()
