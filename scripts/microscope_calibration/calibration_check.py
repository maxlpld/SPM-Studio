"""v1.5: check a calibration on new scans.

After entering the new X/Y constants in the microscope, scan the reference crystal again (at 0° and at 90°),
add the new scans to the project, choose them in Tool settings › Scans and run with Task = Check calibration.
Every scan is measured with the calibration written in its own file (the new one): the lattice vectors a
(row closest to the scan X axis) and b must match the reference within the tolerance (default 3 %).
"""
from __future__ import annotations

import csv
import json

import numpy as np

import calibration_core as cc


def _verdict(ok):
    return 'PASS' if ok else 'FAIL'


def run_check(ctx, collect, select_reference):
    p = ctx.parameters
    log = ctx.log
    tolerance = float(p.get('check_tolerance_percent', 3.0) or 3.0)
    ref = cc.reference_from_parameters(p)
    log(f'Calibration check: reference {ref.name}; tolerance ± {tolerance:g} %')
    detected, skipped = collect(ctx, ref, log)
    scans, used, why = select_reference(ctx, detected, skipped, ref, log)
    for name, reason in skipped:
        log(f'{name}: {reason}', 'warning')
    if not scans:
        raise ValueError('No scan shows the reference lattice: nothing to check. Choose the new scans in Tool '
                         'settings › Scans.')
    if any(s.extra.get('relative') for s in scans):
        log('Some scans have no calibration in their header: their check is relative to 1 nm/V and not '
            'meaningful.', 'warning')
    expected = sorted((used.a_nm, used.b_nm))
    rows, records = [], []
    for s in scans:
        a, b, gamma = cc.cell_parameters(s.basis_image_nm)
        # a = the row closest to the scan X axis; compare each side with the matching reference side
        ea, eb = (expected[0], expected[1]) if a <= b else (expected[1], expected[0])
        da, db = (a / ea - 1) * 100, (b / eb - 1) * 100
        gerr = cc.gamma_error(gamma, used.gamma_deg)
        ok = abs(da) <= tolerance and abs(db) <= tolerance
        axis = cc.axis_label(s)
        along = {'X': 'piezo X', 'Y': 'piezo Y'}.get(axis, 'oblique')
        rows.append([s.name, f'{s.angle_deg:g}°', along, round(a * 10, 4), round(b * 10, 4),
                     round(ea * 10, 4), round(da, 2), round(db, 2),
                     '' if gerr is None else round(gerr, 2), _verdict(ok)])
        records.append({'scan': s.name, 'path': s.extra.get('path'), 'scan_angle_deg': s.angle_deg,
                        'row_along': along, 'a_A': a * 10, 'b_A': b * 10, 'theory_a_A': ea * 10,
                        'theory_b_A': eb * 10, 'deviation_a_percent': da, 'deviation_b_percent': db,
                        'gamma_deg': gamma, 'gamma_error_deg': gerr,
                        'calibration_in_file_nm_per_V': [None if s.extra.get('relative') else s.cx_old * 1e9,
                                                         None if s.extra.get('relative') else s.cy_old * 1e9],
                        'pass': ok})
        log(f'{s.name}: a = {a * 10:.3f} Å ({da:+.2f} %), b = {b * 10:.3f} Å ({db:+.2f} %) → {_verdict(ok)}')
    all_ok = all(r['pass'] for r in records)
    axes_seen = {cc.axis_label(s) for s in scans} - {''}
    columns = ['scan', 'scan angle', 'row a along', 'a (Å)', 'b (Å)', 'theory (Å)', 'a deviation (%)',
               'b deviation (%)', 'γ error (°)', f'within ± {tolerance:g} %']
    ctx.result_table(columns, rows, 'Calibration check')
    verdict = (f'CALIBRATION CHECK: {_verdict(all_ok)} — {sum(r["pass"] for r in records)} / {len(records)} scans '
               f'within ± {tolerance:g} %')
    log(verdict, 'info' if all_ok else 'warning')
    if axes_seen != {'X', 'Y'}:
        log('Only scans at ' + ('0°' if axes_seen == {'X'} else '90°' if axes_seen == {'Y'} else 'oblique angles')
            + ' were checked. Add scans at 0° and 90° to check both piezo axes along the scan direction.', 'warning')
    csv_path = ctx.output_dir / 'calibration_check.csv'
    with csv_path.open('w', newline='', encoding='utf8') as f:
        w = csv.writer(f)
        w.writerow(columns)
        w.writerows(rows)
    ctx.result_file(csv_path, 'Calibration check (CSV)')
    try:
        _figure(ctx, records, tolerance, all_ok)
    except Exception as exc:
        log(f'Check figure could not be drawn: {exc}', 'warning')
    out = ctx.output_dir / 'calibration_check.json'
    out.write_text(json.dumps({'reference': used.name, 'reference_cell_A': [used.a_nm * 10, used.b_nm * 10],
                               'reference_choice': why, 'tolerance_percent': tolerance, 'pass': all_ok,
                               'scans': records, 'skipped': [{'scan': n, 'reason': r} for n, r in skipped]},
                              indent=2, ensure_ascii=False, default=float), encoding='utf8')
    ctx.result_file(out, 'Calibration check (JSON)')
    ctx.progress(100, 'Check done')
    return out


def _figure(ctx, records, tolerance, all_ok):
    from spm_studio.core.plots import plot_style
    from spm_studio.core.analysis_utils import save_plot
    x = np.arange(len(records))
    with plot_style(getattr(ctx, 'plot_config', None)) as plt:
        fig, ax = plt.subplots(figsize=(max(4.5, 1.1 * len(records) + 2), 3.4))
        ax.axhspan(-tolerance, tolerance, color='#2e8b57', alpha=.12, lw=0, label=f'± {tolerance:g} %')
        ax.axhline(0, color='#444444', lw=.8)
        da = [r['deviation_a_percent'] for r in records]
        db = [r['deviation_b_percent'] for r in records]
        ax.bar(x - .18, da, .34, color=str(ctx.parameters.get('vector_a_color', '#16d8f5')), label='a (row closest to X)')
        ax.bar(x + .18, db, .34, color=str(ctx.parameters.get('vector_b_color', '#fbb748')), label='b')
        lim = max(tolerance * 1.6, max(map(abs, da + db)) * 1.35)
        for i, r in enumerate(records):
            top = max(da[i], db[i], 0) + lim * .04
            ax.text(i, top, f'{r["scan"]}\n{r["scan_angle_deg"]:g}° · ' + ('PASS' if r['pass'] else 'FAIL'),
                    ha='center', va='bottom', fontsize=6.5, color='#2e8b57' if r['pass'] else '#c8102e')
        ax.set_xticks([])
        ax.set_xlabel('Scans used for the check')
        ax.set_ylabel('Measured − theory (%)')
        ax.set_ylim(-lim, lim * 1.15)
        ax.set_title(f'Calibration check: {"PASS" if all_ok else "FAIL"}', loc='left')
        ax.legend(fontsize='x-small', loc='best', frameon=True, framealpha=.9, edgecolor='none')
        save_plot(ctx, fig, 'calibration_check')
