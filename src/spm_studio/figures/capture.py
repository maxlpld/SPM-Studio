"""A Matplotlib figure becomes an editable figure document (see ``model``). Qt-free: it runs in the script's own
process, right after the script drew its figure.

Everything a script usually draws is kept as data, not as a picture: curves, points, bars, error bars, filled
areas, steps, reference lines and bands, images with their colour map, texts and arrows, legends, colour bars,
twin axes and insets — with the positions, limits, ticks, fonts and colours the script chose. What cannot be kept
(a rare artist type) is named in ``doc['notes']`` and the rest of the figure is still there.
"""
from __future__ import annotations

import numpy as np

from . import model

MARKERS = ('o', 's', '^', 'v', '<', '>', 'D', 'd', 'p', 'h', '*', '+', 'x', 'P', 'X', '.', '|', '_')
LEGEND_LOCS = {1: 'upper right', 2: 'upper left', 3: 'lower left', 4: 'lower right', 5: 'right', 6: 'center left',
               7: 'center right', 8: 'lower center', 9: 'upper center', 10: 'center'}


def from_figure(fig, name='Figure', source=None) -> dict:
    """The document of ``fig``. The figure is drawn once (off screen) so that every position is final."""
    try:
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
    except Exception:
        fig.draw_without_rendering()
        renderer = fig._get_renderer()
    cap = _Capture(fig, renderer, name)
    doc = cap.run()
    if source:
        doc['source'] = dict(source)
    return doc


class _Capture:
    def __init__(self, fig, renderer, name):
        self.fig = fig
        self.renderer = renderer
        self.k = 25.4 / fig.dpi                       # millimetres per display pixel
        self.fh = fig.bbox.height
        self.doc = model.new_doc(name, fig.bbox.width * self.k, fig.bbox.height * self.k)
        self.doc['page']['background'] = _color(fig.get_facecolor(), 'none')
        self.notes = []
        self.series_of = {}                           # id(artist) -> (plot item, series id)
        self.plot_of = {}                             # id(axes) -> plot item

    # ------------------------------------------------------------------ geometry
    def mm(self, bbox):
        return (bbox.x0 * self.k, (self.fh - bbox.y1) * self.k, max(0.2, bbox.width * self.k),
                max(0.2, bbox.height * self.k))

    def ref(self, array):
        return model.put_array(self.doc, np.asarray(array))

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    # ------------------------------------------------------------------ the figure
    def run(self):
        fig = self.fig
        bars = [ax for ax in fig.axes if _is_colorbar(ax)]
        plain = [ax for ax in fig.axes if ax not in bars and ax.get_visible()]
        twins = {}
        mains = []
        for ax in plain:
            if getattr(ax, 'name', 'rectilinear') != 'rectilinear':
                self.note(f'A {ax.name} plot cannot be edited.')
                continue
            host = next((m for m in mains if _is_twin_y(ax, m)), None)
            if host is not None:
                twins.setdefault(id(host), []).append(ax)
            else:
                mains.append(ax)
        for ax in mains:
            self.plot(ax, twins.get(id(ax), []))
        for ax in mains:
            for child in getattr(ax, 'child_axes', []) or []:
                if child.get_visible() and not _is_colorbar(child) and hasattr(child, 'xaxis'):
                    self.plot(child, [], parent=self.plot_of[id(ax)])
        for cax in bars:
            try:
                self.colorbar(cax)
            except Exception as exc:
                self.note(f'A colour bar was not kept ({type(exc).__name__}).')
        for text in list(fig.texts):
            try:
                self.page_text(text)
            except Exception as exc:
                self.note(f'A text of the page was not kept ({type(exc).__name__}).')
        if getattr(fig, 'legends', None):
            self.note('A legend of the whole page was not kept.')
        if self.notes:
            self.doc['notes'] = self.notes
        model._children_above(self.doc)
        return self.doc

    # ------------------------------------------------------------------ one axes
    def plot(self, ax, twins, parent=None):
        doc = self.doc
        item = model.plot_defaults()             # (the figure was just drawn: every box is the one on the picture)
        item['x'], item['y'], item['w'], item['h'] = self.mm(ax.get_window_extent())
        item['parent'] = parent['id'] if parent else ''
        item['family'] = _family(ax.xaxis.label)
        title_loc = next((w for w in ('left', 'center', 'right') if ax.get_title(loc=w)), 'left')
        title = {'left': ax._left_title, 'center': ax.title, 'right': ax._right_title}[title_loc]
        item['title'] = {**_label(title), 'loc': title_loc, 'pad': _title_pad()}
        default_x = {'left': 0.0, 'center': 0.5, 'right': 1.0}[title_loc]
        try:
            x = float(title.get_position()[0])
            item['title']['x'] = x if abs(x - default_x) > 1e-6 else None
        except Exception:
            item['title']['x'] = None
        item['name'] = (item['title']['text'].strip() or ('Inset' if parent else 'Plot'))[:40]
        item['xaxis'] = self.axis(ax, ax.xaxis, 'x')
        item['yaxis'] = self.axis(ax, ax.yaxis, 'y')
        frame = item['frame']
        for side in ('left', 'right', 'top', 'bottom'):
            frame[side] = bool(ax.spines[side].get_visible())
        shown = [ax.spines[s] for s in ('left', 'bottom', 'right', 'top') if ax.spines[s].get_visible()]
        if shown:
            frame['width'] = float(shown[0].get_linewidth())
            frame['color'] = _color(shown[0].get_edgecolor())
        item['background'] = _color(ax.get_facecolor(), 'none') if ax.patch.get_visible() else 'none'
        grid = ax.xaxis.get_gridlines()
        on = bool(ax.xaxis.get_major_ticks() and ax.xaxis.get_major_ticks()[0].gridline.get_visible()) or \
            bool(ax.yaxis.get_major_ticks() and ax.yaxis.get_major_ticks()[0].gridline.get_visible())
        if grid:
            item['grid'] = {'on': on, 'color': _color(grid[0].get_color()), 'width': float(grid[0].get_linewidth()),
                            'style': _linestyle(grid[0])[0], 'alpha': float(grid[0].get_alpha() or 1.0)}
        aspect = ax.get_aspect()
        item['aspect'] = 'auto' if aspect == 'auto' else float(aspect)
        if not getattr(ax, 'axison', True):                 # ax.axis('off'): only what was drawn inside is shown
            for side in ('left', 'right', 'top', 'bottom'):
                frame[side] = False
            item['xaxis']['visible'] = item['yaxis']['visible'] = False
            item['background'] = 'none'
            item['grid']['on'] = False
        model.add(doc, item)
        self.plot_of[id(ax)] = item
        self.artists(ax, item, 'y')
        for twin in twins:
            item['y2axis'] = self.axis(twin, twin.yaxis, 'y')
            self.plot_of[id(twin)] = item
            self.artists(twin, item, 'y2')
        for axes in [ax] + list(twins):
            for legend in _legends(axes):
                try:
                    item['legends'].append(self.legend(axes, legend, item))
                except Exception as exc:
                    self.note(f'A legend was not kept ({type(exc).__name__}).')
        return item

    def axis(self, ax, axis, which):
        from matplotlib import ticker
        out = model.axis_defaults()
        out['label'] = {**_label(axis.label), 'pad': float(getattr(axis, 'labelpad', 4.0))}
        if which == 'y':                               # a common factor (×10⁻³) written at the other end of the axis
            try:
                out['offset_side'] = 'right' if axis.get_offset_text().get_ha() == 'right' and \
                    axis.get_offset_text().get_position()[0] > 0.5 else ''
            except Exception:
                pass
        lo, hi = (ax.get_xlim() if which == 'x' else ax.get_ylim())
        out['invert'] = bool(lo > hi)
        out['min'], out['max'] = float(min(lo, hi)), float(max(lo, hi))
        scale = axis.get_scale()
        out['scale'] = scale if scale in ('linear', 'log', 'symlog') else 'linear'
        out['visible'] = bool(axis.get_visible())
        side = axis.get_label_position()
        out['side'] = side if side in ('top', 'right') else ''
        ticks = out['ticks']
        major = axis.get_major_ticks()
        if major:
            t = major[0]
            first, second = t.tick1line.get_visible(), t.tick2line.get_visible()
            ticks['show'] = bool(first or second)
            ticks['mirror'] = bool(first and second)
            ticks['labels'] = bool(t.label1.get_visible() or t.label2.get_visible())
            if t.label2.get_visible() and not t.label1.get_visible():
                out['side'] = 'top' if which == 'x' else 'right'
            direction = getattr(t, '_tickdir', 'out')
            ticks['direction'] = direction if direction in ('in', 'out', 'inout') else 'out'
            ticks['length'] = float(t.tick1line.get_markersize())
            ticks['width'] = float(t.tick1line.get_markeredgewidth())
            ticks['color'] = _color(t.tick1line.get_markeredgecolor())
            ticks['pad'] = float(t.get_pad())
            label = t.label1 if t.label1.get_visible() else t.label2
            ticks['size'] = float(label.get_fontsize())
            ticks['rotation'] = float(label.get_rotation())
            if not ticks['show']:
                ticks['direction'] = 'none'
        ticks['minor'] = not isinstance(axis.get_minor_locator(), ticker.NullLocator)
        if ticks['minor']:
            ticks.update(_minor_size(axis))
            # a log axis shorter than a decade writes numbers at its small ticks (2×10⁰ …): kept as they are
            try:
                low, high = out['min'], out['max']
                written = [(float(tick.get_loc()), tick.label1.get_text() or tick.label2.get_text())
                           for tick in axis.get_minor_ticks()
                           if (tick.label1.get_visible() or tick.label2.get_visible())]
                written = [[v, text] for v, text in written if text.strip() and low <= v <= high]
                if written:
                    ticks['minor_labels'] = written[:60]
                    ticks['minor_pad'] = float(axis.get_minor_ticks()[0].get_pad())
            except Exception:
                pass
        ticks['room'] = _tick_room(axis, ticks['size'])
        locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
        if isinstance(locator, ticker.MaxNLocator):
            n = getattr(locator, '_nbins', 0)
            ticks['count'] = int(n) if isinstance(n, (int, np.integer)) else 0
        elif isinstance(locator, ticker.MultipleLocator):
            try:
                ticks['step'] = float(locator._edge.step)
            except Exception:
                pass
        fixed = isinstance(locator, (ticker.FixedLocator, ticker.NullLocator))
        automatic = isinstance(formatter, (ticker.ScalarFormatter, ticker.LogFormatter))
        if isinstance(formatter, ticker.ScalarFormatter):
            ticks['sci_math'] = bool(getattr(formatter, '_useMathText', True))
        if isinstance(formatter, ticker.NullFormatter):
            ticks['labels'] = False
        if fixed or not (automatic or isinstance(formatter, ticker.NullFormatter)):
            values = [float(v) for v in axis.get_majorticklocs()]
            texts = [str(t.get_text()) for t in axis.get_majorticklabels()]
            inside = [i for i, v in enumerate(values) if out['min'] - 1e-12 <= v <= out['max'] + 1e-12]
            ticks['values'] = [values[i] for i in inside]
            if not automatic and len(texts) == len(values):
                ticks['texts'] = [texts[i] for i in inside]
        return out

    # ------------------------------------------------------------------ what is drawn in the axes
    def artists(self, ax, item, which):
        from matplotlib import collections, container, image, lines, patches, text as mtext
        claimed = set()
        entries = []                                   # (zorder, order, series)

        def push(artist, series):
            if series is None:
                return
            series['axis'] = which
            series['z'] = float(artist.get_zorder())
            series['visible'] = bool(artist.get_visible())
            label = str(artist.get_label() or '')
            if not series.get('label'):
                series['label'] = '' if label.startswith('_') else label
            series['id'] = model.new_id(self.doc, 's')
            self.series_of[id(artist)] = (item, series['id'])
            entries.append((series['z'], len(entries), series))

        for cont in getattr(ax, 'containers', []):
            try:
                if isinstance(cont, container.BarContainer) and len(cont.patches):
                    series = self.bars(ax, cont)
                    claimed.update(id(p) for p in cont.patches)
                    series['label'] = _label_of(cont)
                    push(cont.patches[0], series)
                    for p in cont.patches:
                        self.series_of[id(p)] = (item, series['id'])
                    self.series_of[id(cont)] = (item, series['id'])
                elif isinstance(cont, container.ErrorbarContainer):
                    series, used = self.errorbar(ax, cont)
                    claimed.update(id(a) for a in used)
                    series['label'] = _label_of(cont)
                    push(used[0], series)
                    for a in used:
                        self.series_of[id(a)] = (item, series['id'])
                    self.series_of[id(cont)] = (item, series['id'])
            except Exception as exc:
                self.note(f'A {type(cont).__name__} was not kept ({type(exc).__name__}).')
        for artist in ax.get_children():
            if id(artist) in claimed or artist is ax.patch:
                continue
            try:
                if isinstance(artist, lines.Line2D):
                    if artist in ax.spines.values() or getattr(artist, 'axes', None) is not ax:
                        continue
                    push(artist, self.line(ax, artist))
                elif isinstance(artist, image.AxesImage):
                    push(artist, self.image(ax, artist))
                elif isinstance(artist, collections.PathCollection):
                    push(artist, self.scatter(ax, artist))
                elif isinstance(artist, collections.LineCollection):
                    push(artist, self.segments(ax, artist))
                elif isinstance(artist, collections.PolyCollection):
                    push(artist, self.polygons(ax, artist))
                elif isinstance(artist, collections.Collection):
                    self.note(f'A {type(artist).__name__} was not kept.')
                elif isinstance(artist, patches.StepPatch):
                    push(artist, self.stairs(ax, artist))
                elif isinstance(artist, patches.Patch) and not isinstance(artist, patches.FancyBboxPatch) \
                        and artist not in ax.spines.values():
                    push(artist, self.patch(ax, artist))
                elif isinstance(artist, mtext.Text) and artist not in (ax.title, ax._left_title, ax._right_title):
                    if artist.get_text().strip() and artist.get_visible():
                        item['texts'].append(self.text(ax, artist))
            except Exception as exc:
                self.note(f'A {type(artist).__name__} was not kept ({type(exc).__name__}).')
        for _z, _n, series in sorted(entries, key=lambda e: e[:2]):
            item['series'].append(series)

    def coords(self, ax, transform):
        """Which coordinates an artist is drawn in: ``data``, ``axes`` (fractions), ``xdata`` (x in data, y as a
        fraction: a vertical band or line) or ``ydata``; ``None`` for anything else."""
        if transform == ax.transData:
            return 'data'
        if transform == ax.transAxes:
            return 'axes'
        for which in ('grid', 'tick1', 'tick2'):
            if transform == ax.get_xaxis_transform(which):
                return 'xdata'
            if transform == ax.get_yaxis_transform(which):
                return 'ydata'
        return None

    def to_data(self, ax, transform, xy):
        """Points drawn with any transform, as data coordinates of ``ax``."""
        return ax.transData.inverted().transform(transform.transform(np.asarray(xy, float)))

    def line(self, ax, artist):
        s = model.series_defaults('line')
        x = np.asarray(artist.get_xdata(orig=False), float)
        y = np.asarray(artist.get_ydata(orig=False), float)
        coords = self.coords(ax, artist.get_transform())
        if coords is None:
            xy = self.to_data(ax, artist.get_transform(), np.column_stack([x, y]))
            x, y, coords = xy[:, 0], xy[:, 1], 'data'
        s.update(x=self.ref(x), y=self.ref(y), coords=coords, **_line_style(artist))
        return s

    def segments(self, ax, artist):
        segs = artist.get_segments()
        if not segs:
            return None
        coords = self.coords(ax, artist.get_transform())
        parts = []
        for seg in segs:
            seg = np.asarray(seg, float)
            if coords is None:
                seg = self.to_data(ax, artist.get_transform(), seg)
            parts.extend([seg, [[np.nan, np.nan]]])
        xy = np.vstack(parts[:-1])
        s = model.series_defaults('line')
        colors = artist.get_colors()
        widths = artist.get_linewidths()
        style, dashes = _collection_dash(artist)
        s.update(x=self.ref(xy[:, 0]), y=self.ref(xy[:, 1]), coords=coords or 'data',
                 color=_color(colors[0]) if len(colors) else '#000000', width=float(widths[0]) if len(widths) else 1.0,
                 style=style, dashes=dashes, alpha=float(artist.get_alpha() or 1.0))
        return s

    def polygons(self, ax, artist):
        paths = artist.get_paths()
        if not paths:
            return None
        transform = artist.get_transform()
        coords = self.coords(ax, transform)
        parts = []
        for path in paths:
            verts = np.asarray(path.vertices, float)
            if path.codes is not None:
                verts = verts[path.codes != 79]
            if coords is None:
                verts = self.to_data(ax, transform, verts)
            if len(verts):
                parts.extend([verts, [[np.nan, np.nan]]])
        if not parts:
            return None
        xy = np.vstack(parts[:-1])
        s = model.series_defaults('fill')
        faces, edges, widths = artist.get_facecolors(), artist.get_edgecolors(), artist.get_linewidths()
        s.update(x=self.ref(xy[:, 0]), y=self.ref(xy[:, 1]), coords=coords or 'data',
                 color=_color(faces[0], 'none') if len(faces) else 'none',
                 edge=_color(edges[0], 'none') if len(edges) else 'none',
                 ewidth=float(widths[0]) if len(widths) else 1.0, alpha=1.0)
        return s

    def patch(self, ax, artist):
        from matplotlib import patches
        if not artist.get_visible():
            return None
        if isinstance(artist, patches.FancyArrowPatch):
            try:
                paths, _fill = artist._get_path_in_displaycoord()
            except Exception:
                return None
            verts = np.vstack([np.vstack([p.vertices, [[np.nan, np.nan]]]) for p in paths])[:-1]
            ok = np.isfinite(verts).all(axis=1)
            verts[ok] = ax.transData.inverted().transform(verts[ok])
            coords = 'data'
        else:
            path = artist.get_patch_transform().transform_path(artist.get_path())
            flat = path.to_polygons(closed_only=False)
            if not flat:
                return None
            coords = self.coords(ax, artist.get_data_transform())
            parts = []
            for poly in flat:
                poly = np.asarray(poly, float)
                if coords is None:
                    poly = self.to_data(ax, artist.get_data_transform(), poly)
                parts.extend([poly, [[np.nan, np.nan]]])
            verts = np.vstack(parts[:-1])
        s = model.series_defaults('fill')
        face = _color(artist.get_facecolor(), 'none') if artist.get_fill() else 'none'
        s.update(x=self.ref(verts[:, 0]), y=self.ref(verts[:, 1]), coords=coords or 'data', color=face,
                 edge=_color(artist.get_edgecolor(), 'none'), ewidth=float(artist.get_linewidth()),
                 style=_patch_style(artist), alpha=1.0)
        if artist.get_alpha() is not None:
            s['alpha'] = float(artist.get_alpha())
            s['color'] = _opaque(s['color'])
        return s

    def stairs(self, ax, artist):
        values, edges, baseline = artist.get_data()
        s = model.series_defaults('stairs')
        s.update(values=self.ref(np.asarray(values, float)), edges=self.ref(np.asarray(edges, float)),
                 baseline=float(np.ravel(baseline)[0]) if baseline is not None else None,
                 orient='v' if artist.orientation == 'vertical' else 'h', fill=bool(artist.get_fill()),
                 color=_color(artist.get_facecolor(), 'none'), edge=_color(artist.get_edgecolor(), 'none'),
                 ewidth=float(artist.get_linewidth()), style=_patch_style(artist),
                 alpha=float(artist.get_alpha() or 1.0))
        return s

    def bars(self, ax, cont):
        patches = list(cont.patches)
        horizontal = getattr(cont, 'orientation', 'vertical') == 'horizontal'
        x = np.array([(p.get_y() + p.get_height() / 2) if horizontal else (p.get_x() + p.get_width() / 2)
                      for p in patches], float)
        size = np.array([p.get_width() if horizontal else p.get_height() for p in patches], float)
        thick = np.array([p.get_height() if horizontal else p.get_width() for p in patches], float)
        bottom = np.array([p.get_x() if horizontal else p.get_y() for p in patches], float)
        s = model.series_defaults('bar')
        faces = [_color(p.get_facecolor(), 'none') for p in patches]
        s.update(x=self.ref(x), height=self.ref(size),
                 width=float(thick[0]) if np.allclose(thick, thick[0]) else self.ref(thick),
                 bottom=float(bottom[0]) if np.allclose(bottom, bottom[0]) else self.ref(bottom),
                 orient='h' if horizontal else 'v', color=faces[0],
                 colors=None if len(set(faces)) == 1 else faces, edge=_color(patches[0].get_edgecolor(), 'none'),
                 ewidth=float(patches[0].get_linewidth()), alpha=float(patches[0].get_alpha() or 1.0))
        if patches[0].get_alpha() is not None:
            s['color'] = _opaque(s['color'])
        return s

    def errorbar(self, ax, cont):
        data_line, caps, bars = cont.lines
        used = [a for a in ([data_line] + list(caps) + list(bars)) if a is not None]
        s = model.series_defaults('errorbar')
        xy = None
        if data_line is not None:
            xy = np.column_stack([np.asarray(data_line.get_xdata(orig=False), float),
                                  np.asarray(data_line.get_ydata(orig=False), float)])
            s.update(_line_style(data_line))
        else:
            s.update(style='none', marker='none')
        order = [k for k, has in (('x', cont.has_xerr), ('y', cont.has_yerr)) if has]
        for which, coll in zip(order, bars):
            segs = np.asarray(coll.get_segments(), float)             # n × 2 points × (x, y)
            if xy is None:
                xy = segs.mean(axis=1)
            axis = 0 if which == 'x' else 1
            centre = xy[:len(segs), axis]
            s[which + 'lo'] = self.ref(centre - segs[:, :, axis].min(axis=1))
            s[which + 'hi'] = self.ref(segs[:, :, axis].max(axis=1) - centre)
            colors, widths = coll.get_colors(), coll.get_linewidths()
            s['ecolor'] = _color(colors[0]) if len(colors) else ''
            s['ewidth'] = float(widths[0]) if len(widths) else 1.0
        s['capsize'] = float(caps[0].get_markersize()) / 2.0 if caps else 0.0
        s.update(x=self.ref(xy[:, 0]), y=self.ref(xy[:, 1]))
        if data_line is None and s.get('ecolor'):
            s['color'] = s['ecolor']
        return s, used

    def scatter(self, ax, artist):
        offsets = np.asarray(artist.get_offsets(), float)
        if not len(offsets):
            return None
        if artist.get_offset_transform() != ax.transData:
            offsets = self.to_data(ax, artist.get_offset_transform(), offsets)
        s = model.series_defaults('scatter')
        sizes = np.asarray(artist.get_sizes(), float)
        s['size'] = float(sizes[0]) if len(sizes) and np.allclose(sizes, sizes[0]) else \
            (self.ref(sizes) if len(sizes) == len(offsets) else 20.0)
        values = artist.get_array()
        faces = np.asarray(artist.get_facecolors(), float)
        if values is not None and len(np.ravel(values)) == len(offsets):
            lo, hi = artist.get_clim()
            s.update(values=self.ref(np.ma.filled(np.ma.asarray(values, float), np.nan).ravel()),
                     cmap=self.ref(_lut(artist.get_cmap())), vmin=float(lo), vmax=float(hi))
        elif len(faces) == len(offsets) and len(faces) > 1 and not np.allclose(faces, faces[0]):
            s['color'] = self.ref(faces)
        else:
            s['color'] = _color(faces[0], 'none') if len(faces) else 'none'
        edges = np.asarray(artist.get_edgecolors(), float)
        s['edge'] = _color(edges[0], 'none') if len(edges) else 'none'
        widths = artist.get_linewidths()
        s['ewidth'] = float(np.ravel(widths)[0]) if len(np.ravel(widths)) else 1.0
        paths = artist.get_paths()
        s['marker'] = _marker_of(paths[0]) if paths else 'o'
        if artist.get_alpha() is not None:
            s['alpha'] = float(artist.get_alpha())
        s.update(x=self.ref(offsets[:, 0]), y=self.ref(offsets[:, 1]))
        return s

    def image(self, ax, artist):
        from matplotlib.colors import LogNorm
        array = artist.get_array()
        if array is None:
            return None
        s = model.series_defaults('image')
        if array.ndim == 3:
            rgba = np.asarray(array)
            if rgba.dtype.kind == 'f':
                rgba = (np.clip(rgba, 0, 1) * 255).astype(np.uint8)
            s['data'] = self.ref(rgba.astype(np.uint8))
        else:
            s['data'] = self.ref(np.ma.filled(np.ma.asarray(array, float), np.nan).astype(np.float32))
            s['lut'] = self.ref(_lut(artist.get_cmap()))
            s['cmap'] = str(getattr(artist.get_cmap(), 'name', '') or 'custom')
            lo, hi = artist.get_clim()
            s['vmin'], s['vmax'] = float(lo), float(hi)
            s['norm'] = 'log' if isinstance(artist.norm, LogNorm) else 'linear'
        s['extent'] = [float(v) for v in artist.get_extent()]
        s['origin'] = str(artist.origin)
        interp = str(artist.get_interpolation() or 'nearest')
        s['interp'] = 'nearest' if interp in ('none', 'auto', 'antialiased') else interp
        s['alpha'] = float(artist.get_alpha()) if isinstance(artist.get_alpha(), (int, float)) else 1.0
        return s

    def text(self, ax, artist):
        from matplotlib.text import Annotation
        t = model.plot_text_defaults()
        t['id'] = model.new_id(self.doc, 't')
        t.update(text=str(artist.get_text()), size=float(artist.get_fontsize()), color=_color(artist.get_color()),
                 bold=_bold(artist), italic=artist.get_fontstyle() in ('italic', 'oblique'),
                 family=_family(artist), ha=str(artist.get_ha()), va=str(artist.get_va()),
                 rot=float(artist.get_rotation()), z=float(artist.get_zorder()),
                 alpha=float(artist.get_alpha() or 1.0))
        box = artist.get_bbox_patch()
        if box is not None and box.get_visible():
            t.update(fill=_color(box.get_facecolor(), 'none'), edge=_color(box.get_edgecolor(), 'none'),
                     edge_width=float(box.get_linewidth()))
            try:
                t['pad'] = float(box.get_boxstyle().pad) * t['size']
            except Exception:
                pass
        display = np.asarray(artist._get_xy_display(), float)
        coords = None if isinstance(artist, Annotation) else self.coords(ax, artist.get_transform())
        if coords in ('data', 'axes'):
            x, y = artist.get_unitless_position()
        else:
            coords = 'data'
            x, y = ax.transData.inverted().transform(display)
            if not (np.isfinite(x) and np.isfinite(y)):
                coords = 'axes'
                x, y = ax.transAxes.inverted().transform(display)
        t.update(coords=coords, x=float(x), y=float(y))
        if isinstance(artist, Annotation) and artist.arrowprops is not None and artist.arrow_patch is not None:
            try:
                tip = np.asarray(artist._get_position_xy(self.renderer), float)
                tx, ty = ax.transData.inverted().transform(tip)
                style = artist.arrowprops.get('arrowstyle', '-|>')
                t['arrow'] = {'x': float(tx), 'y': float(ty), 'style': style if isinstance(style, str) else '-|>',
                              'color': _color(artist.arrow_patch.get_edgecolor()),
                              'width': float(artist.arrow_patch.get_linewidth())}
            except Exception:
                t['arrow'] = None
        return t

    # ------------------------------------------------------------------ legends
    def legend(self, ax, legend, item):
        from matplotlib import collections, lines, patches
        out = model.legend_defaults()
        out['id'] = model.new_id(self.doc, 'g')
        out['visible'] = bool(legend.get_visible())
        texts = legend.get_texts()
        handles = list(getattr(legend, 'legend_handles', None) or getattr(legend, 'legendHandles', []))
        by_label = {}
        for s in item['series']:
            if s.get('label'):
                by_label.setdefault(s['label'], []).append(s['id'])
        matching = True
        for n, text in enumerate(texts):
            label = str(text.get_text())
            handle = handles[n] if n < len(handles) else None
            ids = by_label.get(label) or []
            if ids:
                out['entries'].append({'series': ids.pop(0)})
            else:
                proxy = {'kind': 'line', 'color': '#000000', 'width': 1.5, 'style': '-', 'marker': 'none',
                         'msize': 4.0, 'face': 'none', 'edge': 'none'}
                if isinstance(handle, lines.Line2D):
                    proxy.update(kind='line', **{k: v for k, v in _line_style(handle).items()
                                                 if k in ('color', 'width', 'style', 'marker', 'msize')})
                elif isinstance(handle, patches.Patch):
                    proxy.update(kind='patch', face=_color(handle.get_facecolor(), 'none'),
                                 edge=_color(handle.get_edgecolor(), 'none'), color=_color(handle.get_facecolor()))
                elif isinstance(handle, collections.PathCollection):
                    faces = handle.get_facecolors()
                    proxy.update(kind='marker', marker='o', color=_color(faces[0]) if len(faces) else '#000000')
                out['entries'].append({'label': label, 'handle': proxy})
            if handle is not None:
                handle_color = _handle_color(handle)
                if handle_color is None or _color(text.get_color()) != handle_color:
                    matching = False
        colors = {_color(t.get_color()) for t in texts}
        if texts and matching and len(colors) > 1:
            out['text_color'] = 'match'
        elif len(colors) == 1 and colors != {'#000000'}:
            out['text_color'] = colors.pop()
        if texts:
            out['size'] = float(texts[0].get_fontsize())
            out['family'] = _family(texts[0])
        out['ncols'] = int(getattr(legend, '_ncols', getattr(legend, '_ncol', 1)) or 1)
        title = legend.get_title()
        out['title'] = str(title.get_text()) if title is not None and title.get_text() not in (None, 'None') else ''
        if out['title']:
            out['title_bold'] = _bold(title)
            out['title_size'] = float(title.get_fontsize())
        frame = legend.get_frame()
        if not legend.get_frame_on() or frame is None:
            out['frame'] = 'none'
        else:
            out['frame'] = 'custom'
            out['face'] = _opaque(_color(frame.get_facecolor(), 'none'))
            out['edge'] = _color(frame.get_edgecolor(), 'none')
            out['edge_width'] = float(frame.get_linewidth())
            alpha = frame.get_alpha()
            out['alpha'] = float(alpha) if alpha is not None else float(model.color_alpha(
                _color(frame.get_facecolor(), 'none'))[3])
        out['handle_length'] = float(getattr(legend, 'handlelength', 2.0) or 2.0)
        out['spacing'] = float(getattr(legend, 'labelspacing', 0.5) or 0.5)
        box = legend.get_window_extent(self.renderer)
        host = ax.get_window_extent()
        out['x'] = float((box.x0 - host.x0) / host.width)
        out['y'] = float((host.y1 - box.y1) / host.height)          # from the top of the axes
        out['loc'] = _docked(legend, box, host, out['size'] * self.fig.dpi / 72.0)
        return out

    # ------------------------------------------------------------------ colour bars and page texts
    def colorbar(self, cax):
        cb = cax._colorbar
        item = model.item_defaults('colorbar')
        item['x'], item['y'], item['w'], item['h'] = self.mm(cax.get_window_extent())
        vertical = cb.orientation == 'vertical'
        item['orient'] = 'v' if vertical else 'h'
        axis = cax.yaxis if vertical else cax.xaxis
        item['label'] = {**_label(axis.label), 'pad': float(getattr(axis, 'labelpad', 4.0))}
        item['family'] = _family(axis.label)
        side = getattr(cb, 'ticklocation', '')
        item['side'] = side if side in ('left', 'top') else ''
        major = axis.get_major_ticks()
        if major:
            label = major[0].label2 if major[0].label2.get_visible() else major[0].label1
            item['ticks'].update(size=float(label.get_fontsize()), color=_color(label.get_color()),
                                 length=float(major[0].tick1line.get_markersize()),
                                 width=float(major[0].tick1line.get_markeredgewidth()),
                                 direction=getattr(major[0], '_tickdir', 'out'), pad=float(major[0].get_pad()))
        from matplotlib import ticker
        if not isinstance(axis.get_minor_locator(), ticker.NullLocator) and len(axis.get_minorticklocs()):
            item['ticks']['minor'] = True
            item['ticks'].update(_minor_size(axis))
        outline = getattr(cb, 'outline', None)
        if outline is not None:
            item['outline'] = float(outline.get_linewidth()) if outline.get_visible() else 0.0
            item['outline_color'] = _color(outline.get_edgecolor())
        title = cax.title
        if str(title.get_text() or '').strip():
            item['title'] = {'text': str(title.get_text()), 'size': float(title.get_fontsize()),
                             'color': _color(title.get_color()), 'bold': _bold(title),
                             'italic': title.get_fontstyle() in ('italic', 'oblique'),
                             'pad': float(getattr(cax, '_spm_title_pad', None) or _axes_title_pad(cax))}
        item['ticks']['room'] = _tick_room(axis, item['ticks']['size'])
        formatter = getattr(cb, 'formatter', None)
        if formatter is not None and hasattr(formatter, '_useMathText'):
            item['ticks']['sci_math'] = bool(formatter._useMathText)
        mappable = cb.mappable
        owner = self.series_of.get(id(mappable))
        lo, hi = mappable.get_clim()
        from matplotlib.colors import LogNorm
        item.update(lut=self.ref(_lut(mappable.get_cmap())), cmap=str(getattr(mappable.get_cmap(), 'name', '')),
                    vmin=float(lo), vmax=float(hi), norm='log' if isinstance(mappable.norm, LogNorm) else 'linear')
        if owner is not None:
            item['parent'], item['series'] = owner[0]['id'], owner[1]
        item['hidden'] = not cax.get_visible()
        model.add(self.doc, item)

    def page_text(self, artist):
        text = str(artist.get_text())
        if not text.strip() or not artist.get_visible():
            return
        box = artist.get_window_extent(self.renderer)
        x, y, w, h = self.mm(box)
        rotation = float(artist.get_rotation()) % 360.0
        item = model.item_defaults('text')
        if abs(rotation - 90.0) < 1 or abs(rotation - 270.0) < 1:
            cx, cy = x + w / 2, y + h / 2
            x, y, w, h = cx - h / 2, cy - w / 2, h, w
            item['rot'] = -rotation
        item.update(x=x, y=y, w=w, h=h, text=text, size=float(artist.get_fontsize()),
                    color=_color(artist.get_color()), bold=_bold(artist),
                    italic=artist.get_fontstyle() in ('italic', 'oblique'), family=_family(artist),
                    align={'center': 'center', 'right': 'right'}.get(artist.get_ha(), 'left'), valign='center',
                    name=text.strip()[:24])
        if getattr(artist, '_spm_panel_label', False):
            item.update(role='panel-letter', name=f'Letter {text.strip()}')
        elif artist is getattr(self.fig, '_suptitle', None):
            item['role'] = 'title'
        model.add(self.doc, item)


# ---------------------------------------------------------------------------------------------- helpers
def _minor_size(axis) -> dict:
    """Length and width of the small ticks of an axis, as drawn."""
    try:
        tick = axis.get_minor_ticks(1)[0]
        return {'minor_length': float(tick.tick1line.get_markersize()),
                'minor_width': float(tick.tick1line.get_markeredgewidth())}
    except Exception:
        return {}


def _axes_title_pad(ax) -> float:
    """The distance (points) between the top of the axes and its title, as drawn."""
    try:
        return float(ax.titleOffsetTrans.get_matrix()[1, 2]) * 72.0 / ax.figure.dpi
    except Exception:
        return 6.0


def _tick_room(axis, size: float) -> float:
    """How Matplotlib counted the room of one tick number when it chose the ticks, relative to the size the
    numbers are drawn at. It is 1 unless the figure was drawn outside the style it was built with; keeping it
    gives the same automatic ticks again."""
    try:
        assumed = float(axis._get_tick_label_size(axis.axis_name))
        ratio = assumed / float(size) if size else 1.0
    except Exception:
        return 1.0
    return round(ratio, 4) if 0.3 < ratio < 3.0 and abs(ratio - 1.0) > 0.01 else 1.0


def _is_colorbar(ax) -> bool:
    return getattr(ax, '_colorbar', None) is not None


def _is_twin_y(ax, host) -> bool:
    if ax is host or not hasattr(ax, 'yaxis'):
        return False
    try:
        if ax not in host.get_shared_x_axes().get_siblings(host):
            return False
    except Exception:
        return False
    a, b = ax.get_window_extent(), host.get_window_extent()
    return bool(np.allclose(a.extents, b.extents, atol=1.0))


def _legends(ax) -> list:
    from matplotlib.legend import Legend
    found = [a for a in ax.get_children() if isinstance(a, Legend)]
    main = ax.get_legend()
    if main is not None and main not in found:
        found.append(main)
    return found


def _title_pad() -> float:
    try:
        import matplotlib
        return float(matplotlib.rcParams['axes.titlepad'])
    except Exception:
        return 5.0


def _color(value, clear='#000000') -> str:
    """Hex text of a Matplotlib colour; ``clear`` when it is ``'none'`` or fully transparent."""
    try:
        if isinstance(value, str):
            if value.lower() in ('none', 'face', 'auto', ''):
                return clear
        else:
            arr = np.asarray(value, float)
            if arr.ndim == 2:
                value = arr[0] if len(arr) else (0.0, 0.0, 0.0, 0.0)
        text = model.to_hex(value)
    except Exception:
        return clear
    return clear if text == 'none' else text


def _opaque(text: str) -> str:
    return text[:7] if isinstance(text, str) and text.startswith('#') and len(text) == 9 else text


def _family(text) -> str:
    try:
        return str(text.get_fontname())
    except Exception:
        return 'DejaVu Sans'


def _bold(text) -> bool:
    weight = text.get_fontweight()
    if isinstance(weight, str):
        return weight in ('bold', 'heavy', 'semibold', 'demibold', 'demi', 'black', 'extra bold')
    try:
        return float(weight) >= 600
    except (TypeError, ValueError):
        return False


def _label(text) -> dict:
    return {'text': str(text.get_text() or ''), 'size': float(text.get_fontsize()), 'color': _color(text.get_color()),
            'bold': _bold(text), 'italic': text.get_fontstyle() in ('italic', 'oblique'), 'family': _family(text)}


def _label_of(artist) -> str:
    label = str(artist.get_label() or '')
    return '' if label.startswith('_') else label


def _linestyle(line) -> tuple:
    """``(style, dashes)``: a named style, or ``'custom'`` with the dash lengths in points."""
    style = str(line.get_linestyle())
    names = {'-': '-', 'solid': '-', '--': '--', 'dashed': '--', '-.': '-.', 'dashdot': '-.', ':': ':',
             'dotted': ':', 'None': 'none', 'none': 'none', '': 'none', ' ': 'none'}
    if style in names:
        return names[style], None
    try:
        _offset, seq = line._unscaled_dash_pattern
        return 'custom', [float(v) for v in seq] if seq else None
    except Exception:
        return '-', None


def _collection_dash(coll) -> tuple:
    try:
        _offset, seq = coll.get_linestyle()[0]
    except Exception:
        return '-', None
    if not seq:
        return '-', None
    return 'custom', [float(v) for v in seq]


def _patch_style(patch) -> str:
    style = str(patch.get_linestyle())
    return {'solid': '-', '-': '-', 'dashed': '--', '--': '--', 'dashdot': '-.', '-.': '-.', 'dotted': ':',
            ':': ':'}.get(style, '-')


def _line_style(line) -> dict:
    style, dashes = _linestyle(line)
    marker = line.get_marker()
    marker = marker if isinstance(marker, str) and marker in MARKERS else ('none' if marker in (None, 'None', 'none',
                                                                                              '', ' ') else 'o')
    color = _color(line.get_color())
    face = _color(line.get_markerfacecolor(), 'none')
    edge = _color(line.get_markeredgecolor(), 'none')
    draw = str(line.get_drawstyle())
    return {'color': color, 'width': float(line.get_linewidth()), 'style': style, 'dashes': dashes,
            'draw': draw if draw in ('steps-pre', 'steps-mid', 'steps-post') else ('steps-pre' if draw == 'steps'
                                                                                else 'default'),
            'marker': marker, 'msize': float(line.get_markersize()), 'mface': '' if face == color else face,
            'medge': '' if edge == color else edge, 'mewidth': float(line.get_markeredgewidth()),
            'alpha': float(line.get_alpha()) if line.get_alpha() is not None else 1.0,
            'cap': _cap(line)}


def _cap(line) -> str:
    try:
        cap = line.get_solid_capstyle()
        cap = getattr(cap, 'value', cap)
        return cap if cap in ('butt', 'round', 'projecting') else 'projecting'
    except Exception:
        return 'projecting'


def _handle_color(handle):
    try:
        if hasattr(handle, 'get_color'):
            return _color(handle.get_color())
        if hasattr(handle, 'get_facecolor'):
            return _color(handle.get_facecolor())
    except Exception:
        return None
    return None


def _lut(cmap) -> np.ndarray:
    """256 RGB entries (0..255) of a colour map: the document never depends on a registered name."""
    table = np.asarray(cmap(np.linspace(0.0, 1.0, 256)), float)[:, :3]
    return np.clip(np.round(table * 255.0), 0, 255).astype(np.uint8)


_MARKER_SHAPES = None


def _marker_of(path) -> str:
    global _MARKER_SHAPES
    from matplotlib.markers import MarkerStyle
    if _MARKER_SHAPES is None:
        _MARKER_SHAPES = {}
        for name in MARKERS:
            style = MarkerStyle(name)
            shape = style.get_path().transformed(style.get_transform()).vertices
            _MARKER_SHAPES[name] = shape / max(1e-12, np.abs(shape).max())
    verts = np.asarray(path.vertices, float)
    verts = verts / max(1e-12, np.abs(verts).max())
    for name, shape in _MARKER_SHAPES.items():
        if shape.shape == verts.shape and np.allclose(shape, verts, atol=2e-3):
            return name
    return 'o'


def _docked(legend, box, host, font_px) -> str:
    """The standard place a legend sits in, when it sits in one (so that it stays there when the plot is
    resized); ``'free'`` otherwise."""
    if getattr(legend, '_bbox_to_anchor', None) is not None:
        return 'free'
    code = getattr(legend, '_loc', 0)
    if isinstance(code, int) and code in LEGEND_LOCS:
        return LEGEND_LOCS[code]
    pad = float(getattr(legend, 'borderaxespad', 0.5) or 0.0) * font_px
    tol = 2.0

    def where(lo, hi, a, b):
        if abs(a - (lo + pad)) < tol:
            return 'low'
        if abs(b - (hi - pad)) < tol:
            return 'high'
        if abs((a + b) / 2 - (lo + hi) / 2) < tol:
            return 'mid'
        return None
    horizontal = where(host.x0, host.x1, box.x0, box.x1)
    vertical = where(host.y0, host.y1, box.y0, box.y1)
    names = {('high', 'high'): 'upper right', ('low', 'high'): 'upper left', ('low', 'low'): 'lower left',
             ('high', 'low'): 'lower right', ('high', 'mid'): 'center right', ('low', 'mid'): 'center left',
             ('mid', 'low'): 'lower center', ('mid', 'high'): 'upper center', ('mid', 'mid'): 'center'}
    return names.get((horizontal, vertical), 'free')
