"""v0.0.43: the Bias-Z spectroscopy script, and scripts that read their own files (no scan open)."""
from __future__ import annotations

import csv
import json
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'bias_z_spectroscopy'
from test_v007_updates_and_assistant import qt_home  # noqa: E402,F401  (isolated home + QApplication)


@pytest.fixture
def core(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT))
    import biasz_core
    return biasz_core


def make_run(path, amplitude, name, *, cpd=0.2, heights=(-0.2, -0.1, 0.0), ratio=0.1, reference=None):
    """A run as the measurement program saves it, with known answers: a = -40 Hz/V², excitation 20 % above free."""
    v = np.linspace(-1, 1.2, 111)
    lines = ['z,direction,bias,channel,value']
    for z in heights:
        for direction, sweep in (('Forward', v), ('Backward', v[::-1])):
            for channel, y in (('OC M1 Freq. Shift (Hz)', -40 * (sweep - cpd) ** 2 - 5 + z),
                               ('OC M1 Excitation (V)', np.full(v.size, 1.2 * amplitude / ratio * 1e-3)),
                               ('OC D1 Amplitude (m)', np.full(v.size, amplitude * 1e-9))):
                lines += [f'{z},{direction},{a!r},{channel},{b!r}' for a, b in zip(sweep.tolist(), y.tolist())]
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as f:
        f.writestr('run/spectra_long.csv', '\n'.join(lines))
        f.writestr('run/session.json', json.dumps({'settings': {'session_name': name, 'z_offsets_nm': list(heights)},
                                                   'm1_reference': reference or {}}))


def run_script(tmp_path, monkeypatch, **params):
    monkeypatch.syspath_prepend(str(SCRIPT))
    sys.modules.pop('module', None)
    import module
    from spm_studio.core.models import Geometry
    from spm_studio.core.module_api import ModuleContext
    from spm_studio.core.plot_settings import validate_plot
    from spm_studio.core.registry import load_manifest, validate_params
    out = tmp_path / 'out'
    out.mkdir()
    mod = load_manifest(SCRIPT / 'module.json')
    ctx = ModuleContext(out / 'no_scan', '', '', np.full((1, 1), np.nan), '', Geometry((1, 1)), {},
                        validate_params(mod, params), out, [], {}, plot_config=validate_plot({'schema_version': 1}),
                        plot_formats=('svg',), module_id=mod.id)
    try:
        module.run(ctx)
    finally:
        sys.modules.pop('module', None)
    return out


def rows(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def test_fit_recovers_the_parabola_and_reports_bad_sweeps(core):
    x = np.linspace(-1, 1, 201)
    fit = core.fit_parabola(x, -40 * (x - 0.1234) ** 2 - 7, 0.2, 1.0)
    assert fit['ok'] and fit['status'] == 'OK'
    assert fit['cpd'] == pytest.approx(0.1234) and fit['top'] == pytest.approx(-7) and fit['a'] == pytest.approx(-40)
    assert fit['width'] == pytest.approx(2 * np.sqrt(1 / 40)) and fit['r2'] == pytest.approx(1)
    assert core.fit_parabola(x, x, 0.2, 1)['status'] == 'Maximum at boundary'
    assert core.fit_parabola([], [], 0.2, 1)['status'] == 'No finite data'
    assert 'Width extrapolated' in core.fit_parabola(x, -2 * x ** 2, 0.2, 1)['status']


def test_energy_and_names(core):
    assert core.free_loss_mev(2, 20, 30000) == pytest.approx(52.28874414837323)          # value of the original page
    assert core.amplitude_in_name('KBr 20nm scan A=500pm') == 0.5 and core.amplitude_in_name('run_2nm') == 2
    assert core.parse_overrides('a_run: A=2, U0=14.5; b: k=22') == [('a_run', {'A': 2.0, 'U0': 14.5}), ('b', {'k': 22.0})]
    with pytest.raises(ValueError, match='Values per run'):
        core.parse_overrides('A=2')


def test_two_runs_end_to_end(tmp_path, monkeypatch):
    runs = tmp_path / 'runs'
    runs.mkdir()
    make_run(runs / 'A=2nm.zip', 2, 'KBr A=2nm')
    make_run(runs / 'A=4nm.zip', 4, 'KBr A=4nm', cpd=0.3)
    with zipfile.ZipFile(runs / 'both.zip', 'w') as f:                                    # found again: counted once
        f.write(runs / 'A=2nm.zip', 'A=2nm.zip')
    (runs / 'broken.zip').write_bytes(b'no')
    out = run_script(tmp_path, monkeypatch, runs_folder=str(runs), quality_factor=30000, reference_value=100,
                     save_fit_check=True, save_curves=True)
    names = {p.name for p in out.iterdir()}
    assert {'2nm_KBr_A_2nm_fits.svg', '4nm_KBr_A_4nm_dissipation.svg', 'amplitude_study.svg', 'runs.csv', 'fits.csv',
            'dissipation.csv', 'curves.csv'} <= names
    from spm_studio.figures import model
    for figure in out.glob('*.spmfig'):
        assert not model.load(figure).get('picture_only'), f'{figure.name} is not editable'
    fits = rows(out / 'fits.csv')
    assert len(fits) == 12 and {round(float(r['cpd_V']), 6) for r in fits} == {0.2, 0.3}
    energies = [float(r['excess_energy_meV_per_cycle']) for r in rows(out / 'dissipation.csv')
                if r['amplitude_nm'] == '2.0']
    assert energies == pytest.approx([0.2 * 52.28874414837323] * len(energies))
    slope = next(r for r in rows(out / 'amplitude_statistics.csv')
                 if r['quantity'] == 'contact potential' and r['direction'] == 'Forward')
    assert slope['runs'] == '2' and float(slope['slope_per_nm']) == pytest.approx(0.05)


def test_without_calibration_the_excitation_stays_in_mv(tmp_path, monkeypatch):
    make_run(tmp_path / 'one.zip', 2, 'KBr')
    out = run_script(tmp_path, monkeypatch, run_zip=str(tmp_path / 'one.zip'))
    assert (out / 'excitation.svg').is_file() and not (out / 'dissipation.svg').exists()
    assert all(r['excess_energy_meV_per_cycle'] == '' for r in rows(out / 'dissipation.csv'))
    assert rows(out / 'runs.csv')[0]['amplitude_source'].startswith('median of measured D1')


def test_a_wrong_ratio_unit_gives_no_energy(tmp_path, monkeypatch):
    make_run(tmp_path / 'one.zip', 2, 'KBr')
    out = run_script(tmp_path, monkeypatch, run_zip=str(tmp_path / 'one.zip'), quality_factor=30000,
                     reference='ratio (nm/mV)', reference_value=100)
    row = rows(out / 'runs.csv')[0]
    assert row['energy_calibrated'] == 'no' and 'check the unit' in row['calibration_notes']


def test_the_app_runs_it_with_no_scan_open(qt_home, tmp_path):
    from PySide6.QtCore import QProcess, Qt
    from spm_studio.ui.main_window import MainWindow
    _home, app = qt_home
    runs = tmp_path / 'my runs'
    runs.mkdir()
    make_run(runs / 'A=2nm.zip', 2, 'KBr')
    win = MainWindow()
    try:
        assert win.scan is None

        def choose(module_id):
            tools = win.browser.tools
            tools.setCurrentRow(next(i for i in range(tools.count())
                                     if tools.item(i).data(Qt.ItemDataRole.UserRole) == module_id))
            app.processEvents()
        choose('bias_z_spectroscopy')
        win.module_panel.widgets['runs_folder'].setText(str(runs))
        assert 'my runs' in win.module_panel.results_hint.text()
        choose('flake_height')                                       # another tool and back: the options are kept
        choose('bias_z_spectroscopy')
        assert win.module_panel.values()['runs_folder'] == str(runs)
        win.run_module()
        end = time.monotonic() + 180
        while time.monotonic() < end and not (win.job is None and win._run_files):
            app.processEvents()
            time.sleep(0.02)
            if win.job is None and win.logs.state.text().startswith('Failed'):
                break
        folder = runs / 'Script results' / 'Bias-Z spectroscopy'
        assert (folder / 'my_runs_biasz_fits.svg').is_file(), win.logs.state.text()
        assert win._result_view is not None and win._result_view.files
        choose('flake_height')                                       # the other scripts still ask for a scan
        win._run_files = []
        win.run_module()
        assert win.job is None or win.job.state() == QProcess.ProcessState.NotRunning
    finally:
        win.close()
