"""v1.5.3: one figure with every scan used (1, 2, 2×2, … panels) and the final calibration below.

Each panel: the scan exactly as recorded (never resized), its title (file, scan angle, slow direction,
trace), the lattice arrows a and b measured on it, the row used for the calibration (along the scan X axis)
and the constant that this scan alone gives. Below the panels: the final X and Y calibration.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

import calibration_core as cc

# The drawing helpers of module.py (make_decorator, _mix, matplotlib_overlay), handed over by module.py itself
# (v1.5.7): never "import module", which could pick another file named module.py on some installations.
HOST = None
VERSION = ''


def _layout(n):
    cols = 1 if n == 1 else 2 if n <= 4 else 3
    return math.ceil(n / cols), cols


def _cmap(ctx):
    import matplotlib
    from matplotlib.colors import ListedColormap
    try:
        from spm_studio.core import display, script_figures as figures
        cfg = getattr(ctx, 'plot_config', None) or {'schema_version': 1}
        style = figures.scan_display_style(cfg, ctx.channel, colormap_override=ctx.parameters.get('scan_colormap', ''))
        lut = np.asarray(display.lut(style.colormap), float) / 255.
        return ListedColormap(lut), style
    except Exception:
        return matplotlib.colormaps['gray'], None


def _limits(data, style):
    finite = data[np.isfinite(data)]
    if not finite.size:
        return 0., 1.
    lo, hi = (1., 99.)
    if style is not None and str(getattr(style, 'range_mode', 'percentile')) == 'percentile':
        lo, hi = float(style.low), float(style.high)
    vmin, vmax = np.percentile(finite, [lo, hi])
    return (float(vmin), float(vmax)) if vmax > vmin else (float(finite.min()), float(finite.max()) + 1e-12)


def _scan_title(s, max_chars=28):
    """Short panel title: file name (shortened in the middle when long) · angle · up/down (· backward)."""
    name = Path(str(s.extra.get('path') or s.name)).stem
    tail = f' · {s.angle_deg:g}°' + (f' {s.slow_direction}' if s.slow_direction else '') + \
        (' · bwd' if s.trace == 'backward' else '')
    room = max(8, max_chars - len(tail))
    if len(name) > room:
        keep = room - 1
        name = name[:(keep + 1) // 2] + '…' + name[len(name) - keep // 2:]
    return name + tail


def _per_scan_value(s, ref, fit, fallback):
    """(axis, row label, measured nm, theory nm, old constant, new constant from this scan) or None."""
    axis = cc.axis_label(s)
    if not axis:
        return None
    cx_old, cy_old = s.cx_old or fallback[0], s.cy_old or fallback[1]
    lab, (vec, theory) = cc.axis_row(s, cc._assign(s, ref, (fit.cx / cx_old, fit.cy / cy_old)))
    vx, vy = vec[0] * 1e-9 / cx_old, vec[1] * 1e-9 / cy_old
    L2 = (theory * 1e-9) ** 2
    if axis == 'X':
        q = (L2 - vy * vy * fit.cy ** 2) / max(vx * vx, 1e-30)
        old = cx_old
    else:
        q = (L2 - vx * vx * fit.cx ** 2) / max(vy * vy, 1e-30)
        old = cy_old
    new = math.sqrt(q) if q > 0 else float('nan')
    name = {'d_short': 'diagonal', 'd_long': 'diagonal'}.get(lab, lab)
    return axis, name, float(np.linalg.norm(vec)), float(theory), old, new, vec


def _fixed(value):
    """Two significant digits, never in scientific notation (0.0067, 0.000023)."""
    if not value or not math.isfinite(value):
        return '0'
    decimals = max(0, 1 - int(math.floor(math.log10(abs(value)))))
    return f'{value:.{decimals}f}'


def _panel(ctx, s, fit, ref, fallback, relative, index, folder, log, spec_only=False):
    """One scan exported exactly like the usual scan export (Export-panel renderer: colorbar, scale bar, fonts),
    with the lattice arrows old (pale, dashed) → new (full colour) and the two legends old → new."""
    m = HOST
    from spm_studio.core import script_figures as figures
    p = ctx.parameters
    ca = str(p.get('vector_a_color', '#16d8f5'))
    cb = str(p.get('vector_b_color', '#fbb748'))
    ccal = str(p.get('calibration_color', '#7ee081'))
    old_c = (m._mix(ca, '#ffffff', .55), m._mix(cb, '#ffffff', .55))
    new_c = (ca, cb)
    pale = m._mix(ccal, '#ffffff', .55)
    w, h = s.size_nm
    new_basis, _matrix = cc.corrected_basis_image(s, fit, fallback)
    a0, b0, g0 = cc.cell_parameters(s.basis_image_nm)
    a1, b1, g1 = cc.cell_parameters(new_basis)
    n_cells = max(1, int(round(.2 * min(w, h) / max(a1, b1, 1e-9))))
    rows = [('a', f'{a0 * 10:.3f} Å', f'{a1 * 10:.3f} Å', old_c[0], new_c[0]),
            ('b', f'{b0 * 10:.3f} Å', f'{b1 * 10:.3f} Å', old_c[1], new_c[1]),
            ('γ', f'{g0:.1f}°', f'{g1:.1f}°', '#d8d8d8', '#ffffff')]
    if n_cells > 1:
        rows.append(('arrows', '', f'{n_cells} × a,  {n_cells} × b', '#d8d8d8', '#f2f2f2'))
    scale = 1 if relative else 1e9
    unit = '' if relative else ' nm/V'
    info = _per_scan_value(s, ref, fit, fallback)
    segment = None
    if info is None:
        cal_rows = [('not used', '', f'scan angle {s.angle_deg:g}° (not 0°/90°)', pale, '#d8d8d8')]
    else:
        axis, name, meas, theory, old, new, vec = info
        cal_rows = [(axis, f'{old * scale:.4g}', f'{new * scale:.4g}{unit}', pale, ccal),
                    (f'{name} ∥ X', f'{meas * 10:.3f} Å', f'{theory * 10:.3f} Å', pale, ccal)]
        img = cc.rotation(s.angle_deg).T @ np.asarray(vec, float)
        if img[0] < 0:
            img = -img
        # v1.5.6: the bar is as long as possible (whole number of rows) while staying inside the scan
        u = img / max(np.linalg.norm(img), 1e-12)
        y_off = -.22 * h
        half_x = .46 * w / max(abs(u[0]), 1e-9)
        half_y = (.46 * h - abs(y_off)) / max(abs(u[1]), 1e-9)
        n_rows = max(1, int(2 * min(half_x, half_y) / max(np.linalg.norm(img), 1e-12)))
        v = img * n_rows
        segment = ((-v[0] / 2, -v[1] / 2 + y_off), (v[0], v[1]))
        cal_rows.append(('bar', '', f'{n_rows} × {name}', pale, '#f2f2f2'))
    corners = (str(p.get('lattice_legend_corner', 'bottom_left')), str(p.get('calibration_legend_corner', 'top_left')))
    if corners[0] == corners[1]:
        corners = (corners[0], 'top_right' if corners[0] != 'top_right' else 'top_left')
    old_vec = np.asarray(s.basis_image_nm) * n_cells
    new_vec = new_basis * n_cells
    decorate = m.make_decorator(old_vec, new_vec, (w, h), rows, cal_rows, {'old': old_c, 'new': new_c}, corners,
                                segment=segment, segment_color=ccal)
    if spec_only:
        return {'decorate': decorate, 'data': np.asarray(s.extra.get('display', ctx.data), float), 'size_nm': (w, h),
                'title': _scan_title(s), 'path': s.extra.get('path') or ctx.scan_path,
                'fallback': (old_vec, new_vec, rows, cal_rows, {'old': old_c, 'new': new_c}, corners, segment, ccal)}
    cfg = getattr(ctx, 'plot_config', None) or {'schema_version': 1}
    style = figures.scan_display_style(cfg, ctx.channel, colormap_override=p.get('scan_colormap', ''))
    title = figures.colorbar_title(cfg, ctx.channel, '')
    data = np.asarray(s.extra.get('display', ctx.data), float)
    base = folder / f'scan_{index:02d}_{Path(str(s.extra.get("path") or s.name)).stem}_{s.trace}'
    formats = tuple(dict.fromkeys(('png',) + tuple(getattr(ctx, 'plot_formats', None) or ('svg',))))
    try:
        written = figures.export_scan_figure(base, scan_path=s.extra.get('path') or ctx.scan_path, data=data,
                                             size_nm=(w, h), channel=ctx.channel, unit=ctx.unit, plot_config=cfg,
                                             formats=formats, style=style, decorate=decorate, title=title,
                                             figure_title=_scan_title(s))
        written = [Path(x) for x in written if x and Path(x).is_file()]
        if not any(x.suffix == '.png' for x in written):
            raise RuntimeError('the Export-panel renderer wrote no PNG')
    except Exception:
        import traceback
        log('Export-panel renderer failed, this scan is drawn with Matplotlib instead:\n'
            + traceback.format_exc(limit=4), 'warning')
        written = m.matplotlib_overlay(base, data, (w, h), old_vec, new_vec, rows, cal_rows,
                                       {'old': old_c, 'new': new_c}, corners, formats, _scan_title(s), title,
                                       p.get('scan_colormap', ''), ctx.unit, segment=segment, segment_color=ccal)
    return [Path(x) for x in written]


def _native_grid(ctx, scans, fit, ref, fallback, relative, log):
    """All scans in one figure with the app's publication renderer (same colorbar, scale bar, frame and fonts
    as Export…), arranged 1 / 1×2 / 2×2 / 2×3. Writes calibration_scans_panels.<fmt> (vector) and returns a
    PNG of it for the version with the final calibration underneath, or None if the renderer is unavailable."""
    from types import SimpleNamespace
    try:
        from spm_studio.core import script_figures as figures
        from spm_studio.core.export_layout import export_publication
        from spm_studio.core.plot_settings import default_scale_bar_color
        figures.ensure_qt_gui()
        cfg = getattr(ctx, 'plot_config', None) or {'schema_version': 1}
        style = figures.scan_display_style(cfg, ctx.channel, colormap_override=ctx.parameters.get('scan_colormap', ''))
        title = figures.colorbar_title(cfg, ctx.channel, '')
        specs = []
        for k, s in enumerate(scans, 1):
            piece = _panel(ctx, s, fit, ref, fallback, relative, k, None, log, spec_only=True)
            specs.append({'kind': 'array', 'data': piece['data'], 'size_nm': [float(v) for v in piece['size_nm']],
                          'style': style, 'title': title, 'unit': '', 'base_unit': str(ctx.unit or ''),
                          'colorbar_position': 'below', 'show_colorbar': True,
                          'scale_bar_color': default_scale_bar_color(ctx.channel),
                          'scale_bar_position': 'bottom_right', 'show_scale_bar': True, 'display_zero': False,
                          'lattice': None, 'decorate': piece['decorate'], 'figure_title': piece['title']})
        rows, cols = _layout(len(specs))
        preset = dict(figures.export_preset(cfg))
        preset['width_mm'] = float(preset['width_mm']) * cols      # every panel the size of a single export
        preset['height_mm'] = float(preset['height_mm']) * rows
        transparent = bool(cfg.get('transparent_background', False))
        main = SimpleNamespace(path=Path(str(scans[0].extra.get('path') or ctx.scan_path)), channels={})
        # v1.6: the grid without the final values is the same picture as calibration_scans: only on request
        wanted = bool(ctx.parameters.get('per_scan_figures', False))
        for fmt in figures.figure_formats(getattr(ctx, 'plot_formats', None) or ('svg',)) if wanted else ():
            if fmt == 'png':
                continue
            out = export_publication(main, specs, ctx.output_dir / f'calibration_scans_panels.{fmt}', preset,
                                     plot_config=cfg, transparent=transparent, arrangement='grid', columns=cols,
                                     panel_letters=False)
            ctx.result_file(out, 'Scans used (Export layout, without the final values) · ' + fmt.upper())
        png_preset = dict(preset, dpi=min(int(preset.get('dpi', 600)), 600))
        png = export_publication(main, specs, ctx.output_dir / 'calibration_scans' / '_grid.png', png_preset,
                                 plot_config=cfg, transparent=False, arrangement='grid', columns=cols,
                                 panel_letters=False)
        return Path(png)
    except Exception:
        import traceback
        log('The Export layout of all scans could not be drawn; the scans are arranged one by one instead:\n'
            + traceback.format_exc(limit=4), 'warning')
        return None


def grid_figure(ctx, scans, fit, ref, fallback, relative, log):
    """Every scan exported like the usual scan export, arranged 1 / 1×2 / 2×2 / …, final calibration below."""
    order = {'up': 0, 'down': 1}
    scans = sorted(scans, key=lambda s: (float(s.angle_deg) % 360, order.get(s.slow_direction, 2), s.trace != 'forward'))
    folder = ctx.output_dir / 'calibration_scans'
    folder.mkdir(exist_ok=True)
    panels = []
    for k, s in enumerate(scans, 1):           # each scan also on its own, exactly like a usual scan export
        files = _panel(ctx, s, fit, ref, fallback, relative, k, folder, log)
        if ctx.parameters.get('per_scan_figures', False):      # v1.6: each scan on its own only on request
            for f in files:
                if f.suffix.lower() != '.png' or 'png' in tuple(getattr(ctx, 'plot_formats', None) or ()):
                    ctx.result_file(f, f'Scan {k}: {_scan_title(s)} · {f.suffix[1:].upper()}')
        panels.append(next(f for f in files if f.suffix.lower() == '.png'))
    native = _native_grid(ctx, scans, fit, ref, fallback, relative, log)
    scale = 1 if relative else 1e9
    unit = '' if relative else ' nm/V'
    ref_cx = float(np.median([s.cx_old or fallback[0] for s in scans]))
    ref_cy = float(np.median([s.cy_old or fallback[1] for s in scans]))
    counts = {a: sum(1 for s in scans if cc.axis_label(s) == a) for a in ('X', 'Y')}

    def line(axis, old, new, sigma, count):
        if fit.missing_axis == axis:
            return f'{axis}  {old * scale:.4g}{unit}  — not measured (no scan at {"0°" if axis == "X" else "90°"}), kept'
        err = f' ± {_fixed(sigma * scale)}' if sigma > 0 and count > 1 else ''
        return (f'{axis}  {old * scale:.4g} → {new * scale:.4g}{err}{unit}   (×{new / old:.4f}, '
                f'{count} scan{"s" if count != 1 else ""} at {"0°/180°" if axis == "X" else "90°/270°"})')
    crystal = str(ref.name or '').split(' — ')[0]
    title = 'Final calibration' + (f' — {crystal}' if crystal and crystal != 'Custom' else '')
    lines = [line('X', ref_cx, fit.cx, fit.sigma_cx, counts['X']), line('Y', ref_cy, fit.cy, fit.sigma_cy, counts['Y'])]
    note = ('Arrows: lattice before (pale, dashed) → after the new calibration (full colour).  Bar: row along the '
            'scan X axis used for the calibration.')
    return compose(ctx, panels, native, len(scans), title, lines, note, 'calibration_scans',
                   'Scans used and calibration')


def compose(ctx, panels, native, n_scans, title, lines, note, basename, label):
    """The panels (or the single native grid image) with the final values underneath, in every figure format."""
    import matplotlib
    matplotlib.use('Agg', force=False)
    from matplotlib.figure import Figure
    from matplotlib.image import imread
    if native is not None:
        panels = [native]                       # one image: the grid drawn by the app's Export renderer
    images = [imread(str(f)) for f in panels]
    rows, cols = _layout(len(images))
    panel_w = 3.6 * (_layout(n_scans)[1] if native is not None else 1)
    aspect = max(im.shape[0] / im.shape[1] for im in images)
    footer = .55 + .27 * len(lines)
    fig = Figure(figsize=(panel_w * cols, panel_w * aspect * rows + footer), dpi=200)
    grid = fig.add_gridspec(rows + 1, cols, height_ratios=[aspect * panel_w] * rows + [footer],
                            hspace=.04, wspace=.04, left=.01, right=.99, top=.99, bottom=.01)
    for k, im in enumerate(images):
        ax = fig.add_subplot(grid[k // cols, k % cols])
        ax.imshow(im, interpolation='lanczos')
        ax.axis('off')
    fax = fig.add_subplot(grid[rows, :])
    fax.axis('off')
    step = .8 / (len(lines) + 1.6)
    fax.text(.0, .95, title, ha='left', va='top', fontsize=8, weight='bold', transform=fax.transAxes)
    fax.text(1.0, .95, f'Microscope calibration v{VERSION}', ha='right', va='top', fontsize=6, color='#888888',
             transform=fax.transAxes)
    for k, text in enumerate(lines):
        fax.text(.0, .95 - step * (k + 1.2), text, ha='left', va='top', fontsize=8, color='#1f6f43',
                 transform=fax.transAxes)
    fax.text(.0, .08, note, ha='left', va='top', fontsize=6, color='#555555', transform=fax.transAxes)
    figure_title = str(ctx.parameters.get('figure_title', '') or '')
    if figure_title:
        fig.suptitle(figure_title, fontsize=9)
    written = []
    for fmt in tuple(getattr(ctx, 'plot_formats', None) or ('svg',)):
        if fmt not in ('png', 'pdf', 'svg', 'jpg'):
            continue
        path = ctx.output_dir / f'{basename}.{fmt}'
        fig.savefig(path, dpi=300, bbox_inches='tight', pad_inches=.03)
        ctx.result_file(path, f'{label} · ' + fmt.upper())
        written.append(path)
    return written


def prepare_qt():
    """Windows / macOS: draw with the normal Qt platform (system fonts). The headless “offscreen” platform has no
    fonts there and every text of the Export renderer came out as empty boxes (v1.5.8)."""
    import os
    import sys
    if sys.platform == 'win32':
        os.environ.setdefault('QT_QPA_PLATFORM', 'windows')
        fonts = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
        if fonts.is_dir():
            os.environ.setdefault('QT_QPA_FONTDIR', str(fonts))
    elif sys.platform == 'darwin':
        os.environ.setdefault('QT_QPA_PLATFORM', 'cocoa')
