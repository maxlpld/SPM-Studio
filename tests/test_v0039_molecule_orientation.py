"""The "Molecule orientation" tool — Antoine Hinaut's scripts adapted for SPM Studio.

A synthetic molecular layer with known positions, axes and sublattices is analysed: the tool must find the
molecules, their axes, the lattice and the two sublattices, write its tables and figures, and say whose work it is.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('scipy')
pytest.importorskip('matplotlib')

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'scripts' / 'molecule_orientation'


@pytest.fixture(scope='module')
def tool():
    spec = importlib.util.spec_from_file_location('molecule_orientation_module', TOOL / 'module.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def layer(n=256, a1=(6.7, 0.0), a2=(0.0, -6.3), tilt=22.0, seed=0, top=70):
    """Elongated blobs on a lattice, their long axis at +tilt or −tilt degrees on alternating sites.
    Returns the image and, per molecule, (column, row, angle in radians, parity)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    image = np.zeros((n, n))
    truth = []
    for i in range(-45, 46):
        for j in range(-45, 46):
            x = 100 + i * a1[0] + j * a2[0] + rng.normal(0, 0.15)
            y = 190 + i * a1[1] + j * a2[1] + rng.normal(0, 0.15)
            if not (8 < x < n - 8 and top < y < n - 8):
                continue
            angle = np.radians((tilt if (i + j) % 2 == 0 else -tilt) + rng.normal(0, 6))
            c, s = np.cos(angle), -np.sin(angle)                 # rows grow downwards
            near = (abs(xx - x) < 7) & (abs(yy - y) < 7)
            u = (xx[near] - x) * c + (yy[near] - y) * s
            v = -(xx[near] - x) * s + (yy[near] - y) * c
            image[near] += np.exp(-(u ** 2 / (2 * 2.0 ** 2) + v ** 2 / (2 * 1.35 ** 2)))
            truth.append((x, y, angle % np.pi, (i + j) % 2))
    image += 0.3 * np.sin(xx / 60.0) + rng.normal(0, 0.03, image.shape)
    return image * 1e-10, np.array(truth)                        # heights of an ångström, in metres


@pytest.fixture(scope='module')
def sample():
    return layer()


def test_the_tool_is_credited_to_antoine_hinaut(tool):
    from spm_studio.core.registry import load_manifest
    manifest = load_manifest(TOOL / 'module.json')
    assert manifest.author == 'Antoine Hinaut' and manifest.id == 'molecule_orientation'
    assert not manifest.missing_dependencies() and set(manifest.requires) == {'numpy', 'scipy', 'matplotlib'}
    assert 'Antoine Hinaut' in tool.__doc__ and tool.__author__ == 'Antoine Hinaut'
    readme = (TOOL / 'README.md').read_text(encoding='utf-8')
    assert 'Antoine Hinaut' in readme.split('\n')[2]
    for name in ('load.py', 'sxm_orient.py', 'circles.py'):
        assert name in tool.__doc__ and name in readme
    assert 'Antoine Hinaut' in (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    assert 'Antoine Hinaut' in (ROOT / 'README.md').read_text(encoding='utf-8')


def test_the_numbers_of_the_original_scripts_are_kept(tool):
    """The constants of sxm_orient.py and circles.py, for the 6.5 px spacing they were written for."""
    assert (tool.DENOISE_SIGMA_PX, tool.BACKGROUND_SIGMA_PX, tool.UPSAMPLING) == (0.6, 10.0, 8)
    assert (tool.DETECTION_SIGMA_PX, tool.MIN_DISTANCE_PX, tool.BORDER_PX) == (1.0, 4.2, 3.6)
    assert (tool.WINDOW_HALF_PX, tool.WINDOW_SIGMA_PX, tool.MOMENT_SIGMA_PX) == (3.4, 1.9, 0.35)
    assert (tool.WINDOW_FLOOR_PERCENTILE, tool.WEAK_PERCENT, tool.NEIGHBOUR_TOLERANCE_PX) == (45.0, 5.0, 1.8)
    assert (tool.LINE_HALF_LENGTH_PX, tool.DISC_RADIUS_PX, tool.TILT_PERCENTILE) == (2.0, 2.9, 95.0)
    assert tool.RED_SCALE == ['#fdd0cc', '#f4796b', '#d7191c', '#7f0000']
    assert tool.BLUE_SCALE == ['#cfe3f5', '#6baed6', '#2171b5', '#08306b']
    assert tool.REFERENCE_SPACING_PX == pytest.approx((6.7 + 6.3) / 2)


def test_local_maxima_follow_the_rule_of_peak_local_max(tool):
    image = np.zeros((40, 40))
    image[10, 10], image[10, 13], image[30, 30], image[1, 20] = 5.0, 4.0, 3.0, 9.0
    found = tool.local_maxima(image, 5, border=3)
    assert [tuple(p) for p in found] == [(10, 10), (30, 30)], 'the weaker of two close maxima and the edge are dropped'
    assert [tuple(p) for p in tool.local_maxima(image, 2)] == [(1, 20), (10, 10), (10, 13), (30, 30)]
    skimage = pytest.importorskip('skimage.feature')
    rng = np.random.default_rng(3)
    from scipy import ndimage as ndi
    noise = ndi.gaussian_filter(rng.normal(size=(120, 120)), 2.0)
    mine = {tuple(p) for p in tool.local_maxima(noise, 6, border=5)}
    theirs = {tuple(p) for p in skimage.peak_local_max(noise, min_distance=6, exclude_border=5)}
    assert mine == theirs


def test_molecules_axes_lattice_and_sublattices_are_found(tool, sample):
    image, truth = sample
    mask = np.zeros(image.shape, bool)
    mask[66:254, 2:254] = True
    peaks = tool.fourier_peaks(tool.band_pass(image), mask)
    periods = sorted(round(p[0], 1) for p in peaks[:2])
    assert periods == [6.3, 6.7]
    spacing = tool.spacing_from_peaks(peaks)
    assert spacing == pytest.approx(6.5, abs=0.1), 'the spacing the original numbers were written for'
    found = tool.detect_molecules(tool.band_pass(image, spacing / 6.5), mask, spacing)
    assert 0.9 * len(truth) < len(found) <= len(truth)
    a1, a2 = tool.lattice_vectors(found[:, :2], spacing)
    assert a1 == pytest.approx([6.7, 0.0], abs=0.08) and a2 == pytest.approx([0.0, -6.3], abs=0.08)
    kept, i, j = tool.index_lattice(found[:, :2], a1, a2, tool.NEIGHBOUR_TOLERANCE_PX)
    assert len(kept) == len(found)
    x, y, theta, eccentricity = found[kept].T
    from scipy.spatial import cKDTree
    distance, nearest = cKDTree(truth[:, :2]).query(np.c_[x, y])
    assert np.median(distance) < 0.2 and distance.max() < 1.0
    error = np.degrees((theta - truth[nearest, 2] + np.pi / 2) % np.pi - np.pi / 2)
    assert np.median(np.abs(error)) < 4.0 and np.percentile(np.abs(error), 90) < 9.0
    parity = (i + j) % 2
    same = float(np.mean(parity == truth[nearest, 3]))
    assert max(same, 1 - same) == 1.0, 'the two sublattices are the true ones'
    stats = tool.sublattice_statistics(theta, eccentricity, i, j)
    axes = sorted(round(g['mean_axis_deg']) for g in stats['groups'])
    assert axes[0] == pytest.approx(-22, abs=3) and axes[1] == pytest.approx(22, abs=3)
    assert stats['p_sin2theta'] < 1e-50 and stats['p_cos2theta'] > 1e-3
    red = stats['groups'][stats['red']]
    assert red['mean_axis_deg'] > 0, 'red is the sublattice with the larger mean double angle'
    strength, top = tool.tilt_strength(theta, eccentricity, parity == stats['red'])
    assert top == pytest.approx(np.percentile(strength, 95)) and np.mean(strength <= 0) < 0.02


def test_the_region_is_what_is_drawn(tool):
    from spm_studio.core.models import ROI
    shape = (100, 120)
    assert tool.region_mask(shape, []).all()
    box = tool.region_mask(shape, [ROI('rectangle', ((10, 20), (59, 69)))])
    assert box.sum() == 50 * 50 and box[20, 10] and box[69, 59] and not box[19, 10]
    outline = [ROI('point', ((10, 10),)), ROI('point', ((110, 10),)), ROI('point', ((60, 90),))]
    triangle = tool.region_mask(shape, outline)
    assert triangle[20, 60] and not triangle[80, 15] and 3000 < triangle.sum() < 4500
    with pytest.raises(ValueError, match='three points'):
        tool.region_mask(shape, outline[:2])
    with pytest.raises(ValueError, match='too small'):
        tool.region_mask(shape, [ROI('rectangle', ((1, 1), (3, 3)))])


def test_a_bent_lattice_is_followed_and_strangers_are_left_out(tool):
    """Neighbour-to-neighbour indexing follows a slow drift that a rigid lattice would lose."""
    points, indices = [], []
    for i in range(-12, 13):
        for j in range(-12, 13):
            x, y = i * 6.7, -j * 6.3
            points.append((x + 0.03 * y * y / 6.3, y + 0.02 * x * x / 6.7))         # bent rows and columns
            indices.append((i, j))
    points += [(200.0, 200.0), (-190.0, 3.2)]                                       # two strangers
    points = np.array(points)
    kept, i, j = tool.index_lattice(points, (6.7, 0.0), (0.0, -6.3), 1.8)
    assert len(kept) == 625 and 625 not in kept and 626 not in kept
    origin = indices[kept[0]]                                  # the indices count from the first molecule
    assert all((i[n] + origin[0], j[n] + origin[1]) == indices[k] for n, k in enumerate(kept))
    rigid = np.array([[a * 6.7, -b * 6.3] for a, b in indices])
    assert np.hypot(*(points[:625] - rigid).T).max() > 10 * 1.8, 'far beyond the tolerance of a single step'


def _context(tmp_path, image, rois=(), params=None, size_nm=(50.0, 50.0), formats=('svg',)):
    from spm_studio.core.models import Geometry, ROI
    from spm_studio.core.module_api import ModuleContext
    from spm_studio.core.plot_settings import validate_plot
    from spm_studio.core.registry import load_manifest, validate_params
    manifest = load_manifest(TOOL / 'module.json')
    out = tmp_path / 'run'
    out.mkdir()
    geometry = Geometry(image.shape, (size_nm[0] * 1e-9, size_nm[1] * 1e-9)) if size_nm else Geometry(image.shape)
    rois = [ROI(kind, tuple(tuple(p) for p in points)) for kind, points in rois]
    scan = tmp_path / 'layer.sxm'
    scan.write_bytes(b'')
    ctx = ModuleContext(scan, 'Z', 'forward', image, 'm', geometry, {}, validate_params(manifest, params or {}), out,
                        [scan], {'Z|forward': image}, rois[-1] if rois else None, [], {'Z': geometry.to_dict()},
                        rois[:-1], validate_plot({'schema_version': 1}), tuple(formats), {'Z': 'm'},
                        tmp_path / 'Script results', manifest.id, manifest.short_name, {})
    seen = {'files': [], 'log': [], 'overlay': [], 'tables': []}
    ctx.result_file = lambda path, title='': seen['files'].append(Path(path))
    ctx.result_table = lambda columns, rows, title='Results': seen['tables'].append((title, columns, rows))
    ctx.log = lambda text, level='info': seen['log'].append(str(text))
    ctx.progress = lambda *a, **k: None
    ctx.overlay = lambda primitives: seen['overlay'].extend(primitives)
    return ctx, seen


def test_a_run_writes_the_tables_the_two_figures_and_draws_on_the_scan(tool, sample, tmp_path):
    pytest.importorskip('PySide6')
    image, truth = sample
    ctx, seen = _context(tmp_path, image, rois=[('rectangle', [(2, 66), (253, 253)])], params={'save_periods': True})
    tool.run(ctx)
    names = sorted(f.name for f in seen['files'])
    assert names == ['molecules.csv', 'orientation.svg', 'periods.csv', 'sublattices.csv', 'tilt.spmfig', 'tilt.svg']
    rows = (tmp_path / 'run' / 'molecules.csv').read_text(encoding='utf-8').strip().split('\n')
    header = rows[0].split(',')
    assert header == ['molecule', 'x_nm', 'y_nm', 'column_px', 'row_px', 'axis_deg', 'eccentricity', 'i', 'j',
                      'sublattice', 'tilt_strength']
    table = [r.split(',') for r in rows[1:]]
    assert 0.9 * len(truth) < len(table) <= len(truth)
    assert {r[9] for r in table} == {'red', 'blue'}
    first = table[0]
    assert float(first[1]) == pytest.approx(float(first[3]) * 50.0 / 256, rel=1e-6), 'nanometres come from the scan'
    summary = (tmp_path / 'run' / 'sublattices.csv').read_text(encoding='utf-8').strip().split('\n')
    assert len(summary) == 3 and summary[0].startswith('sublattice,molecules,mean_axis_deg,mean_eccentricity,p_sin2theta')
    by_name = {line.split(',')[0]: [float(v) for v in line.split(',')[1:]] for line in summary[1:]}
    assert by_name['red'][1] == pytest.approx(22, abs=3) and by_name['blue'][1] == pytest.approx(-22, abs=3)
    assert by_name['red'][0] + by_name['blue'][0] == len(table)
    # the axes are drawn on the scan in the viewer: one line per molecule, red or blue
    assert len(seen['overlay']) == len(table)
    assert {o['color'] for o in seen['overlay']} == {'#ff0000', '#0000ff'} and seen['overlay'][0]['type'] == 'line'
    (x0, y0), (x1, y1) = seen['overlay'][0]['points_px']
    assert np.hypot(x1 - x0, y1 - y0) == pytest.approx(2 * 2.0, rel=0.05), 'half length 2 px, as in the original'
    # what the original scripts printed is in the log
    log = '\n'.join(seen['log'])
    for words in ('Fourier peak: period', 'Molecules:', 'Indexed', 'sublattice red: N =', 'p(sin2θ) =', 'tilt strength'):
        assert words in log, words
    assert seen['tables'] and seen['tables'][0][1] == ['sublattice', 'molecules', 'mean_axis_deg', 'mean_eccentricity']
    svg = (tmp_path / 'run' / 'orientation.svg').read_text(encoding='utf-8')
    assert '#ff0000' in svg and '#0000ff' in svg
    assert svg.count('<polyline') >= len(table), 'one line per molecule in the figure of the scan'
    # the tilt map is an editable figure: two series of discs, each with its colour scale
    from spm_studio.figures import model, pipeline
    document = model.load(tmp_path / 'run' / 'tilt.spmfig')
    if pipeline.is_editable(document):
        plots = [i for i in document['items'] if i['type'] == 'plot']
        bars = [i for i in document['items'] if i['type'] == 'colorbar']
        assert len(plots) == 1 and len(bars) == 2 and document['page']['background'] == '#1e1e1e'
        discs = [s for s in plots[0]['series'] if s['kind'] == 'scatter']
        assert len(discs) == 2 and sum(len(model.get_array(document, s['x'])) for s in discs) == len(table)
        assert {b['label']['text'] for b in bars} == {'', 'tilt strength  (ecc·|sin2θ| along sublattice direction)'}


def test_a_run_without_a_calibration_and_without_a_region(tool, sample, tmp_path):
    pytest.importorskip('PySide6')
    image, truth = sample
    ctx, seen = _context(tmp_path, image[60:, :], size_nm=None, params={'map_background': 'white',
                                                                      'image_colours': 'as displayed'})
    tool.run(ctx)
    header = (tmp_path / 'run' / 'molecules.csv').read_text(encoding='utf-8').split('\n')[0]
    assert 'x_px' in header and 'x_nm' not in header
    assert {f.suffix for f in seen['files']} == {'.csv', '.svg', '.spmfig'}


def test_clear_messages_when_there_is_nothing_to_measure(tool, tmp_path):
    pytest.importorskip('PySide6')
    flat = np.random.default_rng(1).normal(0, 1e-12, (128, 128))
    ctx, seen = _context(tmp_path, flat * 0)
    with pytest.raises(ValueError, match='No periodic lattice|molecule'):
        tool.run(ctx)
    small = tmp_path / 'small'
    small.mkdir()
    ctx, seen = _context(small, np.zeros((16, 16)))
    with pytest.raises(ValueError, match='too small'):
        tool.run(ctx)


def test_the_tool_is_a_bundled_script_with_its_guide_entry():
    manifest = json.loads((TOOL / 'module.json').read_text(encoding='utf-8'))
    assert manifest['selection'] == {'tools': ['rectangle', 'point'], 'multiple': True, 'preview': 'none'}
    options = list(manifest['parameters'])
    assert options[:2] == ['image_colours', 'map_background'], 'the basic options first'
    assert all(manifest['parameters'][k].get('advanced') for k in options[2:])
    assert manifest['parameters']['save_periods']['group'] == 'Extra files'
    guide = (ROOT / 'docs' / 'guide' / 'scripts.md').read_text(encoding='utf-8')
    assert '`author`' in guide
