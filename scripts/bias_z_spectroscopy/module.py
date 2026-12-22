"""Bias-Z spectroscopy: parabola fits, contact potential, dissipation and amplitude study of OC M1 bias sweeps.

SPM Studio version of the offline page "Bias-Z · M1 offline analysis" (v4): same fits, same conversion, same
comparison. Reading, fits and calibration are in ``biasz_core.py``; this file draws and saves.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

import biasz_core as core
from spm_studio.core.plots import plot_style

# key: (name, symbol, unit on the axis, unit in the tables)
QUANTITIES = {
    'cpd': ('contact potential', r'$V_{CPD}$', 'V', 'V'),
    'top': ('maximum shift', r'$\Delta f_{max}$', 'Hz', 'Hz'),
    'width': ('parabola width', r'$\Delta V$', 'V', 'V'),
    'a': ('curvature', r'$a$', r'Hz/V$^2$', 'Hz/V^2'),
    'drive': ('excitation', r'$V_{exc}$', 'mV', 'mV'),
    'energy': ('dissipation', r'$E_{diss}$', 'meV/cycle', 'meV/cycle'),
    'rmse': ('fit error', 'RMSE', 'Hz', 'Hz'),
    'r2': ('R2', r'$R^2$', '', '1'),
}
MAIN = ('cpd', 'top', 'width', 'a', 'drive', 'energy')
STYLES = {'Forward': ('-', 'o', 'new'), 'Backward': ('--', 's', 'accent')}       # line, marker, shared colour
SIZES = {'Forward': 6.5, 'Backward': 4}                 # both stay visible where the two sweeps agree
HEIGHT_RAMP = ('#1f4e79', '#2a7f8c', '#5ba56b', '#e0a526')                      # low Δz dark → high Δz light


def number(value, digits=6):
    return f'{value:.{digits}g}' if value is not None and math.isfinite(value) else '-'


def cell(value):
    """Table value: empty for what does not exist (never an invented number)."""
    if value is None or isinstance(value, float) and not math.isfinite(value):
        return ''
    return value


def optional_number(text, label):
    text = str(text or '').strip().replace(',', '.')
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise ValueError(f'{label}: "{text}" is not a number (leave it empty for the automatic choice)')
    return value


# ------------------------------------------------------------------ analysis
def pick_channel(run, kind, wanted, ctx):
    names = list(dict.fromkeys(t['channel'] for t in run['traces'] if t['kind'] == kind))
    found = [n for n in names if wanted.casefold() in n.casefold()]
    if names and not found:
        ctx.log(f"{run['path']}: no {kind} channel contains \"{wanted}\". Available: {', '.join(names)}", 'warning')
    elif len(found) > 1:
        ctx.log(f"{run['path']}: channel used: {found[0]} (also available: {', '.join(found[1:])})")
    return found[0] if found else None


def analyse(run, p, ctx):
    """Selects the traces of the run and fits every frequency sweep."""
    wanted = core.DIRECTIONS if p['sweeps'] == 'both' else (p['sweeps'].capitalize(),)
    channels = {kind: pick_channel(run, kind, p[option], ctx)
                for kind, option in (('df', 'frequency_channel'), ('exc', 'excitation_channel'))}
    selected = sorted((t for t in run['traces'] if t['direction'] in wanted and t['channel'] == channels[t['kind']]),
                      key=lambda t: t['z'])
    run['sweeps'] = [t for t in selected if t['kind'] == 'df']
    run['excitation'] = [t for t in selected if t['kind'] == 'exc' and t['x'].size]
    run['heights'] = sorted({t['z'] for t in selected})
    for t in run['sweeps']:
        t['fit'] = core.fit_parabola(t['x'], t['y'], p['half_window_mv'] / 1000, p['width_drop_hz'])
    if any('reconstructed' in t['axis'] for t in selected):
        ctx.log(f"{run['path']}: the bias axis was reconstructed when the run was saved", 'warning')


def quality(run) -> dict:
    fits = [t['fit'] for t in run['sweeps'] if t['fit']['ok']]
    values = lambda key: np.array([f[key] for f in fits if math.isfinite(f[key])])
    r2, rmse, n = values('r2'), values('rmse'), values('n')
    of = lambda function, v: float(function(v)) if v.size else math.nan
    return {'fitted': len(fits), 'sweeps': len(run['sweeps']), 'extrapolated': sum(f['extrapolated'] for f in fits),
            'r2': of(np.median, r2), 'r2_worst': of(np.min, r2), 'rmse': of(np.median, rmse),
            'rmse_worst': of(np.max, rmse), 'n': of(np.median, n), 'n_worst': of(np.min, n)}


def report(run, ctx):
    q, cal = run['quality'], run['calibration']
    ctx.log(f"{run['path']}: A = {number(cal['A'])} nm ({cal['A_source']}), {run['saved']}/{run['expected']} heights, "
            f"{q['fitted']}/{q['sweeps']} sweeps fitted, R2 median {number(q['r2'], 4)} (worst "
            f"{number(q['r2_worst'], 4)}), RMSE median {number(q['rmse'], 3)} Hz (worst {number(q['rmse_worst'], 3)} Hz)")
    for t in run['sweeps']:
        if not t['fit']['ok']:
            ctx.log(f"  {number(t['z'])} nm {t['direction'].lower()}: not fitted ({t['fit']['status']})", 'warning')
    if q['extrapolated']:
        ctx.log(f"  {q['extrapolated']} widths reach outside the fitted window (open symbols): raise the fit "
                'half-width or lower the drop')
    if run['excitation']:
        if cal['E0']:
            ctx.log(f"  energy: U0 = {number(cal['U0'])} mV, E0 = {number(cal['E0'])} meV/cycle, "
                    f"k = {number(cal['k'])} N/m, Q = {number(cal['Q'])}")
        elif cal['notes']:
            ctx.log('  excitation shown in mV only: ' + '; '.join(cal['notes']))
        saved = core.positive(run['reference'].get('drive_mV'))
        if saved and not cal['U0']:
            ctx.log(f'  this run holds a drive of {number(saved)} mV measured before it: if that was the free '
                    f'oscillation, choose "{core.SAVED_DRIVE}"')
    else:
        ctx.log('  no OC M1 excitation in this selection')


# ------------------------------------------------------------------ drawing
def height_colours(run):
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    z = run['heights']
    low, high = z[0], z[-1]
    cmap = LinearSegmentedColormap.from_list('heights', HEIGHT_RAMP)
    norm = Normalize(low, high if high > low else low + 1)
    return cmap, norm


def height_bar(fig, axes, run, cmap, norm):
    """Colour scale of the heights (nothing to show for a single height)."""
    if len(run['heights']) < 2:
        return
    from matplotlib.cm import ScalarMappable
    bar = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), ax=axes, pad=0.02, aspect=30)
    bar.set_label(r'$\Delta z$ (nm)')


def key_lines(ax, entries):
    """Grey legend entries telling the line types apart (the colour is the height)."""
    for label, style in entries:
        ax.plot([], [], **{'color': '#444444', 'ls': '-', 'lw': 1.4, **style}, label=label)


def directions_of(traces):
    return [d for d in core.DIRECTIONS if any(t['direction'] == d for t in traces)]


def heading(run, text):
    amplitude = run['calibration']['A']
    return text + (f' · A = {number(amplitude, 4)} nm' if amplitude else '') + \
        (' · SIMULATION' if run['simulated'] else '')


def draw_sweeps(ax, run, cmap, norm, zoom):
    dark = '#444444'
    for t in run['sweeps']:
        f, x, y = t['fit'], t['x'], t['y']
        colour, ls = cmap(norm(t['z'])), STYLES[t['direction']][0]
        if zoom and 'peak' in f:
            near = np.abs(x - f['peak']) <= max(f.get('half', 0) * 1.25, 0.03)
            x, y = x[near], y[near]
        ax.plot(x, y, color=colour, ls=ls, lw=0.9, alpha=0.45)
        if f['ok']:
            u = np.linspace(f['peak'] - f['half'], f['peak'] + f['half'], 101)
            ax.plot(u, core.parabola(f, u), color=colour, ls=ls, lw=2)
    fitted = [t['fit'] for t in run['sweeps'] if 'peak' in t['fit']]
    ax.plot([f['peak'] for f in fitted], [f['raw'] for f in fitted], ls='none', marker='x', ms=4, mew=1, color=dark)
    entries = [('Measured', {'lw': 0.9, 'alpha': 0.45}), ('Fit', {'lw': 2}),
               ('Measured maximum', {'ls': 'none', 'marker': 'x', 'ms': 4})]
    if len(directions_of(run['sweeps'])) == 2:
        entries += [('Forward', {}), ('Backward', {'ls': '--'})]
    key_lines(ax, entries)
    ax.set(xlabel=r'$V_{bias}$ (V)', ylabel=r'$\Delta f$ (Hz)', title=heading(run, 'Sweeps and fits'))
    ax.legend(loc='lower center', fontsize='x-small', ncols=2)


def draw_residuals(ax, run, cmap, norm):
    for t in run['sweeps']:
        if t['fit']['ok']:
            ax.plot(t['fit']['x_fit'], t['fit']['residual'], color=cmap(norm(t['z'])), lw=0.9, alpha=0.8,
                    ls=STYLES[t['direction']][0])
    ax.axhline(0, color='#444444', lw=0.8, ls=':')
    ax.set(xlabel=r'$V_{bias}$ (V)', ylabel='Measured - fit (Hz)', title='Residuals')


def draw_trend(ax, run, key, col, title):
    """One fitted quantity against the height; a sweep without a fit leaves a gap in the line."""
    _name, symbol, unit, _ = QUANTITIES[key]
    open_x, open_y = [], []
    for direction in directions_of(run['sweeps']):
        ls, marker, colour = STYLES[direction]
        own = [t for t in run['sweeps'] if t['direction'] == direction]
        values = [t['fit'][key] if t['fit']['ok'] else math.nan for t in own]
        ax.plot([t['z'] for t in own], values, ls=ls, marker=marker, color=col[colour], lw=1.2, ms=SIZES[direction],
                label=direction)
        if key == 'width':
            open_x += [t['z'] for t in own if t['fit'].get('extrapolated')]
            open_y += [t['fit']['width'] for t in own if t['fit'].get('extrapolated')]
    if open_x:
        ax.plot(open_x, open_y, ls='none', marker='o', ms=2.4, color='white', zorder=5)
        key_lines(ax, [('Extrapolated', {'ls': 'none', 'marker': 'o', 'ms': 4.5, 'mfc': 'white'})])
    ax.set(xlabel=r'$\Delta z$ (nm)', ylabel=f'{symbol} ({unit})', title=title)
    if key in ('cpd', 'width') and ax.get_legend_handles_labels()[0]:
        ax.legend(loc='best', fontsize='x-small')


def fits_figure(ctx, run, name, p):
    col, style = ctx.colors(), ctx.plot_config or {}
    with plot_style(ctx.plot_config) as plt:
        fig, axes = plt.subplots(2, 3, figsize=(style.get('figure_width_in', 7) * 1.75,
                                                style.get('figure_height_in', 4.4) * 1.65),
                                 width_ratios=(1.35, 1, 1))
        fig.set_layout_engine('constrained', w_pad=0.09, wspace=0.02)       # the bar label stays clear of panel b
        cmap, norm = height_colours(run)
        draw_sweeps(axes[0, 0], run, cmap, norm, p['zoom_to_peaks'])
        draw_residuals(axes[1, 0], run, cmap, norm)
        draw_trend(axes[0, 1], run, 'cpd', col, 'Contact potential')
        draw_trend(axes[0, 2], run, 'top', col, 'Maximum shift')
        draw_trend(axes[1, 1], run, 'width', col, f"Width {number(p['width_drop_hz'])} Hz below the maximum")
        draw_trend(axes[1, 2], run, 'rmse', col, 'Fit error')
        for ax in axes[:, 0]:
            height_bar(fig, ax, run, cmap, norm)
        ctx.save_figure(fig, name)
        plt.close(fig)


def dissipation_figure(ctx, run, name, total):
    style = ctx.plot_config or {}
    calibrated = bool(run['calibration']['E0'])
    with plot_style(ctx.plot_config) as plt:
        fig, axes = plt.subplots(1, 1 + calibrated, squeeze=False, figsize=(
            style.get('figure_width_in', 7) * (1.6 if calibrated else 1), style.get('figure_height_in', 4.4)))
        cmap, norm = height_colours(run)
        for t in run['excitation']:
            drawing = dict(color=cmap(norm(t['z'])), ls=STYLES[t['direction']][0], lw=1.3)
            axes[0, 0].plot(t['x'], t['y'], **drawing)
            if calibrated:
                axes[0, 1].plot(t['x'], core.energy(run, t['y'], total), **drawing)
        axes[0, 0].set(ylabel=r'$V_{exc}$ (mV)', title=heading(run, 'Measured excitation'))
        if calibrated:
            axes[0, 1].axhline(0, color='#444444', lw=0.8, ls=':')
            axes[0, 1].set(ylabel=(r'$E_{total}$' if total else r'$E_{diss}$') + ' (meV/cycle)',
                           title='Total energy per cycle' if total else 'Energy lost to the surface per cycle')
        for ax in axes[0]:
            ax.set_xlabel(r'$V_{bias}$ (V)')
        if len(directions_of(run['excitation'])) == 2:
            key_lines(axes[0, 0], [('Forward', {}), ('Backward', {'ls': '--'})])
            axes[0, 0].legend(loc='best', fontsize='x-small')
        height_bar(fig, list(axes[0]), run, cmap, norm)
        ctx.save_figure(fig, name)
        plt.close(fig)


def check_figure(ctx, run, name, height):
    """One sweep in detail; without a height, the first that failed, else the one with the largest error."""
    sweeps = [t for t in run['sweeps'] if t['x'].size]
    if height is not None:
        shown = [t for t in sweeps if abs(t['z'] - height) <= core.MATCH_NM]
        if not shown:
            ctx.log(f"{run['path']}: no sweep at {number(height)} nm for the fit check. Heights: "
                    + ', '.join(number(z) for z in run['heights']), 'warning')
    else:
        failed = [t for t in sweeps if not t['fit']['ok']]
        shown = failed[:1] or sorted(sweeps, key=lambda t: -t['fit']['rmse'])[:1]
    if not shown:
        return
    col, style = ctx.colors(), ctx.plot_config or {}
    with plot_style(ctx.plot_config) as plt:
        fig, axes = plt.subplots(1, 2, figsize=(style.get('figure_width_in', 7) * 1.6,
                                                style.get('figure_height_in', 4.4)))
        for t in shown:
            f, (ls, marker, colour) = t['fit'], STYLES[t['direction']]
            near = np.abs(t['x'] - f['peak']) <= max(0.02, f.get('half', 0) * 1.12)
            axes[0].plot(t['x'][near], t['y'][near], ls='none', marker=marker, ms=3, color=col[colour], alpha=0.6,
                         label=f"{t['direction']}, measured")
            if f['ok']:
                u = np.linspace(f['peak'] - f['half'], f['peak'] + f['half'], 201)
                axes[0].plot(u, core.parabola(f, u), ls=ls, color=col[colour], lw=1.8,
                             label=f"{t['direction']}, fit ($R^2$ = {f['r2']:.4f})")
                axes[1].plot(f['x_fit'], f['residual'], ls=ls, marker=marker, ms=3, lw=0.9, color=col[colour],
                             label=t['direction'])
            else:
                ctx.log(f"Fit check: {number(t['z'])} nm {t['direction'].lower()} has no fit ({f['status']})")
        axes[1].axhline(0, color='#444444', lw=0.8, ls=':')
        axes[0].set(xlabel=r'$V_{bias}$ (V)', ylabel=r'$\Delta f$ (Hz)',
                    title=heading(run, rf"$\Delta z$ = {number(shown[0]['z'], 4)} nm"))
        axes[1].set(xlabel=r'$V_{bias}$ (V)', ylabel='Measured - fit (Hz)', title='Residual')
        axes[0].legend(loc='best', fontsize='x-small')
        ctx.save_figure(fig, name)
        plt.close(fig)


# ------------------------------------------------------------------ amplitude study
def study_height(runs, wanted):
    if wanted is not None:
        return wanted
    counts: dict[float, set] = {}
    for run in runs:
        for t in run['sweeps'] + run['excitation']:
            counts.setdefault(round(t['z'], 6), set()).add(run['key'])
    return min(counts, key=lambda z: (-len(counts[z]), z)) if counts else None


def study_value(run, direction, key, z, p):
    """``(value, height used, status)`` of one run and sweep direction; value ``None`` when it is left out."""
    if not run['calibration']['A']:
        return None, None, 'amplitude unknown'
    traces = run['excitation'] if key in ('drive', 'energy') else run['sweeps']
    near = [t for t in traces if t['direction'] == direction and abs(t['z'] - z) <= core.MATCH_NM + 1e-9]
    if not near:
        return None, None, 'height not measured'
    trace = min(near, key=lambda t: abs(t['z'] - z))
    if key in ('drive', 'energy'):
        drive = core.value_at(trace, p['study_bias_v'])
        if drive is None:
            return None, trace['z'], 'bias outside the sweep'
        if key == 'drive':
            return drive, trace['z'], 'included'
        value = core.energy(run, drive, p['energy'].startswith('total'))
        return (None, trace['z'], 'energy not calibrated') if value is None else (float(value), trace['z'], 'included')
    fit = trace['fit']
    if not fit['ok']:
        return None, trace['z'], fit['status']
    if key == 'width' and fit['extrapolated'] and p['exclude_extrapolated']:
        return None, trace['z'], 'width extrapolated'
    value = fit[key] if math.isfinite(fit[key]) else None
    return value, trace['z'], 'included' + ('' if fit['status'] == 'OK' else f" ({fit['status']})")


def amplitude_study(ctx, runs, name, p):
    """Compares the runs at one height. Returns the rows of the two tables."""
    z = study_height(runs, optional_number(p['study_height_nm'], 'Amplitude study, height'))
    if z is None:
        return [], []
    keys = MAIN if p['study_quantity'] == 'all' else \
        [k for k, q in QUANTITIES.items() if q[0] == p['study_quantity']]
    directions = [d for d in core.DIRECTIONS if any(d in directions_of(r['sweeps'] + r['excitation']) for r in runs)]
    mode = 'simulation' if runs[0]['simulated'] else 'measurement'
    points, statistics, panels = [], [], {}
    for key in keys:
        unit = QUANTITIES[key][3]
        label = QUANTITIES[key][0] + (' (total)' if key == 'energy' and p['energy'].startswith('total') else '')
        bias = p['study_bias_v'] if key in ('drive', 'energy') else ''
        for direction in directions:
            x, y = [], []
            for run in runs:
                value, used, status = study_value(run, direction, key, z, p)
                points.append([run['path'], mode, cell(run['calibration']['A']), run['calibration']['A_source'], direction,
                               label, unit, z, cell(used), bias, cell(value), status])
                if value is not None:
                    x.append(run['calibration']['A'])
                    y.append(value)
            s = core.statistics(x, y)
            statistics.append([label, unit, mode, direction, z, bias, s['n'], cell(s['mean']), cell(s['sd']),
                               cell(s['slope']), cell(s['r2'])])
            if not x and key not in panels and direction == directions[-1]:
                ctx.log(f'  {label}: no run gives a value at this height')
            if x:
                panels.setdefault(key, []).append((direction, np.array(x), np.array(y), s))
    used = len({row[0] for row in points if row[10] != ''})
    levels = len({round(row[2], 9) for row in points if row[10] != ''})
    ctx.log(f'Amplitude study at {number(z)} nm ({mode}): {used} of {len(runs)} runs, {levels} different amplitudes'
            + ('' if levels > 1 else '; another amplitude is needed for a trend'))
    if used < len(runs):
        ctx.log('  the runs left out, with the reason, are in the table amplitude_study')
    if panels:
        draw_study(ctx, panels, name, z, p, mode == 'simulation')
    return points, statistics


def draw_study(ctx, panels, name, z, p, simulated):
    col, style = ctx.colors(), ctx.plot_config or {}
    columns = min(3, len(panels)) if len(panels) != 4 else 2
    rows = math.ceil(len(panels) / columns)
    with plot_style(ctx.plot_config) as plt:
        fig, axes = plt.subplots(rows, columns, squeeze=False, figsize=(
            style.get('figure_width_in', 7) * (0.35 + 0.45 * columns) if columns > 1 else
            style.get('figure_width_in', 7), style.get('figure_height_in', 4.4) * (0.22 + 0.72 * rows if rows > 1 else 1)))
        for ax in axes.flat[len(panels):]:
            ax.set_visible(False)
        for i, (ax, (key, series)) in enumerate(zip(axes.flat, panels.items())):
            title, symbol, unit, _ = QUANTITIES[key]
            total = key == 'energy' and p['energy'].startswith('total')
            for direction, x, y, s in series:
                ls, marker, colour = STYLES[direction]
                ax.plot(x, y, ls='none', marker=marker, ms=SIZES[direction], color=col[colour], label=direction)
                if math.isfinite(s['slope']):
                    ends = np.array([x.min(), x.max()])
                    ax.plot(ends, s['mean'] + s['slope'] * (ends - s['mean_x']), ls=ls, lw=1.2, color=col[colour])
            where = rf", $V_{{bias}}$ = {number(p['study_bias_v'], 4)} V" if key in ('drive', 'energy') else ''
            title = title[0].upper() + title[1:]
            ax.set(xlabel='A (nm)', ylabel=(r'$E_{total}$' if total else symbol) + (f' ({unit})' if unit else ''),
                   title=(title if i or len(panels) == 1 and where else title + rf' · $\Delta z$ = {number(z, 4)} nm')
                   + where + (' · SIMULATION' if simulated and not i else ''))
            ax.margins(0.1)
            if not i:
                ax.legend(loc='best', fontsize='x-small')
        ctx.save_figure(fig, name)
        plt.close(fig)


# ------------------------------------------------------------------ tables
def fit_rows(run):
    keys = ('cpd', 'top', 'width', 'a', 'b', 'c', 'rmse', 'mae', 'worst', 'sigma', 'sse', 'r2', 'adjusted_r2')
    for t in run['sweeps']:
        f = t['fit']
        yield [run['path'], cell(run['calibration']['A']), t['index'], t['z'], t['direction'], cell(f.get('peak')),
               cell(f.get('raw')), 1000 * f['half'] if 'half' in f else '', f.get('n', ''),
               *(cell(f.get(k)) for k in keys), f['status']]


FIT_COLUMNS = ['run', 'amplitude_nm', 'height_index', 'z_nm', 'direction', 'measured_peak_V', 'measured_peak_Hz',
               'half_window_mV', 'samples', 'cpd_V', 'df_max_Hz', 'width_V', 'a_Hz_per_V2', 'b_Hz_per_V', 'c_Hz',
               'rmse_Hz', 'mae_Hz', 'max_abs_residual_Hz', 'residual_sd_Hz', 'sse_Hz2', 'r2', 'adjusted_r2', 'status']


def run_row(run):
    q, cal = run['quality'], run['calibration']
    drive = core.drive_range(run) or ('', '')
    return [run['path'], run['session'], 'simulation' if run['simulated'] else 'measurement', cell(cal['A']),
            cal['A_source'], cell(run['median_nm']), run['saved'], run['expected'], q['fitted'], q['sweeps'],
            q['extrapolated'], cell(q['r2']), cell(q['r2_worst']), cell(q['rmse']), cell(q['rmse_worst']),
            cell(q['n']), cell(q['n_worst']), *drive, cal['k'], cell(cal['Q']), cell(cal['U0']), cell(cal['E0_free']),
            'yes' if cal['E0'] else 'no', '; '.join(cal['notes'])]


RUN_COLUMNS = ['run', 'session', 'kind', 'amplitude_nm', 'amplitude_source', 'measured_D1_median_nm', 'heights_saved',
               'heights_planned', 'sweeps_fitted', 'sweeps', 'widths_extrapolated', 'r2_median', 'r2_worst',
               'rmse_median_Hz', 'rmse_worst_Hz', 'samples_median', 'samples_fewest', 'excitation_min_mV',
               'excitation_max_mV', 'stiffness_N_per_m', 'quality_factor', 'free_drive_mV',
               'free_loss_meV_per_cycle', 'energy_calibrated', 'calibration_notes']


def curve_rows(run):
    for t in run['sweeps']:
        f = t['fit']
        inside = np.abs(t['x'] - f['peak']) <= f['half'] + 2e-7 if 'half' in f else np.zeros(t['x'].size, bool)
        for x, y, i in zip(t['x'].tolist(), t['y'].tolist(), inside.tolist()):
            fitted = float(core.parabola(f, x)) if i and f['ok'] else None
            yield [run['path'], t['index'], t['z'], t['direction'], x, y, int(i), cell(fitted),
                   '' if fitted is None else y - fitted]


def dissipation_rows(run, total):
    for t in run['excitation']:
        e = core.energy(run, t['y'], total)
        for i, (x, y) in enumerate(zip(t['x'].tolist(), t['y'].tolist())):
            yield [run['path'], cell(run['calibration']['A']), t['index'], t['z'], t['direction'], x, y,
                   '' if e is None else float(e[i])]


def file_labels(runs):
    """Short, different names for the figures of each run: ``2nm_session``; nothing for a single run."""
    if len(runs) == 1:
        return ['']
    from spm_studio.core.script_output import clean
    out = []
    for run in runs:
        amplitude = run['calibration']['A']
        base = '_'.join(x for x in (f'{amplitude:.4g}nm'.replace('.', 'p') if amplitude else '',
                                    clean(run['session'])[:50]) if x)
        label, n = base, 2
        while f'{label}_' in out:
            label, n = f'{base}_run{n}', n + 1
        out.append(f'{label}_')
    return out


# ------------------------------------------------------------------ run
def run(ctx):
    p = ctx.parameters
    source = str(p['run_zip']).strip() or str(p['runs_folder']).strip()
    if not source:
        raise ValueError('Choose the folder of the runs (or one run ZIP) in Measurements.')
    if str(p['run_zip']).strip() and not Path(source).expanduser().is_file():
        raise ValueError(f'The run ZIP {source} does not exist. Empty the field to use the folder.')
    ctx.progress(2, 'Looking for runs')
    runs, skipped, duplicates = core.load_runs(source, lambda f, name: ctx.progress(2 + 38 * f, f'Reading {name}'))
    for text in skipped:
        ctx.log(f'Skipped {text}', 'warning')
    if duplicates:
        ctx.log(f'{duplicates} runs found twice, counted once')
    if not runs:
        raise ValueError(f'No Bias-Z run in {source}: a run is a folder or a ZIP with analysis.json or '
                         'spectra_long.csv.' + (' Skipped: ' + '; '.join(skipped[:3]) if skipped else ''))
    wanted = str(p['only_runs']).strip().casefold()
    chosen = [r for r in runs if wanted in f"{r['path']} {r['session']}".casefold()]
    if not chosen:
        raise ValueError(f"No run contains \"{p['only_runs']}\". Runs: " + ', '.join(r['path'] for r in runs))
    runs, typed = chosen, core.overrides_for(chosen, p['values_per_run'])
    measured = [r for r in runs if not r['simulated']]
    total = p['energy'].startswith('total')
    for r in runs:
        analyse(r, p, ctx)
        # the options describe the instrument: simulated runs next to measured ones keep their own saved values
        own = measured if measured else runs
        r['calibration'] = core.calibrate(r, p, typed.get(r['key'], {}), alone=len(own) == 1,
                                          use_options=not (r['simulated'] and measured))
        r['quality'] = quality(r)
    empty = [r for r in runs if not r['sweeps'] and not r['excitation']]
    for r in empty:
        ctx.log(f"{r['path']}: nothing to show with these sweeps and channels", 'warning')
    runs = sorted((r for r in runs if r not in empty), key=lambda r: (r['calibration']['A'] or math.inf, r['path']))
    if not runs:
        raise ValueError('No sweep left with these sweeps and channels.')
    height = optional_number(p['check_height_nm'], 'Fit check at')
    for i, (r, label) in enumerate(zip(runs, file_labels(runs))):
        ctx.progress(40 + 45 * i / len(runs), f"Drawing {r['path']}")
        report(r, ctx)
        if any(t['x'].size for t in r['sweeps']):
            fits_figure(ctx, r, label + 'fits', p)
            if p['save_fit_check']:
                check_figure(ctx, r, label + 'fit_check', height)
        if r['excitation']:
            dissipation_figure(ctx, r, label + ('dissipation' if r['calibration']['E0'] else 'excitation'), total)

    ctx.progress(86, 'Amplitude study')
    points, statistics = [], []
    for simulated, name in ((False, 'amplitude_study'), (True, 'amplitude_study_simulation')):
        group = [r for r in runs if r['simulated'] == simulated]
        if len(group) > 1 and p['study_quantity'] != 'none':
            a, b = amplitude_study(ctx, group, name, p)
            points += a
            statistics += b

    ctx.progress(92, 'Saving the tables')
    ctx.save_table('runs', RUN_COLUMNS, [run_row(r) for r in runs], 'Runs')
    ctx.result_table(['Run', 'A (nm)', 'Fitted', 'R2 median', 'Worst RMSE (Hz)', 'Free drive (mV)', 'Free loss (meV)'],
                     [[r['path'], cell(r['calibration']['A']), f"{r['quality']['fitted']}/{r['quality']['sweeps']}",
                       cell(r['quality']['r2']), cell(r['quality']['rmse_worst']), cell(r['calibration']['U0']),
                       cell(r['calibration']['E0_free'])] for r in runs], 'Runs')
    ctx.save_table('fits', FIT_COLUMNS, [row for r in runs for row in fit_rows(r)], 'Fits by height')
    rows = [row for r in runs for row in dissipation_rows(r, total)]
    if rows:
        kind = 'total' if total else 'excess'
        ctx.save_table('dissipation', ['run', 'amplitude_nm', 'height_index', 'z_nm', 'direction', 'bias_V',
                                       'excitation_mV', f'{kind}_energy_meV_per_cycle'], rows, 'Dissipation')
    if points:
        ctx.save_table('amplitude_study', ['run', 'kind', 'amplitude_nm', 'amplitude_source', 'direction', 'quantity',
                                           'unit', 'z_nm', 'z_used_nm', 'bias_V', 'value', 'status'], points,
                       'Amplitude study')
        ctx.save_table('amplitude_statistics', ['quantity', 'unit', 'kind', 'direction', 'z_nm', 'bias_V', 'runs',
                                                'mean', 'sample_sd', 'slope_per_nm', 'r2'], statistics,
                       'Amplitude study, statistics')
    if p['save_curves']:
        ctx.save_table('curves', ['run', 'height_index', 'z_nm', 'direction', 'bias_V', 'df_Hz', 'in_window', 'fit_Hz',
                                  'residual_Hz'], [row for r in runs for row in curve_rows(r)], 'Curves')
    ctx.progress(100, f"{len(runs)} run{'s' if len(runs) != 1 else ''} analysed")
