"""v1.5 tests: X-axis row method (as in Nanonis), arrows, one-axis fits, scan selection, presets, check."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import calibration_core as cc  # noqa: E402
import scan_selection as sel  # noqa: E402
from test_module import KBR, OLD, TRUE, lattice_scan  # noqa: E402


@pytest.fixture
def axis_mode():
    cc.VECTOR_MODE = 'axis'
    yield
    cc.VECTOR_MODE = 'all'


def test_orient_basis_puts_the_row_closest_to_x_first_pointing_right_and_b_up():
    for t in range(-180, 180, 7):
        r = math.radians(t)
        a = .4 * np.array([math.cos(r), math.sin(r)])
        b = .4 * np.array([-math.sin(r), math.cos(r)])
        out = cc.orient_basis(np.column_stack([b, -a]))
        ang = math.degrees(math.atan2(out[1, 0], out[0, 0]))
        assert abs(ang) <= 45 + 1e-6 and out[0, 0] > 0
        assert out[1, 1] >= 0
        # same lattice: the cell area does not change
        assert abs(abs(np.linalg.det(out)) - .16) < 1e-9


def test_axis_method_0_and_90_degree_scans_give_x_and_y(axis_mode):
    scans = [lattice_scan(0, 8, seed=1), lattice_scan(90, -12, seed=2)]
    fit, eqs = cc.calibrate(scans, KBR)
    assert len(eqs) == 2
    assert fit.cx == pytest.approx(TRUE[0], rel=2e-3)
    assert fit.cy == pytest.approx(TRUE[1], rel=2e-3)
    assert fit.missing_axis == ''


def test_axis_method_uses_the_row_closest_to_the_scan_x_axis_diagonals_included(axis_mode):
    s = lattice_scan(0, 30)                 # a at 30°, b at 120°, diagonal a−b at −15°: the diagonal is closest
    eqs = cc.build_equations([s], KBR)
    assert eqs[0].label in ('d_short', 'd_long')
    assert eqs[0].theory_nm == pytest.approx(KBR.a_nm * math.sqrt(2), rel=1e-6)
    s = lattice_scan(0, 10)                 # a at 10°: a itself
    assert cc.build_equations([s], KBR)[0].label == 'a'


KCL = cc.Reference(0.6293 / math.sqrt(2), 0.6293 / math.sqrt(2), 90.0, 0.6293, 'KCl a/√2 cell')
OLD12 = (12e-9, 12e-9)
TRUE_USER = (13.32e-9, 14.475e-9)      # found by hand in Nanonis on the user's KCl scans


@pytest.mark.parametrize('rot', [45, 43, 47, 40])
def test_kcl_at_45_degrees_x_from_0_and_y_from_90_like_by_hand(axis_mode, rot):
    """The user's case: KCl square cell seen at ~45°; by hand X 12 → 13.32, Y 12 → 14.475 nm/V."""
    scans = [lattice_scan(0, rot, old=OLD12, true=TRUE_USER, ref=KCL, name='0deg'),
             lattice_scan(90, rot + 2, old=OLD12, true=TRUE_USER, ref=KCL, name='90deg')]
    fit, eqs = cc.calibrate(scans, KCL, allow_partial=True)
    assert fit.missing_axis == ''
    assert fit.cx == pytest.approx(TRUE_USER[0], rel=2e-3)
    assert fit.cy == pytest.approx(TRUE_USER[1], rel=2e-3)


def test_y_never_comes_from_a_0_degree_scan(axis_mode):
    """Only 0° scans: Y keeps its previous value, whatever the lattice orientation (even at 45°)."""
    scans = [lattice_scan(0, 45, old=OLD12, true=TRUE_USER, ref=KCL, seed=i) for i in range(2)]
    fit, _ = cc.calibrate(scans, KCL, allow_partial=True)
    assert fit.missing_axis == 'Y' and fit.cy == pytest.approx(OLD12[1])
    # X from the 0° scans with Y unknown: the row along X is exactly along piezo X at 45°+45° = 0°
    assert fit.cx == pytest.approx(TRUE_USER[0], rel=2e-3)


def test_oblique_scans_are_not_used_by_the_axis_method(axis_mode):
    scans = [lattice_scan(0, 45, old=OLD12, true=TRUE_USER, ref=KCL), lattice_scan(30, 45, old=OLD12, ref=KCL)]
    fit, eqs = cc.calibrate(scans, KCL, allow_partial=True)
    assert {e.scan for e in eqs} == {0}
    assert fit.missing_axis == 'Y'


def test_axis_method_with_only_0_degree_scans_calibrates_x_and_keeps_y(axis_mode):
    scans = [lattice_scan(0, 2, seed=i) for i in range(3)]
    with pytest.raises(ValueError):
        cc.calibrate(scans, KBR)                       # not allowed by default
    fit, _ = cc.calibrate(scans, KBR, allow_partial=True)
    assert fit.missing_axis == 'Y'
    assert fit.cy == pytest.approx(OLD[1])
    # nearly along X: X is recovered to the size of the small Y contribution
    assert fit.cx == pytest.approx(TRUE[0], rel=5e-3)


def test_axis_method_with_only_90_degree_scans_calibrates_y(axis_mode):
    fit, _ = cc.calibrate([lattice_scan(90, 1), lattice_scan(90, -2, seed=3)], KBR, allow_partial=True)
    assert fit.missing_axis == 'X'
    assert fit.cy == pytest.approx(TRUE[1], rel=5e-3)


def test_every_preset_has_values_and_a_source():
    for name, preset in cc.MATERIALS.items():
        if preset is None:
            continue
        assert preset['a'] > 0 and preset.get('source'), name
        ref = cc.reference_from_parameters({'material': name})
        assert ref.a_nm == pytest.approx(preset['a'])


def test_kcl_preset_rock_salt_values_and_old_label_still_works():
    name, preset = cc.find_material('KCl(001) — Cl–Cl square cell')        # label of v1.4
    assert name.startswith('KCl(001) — a = 6.29')
    assert preset['a'] == pytest.approx(.6293) and preset['diagonal'] == pytest.approx(.4450)
    assert 'Ladd' in preset['source'] and 'consensus.app' in preset['source']
    ref = cc.reference_from_parameters({'material': name})
    cells = [(0.445, 0.445, 90.0)]
    chosen, _why, dev = cc.choose_reference(cells, ref, .25)
    assert chosen.a_nm == pytest.approx(.6293 / math.sqrt(2), rel=1e-3) and dev < .01


def _ctx(tmp_path, **params):
    files = []
    for n in ('cur.sxm', 'b.sxm', 'c.sxm', 'notes.txt'):
        f = tmp_path / n
        f.write_text('x')
        files.append(str(f))
    return SimpleNamespace(scan_path=files[0], source_paths=files[1:], parameters=params)


def test_scan_selection_this_scan_all_and_chosen(tmp_path):
    ctx = _ctx(tmp_path, scans_used='This scan only')
    assert [p.name for p in sel.selected_paths(ctx)] == ['cur.sxm']
    ctx = _ctx(tmp_path, scans_used='Several scans', several_scans='All scans in the project')
    assert [p.name for p in sel.selected_paths(ctx)] == ['cur.sxm', 'b.sxm', 'c.sxm']
    ctx = _ctx(tmp_path, scans_used='Several scans', several_scans='Choose scans',
               selected_scans=json.dumps([str(tmp_path / 'c.sxm'), str(tmp_path / 'cur.sxm')]))
    assert [p.name for p in sel.selected_paths(ctx)] == ['cur.sxm', 'c.sxm']
    ctx = _ctx(tmp_path, scans_used='Several scans', several_scans='Choose scans', selected_scans='')
    with pytest.raises(ValueError):
        sel.selected_paths(ctx)


def test_manifest_defaults_groups_and_advanced():
    m = json.loads((HERE / 'module.json').read_text(encoding='utf8'))
    p = m['parameters']
    assert m['version'] == '1.5.7'
    assert p['lattice_legend_corner']['default'] == 'bottom_left'
    assert p['calibration_legend_corner']['default'] == 'top_left'
    assert p['material']['choices'] == list(cc.MATERIALS)
    assert p['check_tolerance_percent']['default'] == 3.0
    keys = list(p)
    first_adv = next(i for i, k in enumerate(keys) if p[k].get('advanced'))
    assert all(p[k].get('advanced') for k in keys[first_adv:])          # basic options first, then Advanced
    for d in p.values():
        if d['type'] == 'choice':
            assert d['default'] in d['choices']


def test_check_compares_new_scans_with_the_reference(tmp_path, monkeypatch):
    import calibration_check as chk
    tables, logs = [], []
    ok = lattice_scan(0, 5, old=TRUE, true=TRUE, name='good')               # taken with the right calibration
    bad = lattice_scan(90, 5, old=OLD, true=TRUE, name='old')               # taken with the wrong one
    for s in (ok, bad):
        s.basis_image_nm[:] = cc.orient_basis(s.basis_image_nm)
        s.extra['relative'] = False
    ctx = SimpleNamespace(parameters={'material': 'Custom', 'a_angstrom': 4.667, 'gamma_deg': 90,
                                      'diagonal_angstrom': 0, 'check_tolerance_percent': 3.0},
                          output_dir=tmp_path, log=lambda m, l='info': logs.append(m),
                          result_table=lambda c, r, t='': tables.append(r), result_file=lambda *a: None,
                          progress=lambda *a: None, plot_config=None)
    monkeypatch.setattr(chk, '_figure', lambda *a: None)
    out = chk.run_check(ctx, lambda c, r, l: ([ok, bad], []), lambda c, d, sk, r, l: (d, r, 'as entered'))
    result = json.loads(Path(out).read_text(encoding='utf8'))
    assert [s['pass'] for s in result['scans']] == [True, False]
    assert result['pass'] is False


# ------------------------------------------------------------------ end to end (needs SPM Studio + lattice tool)
def _e2e_ctx(tmp_path, files, params, monkeypatch):
    lattice_tool = HERE.parent / 'lattice_measurements'
    if not (lattice_tool / 'roi_pipeline.py').is_file():
        pytest.skip('Lattice measurements tool not installed next to this one')
    pytest.importorskip('skimage')
    pytest.importorskip('spm_studio')
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from spm_studio.core.io import read_scan
    from spm_studio.core.module_api import ModuleContext
    scan = read_scan(files[0])
    ch = scan.channels['Z']
    out = tmp_path / ('run_' + str(len(list(tmp_path.glob('run_*')))))
    out.mkdir()
    ctx = ModuleContext(files[0], 'Z', 'forward', ch.traces['forward'], 'm', ch.geometry, scan.metadata, params, out,
                        files, {f'Z|{t}': a for t, a in ch.traces.items()}, None, [], {}, [],
                        {'schema_version': 1}, ('svg',), {})
    events = []
    monkeypatch.setattr(ctx, 'log', lambda m, level='info': events.append(m))
    monkeypatch.setattr(ctx, 'progress', lambda *a, **k: None)
    monkeypatch.setattr(ctx, 'result_file', lambda *a, **k: None)
    monkeypatch.setattr(ctx, 'result_table', lambda *a, **k: None)
    return ctx, out, events


BASE = {'material': 'Custom', 'a_angstrom': 6.60, 'gamma_deg': 90.0, 'diagonal_angstrom': 0,
        'traces': 'Active trace only', 'bootstrap_repeats': 20, 'max_deviation_percent': 25.0,
        'z_calibration': 'Off', 'drift_mode': 'No drift correction'}


def _scans(tmp_path, specs, cal):
    from test_module import _image, _write_sxm
    files = []
    for i, (angle, rot) in enumerate(specs):
        path = tmp_path / f'lat_{angle}_{i}_{cal[0]:.3g}.sxm'
        _write_sxm(path, _image(angle, rot, direction='down', drift=(0, 0), old=cal), 20.0, angle, *cal, 'down')
        files.append(path)
    return files


def test_e2e_nanonis_method_0_and_90_degrees(tmp_path, monkeypatch):
    import module
    files = _scans(tmp_path, ((0, 6), (90, -8)), OLD)
    ctx, out, events = _e2e_ctx(tmp_path, files, dict(BASE), monkeypatch)
    doc = json.loads(Path(module.run(ctx)).read_text())
    new = doc['new_calibration_m_per_V']
    assert new['x'] == pytest.approx(TRUE[0], rel=.004), events
    assert new['y'] == pytest.approx(TRUE[1], rel=.004), events
    assert (out / 'calibration_scans.svg').is_file(), events
    assert (out / 'calibration_statistics.svg').is_file(), events
    assert any('→ piezo X' in str(e) for e in events) and any('→ piezo Y' in str(e) for e in events)


def test_e2e_this_scan_only_at_0_degrees_gives_x_and_keeps_y(tmp_path, monkeypatch):
    import module
    files = _scans(tmp_path, ((0, 3), (90, -8)), OLD)
    ctx, out, events = _e2e_ctx(tmp_path, files, dict(BASE, scans_used='This scan only'), monkeypatch)
    doc = json.loads(Path(module.run(ctx)).read_text())
    assert len(doc['scans']) == 1
    assert doc['new_calibration_m_per_V']['x'] == pytest.approx(TRUE[0], rel=.006)
    assert doc['new_calibration_m_per_V']['y'] == pytest.approx(OLD[1])
    assert any('Piezo Y was not measured' in str(e) for e in events)


def test_e2e_check_passes_with_the_right_calibration_and_fails_with_the_old(tmp_path, monkeypatch):
    import module
    good = _scans(tmp_path, ((0, 6), (90, -8)), TRUE)
    ctx, out, events = _e2e_ctx(tmp_path, good, dict(BASE, calibration_mode='Check calibration'), monkeypatch)
    doc = json.loads(Path(module.run(ctx)).read_text())
    assert doc['pass'] is True, events
    assert (out / 'calibration_check.svg').is_file()
    bad = _scans(tmp_path, ((0, 6), (90, -8)), OLD)
    ctx, out, events = _e2e_ctx(tmp_path, bad, dict(BASE, calibration_mode='Check calibration'), monkeypatch)
    doc = json.loads(Path(module.run(ctx)).read_text())
    assert doc['pass'] is False


def _kcl_image(angle, rot, n=256, size=12.0, old=OLD12, true=TRUE_USER):
    """KCl(001): same-species square cell 4.450 Å, seen with the old calibration (bright spots = one ion species)."""
    x = (np.arange(n) + .5) * size / n - size / 2
    X, Y = np.meshgrid(x, x[::-1])
    r = cc.rotation(angle)
    px, py = r[0, 0] * X + r[0, 1] * Y, r[1, 0] * X + r[1, 1] * Y
    tx, ty = px * true[0] / old[0], py * true[1] / old[1]
    t = math.radians(rot)
    a = .6293 / math.sqrt(2)
    k1 = np.array([math.cos(t), math.sin(t)]) / a
    k2 = np.array([-math.sin(t), math.cos(t)]) / a
    return np.cos(2 * np.pi * (k1[0] * tx + k1[1] * ty)) + np.cos(2 * np.pi * (k2[0] * tx + k2[1] * ty))


def test_e2e_kcl_preset_like_the_users_scans(tmp_path, monkeypatch):
    """KCl preset, cell at ~45°, previous calibration 12 nm/V: X → 13.32, Y → 14.475 nm/V (found by hand)."""
    import module
    from test_module import _write_sxm
    files = []
    for angle, rot in ((0, 44), (90, 47), (0, 46)):
        path = tmp_path / f'kcl_{angle}_{rot}.sxm'
        _write_sxm(path, _kcl_image(angle, rot), 12.0, angle, *OLD12, 'down')
        files.append(path)
    params = dict(BASE, material=next(k for k in cc.MATERIALS if k.startswith('KCl')))
    ctx, out, events = _e2e_ctx(tmp_path, files, params, monkeypatch)
    doc = json.loads(Path(module.run(ctx)).read_text())
    new = doc['new_calibration_m_per_V']
    assert new['x'] == pytest.approx(TRUE_USER[0], rel=.006), events
    assert new['y'] == pytest.approx(TRUE_USER[1], rel=.006), events
    # the check on scans taken with the new calibration passes within 3 %
    good = []
    for angle, rot in ((0, 45), (90, 45)):
        path = tmp_path / f'kcl_new_{angle}.sxm'
        _write_sxm(path, _kcl_image(angle, rot, old=(new['x'], new['y'])), 12.0, angle, new['x'], new['y'], 'down')
        good.append(path)
    ctx, out, events = _e2e_ctx(tmp_path, good, dict(params, calibration_mode='Check calibration'), monkeypatch)
    assert json.loads(Path(module.run(ctx)).read_text())['pass'] is True, events


def test_grid_layout_adapts_to_the_number_of_scans():
    from calibration_grid import _layout
    assert [_layout(n) for n in (1, 2, 3, 4, 5, 6)] == [(1, 1), (1, 2), (2, 2), (2, 2), (2, 3), (2, 3)]
