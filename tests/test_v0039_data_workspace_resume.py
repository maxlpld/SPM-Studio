"""v0.0.39 — data tables (Import), the workspace of a project (saved while edited, earlier states) and Resume.

The three parts are tested from the bottom up: the Qt-free cores (tables, formulas, fits, the store, the archive),
plots of tables as figure documents, the Figure editor saving on its own, and finally the whole flow in the main
window, including a session that ends without being closed.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import zipfile
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from spm_studio.core import datatable as dt, project as proj, workspace as ws      # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TUTORIAL = ROOT / 'src' / 'spm_studio' / 'resources' / 'tutorial_scan' / '20261119-KBr001_008.sxm'


# ============================================================================================ data tables
def test_text_tables_are_read_whatever_their_dialect(tmp_path):
    (tmp_path / 'a.csv').write_text('Bias (V),Current [nA],Label\n0.0,1.5,up\n0.1,1.7,up\n0.2,,down\n0.3,2.4,down\n')
    table = dt.read_table(tmp_path / 'a.csv')
    assert [(c.name, c.unit, c.text) for c in table.columns] == [('Bias', 'V', False), ('Current', 'nA', False),
                                                                 ('Label', '', True)]
    assert table.rows == 4 and np.isnan(table.column('Current').values[2]), 'a missing value is empty, not zero'
    assert table.column('Label').values == ['up', 'up', 'down', 'down']
    # semicolons with decimal commas, after comment lines
    (tmp_path / 'b.txt').write_text('# made by a simulation\n# T = 4 K\nx;y\n1,5;2,25\n2,5;6,25\n3,5;12,25\n')
    table = dt.read_table(tmp_path / 'b.txt')
    assert table.names() == ['x', 'y'] and np.allclose(table.column('y').values, [2.25, 6.25, 12.25])
    assert table.notes == ['# made by a simulation', '# T = 4 K']
    # a Nanonis spectroscopy file: a header of key/value lines, then [DATA]
    (tmp_path / 'c.dat').write_text('Experiment\tbias spectroscopy\nDate\t01.01.2026\n\n[DATA]\n'
                                    'Bias calc (V)\tCurrent (A)\n-1.0\t1e-12\n-0.5\t2e-12\n0\t3e-12\n')
    table = dt.read_table(tmp_path / 'c.dat')
    assert table.names() == ['Bias calc', 'Current'] and [c.unit for c in table.columns] == ['V', 'A']
    assert table.rows == 3 and table.notes[0].startswith('Experiment')
    # no header at all, columns separated by spaces
    (tmp_path / 'd.dat').write_text('  1.0   2.0   3.0\n  2.0   4.0   6.0\n')
    assert dt.read_table(tmp_path / 'd.dat').names() == ['A', 'B', 'C']
    # names, then a line of units (as OriginPro writes)
    (tmp_path / 'e.csv').write_text('Long name,Second\nV,A\n1,2\n3,4\n')
    table = dt.read_table(tmp_path / 'e.csv')
    assert table.names() == ['Long name', 'Second'] and [c.unit for c in table.columns] == ['V', 'A']


def test_arrays_and_errors(tmp_path):
    np.save(tmp_path / 'g.npy', np.arange(12.0).reshape(4, 3))
    assert dt.read_table(tmp_path / 'g.npy').names() == ['A', 'B', 'C']
    np.savez(tmp_path / 'h.npz', x=np.arange(5.0), y=np.arange(5.0) ** 2, T=4.2)
    table = dt.read_table(tmp_path / 'h.npz')
    assert table.names() == ['x', 'y'] and table.notes == ['T = 4.2']
    np.save(tmp_path / 'image.npy', np.zeros((600, 600)))
    with pytest.raises(dt.TableError, match='image or a matrix'):
        dt.read_table(tmp_path / 'image.npy')
    (tmp_path / 'empty.csv').write_text('a,b\n')
    with pytest.raises(dt.TableError):
        dt.read_table(tmp_path / 'empty.csv')
    with pytest.raises(dt.TableError, match='does not exist'):
        dt.read_table(tmp_path / 'gone.csv')
    (tmp_path / 'binary.dat').write_bytes(bytes(range(256)) * 20)
    with pytest.raises(dt.TableError):
        dt.read_table(tmp_path / 'binary.dat')


def test_a_folder_lists_data_but_not_notes(tmp_path):
    (tmp_path / 'notes.txt').write_text('These are my notes\nabout 3 things\n1. one\n')
    (tmp_path / 'log.out').write_text('step 1 done\nstep 2 done\n')
    (tmp_path / 'xy.txt').write_text('1 2\n3 4\n5 6\n7 8\n')
    (tmp_path / 'a.csv').write_text('a,b\n1,2\n')
    (tmp_path / 'Script results').mkdir()
    (tmp_path / 'Script results' / 'r.csv').write_text('a,b\n1,2\n')
    assert [Path(p).name for p in dt.find_data_files(tmp_path)] == ['a.csv', 'xy.txt']


def _table():
    table = dt.DataTable('T')
    table.add_column('Bias', [0.0, 1.0, 2.0, 3.0], 'V')
    table.add_column('Current', [1.0, 3.0, 5.0, 7.0], 'nA')
    return table


def test_formulas_calculate_and_follow_the_table():
    table = _table()
    table.add_column('G')
    table.set_formula('G', 'Current / max(Current)')
    assert np.allclose(table.column('G').values, [1 / 7, 3 / 7, 5 / 7, 1.0])
    table.add_column('my col', [1.0, 2.0, 3.0, 4.0])
    table.add_column('H')
    table.set_formula('H', 'col("my col")**2 + i')
    assert np.allclose(table.column('H').values, [1, 5, 11, 19])
    table.set_cell(3, table.index('Current'), '14')               # a cell changes: the formulas follow
    assert np.allclose(table.column('G').values, [1 / 14, 3 / 14, 5 / 14, 1.0])
    assert table.rename('Current', 'I') == 'I' and table.column('G').formula == 'I / max(I)'
    with pytest.raises(dt.TableError, match='calculated'):
        table.set_cell(0, table.index('G'), '1')
    table.sort('I', descending=True)
    assert list(table.column('Bias').values) == [3.0, 2.0, 1.0, 0.0]


@pytest.mark.parametrize('text', ['__import__("os").system("x")', 'open("x")', 'Bias.real', '[1, 2]', 'lambda: 1',
                                  'Bias if 1 else 2', '(1).__class__', 'exec("1")', 'G'])
def test_a_formula_is_read_never_run(text):
    """A formula can come from a project file made by someone else: only arithmetic is possible."""
    table = _table()
    table.add_column('G')
    with pytest.raises(dt.TableError):
        dt.evaluate(table, text, skip='G')


def test_fits_statistics_and_derived_columns():
    rng = np.random.default_rng(3)
    x = np.linspace(-5, 5, 200)
    y = 3 * x + 2 + 0.1 * rng.standard_normal(200)
    result = dt.fit(x, y, 'linear')
    slope, cov = np.polyfit(x, y, 1, cov=True)
    assert np.allclose(result['values'], slope) and np.allclose(result['errors'], np.sqrt(np.diag(cov)), rtol=1e-6)
    # large x values (nanometres written in metres, frequencies in Hz) must not spoil a polynomial fit
    big = x * 1e9 + 5e9
    result = dt.fit(big, 2 * big ** 2 + 3, 'quadratic')
    assert abs(result['values'][0] - 2) < 1e-9 and result['r2'] > 0.999999
    result = dt.fit(x, 1 + 4 * np.exp(-0.5 * ((x - 1) / 0.7) ** 2), 'gaussian')
    assert np.allclose(result['values'], [1, 4, 1, 0.7], atol=1e-6)
    result = dt.fit(x, 1 + 4 * 0.5 ** 2 / ((x - 1) ** 2 + 0.5 ** 2), 'lorentzian')
    assert np.allclose(np.abs(result['values']), [1, 4, 1, 0.5], atol=1e-6)
    with pytest.raises(dt.TableError, match='at least'):
        dt.fit([1, 2], [1, 2], 'quadratic')
    stats = dt.statistics(_table(), ['Current'])[0]
    assert (stats['n'], stats['mean'], stats['min'], stats['max'], stats['sum']) == (4, 4.0, 1.0, 7.0, 16.0)
    assert np.allclose(dt.derivative(x, x ** 2)[5:-5], 2 * x[5:-5])
    assert abs(dt.integral(x, np.ones_like(x))[-1] - 10.0) < 1e-9
    assert dt.normalise([1, 2, 4])[-1] == 1.0 and list(dt.normalise([1, 2, 3], 'range')) == [0.0, 0.5, 1.0]
    assert np.allclose(dt.smooth([0, 0, 3, 0, 0], 3), [0, 1, 1, 1, 0])


def test_long_curves_are_thinned_without_losing_their_shape():
    n = 400_000
    x = np.linspace(0, 100, n)
    y = np.sin(x)
    y[123_457] = 25.0                                             # one sharp peak
    y[300_001] = -31.0
    xs, ys = dt.decimate(x, y, 20_000)
    assert xs.size <= 21_000 and ys.max() == 25.0 and ys.min() == -31.0, 'peaks survive'
    assert xs[0] == x[0] and xs[-1] == x[-1] and np.all(np.diff(xs) > 0)
    same_x, same_y = dt.decimate(x[:100], y[:100], 20_000)
    assert same_x.size == 100


def test_the_table_file_keeps_everything(tmp_path):
    table = _table()
    table.add_column('Label', ['a', 'b', 'c', 'd'], text=True)
    table.add_column('G')
    table.set_formula('G', 'Current * 2')
    table.plot = {'kind': 'points', 'x': 'Bias', 'y': ['G']}
    table.notes = ['# note']
    path = dt.save(table, tmp_path / 't.spmtable')
    again = dt.read_table(path)
    assert again.names() == table.names() and again.column('G').formula == 'Current * 2'
    assert again.column('Label').values == ['a', 'b', 'c', 'd'] and again.plot == table.plot
    assert np.array_equal(again.column('Current').values, table.column('Current').values)
    assert not list(tmp_path.glob('*.tmp'))
    csv = dt.write_csv(table, tmp_path / 'out.csv')
    assert dt.read_table(csv).names() == table.names()
    with pytest.raises(dt.TableError):
        dt.from_document({'format': 'something else'})


# ============================================================================================ the workspace
def test_the_store_keeps_items_and_their_earlier_states(tmp_path):
    store = ws.Store(tmp_path / 'P' / 'Workspace')
    first = store.add('figure', 'Fig: one/two', '{"v":1}')
    second = store.add('figure', 'Fig: one/two', '{"v":10}')
    assert first['file'] == 'Figures/Fig one two.spmfig' and second['file'] == 'Figures/Fig one two 2.spmfig'
    store.write(first['id'], '{"v":2}')
    store.write(first['id'], '{"v":3}')
    assert store.read(first['id']) == '{"v":3}', 'a reader sees what is waiting to be written'
    ws.writer().flush()
    assert (store.root / first['file']).read_text() == '{"v":3}'
    versions = store.versions(first['id'])
    assert [(v['reason'], v['path'].read_text()) for v in versions] == [('opened', '{"v":1}')], \
        'the state before the first change of a session is kept, once'
    store._last_snapshot[first['id']] -= ws.SNAPSHOT_SECONDS + 1          # … then every few minutes
    store.write(first['id'], '{"v":4}')
    ws.writer().flush()
    assert [v['reason'] for v in store.versions(first['id'])] == ['auto', 'opened']
    assert not list((tmp_path / 'P').rglob('*.tmp'))
    # another start of the program finds everything
    again = ws.Store(tmp_path / 'P' / 'Workspace')
    assert {i['name'] for i in again.items()} == {'Fig: one/two'} and len(again.items()) == 2
    assert again.by_file(store.root / first['file'])['id'] == first['id']
    # the index is lost: the files are listed again
    (store.root / ws.INDEX).unlink()
    assert sorted(i['name'] for i in ws.Store(store.root).items()) == ['Fig one two', 'Fig one two 2']


def test_history_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(ws, 'KEEP_VERSIONS', 5)
    store = ws.Store(tmp_path / 'Workspace')
    item = store.add('table', 'T', '0')
    for n in range(1, 12):
        store._last_snapshot.pop(item['id'], None)
        store.write(item['id'], str(n))
        ws.writer().flush()
    assert len(store.versions(item['id'])) == 5
    assert store.versions(item['id'])[0]['path'].read_text() == '10', 'the newest states are the ones kept'


def test_a_removed_item_can_still_be_found_by_hand(tmp_path):
    store = ws.Store(tmp_path / 'Workspace')
    item = store.add('table', 'T', 'content')
    store.remove(item['id'])
    assert store.items() == [] and not (store.root / item['file']).exists()
    assert [v['path'].read_text() for v in store._versions(item['id'])] == ['content']


def test_an_unsaved_session_moves_into_its_project(tmp_path):
    session = ws.Store(tmp_path / 'recovery' / 'work')
    table = session.add('table', 'T', '{}')
    session.write(table['id'], '{"x":1}')
    ws.writer().flush()
    project = ws.Store(tmp_path / 'P' / 'Workspace')
    project.add('table', 'T', 'already there')
    assert session.move_to(tmp_path / 'P' / 'Workspace')
    moved = ws.Store(tmp_path / 'P' / 'Workspace')
    assert sorted(i['file'] for i in moved.items()) == ['Tables/T 2.spmtable', 'Tables/T.spmtable']
    assert moved.read(table['id']) == '{"x":1}' and len(moved.versions(table['id'])) == 1
    assert not (tmp_path / 'recovery' / 'work').exists()


def test_result_figures_changed_here_are_remembered(tmp_path):
    project = tmp_path / 'P'
    figure = project / 'Script results' / 'X' / 'r.spmfig'
    figure.parent.mkdir(parents=True)
    figure.write_text('before')
    store = ws.Store(project / 'Workspace')
    assert store.snapshot_file(figure) is not None
    figure.write_text('after')
    assert store.snapshot_file(figure) is None, 'not again within a few minutes'
    assert [v['path'].read_text() for v in store.versions_of_file(figure)] == ['before']
    ws.writer().flush()
    tracked = ws.Store(project / 'Workspace').tracked_files()
    assert [t['path'].resolve() for t in tracked] == [figure.resolve()]
    index = json.loads((project / 'Workspace' / ws.INDEX).read_text())
    assert str(tmp_path) not in json.dumps(index), 'a file of the project is stored relative to it'


def _project_for_archive(tmp_path):
    project = tmp_path / 'P'
    (tmp_path / 'elsewhere').mkdir()
    (tmp_path / 'elsewhere' / 's1.sxm').write_text('scan outside')
    (tmp_path / 'elsewhere' / 'data.csv').write_text('a,b\n1,2\n')
    project.mkdir()
    (project / 'in.sxm').write_text('scan inside')
    (project / 'Script results' / 'X').mkdir(parents=True)
    (project / 'Script results' / 'X' / 'r.svg').write_text('<svg/>')
    store = ws.Store(project / 'Workspace')
    item = store.add('figure', 'Fig', '{}')
    store.write(item['id'], '{"changed":1}')
    ws.writer().flush()
    outside = str(tmp_path / 'elsewhere' / 's1.sxm')
    doc = proj.new_document('P', project)
    doc['scans'] = [outside, 'in.sxm']
    doc['current'] = outside
    doc['data'] = [{'id': '1', 'path': str(tmp_path / 'elsewhere' / 'data.csv'), 'name': 'data', 'store': '', 'plot': {}}]
    doc['state'] = {'views': {outside: {'channel': 'Z'}},
                    'styles': {proj.key_text((outside, 'Z', 'forward')): {'cmap': 'gray'}}}
    return project, doc


def test_the_archive_opens_on_another_computer(tmp_path):
    project, doc = _project_for_archive(tmp_path)
    before = json.dumps(doc, sort_keys=True)
    result = ws.export_archive(project, doc, tmp_path / 'out' / ('P' + ws.ARCHIVE_SUFFIX))
    assert json.dumps(doc, sort_keys=True) == before, 'the project itself is not changed'
    names = sorted(zipfile.ZipFile(result['path']).namelist())
    assert names == ['P/External files/data.csv', 'P/External files/s1.sxm', 'P/Script results/X/r.svg',
                     'P/Workspace/Figures/Fig.spmfig', 'P/Workspace/index.json', 'P/in.sxm',
                     'P/spm-studio-project.json'], 'everything needed, and no History unless asked'
    assert result['external'] == 2 and result['missing'] == []
    unpacked = ws.import_archive(result['path'], tmp_path / 'other computer')
    got = proj.load_project(unpacked)
    assert got['scans'] == ['External files/s1.sxm', 'in.sxm'] and got['data'][0]['path'] == 'External files/data.csv'
    assert list(got['state']['views']) == ['External files/s1.sxm']
    assert all(Path(proj.from_stored_path(s, unpacked)).is_file() for s in got['scans'])
    text = json.dumps(got) + (unpacked / 'Workspace' / 'index.json').read_text()
    assert str(tmp_path / 'elsewhere') not in text and str(project) not in text, 'no path of the first computer'
    with_history = ws.export_archive(project, doc, tmp_path / 'out' / 'h.zip', history=True)
    assert any('/backup/graph/' in n for n in zipfile.ZipFile(with_history['path']).namelist())


def test_an_archive_cannot_write_outside_its_folder(tmp_path):
    bad = tmp_path / 'bad.zip'
    with zipfile.ZipFile(bad, 'w') as bundle:
        bundle.writestr('x/' + proj.PROJECT_FILE, '{}')
        bundle.writestr('../evil.txt', 'no')
    with pytest.raises(ValueError, match='outside'):
        ws.import_archive(bad, tmp_path / 'target')
    assert not (tmp_path / 'evil.txt').exists()
    plain = tmp_path / 'plain.zip'
    with zipfile.ZipFile(plain, 'w') as bundle:
        bundle.writestr('readme.txt', 'hello')
    with pytest.raises(ValueError, match='does not contain'):
        ws.import_archive(plain, tmp_path / 'target2')


def test_the_state_of_one_scan_can_be_taken_out_and_put_back():
    doc = proj.new_document('x')
    doc['state'] = {'views': {'a.sxm': {'channel': 'Z', 'crop_region': {'left': 1}}, 'b.sxm': {'channel': 'Z'}},
                    'pipelines': {proj.key_text(('a.sxm', 'Z', 'forward')): [{'operation': 'plane', 'params': {}}],
                                  proj.key_text(('b.sxm', 'Z', 'forward')): [{'operation': 'x'}]}}
    assert proj.scan_work(doc, 'a.sxm') == ['1 processing step', 'cropped'] and proj.scan_work(doc, 'c.sxm') == []
    state = proj.scan_state(doc, 'a.sxm')
    other = proj.new_document('y')
    proj.set_scan_state(other, 'a.sxm', state)
    assert proj.scan_state(other, 'a.sxm') == state
    assert proj.scan_digests(doc)['a.sxm'] != proj.scan_digests(doc)['b.sxm']
    digest_b = proj.scan_digest(doc, 'b.sxm')
    proj.set_scan_state(doc, 'a.sxm', proj.scan_state(other, 'never seen'))     # back to "as loaded"
    assert proj.scan_work(doc, 'a.sxm') == [] and proj.scan_digest(doc, 'b.sxm') == digest_b, 'b is untouched'


# ============================================================================================ plots of tables
def _spectrum():
    rng = np.random.default_rng(0)
    x = np.linspace(-2, 2, 300)
    table = dt.DataTable('Spectrum')
    table.add_column('Bias', x, 'V')
    table.add_column('dIdV', 1 + 3 * np.exp(-0.5 * ((x - 0.3) / 0.25) ** 2) + 0.05 * rng.standard_normal(300), 'nS')
    table.add_column('Current', np.cumsum(table.column('dIdV').values) * 0.01, 'nA')
    table.add_column('err', 0.05 + 0 * x, 'nS')
    return table


@pytest.mark.parametrize('spec', [
    {'kind': 'line', 'x': 'Bias', 'y': ['dIdV', 'Current'], 'fit': 'gaussian'},
    {'kind': 'points', 'x': 'Bias', 'y': ['dIdV']},
    {'kind': 'errorbars', 'x': 'Bias', 'y': ['dIdV'], 'yerr': 'err'},
    {'kind': 'bars', 'x': 'Bias', 'y': ['dIdV']},
    {'kind': 'histogram', 'y': ['dIdV', 'Current']},
    {'kind': 'line+points', 'x': '', 'y': ['Current'], 'logy': True, 'title': 'Log'},
    {'kind': 'line', 'x': 'Bias', 'y': ['Current'], 'logy': True, 'grid': True},     # less than a decade
], ids=lambda s: s['kind'] + ('-log' if s.get('logy') else ''))
def test_a_plot_of_a_table_is_an_editable_figure(spec):
    """What the Figure editor opens is the plot that was previewed: drawn again from its document, it is the same."""
    pytest.importorskip('matplotlib')
    from spm_studio.figures import dataplot, verify
    table = _spectrum()
    fig, notes = dataplot.figure(table, spec)
    doc, _ = dataplot.build(table, spec)
    assert verify.check(fig, doc) == '', verify.check(fig, doc)
    plot = doc['items'][0]
    assert plot['type'] == 'plot' and plot['series'], 'curves are data, not a picture'
    if spec.get('fit'):
        assert any('Gaussian' in n and 'R²' in n for n in notes)
        assert [s['label'] for s in plot['series']][-1] == 'Gaussian fit'
    if spec['kind'] != 'histogram' and spec.get('x'):
        assert plot['xaxis']['label']['text'] == 'Bias (V)'


def test_a_long_table_is_plotted_from_fewer_points_and_says_so():
    pytest.importorskip('matplotlib')
    from spm_studio.figures import dataplot, model
    n = 300_000
    table = dt.DataTable('Long')
    table.add_column('t', np.linspace(0, 100, n), 's')
    table.add_column('v', np.sin(np.linspace(0, 100, n)), 'V')
    started = time.perf_counter()
    doc, notes = dataplot.build(table)
    assert time.perf_counter() - started < 5.0
    assert any('300,000 points' in n for n in notes)
    series = doc['items'][0]['series'][0]
    assert model.get_array(doc, series['x']).size <= 21_000
    assert table.rows == n, 'the table keeps every point'
    assert dataplot.spec_of(table)['x'] == 't' and dataplot.spec_of(table)['y'] == ['v']


def test_plot_choices_are_made_valid():
    from spm_studio.figures import dataplot
    table = _spectrum()
    spec = dataplot.spec_of(table, {'kind': 'pie', 'x': 'gone', 'y': ['dIdV', 'gone'], 'bins': 10 ** 9, 'fit': 'magic'})
    assert spec['kind'] == 'line' and spec['x'] == '' and spec['y'] == ['dIdV'] and spec['bins'] == 2000
    assert spec['fit'] == ''
    with pytest.raises(dt.TableError, match='at least one column'):
        dataplot.figure(table, {'kind': 'line', 'y': []})


# ============================================================================================ Qt
@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _own_settings(tmp_path, monkeypatch):
    for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'APPDATA', 'LOCALAPPDATA'):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    yield
    ws.writer().flush()


def _pump(app, seconds=0.2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def _wait(app, condition, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return bool(condition())


def test_the_figure_editor_saves_while_you_edit_and_can_go_back(app, tmp_path):
    pytest.importorskip('matplotlib')
    from spm_studio.figures import dataplot, model, studio
    store = ws.Store(tmp_path / 'P' / 'Workspace')
    window = studio.FigureStudio()
    window.store = lambda: store
    try:
        empty = window.new_figure()
        window.autosave_now()
        assert empty.path is None and store.items() == [], 'an untouched empty page is not kept'
        doc, _ = dataplot.build(_spectrum(), {'kind': 'line', 'x': 'Bias', 'y': ['dIdV']})
        tab = window.open_document(doc, name='My plot')
        assert tab.path is not None and tab.item_id and tab.path.parent.name == 'Figures'
        assert [i['name'] for i in store.items()] == ['My plot'], 'kept in the project the moment it is made'
        plot = tab.doc['items'][0]
        start = (plot['x'], plot['y'])
        tab.scene.edit(lambda: model.move(tab.doc, [plot['id']], 7.0, 3.0))
        assert tab.unsaved and window._autosave.isActive(), 'a save is on its way without being asked for'
        window.autosave_now()
        ws.writer().flush()
        on_disk = model.load(tab.path)['items'][0]
        assert (on_disk['x'], on_disk['y']) == (start[0] + 7.0, start[1] + 3.0)
        assert not tab.unsaved and not tab.scene.modified and not tab.title().endswith('•')
        versions = store.versions(tab.item_id)
        assert len(versions) == 1 and versions[0]['reason'] == 'opened', 'the state before the change is kept'
        # History: back to the first state, as one step that Undo takes back
        state = model.state_of(tab.doc, model.loads(store.read_version(versions[0])))
        tab.scene.edit(lambda: model.restore(tab.doc, state))
        now = tab.doc['items'][0]
        assert (now['x'], now['y']) == start
        tab.scene.undo()
        assert (tab.doc['items'][0]['x'], tab.doc['items'][0]['y']) == (start[0] + 7.0, start[1] + 3.0)
        # closing never asks about a figure that is kept in the project
        asked = []
        window._confirm_close = lambda _tab: asked.append(1) or False
        assert window.close_tab(window.tabs.indexOf(tab)) and not asked
        # … and it opens again as it was left
        again = window.open_file(store.root / store.items()[0]['file'])
        assert again.item_id == store.items()[0]['id'] and again.doc['items'][0]['x'] == start[0] + 7.0
    finally:
        for index in range(window.tabs.count()):
            window.tabs.widget(index).scene.modified = False
        window.close()
        window.deleteLater()
        app.processEvents()


def test_a_result_figure_is_saved_but_its_pictures_wait_for_export(app, tmp_path):
    pytest.importorskip('matplotlib')
    from spm_studio.figures import dataplot, model, paint, studio
    results = tmp_path / 'P' / 'Script results' / 'Tool'
    results.mkdir(parents=True)
    doc, _ = dataplot.build(_spectrum(), {'kind': 'line', 'x': 'Bias', 'y': ['dIdV']})
    source = model.save(doc, results / 'scan_tool_plot.spmfig')
    paint.export_formats(doc, results / 'scan_tool_plot', ['png'], dpi=80)
    picture = results / 'scan_tool_plot.png'
    picture_before = picture.read_bytes()
    store = ws.Store(tmp_path / 'P' / 'Workspace')
    window = studio.FigureStudio()
    window.store = lambda: store
    try:
        tab = window.open_file(picture)
        assert tab.path == source and tab.targets and not tab.item_id
        plot = tab.doc['items'][0]
        tab.scene.edit(lambda: model.setp(plot, 'xaxis.label.text', 'Changed'))
        window.autosave_now()
        saved = model.load(source)
        assert saved['items'][0]['xaxis']['label']['text'] == 'Changed' and saved.get('pending_export') is True
        assert picture.read_bytes() == picture_before, 'pictures change only when the figure is exported'
        assert tab.scene.modified and tab.title().endswith('•'), 'the tab shows that an export is due'
        assert [v['reason'] for v in store.versions_of_file(source)] == ['opened']
        old = model.loads(store.read_version(store.versions_of_file(source)[0]))
        assert old['items'][0]['xaxis']['label']['text'] == 'Bias (V)'
        assert window.export_tab(tab, base=results / 'scan_tool_plot', formats=['png'], dpi=80, replace=True)
        assert picture.read_bytes() != picture_before and 'pending_export' not in model.load(source)
        assert not tab.scene.modified
        assert [v['reason'] for v in store.versions_of_file(source)][0] == 'export'
    finally:
        for index in range(window.tabs.count()):
            window.tabs.widget(index).scene.modified = False
        window.close()
        window.deleteLater()
        app.processEvents()


def test_without_a_workspace_the_editor_saves_by_hand_as_before(app, tmp_path):
    from spm_studio.figures import model, studio
    window = studio.FigureStudio()
    try:
        tab = window.new_figure()
        tab.scene.edit(lambda: model.add(tab.doc, {**model.item_defaults('text'), 'id': 't1', 'text': 'Hello'}))
        window.autosave_now()
        assert tab.path is None and tab.scene.modified and not window.act_history.isEnabled()
        assert not window._autosave.isActive()
    finally:
        tab.scene.modified = False
        window.close()
        window.deleteLater()
        app.processEvents()


def test_the_data_view_edits_calculates_and_plots(app):
    pytest.importorskip('matplotlib')
    from PySide6.QtCore import Qt
    from spm_studio.ui.data_view import ColumnDialog, DataView
    view = DataView()
    view.resize(1100, 700)
    table = _spectrum()
    changed, plots, opened = [], [], []
    view.changed.connect(lambda: changed.append(1))
    view.plotChanged.connect(lambda: plots.append(1))
    view.openFigure.connect(lambda doc, name: opened.append((doc, name)))
    try:
        view.set_table(table, info='spectrum.csv')
        view.show()
        _pump(app, 0.4)
        assert view.model.rowCount() == 300 and view.model.columnCount() == 4
        assert view.model.headerData(0, Qt.Orientation.Horizontal) == 'Bias\nV'
        assert '300 rows × 4 columns' in view.info.text() and not view.preview.pixmap().isNull()
        assert view.x.currentData() == 'Bias' and table.plot['y'] == ['dIdV', 'Current', 'err']
        # typing in a cell
        index = view.model.index(0, 1)
        assert not view.model.setData(index, 'not a number') and not changed
        assert view.model.setData(index, '42') and changed and table.column('dIdV').values[0] == 42.0
        view.undo()
        assert table.column('dIdV').values[0] != 42.0 and view.btn_redo.isEnabled()
        # a calculated column, through the dialog's own check
        dialog = ColumnDialog(table, view)
        dialog.name.setText('G')
        dialog.formula.setText('dIdV / ')
        assert not dialog._check() and dialog.state.text()
        dialog.formula.setText('dIdV / max(dIdV)')
        assert dialog._check() and dialog.state.text().startswith('First values')
        dialog.deleteLater()
        view._before()
        table.add_column('G')
        table.set_formula('G', 'dIdV / max(dIdV)')
        view._after(structure=True)
        assert view.model.columnCount() == 5 and not (view.model.flags(view.model.index(0, 4)) & Qt.ItemFlag.ItemIsEditable)
        assert 'dIdV / max(dIdV)' in view.model.headerData(4, Qt.Orientation.Horizontal)
        # the plot follows the choices
        before = len(plots)
        view.kind.setCurrentIndex(view.kind.findData('points'))
        view.fit.setCurrentIndex(view.fit.findData('gaussian'))
        assert len(plots) > before and table.plot['kind'] == 'points' and table.plot['fit'] == 'gaussian'
        view._draw_preview()
        assert 'Gaussian' in view.notes.text() and view.btn_open.isEnabled()
        view.btn_open.click()
        assert opened and opened[0][0]['items'][0]['type'] == 'plot' and opened[0][1].startswith('Spectrum')
        # nothing ticked: a hint instead of a plot, and nothing to open
        for row in range(view.y.count()):
            view.y.item(row).setCheckState(Qt.CheckState.Unchecked)
        view._draw_preview()
        assert not view.btn_open.isEnabled() and 'Tick' in view.preview.text()
    finally:
        view.close()
        view.deleteLater()
        app.processEvents()


def test_a_million_rows_stay_usable(app):
    """Only what is visible is drawn, and the plot is made from a thinned copy."""
    pytest.importorskip('matplotlib')
    from spm_studio.ui.data_view import DataView
    n = 1_000_000
    table = dt.DataTable('Big')
    table.add_column('t', np.linspace(0, 100, n), 's')
    table.add_column('v', np.sin(np.linspace(0, 100, n)), 'V')
    view = DataView()
    view.resize(1100, 700)
    try:
        started = time.perf_counter()
        view.set_table(table)
        view.show()
        app.processEvents()
        view._draw_preview()
        view.view.scrollToBottom()
        app.processEvents()
        view.grab()
        assert time.perf_counter() - started < 6.0
        assert view.model.rowCount() == n and '1,000,000 points' in view.notes.text()
    finally:
        view.close()
        view.deleteLater()
        app.processEvents()


@pytest.fixture()
def main_window(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / 'qsettings'))
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(tmp_path / 'qsettings'))
    from spm_studio.figures import studio
    from spm_studio.ui.main_window import MainWindow
    studio._INSTANCE['window'] = None
    windows = []

    def make():
        window = MainWindow()
        window.resize(1400, 860)
        windows.append(window)
        return window
    yield make
    editor = studio._INSTANCE.get('window')
    if editor is not None:
        for index in range(editor.tabs.count()):
            editor.tabs.widget(index).scene.modified = False
        editor.close()
        editor.deleteLater()
        studio._INSTANCE['window'] = None
    for window in windows:
        window.close()
        window.deleteLater()
    app.processEvents()


def _project(tmp_path):
    folder = tmp_path / 'Project'
    folder.mkdir()
    shutil.copy(TUTORIAL, folder / 'scan.sxm')
    x = np.linspace(-1, 1, 201)
    np.savetxt(folder / 'spectrum.csv', np.c_[x, 1 + 2 * np.exp(-0.5 * ((x - 0.2) / 0.15) ** 2)], delimiter=',',
               header='Bias (V),dIdV (nS)', comments='')
    outside = tmp_path / 'simulation'
    outside.mkdir()
    np.savetxt(outside / 'energy.dat', np.c_[np.arange(50), np.exp(-np.arange(50) / 10)], header='step energy')
    (outside / 'notes.txt').write_text('just some notes\nnothing here\n')
    return folder, outside


def test_import_is_one_command_for_scans_and_data(main_window, app, tmp_path):
    window = main_window()
    assert window.open_button.accessibleName() == 'Import' and 'data files' in window.open_button.toolTip()
    assert [a.text() for a in window.import_menu.actions() if a.text()] == \
        ['Files…', 'Folder…', 'New empty data table', 'Project archive…']
    assert window._shortcut_actions['file.open'].text().startswith('Import')
    assert not window.browser.data_box.isVisibleTo(window.browser), 'no Data list until there is data'
    folder, outside = _project(tmp_path)
    window.show()
    result = window.import_paths([str(folder / 'scan.sxm'), str(folder / 'spectrum.csv'), str(outside / 'notes.pdf')])
    assert (result['scans'], result['tables'], result['skipped']) == (1, 1, ['notes.pdf'])
    assert window.browser.files.count() == 1 and [i.name for i in window.workbench.items] == ['spectrum']
    assert window.browser.data_box.isVisibleTo(window.browser) and window.browser.data_title.text() == 'Data — 1 table'
    assert not window.workbench.showing_data, 'a scan came along: the scan is shown'
    again = window.import_paths([str(folder / 'spectrum.csv')])
    assert again['tables'] == 0 and len(window.workbench.items) == 1, 'the same file is listed once'
    # a folder: its scans and its data files, not its notes
    window.import_paths([str(outside)])
    assert _wait(app, lambda: len(window.workbench.items) == 2)
    assert sorted(i.name for i in window.workbench.items) == ['energy', 'spectrum']


def test_a_table_is_shown_changed_and_kept_beside_the_scans(main_window, app, tmp_path):
    pytest.importorskip('matplotlib')
    window = main_window()
    folder, _outside = _project(tmp_path)
    window.show()
    window.projects.open_folder(folder)
    assert _wait(app, lambda: window.scan is not None and len(window.workbench.items) == 1), \
        'a new project lists the scans and the data files of its folder'
    bench = window.workbench
    item = bench.items[0]
    bench.select_data(item.id)
    view = bench.view
    assert bench.showing_data and view.isVisibleTo(window) and view.model.rowCount() == 201
    assert not window.channel_scroll.isVisibleTo(window) and not window.right_tabs.isVisibleTo(window)
    assert window.scan is not None, 'the scan stays loaded behind'
    source_before = (folder / 'spectrum.csv').read_bytes()
    view._before()
    view.table().add_column('norm')
    view.table().set_formula('norm', 'dIdV / max(dIdV)')
    view._after(structure=True)
    assert bench._save_timer.isActive(), 'the change is on its way to the disk without being asked for'
    bench.save_tables()
    ws.writer().flush()
    assert item.store_id and (folder / 'Workspace' / 'Tables' / 'spectrum.spmtable').is_file()
    assert (folder / 'spectrum.csv').read_bytes() == source_before, 'the imported file is never changed'
    store = bench.store()
    versions = store.versions(item.store_id)
    assert [v['reason'] for v in versions] == ['import']
    assert dt.from_document(json.loads(store.read_version(versions[0]))).names() == ['Bias', 'dIdV']
    assert dt.from_document(json.loads(store.read(item.store_id))).names() == ['Bias', 'dIdV', 'norm']
    assert 'edited' in window.browser.data_files.item(0).text()
    # the project file knows the table, its changed state and its plot — with a path relative to the project
    view.fit.setCurrentIndex(view.fit.findData('gaussian'))
    doc = window.projects.capture()
    entry = doc['data'][0]
    assert entry['path'] == 'spectrum.csv' and entry['store'] == item.store_id and entry['plot']['fit'] == 'gaussian'
    assert doc['current_data'] == item.id
    # back to the scan with one click, everything as it was
    window.browser.files.itemClicked.emit(window.browser.files.item(0))
    assert not bench.showing_data and window.channel_scroll.isVisibleTo(window) and window.right_tabs.isVisibleTo(window)
    assert not view.isVisibleTo(window)
    # the plot becomes a figure of the project, and a scan joins it on the same page
    bench.select_data(item.id)
    view._draw_preview()
    view.btn_open.click()
    editor = window._figure_studio(show=False)
    tab = editor.tab()
    assert tab is not None and tab.item_id and tab.path.parent == folder / 'Workspace' / 'Figures'
    sources = window._figure_scan_sources()
    assert sources and editor.add_scan(sources[0][1]) is not None
    assert [label for label, _loader in editor.table_sources()] == ['spectrum']
    editor.autosave_now()
    ws.writer().flush()
    from spm_studio.figures import model
    assert sorted(i['type'] for i in model.load(tab.path)['items']) == ['plot', 'scan']


def test_a_session_that_ends_without_being_closed_is_resumed(main_window, app, tmp_path, monkeypatch):
    """The first window is never closed properly; a second start finds everything and offers it."""
    pytest.importorskip('matplotlib')
    from spm_studio.figures import model
    from spm_studio.ui import workbench as bench_module
    first = main_window()
    folder, _outside = _project(tmp_path)
    first.show()
    first.projects.open_folder(folder)
    assert _wait(app, lambda: first.scan is not None and len(first.workbench.items) == 1)
    bench = first.workbench
    bench.select_data(bench.items[0].id)
    view = bench.view
    view._before()
    view.table().add_column('norm')
    view.table().set_formula('norm', 'dIdV * 2')
    view._after(structure=True)
    view._draw_preview()
    view.btn_open.click()
    editor = first._figure_studio(show=False)
    tab = editor.tab()
    plot = tab.doc['items'][0]
    tab.scene.edit(lambda: model.setp(plot, 'xaxis.label.text', 'Edited before the crash'))
    # what the timers do within about a second (table, figure) and fifteen (project), then the process dies
    bench.save_tables()
    editor.autosave_now()
    first.projects.autosave()
    ws.writer().flush()
    first.projects._writer.flush()
    assert proj.load_state()['clean_exit'] is False
    figure_file = tab.path
    tab.scene.modified = False

    shown = {}

    def fake_exec(dialog):
        shown['crashed'] = any('not closed normally' in label.text()
                               for label in dialog.findChildren(bench_module.QLabel))
        shown['entries'] = [(e['kind'], e['title'], e['detail']) for e in dialog.entries()]
        for entry in dialog.entries():
            if entry['kind'] == 'figure':
                dialog.action = ('open', entry)
        return 1
    monkeypatch.setattr(bench_module.ResumeDialog, 'exec', fake_exec)
    second = main_window()
    second.show()
    assert second.resume_tool.accessibleName() == 'Resume'   # v0.0.42: icons only
    assert second.projects.restore_at_start()
    assert _wait(app, lambda: 'entries' in shown, 6.0), 'Resume opens by itself after a crash'
    assert shown['crashed']
    assert ('table', 'spectrum', 'Changed here, with a plot') in shown['entries']
    assert any(kind == 'figure' and detail == 'Figure of the project' for kind, _t, detail in shown['entries'])
    assert second.browser.files.count() == 1 and [i.name for i in second.workbench.items] == ['spectrum']
    reopened = second._figure_studio(show=False).tab()
    assert reopened is not None and reopened.path == figure_file
    assert reopened.doc['items'][0]['xaxis']['label']['text'] == 'Edited before the crash'
    # the table comes back with its calculated column and its plot
    second.workbench.select_data(second.workbench.items[0].id)
    table = second.workbench.view.table()
    assert table.names() == ['Bias', 'dIdV', 'norm'] and table.column('norm').formula == 'dIdV * 2'
    # the same list any time, from the button
    shown.clear()
    second.resume_tool.click()
    assert shown and not shown['crashed']


def test_a_scan_can_go_back_to_an_earlier_state(main_window, app, tmp_path):
    from spm_studio.core.models import ProcessingStep
    window = main_window()
    folder, _outside = _project(tmp_path)
    window.show()
    window.projects.open_folder(folder)
    assert _wait(app, lambda: window.scan is not None)
    scan = str((folder / 'scan.sxm').resolve())
    bench, store = window.workbench, window.workbench.store()
    window.projects.autosave()
    assert store.project_versions() == [] and not (folder / 'Workspace').exists(), \
        'opening a folder and looking at its scans leaves nothing behind'
    key = (scan, window._current_channel, 'forward')
    window.pipelines[key] = [ProcessingStep('plane_level', {}, True)]
    window.projects.autosave()
    assert [v['reason'] for v in store.project_versions()] == ['start'], \
        'the first change keeps the project as it was opened'
    store.snapshot_project(window.projects.capture(), 'auto', force=True)
    window.pipelines[key] = [ProcessingStep('plane_level', {}, True), ProcessingStep('gaussian', {'sigma': 2.0}, True)]
    doc = window.projects.capture()
    stored = proj.to_stored_path(scan, folder)
    assert proj.scan_work(doc, stored) == ['2 processing steps'] and stored in doc['touched']
    versions, _stored, _now = bench.scan_versions(scan)
    assert [v['work'] for v in versions] == ['1 processing step', 'as loaded, nothing done']
    entries = [e for e in bench.resume_entries() if e['kind'] == 'scan']
    assert [(e['title'], e['detail']) for e in entries] == [('scan.sxm', '2 processing steps')]
    assert bench.restore_scan(scan, versions[0]['document'])
    assert _wait(app, lambda: window.scan is not None)
    assert [s.operation for s in window.pipelines[key]] == ['plane_level']
    assert window.browser.files.count() == 1
    # the state left behind is itself in the history: going back can be undone
    versions, _stored, _now = bench.scan_versions(scan)
    assert '2 processing steps' in [v['work'] for v in versions]


def test_what_was_made_in_an_unsaved_session_moves_into_the_new_project(main_window, app, tmp_path, monkeypatch):
    from spm_studio.ui import projects as projects_module
    window = main_window()
    window.show()
    window.projects.ensure_session()
    table_item = window.new_data_table()
    assert window.workbench.showing_data and table_item.store_id
    view = window.workbench.view
    view.model.setData(view.model.index(0, 0), '1.5')
    window.workbench.save_tables()
    ws.writer().flush()
    session_root = ws.root_for(None)
    assert (session_root / 'Tables' / 'Table 1.spmtable').is_file()
    doc = window.projects.capture()
    assert doc['data'][0]['path'] == '' and doc['data'][0]['store'] == table_item.store_id
    target = tmp_path / 'New project'
    target.mkdir()
    monkeypatch.setattr(projects_module.QFileDialog, 'getExistingDirectory', staticmethod(lambda *a, **k: str(target)))
    monkeypatch.setattr(projects_module.QMessageBox, 'question',
                        staticmethod(lambda *a, **k: projects_module.QMessageBox.StandardButton.Yes))
    window.projects.new_project()
    _pump(app, 0.3)
    assert (target / 'Workspace' / 'Tables' / 'Table 1.spmtable').is_file() and not session_root.exists()
    assert [i.name for i in window.workbench.items] == ['Table 1']
    window.workbench.select_data(window.workbench.items[0].id)
    assert window.workbench.view.table().column('A').values[0] == 1.5
