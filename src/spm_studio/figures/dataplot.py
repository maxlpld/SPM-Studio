"""Plots of data tables, as figure documents.

A plot is described by a small dictionary, the *plot description* (kept with its table, so the plot comes back as
it was), and is drawn with the shared figure look of SPM Studio.  The result is an ordinary figure document: the
Figure editor opens it, a figure preset restyles it, and it can be put on a page beside scans and other plots.

Plot description (every key is optional)::

    {"kind": "line",              # line | points | line+points | bars | errorbars | histogram
     "x": "Bias",                 # a column; "" = the row number
     "y": ["Current", "dI/dV"],   # one curve per column
     "yerr": "Error",             # errorbars: the column of ± errors
     "title": "", "xlabel": "", "ylabel": "",       # "" = from the column names and units
     "logx": false, "logy": false, "legend": true, "grid": false,
     "bins": 40,                  # histogram
     "fit": "",                   # "" or a key of datatable.FIT_MODELS: drawn over the first curve
     "smooth": 0,                 # > 1: moving average over this many points, drawn instead of the raw curve
     "width_mm": 120, "height_mm": 85}

Long curves are thinned for drawing only (:func:`spm_studio.core.datatable.decimate`): the table keeps every point.
"""
from __future__ import annotations

import numpy as np

from ..core import datatable

KINDS = (('line', 'Line'), ('points', 'Points'), ('line+points', 'Line and points'), ('bars', 'Bars'),
         ('errorbars', 'Error bars'), ('histogram', 'Histogram'))
DEFAULTS = {'kind': 'line', 'x': '', 'y': [], 'yerr': '', 'title': '', 'xlabel': '', 'ylabel': '', 'logx': False,
            'logy': False, 'legend': True, 'grid': False, 'bins': 40, 'fit': '', 'smooth': 0,
            'width_mm': 120.0, 'height_mm': 85.0}
LINE_POINTS = 20000        # per curve, in a document
SCATTER_POINTS = 20000
BAR_LIMIT = 400


def spec_of(table, spec=None) -> dict:
    """``spec`` completed and made valid for ``table`` (unknown columns dropped, a first sensible choice made)."""
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (spec or table.plot or {}).items() if k in DEFAULTS})
    numeric = table.numeric_names()
    if out['kind'] not in dict(KINDS):
        out['kind'] = 'line'
    if out['x'] and out['x'] not in numeric:
        out['x'] = ''
    out['y'] = [name for name in (out['y'] if isinstance(out['y'], list) else [out['y']]) if name in numeric]
    if not (spec or table.plot):                        # first time: first column against the others (up to four)
        if len(numeric) > 1:
            out['x'], out['y'] = numeric[0], numeric[1:5]
        else:
            out['y'] = numeric[:1]
    if out['yerr'] not in numeric:
        out['yerr'] = ''
    if out['fit'] not in datatable.FIT_MODELS:
        out['fit'] = ''
    out['bins'] = int(min(max(int(out['bins'] or 40), 2), 2000))
    out['smooth'] = int(min(max(int(out['smooth'] or 0), 0), 100001))
    out['width_mm'] = float(min(max(float(out['width_mm'] or 120.0), 30.0), 600.0))
    out['height_mm'] = float(min(max(float(out['height_mm'] or 85.0), 25.0), 600.0))
    return out


def _axis_label(table, names, given: str) -> str:
    if given:
        return given
    names = [n for n in names if n]
    if not names:
        return ''
    if len(names) == 1:
        return table.column(names[0]).label()
    units = {table.column(n).unit for n in names}
    return f'({units.pop()})' if len(units) == 1 and '' not in units else ''


def series_of(table, spec: dict) -> list:
    """The curves of the plot as ``(label, x, y, error)`` — finite points only, thinned when they are many."""
    out = []
    rows = table.rows
    x_all = table.column(spec['x']).numbers() if spec['x'] else np.arange(rows, dtype=float)
    error_all = table.column(spec['yerr']).numbers() if spec['yerr'] and spec['kind'] == 'errorbars' else None
    for name in spec['y']:
        y = table.column(name).numbers()
        good = np.isfinite(x_all) & np.isfinite(y)
        if spec['logx']:
            good &= x_all > 0
        if spec['logy']:
            good &= y > 0
        x, y = x_all[good], y[good]
        error = np.abs(error_all[good]) if error_all is not None else None
        if spec['smooth'] > 1 and spec['kind'] in ('line', 'line+points'):
            y = datatable.smooth(y, spec['smooth'])
        if spec['kind'] in ('line', 'line+points') and x.size > LINE_POINTS:
            x, y = datatable.decimate(x, y, LINE_POINTS)
        elif spec['kind'] in ('points', 'errorbars') and x.size > SCATTER_POINTS:
            step = int(np.ceil(x.size / SCATTER_POINTS))
            x, y = x[::step], y[::step]
            error = error[::step] if error is not None else None
        elif spec['kind'] == 'bars' and x.size > BAR_LIMIT:
            raise datatable.TableError(f'Bars are for up to {BAR_LIMIT} values; {name!r} has {x.size}. '
                                       'Use a line or a histogram.')
        out.append((name, x, y, error))
    return out


def figure(table, spec=None, plot_config=None, *, dpi=None):
    """The Matplotlib figure of the plot (drawn off screen; ``dpi`` sets how many pixels).  Returns
    ``(figure, messages)``."""
    import matplotlib
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from ..core.plots import PAPER, style_axes, style_rc
    spec = spec_of(table, spec)
    if not spec['y']:
        raise datatable.TableError('Choose at least one column of numbers to plot.')
    messages = []
    with matplotlib.rc_context(style_rc(plot_config)):
        fig = Figure(figsize=(spec['width_mm'] / 25.4, spec['height_mm'] / 25.4), layout='constrained',
                     **({'dpi': float(dpi)} if dpi else {}))
        FigureCanvasAgg(fig)
        ax = fig.add_subplot()
        kind = spec['kind']
        if kind == 'histogram':
            from ..core.palettes import default_colors
            colours = default_colors()
            pooled = [table.column(n).numbers() for n in spec['y']]
            finite = np.concatenate([v[np.isfinite(v)] for v in pooled]) if pooled else np.zeros(0)
            if not finite.size:
                raise datatable.TableError('There are no numbers to count in the chosen columns.')
            edges = np.histogram_bin_edges(finite, bins=spec['bins'])
            for k, (name, values) in enumerate(zip(spec['y'], pooled)):
                counts, _ = np.histogram(values[np.isfinite(values)], bins=edges)
                ax.stairs(counts, edges, fill=True, alpha=1.0 if len(pooled) == 1 else 0.55,
                          color=colours[k % len(colours)], label=name)
            ax.set_xlabel(_axis_label(table, spec['y'], spec['xlabel']))
            ax.set_ylabel(spec['ylabel'] or 'Count')
        else:
            curves = series_of(table, spec)
            if not any(x.size for _, x, _, _ in curves):
                raise datatable.TableError('The chosen columns have no finite points to plot.')
            width = 0.8
            if kind == 'bars':
                xs = np.unique(np.concatenate([x for _, x, _, _ in curves]))
                step = float(np.min(np.diff(xs))) if xs.size > 1 else 1.0
                width = 0.8 * step / max(len(curves), 1)
            for k, (name, x, y, error) in enumerate(curves):
                if kind == 'line':
                    ax.plot(x, y, label=name)
                elif kind == 'points':
                    ax.plot(x, y, linestyle='none', marker='o', label=name)
                elif kind == 'line+points':
                    ax.plot(x, y, marker='o', label=name)
                elif kind == 'bars':
                    ax.bar(x + (k - (len(curves) - 1) / 2.0) * width, y, width=width, label=name)
                elif kind == 'errorbars':
                    ax.errorbar(x, y, yerr=error, fmt='o', label=name)
                total = int(np.isfinite(table.column(name).numbers()).sum())
                if x.size < total and kind in ('line', 'line+points', 'points', 'errorbars') and \
                        not spec['logx'] and not spec['logy']:
                    messages.append(f'{name}: {total:,} points, drawn with {x.size:,} (the table keeps them all).')
            if spec['fit'] and curves and kind != 'bars':
                name, x, y, _ = curves[0]
                try:
                    result = datatable.fit(x, y, spec['fit'])
                    ax.plot(result['x'], result['y'], color=PAPER['accent'], linewidth=1.2,
                            label=f"{result['label']} fit")
                    messages.append(f'{name} — ' + datatable.describe_fit(result))
                except datatable.TableError as exc:
                    messages.append(f'Fit: {exc}')
            ax.set_xlabel(_axis_label(table, [spec['x']], spec['xlabel']) or ('Row' if not spec['x'] else ''))
            ax.set_ylabel(_axis_label(table, spec['y'], spec['ylabel']))
        if spec['title']:
            ax.set_title(spec['title'])
        style_axes(fig, plot_config)
        if kind != 'histogram':                      # after the shared look, which sets the ticks of linear axes
            if spec['logx']:
                ax.set_xscale('log')
            if spec['logy']:
                ax.set_yscale('log')
        if spec['grid']:
            ax.grid(True)
        handles, labels = ax.get_legend_handles_labels()
        if spec['legend'] and len(handles) > 1:
            ax.legend()
        fig.canvas.draw()
    return fig, messages


def build(table, spec=None, plot_config=None, *, name: str = '') -> tuple:
    """The plot as a figure document.  Returns ``(document, messages)``."""
    from . import capture
    fig, messages = figure(table, spec, plot_config)
    source = {'table': table.name, 'file': table.source, 'plot': spec_of(table, spec)}
    doc = capture.from_figure(fig, name or table.name, source=source)
    return doc, messages
