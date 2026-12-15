"""v0.0.39 — the figure system: editable figures of scripts, presets, the Auto switch, the Figure editor.

What is checked, in the order a figure lives: a script figure is captured and drawn again the same; a preset
restyles it and keeps its layout; pictures are written; the editor moves, resizes, edits and annotates with the
mouse; scans, pictures and other figures join a page; Auto on writes the pictures directly, Auto off opens the
editor.
"""
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('matplotlib')
pytest.importorskip('PySide6')

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
TUTORIAL = ROOT / 'src' / 'spm_studio' / 'resources' / 'tutorial_scan' / '20261119-KBr001_008.sxm'


@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _own_settings(tmp_path, monkeypatch):
    """Each test has its own personalisation folder and its own stored settings."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setenv('APPDATA', str(tmp_path / 'appdata'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'localappdata'))
    from spm_studio.figures import pipeline
    store = {}
    monkeypatch.setattr(pipeline, '_settings', lambda: _Store(store))
    yield


class _Store:
    def __init__(self, data):
        self.data = data

    def value(self, key, default=None):
        return self.data.get(key, default)

    def setValue(self, key, value):
        self.data[key] = value


def _figure():
    """A script-like figure with a bit of everything: curves, points, error bars, a twin axis, an image with
    its colour bar, bars, steps, two legends, a note and an arrow."""
    import matplotlib
    matplotlib.use('Agg')
    from spm_studio.core.plots import plot_style
    with plot_style() as plt:
        fig = plt.figure(figsize=(7, 4.4), layout='constrained')
        ax, ax2 = fig.subplots(1, 2)
        x = np.linspace(0, 10, 200)
        ax.plot(x, np.sin(x), label='forward')
        ax.plot(x, np.cos(x), '--', label='backward $\\Delta f$')
        ax.scatter(x[::20], np.sin(x[::20]) * .5, s=18, label='points', color='#2a7f62')
        ax.errorbar(x[::40], np.cos(x[::40]) * .6, yerr=.1, fmt='o', ms=3, capsize=2, label='err')
        ax.axhline(0, color='#444444', lw=.6)
        ax.axvspan(2, 3, color='#e8eef5')
        ax.set_xlabel('Distance (nm)')
        ax.set_ylabel('Height (pm)')
        ax.set_title('Profiles')
        ax.legend()
        ax.text(.05, .9, 'note', transform=ax.transAxes)
        ax.annotate('peak', (1.57, 1), (3, .7), arrowprops={'arrowstyle': '->'})
        twin = ax.twinx()
        twin.plot(x, x ** 2, color='#d08c00', label='square')
        twin.set_ylabel('Square (a.u.)')
        image = ax2.imshow(np.add.outer(np.arange(32.), np.arange(32.)), cmap='viridis', extent=(0, 20, 0, 20),
                           origin='lower')
        fig.colorbar(image, ax=ax2, location='bottom', label='$Z$ (pm)')
        ax2.set_title('Scan')
        ax2.bar([4, 8, 12], [5, 9, 3], width=2, color='w', alpha=.5, label='bars')
        ax2.stairs([3, 6, 4], [14, 16, 18, 20], color='r')
        ax2.legend(loc='upper left')
    return fig


@pytest.fixture()
def doc(app):
    from spm_studio.figures import capture
    import matplotlib.pyplot as plt
    fig = _figure()
    try:
        return capture.from_figure(fig, 'test')
    finally:
        plt.close(fig)


MM = 72.0 / 25.4


def _plots(doc):
    return [i for i in doc['items'] if i['type'] == 'plot']


def _pixels(image):
    from PySide6.QtGui import QImage
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    raw = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    return raw[:, :image.width() * 4].reshape(image.height(), image.width(), 4)[:, :, :3].astype(float)


# ---------------------------------------------------------------------------------------------- the document
def test_a_script_figure_becomes_an_editable_document(doc):
    plots = _plots(doc)
    assert len(plots) == 2 and not doc.get('notes')
    left, right = plots
    assert left['title']['text'] == 'Profiles' and left['xaxis']['label']['text'] == 'Distance (nm)'
    assert left['y2axis'] and left['y2axis']['label']['text'] == 'Square (a.u.)'
    kinds = [s['kind'] for s in left['series']]
    assert kinds.count('line') >= 4 and 'scatter' in kinds and 'errorbar' in kinds and 'fill' in kinds
    assert [s['label'] for s in left['series'] if s.get('axis') == 'y2'] == ['square']
    assert {s['kind'] for s in right['series']} >= {'image', 'bar', 'stairs'}
    assert len(left['legends']) == 1 and len(left['legends'][0]['entries']) >= 4
    assert {t['text'] for t in left['texts']} == {'note', 'peak'}
    assert next(t for t in left['texts'] if t['text'] == 'peak')['arrow']
    bar = next(i for i in doc['items'] if i['type'] == 'colorbar')
    assert bar['parent'] == right['id'] and bar['label']['text'] == '$Z$ (pm)'


def test_the_document_is_one_json_file_and_reads_back_the_same(doc, tmp_path):
    from spm_studio.figures import model
    path = model.save(doc, tmp_path / 'figure.spmfig')
    text = path.read_text(encoding='utf-8')
    head = json.loads(text)
    assert head['format'] == model.FORMAT and head['version'] == model.VERSION
    again = model.load(path)
    assert model.public(again)['items'] == model.public(doc)['items']
    image = next(s for s in _plots(again)[1]['series'] if s['kind'] == 'image')
    assert model.get_array(again, image['data']).shape == (32, 32)
    assert not any(key.startswith('_') for key in head), 'working caches are not saved'


def test_the_redrawn_figure_matches_what_matplotlib_drew(app, tmp_path):
    """The editor's own drawing of a captured figure is the figure Matplotlib saved."""
    import matplotlib.pyplot as plt
    from PySide6.QtGui import QImage
    from spm_studio.figures import capture, paint
    fig = _figure()
    try:
        fig.savefig(tmp_path / 'reference.png', dpi=100)
        document = capture.from_figure(fig, 'test')
    finally:
        plt.close(fig)
    mine = _pixels(paint.render_image(document, dpi=100))
    reference = _pixels(QImage(str(tmp_path / 'reference.png')))
    h, w = min(mine.shape[0], reference.shape[0]), min(mine.shape[1], reference.shape[1])
    assert abs(mine.shape[0] - reference.shape[0]) <= 2 and abs(mine.shape[1] - reference.shape[1]) <= 2

    def coarse(a, n=8):                                    # edges differ by a fraction of a pixel: compare
        a = a[:h - h % n, :w - w % n]                      # the ink of small cells instead
        return a.reshape(a.shape[0] // n, n, a.shape[1] // n, n, 3).mean(axis=(1, 3))

    def differing(image):
        difference = np.abs(coarse(image) - coarse(reference)).mean(axis=2)
        return difference.mean(), float((difference > 30).mean())
    mean, cells = differing(mine)
    assert mean < 3.5 and cells < 0.004, (mean, cells)
    # the same measure does see a real difference: one curve less
    _plots(document)[0]['series'][-1]['visible'] = False
    assert differing(_pixels(paint.render_image(document, dpi=100)))[1] > cells + 0.003


def test_the_editable_copy_is_checked_against_the_figure(app):
    """Right after the capture, the document is drawn again with Matplotlib and compared with the figure. Only
    a document that gives the same figure is kept; anything else is kept as a picture."""
    import matplotlib.pyplot as plt
    from spm_studio.core.plots import plot_style
    from spm_studio.figures import capture, model, verify
    with plot_style():
        fig = _figure()
        document = capture.from_figure(fig, 'test')
        assert verify.difference(fig, document) < 0.001 and verify.check(fig, document) == ''
        left = _plots(document)[0]
        left['series'][-1]['visible'] = False               # one thin curve less
        assert 'differs from the figure' in verify.check(fig, document)
        left['series'][-1]['visible'] = True
        left['xaxis']['max'] = 12.0                         # another range
        assert verify.check(fig, document)
        left['xaxis']['max'] = 10.5
        document['notes'] = ['A hexbin was not kept.']      # an artist the capture does not know
        assert verify.check(fig, document) == 'A hexbin was not kept.'
        picture = verify.as_picture(fig, 'test', {'script': 's'}, 'A hexbin was not kept.')
    plt.close(fig)
    assert [i['type'] for i in picture['items']] == ['picture'] and picture['picture_only']
    assert picture['page']['w'] == pytest.approx(document['page']['w']) and picture['notes'] == ['A hexbin was not kept.']
    assert model.get_bytes(picture, picture['items'][0]['data'])[:4] == b'\x89PNG'
    again = model.loads(model.dumps(picture))
    assert again['picture_only'] and again['source'] == {'script': 's'}


def test_a_figure_that_cannot_be_edited_is_kept_as_a_picture_and_never_restyled(app, tmp_path):
    """A polar plot: its pictures are written as always, its editable copy holds the picture, and a preset
    leaves it alone."""
    import types
    from spm_studio.core.analysis_utils import save_plot
    from spm_studio.core.plots import plot_style
    from spm_studio.figures import model, pipeline
    logged, files = [], []
    ctx = types.SimpleNamespace(plot_config=None, plot_formats=('svg',), output_dir=tmp_path, module_id='demo',
                                scan_path='scan.sxm', log=lambda text, *a, **k: logged.append(text),
                                result_file=lambda path, title='': files.append(Path(path)))
    with plot_style() as plt:
        fig = plt.figure()
        ax = fig.add_subplot(projection='polar')
        ax.plot([0, 1, 2], [1, 2, 3])
        save_plot(ctx, fig, 'rose')
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1], label='line')
        save_plot(ctx, fig, 'plain')
    assert [f.name for f in files] == ['rose.svg', 'rose.spmfig', 'plain.svg', 'plain.spmfig']
    assert any('rose' in line and 'kept as a picture' in line and 'polar' in line for line in logged)
    assert not any('plain' in line for line in logged)
    rose, plain = model.load(tmp_path / 'rose.spmfig'), model.load(tmp_path / 'plain.spmfig')
    assert not pipeline.is_editable(rose) and pipeline.is_editable(plain)
    before = (tmp_path / 'rose.svg').read_bytes()
    notes = []
    written = pipeline.restyle_run(files, 'Presentation', log=notes.append)
    assert [p.name for p in written] == ['plain.svg']
    assert (tmp_path / 'rose.svg').read_bytes() == before, 'the picture of the script is untouched'
    assert len(notes) == 1 and 'rose.spmfig' in notes[0] and 'kept as the script drew it' in notes[0]


def test_undo_snapshots_and_object_helpers(doc):
    from spm_studio.figures import model
    left, right = _plots(doc)
    bar = next(i for i in doc['items'] if i['type'] == 'colorbar')
    before = model.snapshot(doc)
    x, y, w, h = model.bounds(right)
    offset = bar['x'] - x
    model.move(doc, [right['id']], 10, 5)
    assert model.bounds(right)[:2] == (x + 10, y + 5) and bar['x'] == pytest.approx(x + 10 + offset)
    model.set_bounds(doc, right, x, y, w / 2, h / 2)
    assert bar['w'] == pytest.approx(model.bounds(right)[2] * (bar['w'] / model.bounds(right)[2]))
    copies = model.duplicate(doc, [right['id']])
    assert len(copies) == 1 and len(_plots(doc)) == 3
    copy_bar = [i for i in doc['items'] if i['type'] == 'colorbar' and i['parent'] == copies[0]]
    assert len(copy_bar) == 1 and model.find_series(model.find(doc, copies[0]), copy_bar[0]['series'])
    model.remove(doc, copies)
    assert len(_plots(doc)) == 2 and len([i for i in doc['items'] if i['type'] == 'colorbar']) == 1
    model.restore(doc, before)
    assert model.bounds(_plots(doc)[1]) == (x, y, w, h)
    model.setp(left, 'xaxis.ticks.direction', 'out')
    assert model.getp(left, 'xaxis.ticks.direction') == 'out'


def test_a_plot_with_a_second_y_axis_is_one_panel(app):
    """A twin axis is not a panel of its own: one letter per plot, in the script figure and in the document."""
    import matplotlib.pyplot as plt
    from spm_studio.core.plots import finalize_publication_figure, plot_style
    from spm_studio.figures import capture
    with plot_style() as style:
        fig, (first, second) = style.subplots(1, 2)
        first.plot([0, 1], [0, 1], label='a')
        twin = first.twinx()
        twin.plot([0, 1], [1, 0], label='b')
        second.plot([0, 1], [0, 2])
        finalize_publication_figure(fig, None)
        letters = [t.get_text() for t in fig.texts if getattr(t, '_spm_panel_label', False)]
        document = capture.from_figure(fig, 'twin')
    plt.close(fig)
    assert letters == ['a', 'b']
    assert [i['text'] for i in document['items'] if i.get('role') == 'panel-letter'] == ['a', 'b']
    assert len(_plots(document)) == 2 and _plots(document)[0]['y2axis']


# ---------------------------------------------------------------------------------------------- drawing
def test_every_part_of_a_plot_can_be_found_under_the_mouse(doc, app):
    from spm_studio.figures.panels import PanelCache
    cache = PanelCache()
    left = _plots(doc)[0]
    panel = cache.get(doc, left)
    assert not panel.error
    kinds = {p.kind for p in panel.parts}
    assert kinds >= {'series', 'legend', 'entry', 'title', 'xlabel', 'ylabel', 'y2label', 'xaxis', 'yaxis', 'y2axis', 'text'}
    title = panel.find('title')
    hit = panel.hit(title.box[0] + title.box[2] / 2, title.box[1] + title.box[3] / 2)
    assert hit.kind == 'title'
    curve = next(p for p in panel.parts if p.kind == 'series' and p.line is not None and len(p.line) > 50)
    x, y = curve.line[len(curve.line) // 2]
    assert panel.hit(float(x), float(y)).kind in ('series', 'entry', 'legend', 'text')
    assert cache.get(doc, left) is panel, 'an unchanged plot is not drawn again'
    left['x'] += 5
    assert cache.get(doc, left) is panel, 'moving a plot does not draw it again'
    left['title']['text'] = 'Other'
    assert cache.get(doc, left) is not panel


def test_changes_are_fast_enough_to_feel_live(doc, app):
    import time
    from spm_studio.figures.panels import PanelCache
    cache = PanelCache()
    left = _plots(doc)[0]
    cache.get(doc, left)
    times = []
    for width in (1.0, 2.0, 3.0, 4.0):
        left['series'][0]['width'] = width
        start = time.perf_counter()
        cache.get(doc, left)
        times.append(time.perf_counter() - start)
    assert sorted(times)[1] < 0.6, times                   # typically 0.05 s; generous for slow test machines


def test_annotation_objects_draw_and_export(app, tmp_path):
    from spm_studio.figures import model, paint
    doc = model.new_doc('Objects', 160, 110)
    for kind, values in (('text', dict(text='Plain\nsecond line', x=10, y=8)),
                         ('text', dict(text='Boxed $\\Delta f$', x=60, y=8, fill='#e8eef5', edge='#1f4e79')),
                         ('rect', dict(x=10, y=30, w=30, h=18, fill='#e8eef5', edge='#1f4e79')),
                         ('ellipse', dict(x=50, y=30, w=30, h=18, fill='none', edge='#c8102e', style='--')),
                         ('line', dict(pts=[[90, 32], [130, 46]], end='arrow')),
                         ('curve', dict(pts=[[90, 60], [110, 50], [140, 66]], end='open')),
                         ('callout', dict(text='Callout', x=20, y=70, tip=[60, 60]))):
        item = model.item_defaults(kind)
        item.update(values)
        if kind in ('text', 'callout'):
            item['w'], item['h'] = paint.text_size(item)
        model.add(doc, item)
    for n, shape in enumerate(paint.MARKER_SHAPES):
        marker = model.item_defaults('marker')
        marker.update(pts=[[12 + 14 * n, 95]], shape=shape, label=str(n + 1))
        model.add(doc, marker)
    image = _pixels(paint.render_image(doc, dpi=72))
    assert (image < 250).any(axis=2).mean() > 0.01
    written = paint.export_formats(doc, tmp_path / 'objects', ['svg', 'pdf', 'png', 'jpg'], dpi=150)
    assert [p.suffix for p in written] == ['.svg', '.pdf', '.png', '.jpg'] and all(p.stat().st_size > 800 for p in written)
    svg = (tmp_path / 'objects.svg').read_text(encoding='utf-8')
    assert 'Callout' in svg, 'text stays text in vector files'
    paint.export(doc, tmp_path / 'outlined.svg', text_as_text=False)
    assert 'Callout' not in (tmp_path / 'outlined.svg').read_text(encoding='utf-8')
    with pytest.raises(ValueError):
        paint.export(doc, tmp_path / 'objects.gif')


def test_exported_files_show_what_the_screen_shows(doc, app, tmp_path):
    """Every format, at any resolution, is the page as the editor draws it: same scale, same place."""
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from spm_studio.figures import model, paint
    note = model.item_defaults('text')
    note.update(text='Sample B, 7.5 pt', size=7.5, x=60.0, y=2.0)
    note['w'], note['h'] = paint.text_size(note)
    model.add(doc, note)
    for dpi in (72, 150, 300):
        screen = _pixels(paint.render_image(doc, dpi=dpi))
        paint.export(doc, tmp_path / f'page_{dpi}.png', dpi=dpi, crop=False)
        written = _pixels(QImage(str(tmp_path / f'page_{dpi}.png')))
        assert written.shape == screen.shape, dpi
        assert np.abs(written - screen).mean() < 0.05, (dpi, np.abs(written - screen).mean())
    screen_image = paint.render_image(doc, dpi=100)
    screen = _pixels(screen_image)

    def close_to_screen(image, what, allowed):          # a wrong scale or place gives 0.2 and more
        difference = np.abs(_pixels(image) - screen).mean(axis=2)
        cells = difference[:difference.shape[0] // 8 * 8, :difference.shape[1] // 8 * 8]
        cells = cells.reshape(cells.shape[0] // 8, 8, cells.shape[1] // 8, 8).mean(axis=(1, 3))
        assert (cells > 30).mean() < allowed, (what, (cells > 30).mean())
    paint.export(doc, tmp_path / 'page.svg', dpi=300, crop=False)
    renderer = QSvgRenderer(str(tmp_path / 'page.svg'))
    assert renderer.isValid()
    back = QImage(screen_image.size(), QImage.Format.Format_RGB32)
    back.fill(QColor('#ffffff'))
    painter = QPainter(back)
    renderer.render(painter)
    painter.end()
    close_to_screen(back, 'svg', 0.012)       # read back with Qt's own SVG reader, which older versions keep simple
    try:
        from PySide6.QtPdf import QPdfDocument
    except ImportError:
        return
    paint.export(doc, tmp_path / 'page.pdf', dpi=300, crop=False)
    pdf = QPdfDocument()
    pdf.load(str(tmp_path / 'page.pdf'))
    assert pdf.pageCount() == 1
    points = pdf.pagePointSize(0)
    assert points.width() == pytest.approx(doc['page']['w'] * MM, abs=1.5)
    assert points.height() == pytest.approx(doc['page']['h'] * MM, abs=1.5)
    page = pdf.render(0, screen_image.size())
    back.fill(QColor('#ffffff'))
    painter = QPainter(back)
    painter.drawImage(0, 0, page)
    painter.end()
    close_to_screen(back, 'pdf', 0.015)       # a PDF page is a whole number of points: a hair of scale


def test_text_keeps_fractions_of_a_point(app):
    from spm_studio.figures import model, paint
    widths = []
    for size in (7.0, 7.5, 8.0):
        item = model.item_defaults('text')
        item.update(text='A fairly long line of text to measure', size=size)
        widths.append(paint.text_size(item)[0])
    assert widths[0] < widths[1] < widths[2]
    assert widths[1] == pytest.approx((widths[0] + widths[2]) / 2, rel=0.03)


# ---------------------------------------------------------------------------------------------- presets
def test_builtin_presets_and_the_example_file(app):
    from spm_studio.figures import presets
    names = presets.names()
    assert names[:5] == ['Paper', 'Paper, open frame', 'Colour-blind safe', 'Presentation', 'Dark slide']
    assert 'Thesis' in names and presets.is_user('Thesis') and not presets.is_user('Paper')
    for name in names:
        preset = presets.load(name)
        assert preset['name'] == name and preset['format'] == presets.FORMAT
    assert presets.load('') is None and presets.load('No such preset') is None
    assert presets.export_options(presets.load('Dark slide')) == {'dpi': 300, 'transparent': True}
    assert presets.export_options(None) == {'dpi': 600, 'transparent': False}


def test_a_preset_restyles_and_only_says_what_it_says(doc):
    from spm_studio.figures import presets
    left = _plots(doc)[0]
    width = left['frame']['width']
    presets.apply(doc, {'name': 'Colours only', 'lines': {'colors': ['#111111', '#222222', '#333333']}})
    named = [s for s in left['series'] if s['kind'] == 'line' and str(s.get('label') or '').strip() and s.get('axis') != 'y2']
    assert [s['color'] for s in named[:2]] == ['#111111', '#222222']
    assert left['frame']['width'] == width, 'a section that is absent changes nothing'
    presets.apply(doc, presets.load('Paper, open frame'))
    right = _plots(doc)[1]
    assert not right['frame']['top'] and not right['frame']['right'] and right['frame']['left']
    assert not left['frame']['top'] and left['frame']['right'], 'a plot with a right axis keeps its right side'
    assert left['xaxis']['ticks']['direction'] == 'out'
    presets.apply(doc, presets.load('Colour-blind safe'))
    assert left['legends'][0]['text_color'] == 'match' and named[0]['color'] == '#0072b2'
    reference = next(s for s in left['series'] if s.get('coords') == 'ydata')
    assert reference['color'] == '#444444', 'reference lines keep their colour'


def test_a_preset_with_larger_text_keeps_the_layout(doc, app):
    from spm_studio.figures import layout, presets
    from spm_studio.figures.panels import PanelCache
    cache = PanelCache()
    before = layout.cells(doc, cache)
    sizes = {i['id']: (i['w'], i['h']) for i in _plots(doc)}
    layout.apply_preset(doc, presets.load('Presentation'), cache=cache)
    after = layout.cells(doc, cache)
    for key, old in before.items():
        new = after[key]
        assert max(abs(a - b) for a, b in zip(old, new)) < 1.5, (key, old, new)
    left = _plots(doc)[0]
    assert left['xaxis']['label']['size'] == 15 and left['w'] < sizes[left['id']][0]
    boxes = sorted(after.values())
    assert boxes[0][2] <= boxes[1][0] + 0.5, 'the two plots still do not overlap'


def test_the_look_of_a_plot_is_saved_as_a_preset_and_removed_again(doc, app):
    from spm_studio.figures import presets
    left = _plots(doc)[0]
    left['frame']['width'] = 2.2
    left['xaxis']['ticks']['direction'] = 'inout'
    preset = presets.from_plot(doc, left, 'Mine')
    assert preset['axes']['line_width'] == 2.2 and preset['axes']['tick_direction'] == 'inout'
    path = presets.save(preset)
    assert path.parent == presets.folder() and 'Mine' in presets.names() and presets.is_user('Mine')
    assert presets.load('Mine')['axes']['line_width'] == 2.2
    assert presets.delete('Mine') and 'Mine' not in presets.names()
    with pytest.raises(ValueError):
        presets.validate({'format': 'something else', 'name': 'x'})
    assert 'unknown' not in presets.validate({'name': 'x', 'unknown': 1, 'axes': {'tick_direction': 'sideways'}})
    assert 'axes' not in presets.validate({'name': 'x', 'axes': {'tick_direction': 'sideways'}})


def test_presets_are_a_library_kind_with_a_guide(app):
    from spm_studio.core import library, paths
    from spm_studio.figures import presets
    assert library.KINDS['figure_presets'].folder == presets.FOLDER
    items = library.list_items('figure_presets')
    assert [i.name for i in items] == ['thesis.json'] and all(i.valid for i in items)
    assert any(entry[1] == 'figure_presets' for entry in paths.GUIDES)
    guide = (ROOT / 'customization' / 'figure_presets' / 'README.md').read_text(encoding='utf-8')
    import re
    blocks = re.findall(r'```json\n(.*?)```', guide, re.S)
    assert blocks
    for block in blocks:
        example = json.loads(block)
        clean = presets.validate(example)
        for section in ('font', 'axes', 'lines', 'legend', 'colorbar', 'page', 'panel_letters', 'scan', 'export'):
            assert clean[section] == example[section], f'the guide shows a key the app does not read ({section})'
    for name in presets.BUILTIN:
        assert f'`{name}`' in guide
    bad = presets.folder() / 'bad.json'
    bad.write_text('{"axes": {}}', encoding='utf-8')
    assert not next(i for i in library.list_items('figure_presets') if i.name == 'bad.json').valid


# ---------------------------------------------------------------------------------------------- pages
def _scan():
    from spm_studio.core.io import read_scan
    return read_scan(TUTORIAL)


def test_scans_pictures_and_other_figures_join_a_page(doc, app, tmp_path):
    from spm_studio.core.models import ImageStyle
    from spm_studio.figures import layout, model, paint
    scan = _scan()
    page = model.new_doc('Figure 1', 183, 110)
    z = scan.preferred_channel()
    first = layout.add_scan_channel(page, scan, z, style=ImageStyle(colormap='Gold'))
    assert first['type'] == 'scan' and first['size_nm'][0] > 0 and first['style']['colormap'] == 'Gold'
    assert first['lut'] and model.get_array(page, first['lut']).shape == (256, 3)
    second = layout.add_scan(page, np.random.default_rng(1).normal(size=(64, 128)), [40.0, 20.0], channel='Bias', unit='V')
    assert second['h'] == pytest.approx(second['w'] / 2) and second['x'] > first['x'] + first['w']
    paint.export(doc, tmp_path / 'other.png', dpi=80)
    picture = layout.add_picture(page, tmp_path / 'other.png')
    assert picture['type'] == 'picture' and picture['w'] / picture['h'] == pytest.approx(
        doc['page']['w'] / doc['page']['h'], rel=0.35)
    made = layout.add_figure(page, doc)
    assert len([i for i in page['items'] if i['type'] == 'plot']) == 2 and len(made) >= 2
    assert not [i for i in page['items'] if i.get('role') == 'panel-letter'], 'letters are made for the new page'
    box = layout.content_extent(page)
    assert page['page']['w'] >= box[2] and page['page']['h'] >= box[3], 'the page grew to hold everything'
    with pytest.raises(ValueError):
        layout.add_picture(page, tmp_path / 'notes.txt')
    image = _pixels(paint.render_image(page, dpi=40))
    assert image.std() > 5
    model.save(page, tmp_path / 'page.spmfig')
    assert len(model.load(tmp_path / 'page.spmfig')['items']) == len(page['items'])


def test_a_grid_aligns_the_axes_and_nothing_overlaps(doc, app):
    from spm_studio.figures import layout, model
    from spm_studio.figures.panels import PanelCache
    cache = PanelCache()
    page = model.new_doc('Grid', 180, 120)
    for _ in range(2):
        layout.add_figure(page, doc, cache=cache)
    plots = [i for i in page['items'] if i['type'] == 'plot']
    assert len(plots) == 4
    placed = layout.arrange(page, [p['id'] for p in plots], 2, cache)
    layout.letter_panels(page, cache, style='(a)')
    rows = [[model.find(page, i) for i in placed[n:n + 2]] for n in (0, 2)]
    assert rows[0][0]['x'] == pytest.approx(rows[1][0]['x']) and rows[0][1]['x'] == pytest.approx(rows[1][1]['x'])
    assert rows[0][0]['y'] == pytest.approx(rows[0][1]['y']) and rows[1][0]['y'] == pytest.approx(rows[1][1]['y'])
    boxes = [layout.cluster_extent(page, p, cache) for p in plots]
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            p, q = boxes[a], boxes[b]
            assert p[2] <= q[0] + 0.01 or q[2] <= p[0] + 0.01 or p[3] <= q[1] + 0.01 or q[3] <= p[1] + 0.01, (p, q)
    letters = [i['text'] for i in page['items'] if i.get('role') == 'panel-letter']
    assert letters == ['(a)', '(b)', '(c)', '(d)']
    layout.arrange(page, [p['id'] for p in plots], 2, cache, width=183.0)
    assert page['page']['w'] == pytest.approx(183.0, abs=0.6)
    assert [i['text'] for i in page['items'] if i.get('role') == 'panel-letter'] == letters
    layout.arrange(page, [p['id'] for p in plots], 2, cache, width=120.0, text='keep')
    assert page['page']['w'] == pytest.approx(120.0, abs=1.0)


def test_an_inset_follows_its_plot_and_can_be_released(doc, app):
    from spm_studio.figures import layout, model
    left, right = _plots(doc)
    layout.make_inset(doc, right, left)
    assert right['parent'] == left['id']
    relative = model.relative(doc, right)
    assert 0.3 < relative[0] < 0.8 and relative[2] < 0.6
    bar = next(i for i in doc['items'] if i['type'] == 'colorbar')
    assert bar['hidden'], 'the colour bar of an inset is put away'
    x = right['x']
    model.move(doc, [left['id']], 12, 0)
    assert right['x'] == pytest.approx(x + 12)
    model.set_relative(doc, right, 0.1, 0.1, 0.3, 0.3)
    assert right['x'] == pytest.approx(left['x'] + 0.1 * left['w']) and right['w'] == pytest.approx(0.3 * left['w'])
    layout.release(doc, right)
    model.move(doc, [left['id']], 5, 0)
    assert right['parent'] == '' and right['x'] == pytest.approx(left['x'] - 5 + 0.1 * left['w'])
    with pytest.raises(ValueError):
        layout.make_inset(doc, left, left)


# ---------------------------------------------------------------------------------------------- the editor
def _editor(app, doc, tmp_path):
    from spm_studio.figures import model, studio
    path = model.save(doc, tmp_path / 'edit.spmfig')
    window = studio.FigureStudio()
    window.resize(1400, 880)
    window.show()
    tab = window.open_file(path)
    app.processEvents()
    tab.view.fit()
    app.processEvents()
    return window, tab


def _drag(app, view, start, end, steps=6):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    port = view.viewport()
    QTest.mousePress(port, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    app.processEvents()
    for k in range(1, steps + 1):
        QTest.mouseMove(port, QPoint(int(start.x() + (end.x() - start.x()) * k / steps),
                                     int(start.y() + (end.y() - start.y()) * k / steps)))
        app.processEvents()
    QTest.mouseRelease(port, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    app.processEvents()


def _at(view, x_mm, y_mm):
    from PySide6.QtCore import QPointF
    return view.mapFromScene(QPointF(x_mm * MM, y_mm * MM))


def _part_point(tab, plot, part):
    from PySide6.QtCore import QPointF
    from spm_studio.figures import paint
    rect = paint.rect_pt(plot)
    return tab.view.mapFromScene(QPointF(rect.x() + part.box[0] + part.box[2] / 2, rect.y() + part.box[1] + part.box[3] / 2))


def test_the_mouse_moves_resizes_and_undoes(doc, app, tmp_path):
    from PySide6.QtCore import QPoint
    from spm_studio.figures import model
    window, tab = _editor(app, doc, tmp_path)
    try:
        figure, view = tab.scene, tab.view
        figure.snap = False
        right = _plots(figure.doc)[1]
        x, w, h = right['x'], right['w'], right['h']
        bar = next(i for i in figure.doc['items'] if i['type'] == 'colorbar')
        bar_x = bar['x']
        start = _at(view, right['x'] + right['w'] * 0.5, right['y'] + right['h'] * 0.5)
        _drag(app, view, start, QPoint(start.x() + 40, start.y() + 10))
        right = model.find(figure.doc, right['id'])
        moved = right['x'] - x
        assert moved > 3 and figure.selected == [right['id']] and figure.modified
        assert next(i for i in figure.doc['items'] if i['type'] == 'colorbar')['x'] == pytest.approx(bar_x + moved)
        figure.undo()
        assert model.find(figure.doc, right['id'])['x'] == pytest.approx(x)
        figure.redo()
        assert model.find(figure.doc, right['id'])['x'] == pytest.approx(x + moved)
        figure.undo()
        right = model.find(figure.doc, right['id'])
        figure.select([right['id']])
        handle = dict(figure.handle_rects(right))[('size', 1, 1)]
        start = view.mapFromScene(handle)
        _drag(app, view, start, QPoint(start.x() - 50, start.y() - 30))
        right = model.find(figure.doc, right['id'])
        assert right['w'] < w - 3 and right['h'] < h - 2 and right['x'] == pytest.approx(x)
        figure.undo()
        figure.select([right['id']])
        view.setFocus()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        QTest.keyClick(view, Qt.Key.Key_Right)
        QTest.keyClick(view, Qt.Key.Key_Right)
        assert model.find(figure.doc, right['id'])['x'] == pytest.approx(x + 1.0)
        depth = len(figure._undo)
        figure.undo()
        assert model.find(figure.doc, right['id'])['x'] == pytest.approx(x) and len(figure._undo) == depth - 1, \
            'two presses of an arrow key are one step of undo'
    finally:
        tab.scene.modified = False
        window.close()


def test_a_click_selects_the_curve_the_legend_or_the_title(doc, app, tmp_path):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    from spm_studio.figures import model, paint
    window, tab = _editor(app, doc, tmp_path)
    try:
        figure, view = tab.scene, tab.view
        left = _plots(figure.doc)[0]
        panel = figure.cache.get(figure.doc, left)
        rect = paint.rect_pt(left)
        square = next(s for s in left['series'] if s.get('label') == 'square')
        part = panel.find('series', square['id'])
        px, py = part.line[int(len(part.line) * 0.85)]
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         view.mapFromScene(QPointF(rect.x() + px, rect.y() + py)))
        app.processEvents()
        assert figure.sub == {'item': left['id'], 'kind': 'series', 'ref': square['id'], 'index': -1}
        form = next(f for f in window.inspector.forms if f.key == square['id'])
        for path, kind, _options, widget in form.rows:
            if path == 'width':
                widget.setValue(3.0)
            elif path == 'color':
                widget._choose('#d55e00')
            elif path == 'style':
                widget.setCurrentIndex(widget.findData('--'))
                widget.activated.emit(widget.currentIndex())
            elif path == 'label':
                widget.setText('quadratic')
                widget.textEdited.emit('quadratic')
        app.processEvents()
        square = model.find_series(model.find(figure.doc, left['id']), square['id'])
        assert (square['width'], square['color'], square['style'], square['label']) == (3.0, '#d55e00', '--', 'quadratic')
        # dragging the legend frees it
        left = model.find(figure.doc, left['id'])
        panel = figure.cache.get(figure.doc, left)
        legend = panel.find('legend', left['legends'][0]['id'])
        start = view.mapFromScene(QPointF(rect.x() + legend.box[0] + legend.box[2] - 3, rect.y() + legend.box[1] + 2))
        _drag(app, view, start, QPoint(start.x() + 60, start.y() - 30))
        spec = model.find(figure.doc, left['id'])['legends'][0]
        assert spec['loc'] == 'free' and figure.sub['kind'] in ('legend', 'entry')
        # an axis
        axis = figure.cache.get(figure.doc, model.find(figure.doc, left['id'])).find('xaxis')
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         _part_point(tab, left, axis))
        app.processEvents()
        assert figure.sub['kind'] in ('xaxis', 'xlabel')
    finally:
        tab.scene.modified = False
        window.close()


def test_legend_rows_are_ordered_grouped_and_split(doc, app, tmp_path):
    from spm_studio.figures import model
    from spm_studio.figures.inspector import LegendPage
    window, tab = _editor(app, doc, tmp_path)
    try:
        figure = tab.scene
        left = _plots(figure.doc)[0]
        figure.select([left['id']], {'item': left['id'], 'kind': 'legend', 'ref': left['legends'][0]['id'], 'index': -1})
        app.processEvents()
        page = window.inspector.findChild(LegendPage)
        assert page is not None and page.rows.count() == len(left['legends'][0]['entries'])
        first = left['legends'][0]['entries'][0]['series']
        page.rows.item(0).setSelected(True)
        page._shift(1)
        entries = model.find(figure.doc, left['id'])['legends'][0]['entries']
        assert entries[1]['series'] == first
        page.rows.clearSelection()
        page.rows.item(0).setSelected(True)
        page._add_section()
        entries = model.find(figure.doc, left['id'])['legends'][0]['entries']
        assert entries[0] == {'section': 'Group'}
        app.processEvents()
        page = window.inspector.findChild(LegendPage)      # a legend with another number of rows: a new panel
        page.rows.clearSelection()
        page.rows.item(page.rows.count() - 1).setSelected(True)
        page._split()
        app.processEvents()
        legends = model.find(figure.doc, left['id'])['legends']
        assert len(legends) == 2 and len(legends[1]['entries']) == 1 and legends[1]['loc'] == 'free'
        # renaming a row renames the curve
        page = window.inspector.findChild(LegendPage)
        row = next(page.rows.item(n) for n in range(page.rows.count())
                   if 'series' in legends[0]['entries'][page.rows.item(n).data(0x0100)])
        series_id = legends[0]['entries'][row.data(0x0100)]['series']
        row.setText('renamed in the legend')
        app.processEvents()
        assert model.find_series(model.find(figure.doc, left['id']), series_id)['label'] == 'renamed in the legend'
        panel = figure.cache.get(figure.doc, model.find(figure.doc, left['id']))
        assert not panel.error and len([p for p in panel.parts if p.kind == 'legend']) == 2
    finally:
        tab.scene.modified = False
        window.close()


def test_the_tools_draw_and_texts_are_typed_in_place(doc, app, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from spm_studio.figures import model
    window, tab = _editor(app, doc, tmp_path)
    try:
        figure, view = tab.scene, tab.view
        count = len(figure.doc['items'])
        window.set_tool('text')
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _at(view, 120, 6))
        app.processEvents()
        assert view.editing() and figure.tool == 'select'
        view._editor.setPlainText('Sample B, 5 K')
        QTest.keyClick(view._editor, Qt.Key.Key_Return)
        app.processEvents()
        text = figure.one()
        assert text['type'] == 'text' and text['text'] == 'Sample B, 5 K' and text['w'] > 15
        right = _plots(figure.doc)[1]
        window.set_tool('marker')
        QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         _at(view, right['x'] + 20, right['y'] + 20))
        app.processEvents()
        marker = figure.one()
        assert marker['type'] == 'marker' and marker['label'] == '1' and marker['parent'] == right['id']
        x = marker['pts'][0][0]
        figure.select([right['id']])
        figure.nudge(7, 0)
        assert model.find(figure.doc, marker['id'])['pts'][0][0] == pytest.approx(x + 7), 'a marker follows its plot'
        window.set_tool('arrow')
        _drag(app, view, _at(view, 100, 100), _at(view, 125, 90))
        arrow = figure.one()
        assert arrow['type'] == 'line' and arrow['end'] == 'arrow' and arrow['pts'][1][0] == pytest.approx(125, abs=0.6)
        for tool, kind in (('rect', 'rect'), ('ellipse', 'ellipse'), ('curve', 'curve'), ('line', 'line')):
            window.set_tool(tool)
            _drag(app, view, _at(view, 40, 95), _at(view, 70, 108))
            assert figure.one()['type'] == kind
        window.set_tool('callout')
        _drag(app, view, _at(view, 60, 30), _at(view, 80, 15))
        assert view.editing() and figure.one()['type'] == 'callout'
        QTest.keyClick(view._editor, Qt.Key.Key_Escape)
        app.processEvents()
        assert figure.one() is None and not [i for i in figure.doc['items'] if i['type'] == 'callout'], \
            'Escape gives up a text that was just created'
        assert len(figure.doc['items']) == count + 7
        left = _plots(figure.doc)[0]
        title = figure.cache.get(figure.doc, left).find('title')
        QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                          _part_point(tab, left, title))
        app.processEvents()
        assert view.editing()
        view._editor.setPlainText('Line profiles')
        QTest.keyClick(view._editor, Qt.Key.Key_Return)
        app.processEvents()
        assert _plots(figure.doc)[0]['title']['text'] == 'Line profiles'
        figure.select([arrow['id']])
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Delete)
        assert model.find(figure.doc, arrow['id']) is None
    finally:
        tab.scene.modified = False
        window.close()


def test_copy_paste_group_align_and_order(doc, app, tmp_path):
    from spm_studio.figures import model
    window, tab = _editor(app, doc, tmp_path)
    try:
        figure = tab.scene
        left, right = _plots(figure.doc)
        figure.select([left['id'], right['id']])
        figure.align('top')
        left, right = _plots(figure.doc)
        assert left['y'] == pytest.approx(right['y'])
        figure.group()
        figure.select([])
        assert set(model.group_members(figure.doc, left['id'])) == {left['id'], right['id']}
        figure.select(model.group_members(figure.doc, left['id']))
        figure.ungroup()
        assert model.group_members(figure.doc, left['id']) == [left['id']]
        figure.select([right['id']])
        assert figure.copy() and figure.can_paste()
        figure.paste()
        assert len(_plots(figure.doc)) == 3 and len([i for i in figure.doc['items'] if i['type'] == 'colorbar']) == 2
        pasted = figure.selected[0]
        figure.restack('back')
        assert figure.doc['items'][0]['id'] == pasted
        figure.restack('front')
        order = [i['id'] for i in figure.doc['items']]
        assert order.index(pasted) > order.index(left['id'])
        figure.duplicate()
        assert len(_plots(figure.doc)) == 4
        figure.delete_selected()
        assert len(_plots(figure.doc)) == 3
        window.objects.rebuild()
        assert len(window.objects._nodes()) == len(figure.doc['items'])
    finally:
        tab.scene.modified = False
        window.close()


def test_the_editor_saves_exports_and_applies_presets(doc, app, tmp_path):
    from spm_studio.figures import model, paint, pipeline
    window, tab = _editor(app, doc, tmp_path)
    try:
        paint.export_formats(tab.doc, tmp_path / 'edit', ['svg', 'png'], dpi=80)
        tab.targets = pipeline.pictures_of(tab.path)
        assert [p.name for p in tab.targets] == ['edit.svg', 'edit.png']
        before = (tmp_path / 'edit.svg').read_bytes()
        window.preset_combo.setCurrentIndex(window.preset_combo.findData('Colour-blind safe'))
        window.apply_preset()
        assert tab.scene.modified and tab.title().endswith('•') and tab.scene.can_undo()
        written = []
        window.exported.connect(written.extend)
        assert window.export_tab(tab, base=tmp_path / 'edit', formats=['svg', 'png'], dpi=80, replace=True)
        assert sorted(Path(p).name for p in written) == ['edit.png', 'edit.svg']
        assert (tmp_path / 'edit.svg').read_bytes() != before and not tab.scene.modified
        saved = model.load(tab.path)
        assert saved['preset'] == 'Colour-blind safe' and _plots(saved)[0]['legends'][0]['text_color'] == 'match'
        # a new figure that is exported keeps its editable source beside the pictures
        fresh = window.new_figure('Fresh')
        window.set_tool('rect')
        _drag(app, fresh.view, _at(fresh.view, 20, 20), _at(fresh.view, 60, 50))
        assert window.export_tab(fresh, base=tmp_path / 'fresh', formats=['pdf'], dpi=80)
        assert fresh.path == tmp_path / 'fresh.spmfig' and fresh.path.is_file() and (tmp_path / 'fresh.pdf').is_file()
        # opening the picture of a figure opens the figure itself, once
        assert window.open_file(tmp_path / 'edit.png') is tab
        window.tabs.setCurrentWidget(fresh)
        window.add_files([tmp_path / 'edit.svg'])
        assert len(_plots(fresh.doc)) == 2, 'adding the picture of a figure adds its editable plots'
    finally:
        for index in range(window.tabs.count()):
            window.tabs.widget(index).scene.modified = False
        window.close()


def test_the_properties_panel_follows_the_selection(doc, app, tmp_path):
    from PySide6.QtWidgets import QTabWidget
    window, tab = _editor(app, doc, tmp_path)
    try:
        figure = tab.scene
        inspector = window.inspector
        assert any(form.key == 'page' for form in inspector.forms), 'nothing selected: the page'
        left = _plots(figure.doc)[0]
        for kind, page in (('xaxis', 'X'), ('yaxis', 'Y'), ('y2label', 'Y right'), ('legend', 'Legend'),
                           ('title', 'Plot'), ('text', 'Notes'), ('series', 'Curves')):
            ref = {'legend': left['legends'][0]['id'], 'text': left['texts'][0]['id'],
                   'series': left['series'][0]['id']}.get(kind, '')
            figure.select([left['id']], {'item': left['id'], 'kind': kind, 'ref': ref, 'index': -1})
            app.processEvents()
            tabs = inspector.findChild(QTabWidget)
            assert tabs.tabText(tabs.currentIndex()) == page, kind
        # a field writes into the document, undo brings the field back
        figure.select([left['id']], {'item': left['id'], 'kind': 'xaxis', 'ref': '', 'index': -1})
        app.processEvents()
        form = next(f for f in inspector.forms if any(r[0] == 'xaxis.min' for r in f.rows))
        row = next(r for r in form.rows if r[0] == 'xaxis.ticks.direction')
        row[3].setCurrentIndex(row[3].findData('out'))
        row[3].activated.emit(row[3].currentIndex())
        assert _plots(figure.doc)[0]['xaxis']['ticks']['direction'] == 'out'
        limit = next(r for r in form.rows if r[0] == 'xaxis.min')
        limit[3].setText('2,5')
        limit[3].editingFinished.emit()
        assert _plots(figure.doc)[0]['xaxis']['min'] == 2.5
        figure.undo()
        figure.undo()
        app.processEvents()
        form = next(f for f in inspector.forms if any(r[0] == 'xaxis.min' for r in f.rows))
        assert next(r for r in form.rows if r[0] == 'xaxis.ticks.direction')[3].currentData() == 'in'
        # geometry in millimetres
        figure.select([left['id']])
        app.processEvents()
        geometry = next(f for f in inspector.forms if f.key.endswith(':geometry'))
        geometry.rows[2][3].setValue(50.0)
        assert _plots(figure.doc)[0]['w'] == pytest.approx(50.0)
    finally:
        tab.scene.modified = False
        window.close()


# ---------------------------------------------------------------------------------------------- scripts and Auto
def _run_script(tmp_path, module='kpfm_edge', formats=('svg', 'png')):
    """Run a bundled script as the app does and publish its results; returns the published files."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('_v0035', ROOT / 'tests' / 'test_v0035_unified_scripts.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    ctx, mod, files = helper._ctx(tmp_path, module, {}, [('line', [(20, 128), (230, 128)])], 'Bias', formats)
    helper._run(module, ctx)
    from spm_studio.core.script_output import publish
    done = publish(tmp_path / ('run_' + module), files, scan_path=str(TUTORIAL), module_id=mod.id,
                   script_name=mod.name, work=tmp_path, formats=list(formats), short_name=mod.short_name)
    return [Path(f) for f in done['files']]


def test_a_script_saves_an_editable_figure_beside_its_pictures(app, tmp_path):
    pytest.importorskip('scipy')
    from spm_studio.figures import model, pipeline
    files = _run_script(tmp_path)
    figures = pipeline.run_documents(files)
    assert len(figures) == 1
    figure = figures[0]
    assert figure.suffix == '.spmfig' and sorted(p.suffix for p in pipeline.pictures_of(figure)) == ['.png', '.svg']
    assert all(p.with_suffix('') == figure.with_suffix('') for p in pipeline.pictures_of(figure))
    assert pipeline.figure_of(figure.with_suffix('.svg')) == figure and pipeline.figure_of(tmp_path / 'none.svg') is None
    doc = model.load(figure)
    assert doc['source']['script'] == 'kpfm_edge' and len(_plots(doc)) >= 1 and not doc.get('notes')
    assert pipeline.formats_of(figure) == ['svg', 'png']


def test_auto_on_writes_the_pictures_again_with_the_preset(app, tmp_path):
    pytest.importorskip('scipy')
    from spm_studio.figures import model, pipeline
    files = _run_script(tmp_path)
    figure = pipeline.run_documents(files)[0]
    svg = figure.with_suffix('.svg')
    before = svg.read_bytes()
    log = []
    written = pipeline.restyle_run(files, 'Paper, open frame', log=log.append)
    assert sorted(p.suffix for p in written) == ['.png', '.svg'] and not log
    assert svg.read_bytes() != before
    doc = model.load(figure)
    assert doc['preset'] == 'Paper, open frame' and not _plots(doc)[0]['frame']['top']
    assert not [p for p in figure.parent.iterdir() if p.suffix == '.pdf'], 'only the formats of the run are written'
    assert pipeline.restyle_run(files, 'No such preset', log=log.append) == [] and 'No such preset' in log[0]
    assert svg.is_file(), 'a preset that fails leaves the pictures of the script'


def test_the_figures_row_remembers_auto_and_the_preset(app):
    from spm_studio.figures import pipeline
    from spm_studio.figures.panel import FiguresRow, NO_PRESET
    row = FiguresRow()
    assert row.auto() and row.preset_name() == '' and row.preset.itemText(0) == NO_PRESET
    assert 'directly' in row.hint.text() and 'as the script draws them' in row.hint.text()
    changes = []
    row.autoChanged.connect(changes.append)
    row.presetChanged.connect(changes.append)
    row.switch.click()
    row.set_preset('Presentation')
    assert changes == [False, 'Presentation']
    assert not pipeline.auto() and pipeline.preset_name() == 'Presentation'
    assert 'Figure editor' in row.hint.text() and 'Presentation' in row.hint.text()
    again = FiguresRow()
    assert not again.auto() and again.preset_name() == 'Presentation'
    pipeline.set_preset_name('Deleted meanwhile')
    assert pipeline.preset_name() == ''
    row.deleteLater()
    again.deleteLater()


@pytest.fixture()
def main_window(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / 'qsettings'))
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(tmp_path / 'qsettings'))
    from spm_studio.figures import studio
    from spm_studio.ui.main_window import MainWindow
    studio._INSTANCE['window'] = None
    window = MainWindow()
    yield window
    editor = studio._INSTANCE.get('window')
    if editor is not None:
        for index in range(editor.tabs.count()):
            editor.tabs.widget(index).scene.modified = False
        editor.close()
        editor.deleteLater()
        studio._INSTANCE['window'] = None
    window.close()
    window.deleteLater()
    app.processEvents()


def test_the_script_panel_starts_with_the_figures_row(main_window, app):
    from spm_studio.figures.panel import FiguresRow
    panel = main_window.module_panel
    assert isinstance(panel.figures, FiguresRow)
    assert panel.layout().itemAt(0).widget() is panel.figures, 'the Auto switch is at the very top of the panel'
    assert main_window.figures_tool.toolTip().startswith('Figure editor')


def test_after_a_run_auto_decides_what_happens_to_the_figures(main_window, app, tmp_path):
    pytest.importorskip('scipy')
    from spm_studio.figures import model, pipeline, studio
    files = _run_script(tmp_path)
    figure = pipeline.run_documents(files)[0]
    svg = figure.with_suffix('.svg')
    row = main_window.module_panel.figures
    logged = []
    main_window._log = lambda text, **_k: logged.append(text)
    # Auto on, no preset: the files of the script are final
    row.set_auto(True)
    row.set_preset('')
    as_drawn = svg.read_bytes()
    main_window._run_files = [str(f) for f in files]
    main_window._finish_figures()
    app.processEvents()
    assert svg.read_bytes() == as_drawn and studio._INSTANCE['window'] is None
    # Auto on with a preset: written again, nothing opens
    row.set_preset('Paper, open frame')
    main_window._finish_figures()
    app.processEvents()
    assert svg.read_bytes() != as_drawn and studio._INSTANCE['window'] is None
    assert any('Paper, open frame' in line and '1 figure' in line for line in logged)
    # the list of results does not show the editable source as a row of its own
    main_window.logs.outputs.clear()
    for f in files:
        main_window._add_result(str(f), f.suffix.lstrip('.').upper())
    names = [main_window.logs.outputs.item(n).text() for n in range(main_window.logs.outputs.count())]
    assert names and not any('.spmfig' in n for n in names)
    # Auto off: the editor opens on the figure, starting from the preset; the files wait for Export
    row.set_auto(False)
    row.set_preset('Colour-blind safe')
    styled = svg.read_bytes()
    main_window._finish_figures()
    for _ in range(20):
        app.processEvents()
    editor = studio._INSTANCE['window']
    assert editor is not None and editor.isVisible() and editor.tabs.count() == 1
    tab = editor.tab()
    assert tab.path == figure and [p.name for p in tab.targets] == [svg.name, figure.with_suffix('.png').name]
    assert _plots(tab.doc)[0]['legends'][0]['text_color'] == 'match' and tab.scene.modified
    assert svg.read_bytes() == styled, 'nothing is written until Export'
    assert editor.export_tab(tab, base=figure.with_suffix(''), formats=['svg', 'png'], dpi=100, replace=True)
    assert svg.read_bytes() != styled and model.load(figure)['preset'] == 'Colour-blind safe'
    assert any('Figure exported' in line for line in logged)
    # the preview of a result offers to edit it, when it has an editable copy
    preview = main_window._ensure_result_preview()
    preview.set_reports([str(svg)], 'Selected result')
    assert not preview.edit_figure.isHidden()
    editor.tabs.setCurrentIndex(-1)
    preview.edit_figure.click()
    app.processEvents()
    assert editor.tab() is tab
    loose = tmp_path / 'loose.png'
    from PySide6.QtGui import QImage
    QImage(8, 8, QImage.Format.Format_RGB32).save(str(loose))
    preview.set_reports([str(loose)], 'Selected image result')
    assert preview.edit_figure.isHidden()
    # a run without an editable figure says so instead of opening an empty editor
    main_window._run_files = [str(f) for f in files if f.suffix == '.csv']
    logged.clear()
    main_window._finish_figures()
    assert any('no editable figure' in line for line in logged)


def test_the_open_scan_is_offered_to_the_editor(main_window, app, tmp_path):
    from spm_studio.core.models import ImageStyle
    from spm_studio.figures import studio
    assert main_window._figure_scan_sources() == []
    scan = _scan()
    main_window.scan = scan
    main_window._current_channel = scan.preferred_channel()
    main_window.viewer.data = np.array(scan.channels[main_window._current_channel].traces['forward'], float)
    main_window.viewer.geometry = scan.channels[main_window._current_channel].geometry
    main_window.viewer.style = ImageStyle(colormap='Gold')
    sources = main_window._figure_scan_sources()
    assert len(sources) == 1 + sum(len(c.traces) for c in scan.channels.values())
    assert 'as displayed' in sources[0][0] and all('as recorded' in s[0] for s in sources[1:])
    editor = main_window._figure_studio(show=False)
    assert editor.scan_sources == main_window._figure_scan_sources
    item = editor.add_scan(sources[0][1])
    assert item['type'] == 'scan' and item['style']['colormap'] == 'Gold' and editor.tab().doc['items'] == [item]
    editor.add_scan(sources[1][1])
    assert len(editor.tab().doc['items']) == 2
    editor._fill_add_menu()
    titles = [a.text() for a in editor.add_menu.actions()]
    assert titles[0] == 'Image of the open scan' and 'Scan from a file…' in titles


def test_results_menu_and_guide_mention_the_editor():
    source = (ROOT / 'src' / 'spm_studio' / 'ui' / 'main_window.py').read_text(encoding='utf-8')
    assert "'Edit figure…'" in source and "'Add to the open figure'" in source
    guide = (SCRIPTS / 'README.md').read_text(encoding='utf-8')
    assert '.spmfig' in guide and 'figure_presets' in guide
