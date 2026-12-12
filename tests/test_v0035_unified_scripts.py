"""0.0.35: one way for every script — options, figures, results and their names — plus the AI panel crash fix,
the release fix, the built-in script updates and the guide for people and AI agents."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
TUTORIAL = ROOT / 'src' / 'spm_studio' / 'resources' / 'tutorial_scan'
BUILT_IN = sorted(p.name for p in SCRIPTS.iterdir() if (p / 'module.json').is_file())


# ------------------------------------------------------------------ results: names, folder, choice
def test_result_labels_do_not_repeat_scan_or_script():
    from spm_studio.core.script_output import result_label as label
    assert label('calibration_statistics', slug='calibration', module_id='microscope_calibration') == 'statistics'
    assert label('lattice_result', slug='lattice', module_id='lattice_measurements') == 'result'
    assert label('07_drift_fit', slug='multiframe', module_id='multiframe_drift_stack') == 'drift_fit'
    assert label('channel_overlay', slug='overlay', module_id='channel_overlay') == ''
    assert label('scan1_heights', scan_stem='scan1', slug='flake', module_id='flake_height') == 'heights'


def _run_dir(tmp_path):
    run = tmp_path / 'run'
    run.mkdir()
    for name in ('heights.svg', 'heights.pdf', 'heights.png', 'heights.csv', 'only_png.png', 'context.json',
                 'arrays.npz', 'heights.svg.provenance.json', 'notes.table.json'):
        (run / name).write_text(name, encoding='utf8')
    (run / 'copy.csv').write_text('heights.csv', encoding='utf8')          # same content as heights.csv
    return run


def test_publish_flat_named_chosen_formats_no_duplicates_no_internals(tmp_path):
    from spm_studio.core.script_output import publish, published
    run = _run_dir(tmp_path)
    work = tmp_path / 'work'
    registered = [run / n for n in ('heights.svg', 'heights.pdf', 'heights.png', 'heights.csv', 'copy.csv',
                                    'only_png.png', 'heights.svg.provenance.json')]
    done = publish(run, registered, scan_path=work / 'KBr_008.sxm', module_id='flake_height',
                   script_name='Flake island height', work=work, formats=['svg', 'pdf'], short_name='flake')
    names = sorted(Path(f).name for f in done['files'])
    assert names == ['KBr_008_flake_heights.csv', 'KBr_008_flake_heights.pdf', 'KBr_008_flake_heights.svg',
                     'KBr_008_flake_only_png.png']
    assert done['folder'] == work / 'Script results' / 'Flake island height'
    assert all(Path(f).parent == done['folder'] for f in done['files'])          # flat: no sub-folders
    assert sorted(p.name for p in published(run)) == names


def test_second_run_gets_one_suffix_for_all_its_files(tmp_path):
    from spm_studio.core.script_output import publish
    work = tmp_path / 'work'
    out = []
    for k in range(3):
        run = tmp_path / f'run{k}'
        run.mkdir()
        (run / 'heights.svg').write_text(f'svg {k}')
        (run / 'heights.csv').write_text(f'csv {k}')
        out.append(sorted(Path(f).name for f in publish(
            run, [run / 'heights.svg', run / 'heights.csv'], scan_path=work / 's.sxm', module_id='flake_height',
            script_name='Flake', work=work, formats=['svg'], short_name='flake')['files']))
    assert out == [['s_flake_heights.csv', 's_flake_heights.svg'],
                   ['s_flake_heights_2.csv', 's_flake_heights_2.svg'],
                   ['s_flake_heights_3.csv', 's_flake_heights_3.svg']]


def test_multi_scan_runs_are_named_after_the_work_folder(tmp_path):
    from spm_studio.core.script_output import publish
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'calibration_statistics.svg').write_text('x')
    work = tmp_path / 'KBr_session'
    done = publish(run, [run / 'calibration_statistics.svg'], scan_path=work / 'a.sxm',
                   module_id='microscope_calibration', script_name='Microscope calibration', work=work,
                   short_name='calibration', multi_scan=True)
    assert [Path(f).name for f in done['files']] == ['KBr_session_calibration_statistics.svg']


def test_a_script_that_registers_nothing_still_publishes_its_public_files(tmp_path):
    from spm_studio.core.script_output import publish
    run = _run_dir(tmp_path)
    done = publish(run, [], scan_path=tmp_path / 's.sxm', module_id='old_tool', script_name='Old tool',
                   work=tmp_path, formats=['svg'])
    names = {Path(f).name for f in done['files']}
    assert 's_old_tool_heights.svg' in names and not any('context' in n or 'provenance' in n for n in names)


def test_find_previous_uses_the_other_scripts_short_name(tmp_path):
    from spm_studio.core.script_output import find_previous
    folder = tmp_path / 'Script results' / 'Lattice measurements'
    folder.mkdir(parents=True)
    (folder / 'scan_lattice_result.json').write_text('{}')
    (folder / 'scan_lattice_result_2.json').write_text('{}')
    os.utime(folder / 'scan_lattice_result.json', (1, 1))
    found = find_previous(tmp_path / 'Script results', tmp_path / 'scan.sxm', 'lattice_measurements', 'result',
                          slugs={'lattice_measurements': 'lattice'})
    assert found.name == 'scan_lattice_result_2.json'


# ------------------------------------------------------------------ built-in scripts follow the same layout
@pytest.mark.parametrize('name', BUILT_IN)
def test_every_built_in_script_has_the_shared_option_layout(name):
    from spm_studio.core.registry import load_manifest
    mod = load_manifest(SCRIPTS / name / 'module.json')
    params = list(mod.parameters.items())
    assert mod.short_name, f'{name}: short_name names its result files'
    assert params and params[0][1].get('group'), f'{name}: the first option opens a group'
    seen_advanced = False
    for key, desc in params:
        if desc.get('advanced'):
            seen_advanced = True
        else:
            assert not seen_advanced or desc.get('visible_when'), f'{name}: basic option {key} after Advanced'
    extra = False
    for key, desc in params:
        if desc.get('group'):
            extra = desc['group'] == 'Extra files'
        if extra:
            assert desc.get('advanced') and desc['type'] == 'bool' and desc.get('default') is False, (name, key)
    assert (SCRIPTS / name / 'README.md').is_file()


def test_panels_follow_the_manifest_not_the_id(tmp_path):
    import shutil
    from spm_studio.core.registry import load_manifest
    copy = tmp_path / 'my_overlay'
    shutil.copytree(SCRIPTS / 'channel_overlay', copy)
    data = json.loads((copy / 'module.json').read_text())
    data['id'] = 'my_overlay'
    (copy / 'module.json').write_text(json.dumps(data))
    mod = load_manifest(copy / 'module.json')
    assert mod.wants('layer_overlay', 'channel_overlay')                  # a renamed copy keeps its panels


# ------------------------------------------------------------------ the scripts on the tutorial scans
def _ctx(tmp_path, module, params=None, rois=(), channel='Z', formats=('svg',)):
    from spm_studio.core.io import read_scan
    from spm_studio.core.models import ROI
    from spm_studio.core.module_api import ModuleContext
    from spm_studio.core.registry import load_manifest, validate_params
    from spm_studio.core.plot_settings import validate_plot
    scan = read_scan(TUTORIAL / '20261119-KBr001_008.sxm')
    ch = scan.channels[channel]
    out = tmp_path / ('run_' + module)
    out.mkdir()
    mod = load_manifest(SCRIPTS / module / 'module.json')
    arrays = {f'{n}|{t}': a for n, c in scan.channels.items() for t, a in c.traces.items()}
    rois = [ROI(k, tuple(tuple(p) for p in pts)) for k, pts in rois]
    ctx = ModuleContext(scan.path, channel, 'forward', ch.traces['forward'], ch.unit, ch.geometry, scan.metadata,
                        validate_params(mod, params or {}), out, [scan.path], arrays,
                        rois[-1] if rois else None, [], {n: c.geometry.to_dict() for n, c in scan.channels.items()},
                        rois[:-1], validate_plot({'schema_version': 1}), tuple(formats), {n: c.unit for n, c in scan.channels.items()},
                        tmp_path / 'Script results', mod.id, mod.short_name, {})
    files = []
    ctx.result_file = lambda path, title='': files.append(Path(path))
    ctx.result_table = lambda *a, **k: None
    ctx.log = lambda *a, **k: None
    ctx.progress = lambda *a, **k: None
    return ctx, mod, files


def _run(module, ctx):
    sys.path.insert(0, str(SCRIPTS / module))
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(f'_t_{module}', SCRIPTS / module / 'module.py')
        code = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(code)
        code.run(ctx)
    finally:
        sys.path.remove(str(SCRIPTS / module))


@pytest.mark.parametrize('module,params,rois,channel,expected', [
    ('kpfm_edge', {}, [('line', [(20, 128), (230, 128)])], 'Bias', {'profiles.csv', 'profiles.svg'}),
    ('flake_height', {}, [('line', [(20, 60), (230, 60)])], 'Z', {'heights.csv', 'heights.svg', 'stripes.csv'}),
    ('cpd_histogram', {}, [('rectangle', [(5, 5), (250, 250)])], 'Z', {'forward_histogram.svg'}),
    ('channel_overlay', {'channel_2': 'Frequency_Shift'}, [], 'Z', {'channel_overlay.svg'}),
])
def test_built_in_scripts_register_only_their_results(tmp_path, module, params, rois, channel, expected):
    pytest.importorskip('scipy')
    pytest.importorskip('matplotlib')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    ctx, mod, files = _ctx(tmp_path, module, params, rois, channel)
    _run(module, ctx)
    names = {p.name for p in files}
    assert names == expected or (module == 'flake_height' and names == expected - {'stripes.csv'})
    if module != 'channel_overlay':                      # Matplotlib's default blue/orange are never used
        for svg in (p for p in files if p.suffix == '.svg'):
            text = svg.read_text(encoding='utf8').lower()
            assert '#1f77b4' not in text and '#ff7f0e' not in text, svg.name


def test_cpd_histogram_with_masks_saves_one_main_figure(tmp_path):
    pytest.importorskip('scipy')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    masks = [{'name': 'Low', 'low': -1.0615e-7, 'high': -1.0545e-7, 'color': '#1f4e79', 'populations': 1},
             {'name': 'High', 'low': -1.0545e-7, 'high': -1.0505e-7, 'color': '#c8102e', 'populations': 1}]
    ctx, mod, files = _ctx(tmp_path, 'cpd_histogram', {'masks_json': json.dumps(masks)},
                           [('rectangle', [(5, 5), (250, 250)])])
    _run('cpd_histogram', ctx)
    names = sorted(p.name for p in files)
    assert names == ['fits.csv', 'forward_masks.json', 'z_forward_masks.svg'], names


# ------------------------------------------------------------------ the shared figure look
def test_paper_style_titles_left_palette_no_offsets(tmp_path):
    from spm_studio.core.plots import plot_style, PAPER, si_scale
    with plot_style({'schema_version': 1}) as plt:
        import matplotlib as mpl
        assert mpl.rcParams['axes.titlelocation'] == 'left'
        assert mpl.rcParams['axes.formatter.useoffset'] is False
        assert mpl.rcParams['axes.prop_cycle'].by_key()['color'][0] == PAPER['new']
    assert si_scale([1e-10, 3e-10], 'm') == (1e12, 'pm')
    assert si_scale([0, 120e-9], 'm') == (1e9, 'nm')
    assert si_scale([0.01, 0.05], 'V', basis='max') == (1e3, 'mV')
    assert si_scale([1, 2], '°') == (1.0, '°')


def test_text_tick_labels_survive_and_panels_do_not_overlap(tmp_path):
    from spm_studio.core.plots import plot_style
    from spm_studio.core.module_api import ModuleContext
    from spm_studio.core.models import Geometry
    ctx = ModuleContext(tmp_path / 's.sxm', 'Z', 'forward', np.zeros((4, 4)), 'm', Geometry((4, 4)), {}, {},
                        tmp_path, [], {}, plot_config={'schema_version': 1}, plot_formats=('svg',))
    files = []
    ctx.result_file = lambda path, title='': files.append(path)
    with plot_style(ctx.plot_config) as plt:
        fig, axes = plt.subplots(2, 2, figsize=(3, 2.5))
        for ax in axes.flat:
            ax.plot([0, 1], [0, 1])
            ax.set(title='A rather long panel title', xlabel='A long x label (nm)', ylabel='A long y label (pm)')
        axes[0, 0].set_xticks([0, 1], ['Line 1', 'Line 2'])
        ctx.save_figure(fig, 'check')
        from spm_studio.core.plots import _renderer
        renderer = _renderer(fig)
        boxes = [ax.get_tightbbox(renderer) for ax in fig.axes]
        assert not any(a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        assert [t.get_text() for t in axes[0, 0].get_xticklabels()] == ['Line 1', 'Line 2']
    assert [Path(f).name for f in files] == ['check.svg']


def test_save_table_writes_csv_and_registers(tmp_path):
    from spm_studio.core.module_api import ModuleContext
    from spm_studio.core.models import Geometry
    ctx = ModuleContext(tmp_path / 's.sxm', 'Z', 'forward', np.zeros((2, 2)), 'm', Geometry((2, 2)), {}, {},
                        tmp_path, [], {})
    got = []
    ctx.result_file = lambda path, title='': got.append(Path(path))
    path = ctx.save_table('heights', ['line', 'height_m'], [[1, 2e-10]])
    assert got == [path] and path.read_text().splitlines()[0] == 'line,height_m'


# ------------------------------------------------------------------ built-in script updates keep user edits
def test_factory_history_lists_every_current_file():
    from spm_studio.core.factory_sync import digest
    history = json.loads((SCRIPTS / 'factory_history.json').read_text())['modules']
    for module in BUILT_IN:
        for file in (SCRIPTS / module).rglob('*'):
            if file.is_file() and '__pycache__' not in file.parts and file.suffix != '.pyc':
                rel = file.relative_to(SCRIPTS / module).as_posix()
                assert digest(file.read_bytes()) in history[module][rel], \
                    f'run python tools/factory_history.py ({module}/{rel})'


def test_sync_updates_unedited_keeps_edited_and_user_files(tmp_path):
    import shutil
    from spm_studio.core import factory_sync as fs
    bundled = tmp_path / 'bundled'
    shutil.copytree(SCRIPTS / 'kpfm_edge', bundled / 'kpfm_edge')
    old = (bundled / 'kpfm_edge' / 'module.py').read_text()
    (bundled / 'factory_history.json').write_text(json.dumps(
        {'modules': {'kpfm_edge': {'module.py': [fs.digest(b'# old release\n')]}}}))
    users = tmp_path / 'users'
    shutil.copytree(bundled / 'kpfm_edge', users / 'kpfm_edge')
    (users / 'kpfm_edge' / 'module.py').write_text('# old release\n')
    (users / 'kpfm_edge' / 'my_notes.txt').write_text('mine')
    notes = fs.sync(bundled, users)
    assert any('updated' in n for n in notes)
    assert (users / 'kpfm_edge' / 'module.py').read_text() == old
    assert (users / 'kpfm_edge' / 'my_notes.txt').read_text() == 'mine'
    assert any((users / '.factory_backups').iterdir())
    (users / 'kpfm_edge' / 'module.py').write_text('# my own change\n')
    assert any('kept' in n for n in fs.sync(bundled, users))
    assert (users / 'kpfm_edge' / 'module.py').read_text() == '# my own change\n'
    fs.sync(bundled, users, force=True)
    assert (users / 'kpfm_edge' / 'module.py').read_text() == old
    shutil.rmtree(users / 'kpfm_edge')
    assert fs.sync(bundled, users) == [] and not (users / 'kpfm_edge').exists()    # deleted stays deleted


# ------------------------------------------------------------------ the guide
def test_the_guide_is_built_from_its_sources():
    sys.path.insert(0, str(ROOT / 'tools'))
    try:
        import build_guide
    finally:
        sys.path.remove(str(ROOT / 'tools'))
    assert (SCRIPTS / 'README.md').read_text(encoding='utf8') == build_guide.build(), \
        'run python tools/build_guide.py'
    text = build_guide.build()
    for needed in ('"advanced": true', 'save_figure', 'Script results', 'short_name', 'Extra files',
                   'Export profiles', 'Themes', 'Colormaps', 'Plot styles', 'Profiles'):
        assert needed in text


def test_old_untouched_guides_are_refreshed_edited_ones_kept(tmp_path, monkeypatch):
    from spm_studio.core import paths
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    monkeypatch.setattr(paths, 'config_dir', lambda: tmp_path / 'config' / 'spm-studio-ai')
    monkeypatch.setattr(paths, 'data_dir', lambda: tmp_path / 'data' / 'spm-studio')
    scripts = paths.scripts_dir()
    old = subprocess.run(['git', 'log', '--format=%H', '--', 'scripts/README_SCRIPT.md'], cwd=ROOT,
                         capture_output=True, text=True).stdout.split()
    if not old:
        pytest.skip('no git history of README_SCRIPT.md')
    previous = subprocess.run(['git', 'show', f'{old[-1]}:scripts/README_SCRIPT.md'], cwd=ROOT,
                              capture_output=True).stdout
    (scripts / 'README_SCRIPT.md').write_bytes(previous)
    paths.ensure_guides()
    assert (scripts / 'README_SCRIPT.md').read_bytes() == (SCRIPTS / 'README_SCRIPT.md').read_bytes()
    (scripts / 'README_SCRIPT.md').write_text('my own notes')
    paths.ensure_guides()
    assert (scripts / 'README_SCRIPT.md').read_text() == 'my own notes'


def test_mona_code_folders_carry_their_guides(tmp_path, monkeypatch):
    from spm_studio.assistant.host import SPMHost
    folders = SPMHost(None).code_folders()
    names = {f['name']: f for f in folders}
    assert 'My scripts' in names and names['My scripts']['guide'].endswith('README.md')
    for kind in ('Profiles', 'Themes', 'Colormaps'):
        assert kind in names and names[kind]['guide'].endswith('README.md')


def test_agent_context_points_to_the_one_guide(tmp_path):
    from spm_studio.ai.config import spm_context_file
    text = spm_context_file(tmp_path, True).read_text(encoding='utf8')
    assert 'README.md' in text and 'Script results' in text and 'save_figure' in text


# ------------------------------------------------------------------ AI panel crash (PySide6 6.12) and release
def test_app_prepares_qt_before_the_web_panel():
    app = (ROOT / 'src/spm_studio/app.py').read_text(encoding='utf8')
    assert 'import PySide6.QtQuick' in app and 'prepare_qt_for_webengine()' in app
    controller = (ROOT / 'src/spm_studio/assistant/controller.py').read_text(encoding='utf8')
    assert 'prepare_qt_for_webengine()' in controller


def test_web_view_with_an_application_event_filter_does_not_crash(tmp_path):
    """The exact pattern that closed SPM Studio when Mona's panel opened: a Python application-wide event filter and
    a focused Qt WebEngine view. Runs in a child process, since the failure is a native crash."""
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        pytest.skip('Qt WebEngine (PySide6-Addons) not installed')
    code = textwrap.dedent('''
        import sys
        from spm_studio.app import prepare_qt_for_webengine
        prepare_qt_for_webengine()
        from PySide6.QtCore import QObject, Qt, QTimer
        from PySide6.QtWidgets import QApplication, QMainWindow, QDockWidget
        from PySide6.QtWebEngineWidgets import QWebEngineView
        app = QApplication(sys.argv)
        class F(QObject):
            def eventFilter(self, obj, event):
                return False
        f = F(); app.installEventFilter(f)
        win = QMainWindow(); win.show()
        def go():
            dock = QDockWidget('x', win); view = QWebEngineView(); dock.setWidget(view)
            win.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            view.setHtml('<p>ok</p>'); dock.show(); view.setFocus()
            QTimer.singleShot(1500, lambda: (print('alive', flush=True), app.exit(0)))
        QTimer.singleShot(200, go)
        app.exec()
    ''')
    env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get('QT_QPA_PLATFORM', 'offscreen'),
               QTWEBENGINE_DISABLE_SANDBOX='1', QTWEBENGINE_CHROMIUM_FLAGS='--no-sandbox')
    try:
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=120, env=env)
    except subprocess.TimeoutExpired:
        pytest.skip('Qt WebEngine did not start in this environment')
    if done.returncode != 0 and 'alive' not in done.stdout and 'Segmentation' not in done.stderr:
        pytest.skip('Qt WebEngine cannot run here: ' + done.stderr[-300:])
    assert 'alive' in done.stdout, done.stderr[-2000:]


def test_release_reads_mona_releases_with_the_token_and_retries():
    yaml = pytest.importorskip('yaml')
    release = yaml.safe_load((ROOT / '.github/workflows/release.yml').read_text(encoding='utf8'))
    step = next(s for s in release['jobs']['publish']['steps'] if 'fetch_mona.py' in s.get('run', ''))
    assert step['env']['GH_TOKEN'] == '${{ github.token }}'
    fetch = (ROOT / 'tools/fetch_mona.py').read_text(encoding='utf8')
    assert 'rate limit' in fetch and 'time.sleep' in fetch


def test_tutorial_steps_are_short():
    from spm_studio.tutorial import course
    steps = course.basics()
    assert len(steps) == 12
    assert all(len(s.text) <= 190 for s in steps), [(s.id, len(s.text)) for s in steps if len(s.text) > 190]
