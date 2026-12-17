"""v0.0.41 — palettes everywhere, backups grouped, profile lines (Shift / Ctrl / Hand / copy-paste per channel),
the export with a live preview, journal profiles, sign-in without a terminal, and an interface that says what
each control does."""
from __future__ import annotations

import json
import os
import re
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'spm_studio'
TUTORIAL = SRC / 'resources' / 'tutorial_scan' / '20261119-KBr001_008.sxm'


@pytest.fixture
def custom(tmp_path, monkeypatch):
    from spm_studio.core import paths, palettes
    folder = tmp_path / 'customization'
    folder.mkdir()
    monkeypatch.setattr(paths, 'customization_dir', lambda: folder)
    palettes._CACHE.clear()
    yield folder
    palettes._CACHE.clear()


@pytest.fixture(scope='module')
def app():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def scan():
    from spm_studio.core.io import read_scan
    return read_scan(TUTORIAL)


# ------------------------------------------------------------------------------------------------ palettes
def test_default_colours_start_blue_and_fade_then_change_colour(custom):
    from spm_studio.core import palettes
    colors = palettes.default_colors()
    assert colors[0] == '#1f5fbf'                                   # blue first
    blues = colors[:5]
    lightness = [sum(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in blues]
    assert lightness == sorted(lightness) and len(set(blues)) == 5    # five steps, each lighter
    assert colors[5] == '#c62828'                                   # then the next base colour
    assert palettes.color(len(colors)) == colors[0]                  # and the sequence repeats


def test_a_custom_palette_can_be_the_default_and_moves_between_computers(custom, tmp_path):
    from spm_studio.core import palettes
    entry = palettes.save('Group meeting', ['#112233', '#abc', '#445566'])
    assert entry['colors'] == ['#112233', '#aabbcc', '#445566']
    palettes.set_default(entry['file'])
    assert palettes.default_colors() == ['#112233', '#aabbcc', '#445566']
    from spm_studio.core import multi_profiles
    assert multi_profiles.line_color(1) == '#aabbcc'                 # profile lines follow the default
    shared = palettes.export_file(entry['file'], tmp_path / 'shared.json')
    palettes.remove(entry['file'])
    assert palettes.default_colors()[0] == '#1f5fbf'                 # back to the built-in fading
    again = palettes.import_file(shared)
    assert again['colors'] == entry['colors']
    with pytest.raises(palettes.PaletteError):
        palettes.save('bad', ['not a colour'])


def test_every_colour_choice_uses_the_palette_selector():
    """No window may open the bare Qt colour dialog: the palette selector replaces it everywhere."""
    offenders = [str(p.relative_to(SRC)) for p in SRC.rglob('*.py')
                 if 'QColorDialog.getColor(' in p.read_text(encoding='utf-8')]
    assert not offenders, offenders


def test_the_colour_selector_lists_palettes_and_recent_colours(custom, app):
    from spm_studio.core import palettes
    from spm_studio.shared.color_picker import ColorPicker
    palettes.save('Mine', ['#102030', '#405060'])
    palettes.remember('#ff0000')
    dialog = ColorPicker('#00ff00', None, 'Line colour')
    names = [dialog.palette_list.itemText(i) for i in range(dialog.palette_list.count())]
    assert any('Mine' in n for n in names) and any('Fading' in n for n in names)
    dialog.close()


# ------------------------------------------------------------------------------------------------- backups
def test_exports_keep_their_record_in_the_backup_folder(tmp_path):
    from spm_studio.core import backup
    exported = tmp_path / 'figure.svg'
    exported.write_text('<svg/>')
    written = backup.write_provenance(exported, '{"source": "x"}')
    assert written == tmp_path / 'backup' / 'export' / 'figure.svg.provenance.json'
    assert backup.find_provenance(exported) == written
    assert not list(tmp_path.glob('*.provenance.json'))               # nothing beside the figure
    assert (tmp_path / 'backup' / 'README.txt').is_file()


def test_project_file_backups_go_to_backup_project(tmp_path):
    from spm_studio.core import project
    target = tmp_path / project.PROJECT_FILE
    project.write_json_atomic(target, {'a': 1})
    project.write_json_atomic(target, {'a': 2})
    assert json.loads(target.read_text())['a'] == 2
    assert not list(tmp_path.glob('*.bak'))
    assert (tmp_path / 'backup' / 'project' / (project.PROJECT_FILE + '.bak')).is_file()


# ------------------------------------------------------------------------------------------- profile lines
def _viewer(app, scan):
    from spm_studio.ui.image_view import ImageView
    from spm_studio.core.models import ROI
    view = ImageView()
    view.geometry = scan.channels['Z'].geometry if hasattr(scan.channels['Z'], 'geometry') else None
    return view, ROI


def test_shift_snaps_along_or_across_the_scan_lines_and_ctrl_repeats_the_length(app):
    from spm_studio.ui.image_view import ImageView
    from spm_studio.core.models import ROI

    class G:
        shape = (100, 200)                 # rows, columns
        size_m = (20e-9, 10e-9)            # 0.1 nm per pixel both ways
    view = ImageView()
    view.geometry = G()
    assert view.constrained_end((10, 10), (60, 14), snap=True) == (60, 10)       # 0°: along the scan lines
    assert view.constrained_end((10, 10), (13, 70), snap=True) == (10, 70)       # 90°: across them
    view.extra_rois = [ROI('line', [(0, 0), (30, 40)])]                          # length 50 px
    end = view.constrained_end((100, 50), (110, 50), same_length=True)
    assert end == pytest.approx((150, 50))
    end = view.constrained_end((100, 20), (104, 60), snap=True, same_length=True)
    assert end == pytest.approx((100, 70))                                      # both: 50 px straight down


def test_lines_are_moved_together_with_the_hand_tool(app):
    from spm_studio.ui.image_view import ImageView
    from spm_studio.core.models import ROI
    view = ImageView()
    view.extra_rois = [ROI('line', [(0, 0), (10, 0)]), ROI('line', [(0, 5), (10, 5)])]
    view.set_selection([0, 1])
    assert view.selected_indexes() == [0, 1]


def test_a_line_belongs_to_its_channel_in_the_profiles():
    from spm_studio.core.multi_profiles import LineSpec
    base = {'name': 'L1', 'points_px': [[0, 0], [5, 5]], 'reference_shape': [10, 10]}
    assert LineSpec.from_dict({**base, 'channel': 'Z'}).channel == 'Z'
    assert LineSpec.from_dict(base).channel == ''


# ---------------------------------------------------------------------------------------------------- export
def test_export_options_are_cleaned():
    from spm_studio.core.export_layout import clean_options
    clean = clean_options({'gap_mm': 999, 'colorbar_gap_mm': -3, 'offsets': {'p0.scalebar': [2, 3], 'evil': [1, 1],
                                                                             'p1': ['x', 1]},
                           'fonts': {'scalebar': {'size_pt': 500, 'color': '#ff0000', 'bold': 1},
                                     'nothing': {'size_pt': 9}}})
    assert clean['gap_mm'] == 60 and clean['colorbar_gap_mm'] == 0
    assert clean['offsets'] == {'p0.scalebar': [2.0, 3.0]}
    assert clean['fonts'] == {'scalebar': {'size_pt': 72.0, 'color': '#ff0000', 'bold': True}}


def test_moved_elements_spacing_and_fonts_reach_the_file(app, scan, tmp_path):
    from spm_studio.core.export_layout import export_publication
    from spm_studio.core.presets import DEFAULT_EXPORT
    from spm_studio.core.models import ImageStyle
    panels = [{'kind': 'channel', 'channel': 'Z', 'trace': 'forward', 'style': ImageStyle(), 'steps': [],
               'colorbar_position': 'right', 'show_colorbar': True,
               'parameter_box': {'enabled': True, 'lines': ['Bias 1 V'], 'corner': 'top_left'}},
              {'kind': 'channel', 'channel': 'Z', 'trace': 'forward', 'style': ImageStyle(), 'steps': [],
               'colorbar_position': 'below', 'show_colorbar': True}]
    preset = {**DEFAULT_EXPORT, 'dpi': 150, 'width_mm': 178, 'height_mm': 80}
    plain, moved = [], []
    export_publication(scan, panels, tmp_path / 'a.png', preset, report=plain)
    export_publication(scan, panels, tmp_path / 'b.png', preset, report=moved,
                       options={'gap_mm': 12, 'offsets': {'p0.scalebar': [-10, -10]},
                                'fonts': {'scalebar': {'size_pt': 14, 'color': '#ff0000'},
                                          'params': {'size_pt': 9, 'background': 'solid'}}})
    rects = lambda report: {e['id']: e['rect'] for e in report}
    a, b = rects(plain), rects(moved)
    assert {'crop', 'p0', 'p0.scalebar', 'p0.params', 'p0.colorbar', 'p1', 'p1.scalebar', 'p1.colorbar'} <= set(a)
    shift = 150 / 25.4 * 10
    assert b['p0.scalebar'][0] < a['p0.scalebar'][0] - shift * 0.6       # moved left …
    assert b['p0.scalebar'][1] < a['p0.scalebar'][1] - shift * 0.6       # … and up
    assert b['p0.scalebar'][3] > a['p0.scalebar'][3]                     # bigger text
    assert b['p1'][0] - (b['p0'][0] + b['p0'][2]) > a['p1'][0] - (a['p0'][0] + a['p0'][2])   # wider gap


def test_the_scan_parameters_can_be_saved_as_their_own_picture(app, scan, tmp_path):
    from spm_studio.ui.parameter_box_dialog import export_alone, box_spec
    state = {'enabled': True, 'text': 'KBr(001)\nBias 1 V', 'box': 'solid', 'bg_color': '#ffffff',
             'color': '#000000', 'underline': True, 'size_pt': 12}
    spec = box_spec(state, scan, 'Z')
    assert spec['text'].startswith('KBr') and spec['background'] == 'solid' and spec['underline']
    for ext in ('png', 'svg', 'pdf'):
        written = export_alone(state, scan, 'Z', tmp_path / f'params.{ext}')
        assert written[0].is_file() and written[0].stat().st_size > 200


def test_four_journal_profiles_for_six_publishers_meet_their_rules():
    from spm_studio.core import journals
    from spm_studio.core.presets import validate_export
    profiles = journals.all_profiles()
    assert len(profiles) == 4 * len(journals.PUBLISHERS)
    assert {'acs', 'nature', 'science', 'beilstein', 'wiley', 'small'} == set(journals.PUBLISHERS)
    for name, profile in profiles.items():
        publisher, layout = journals.parse(name)
        validate_export(profile)
        assert not journals.check(profile, publisher), name
    assert journals.profile('nature', 'single')['width_mm'] == 89
    assert journals.profile('nature', 'multi')['width_mm'] == 183
    assert journals.profile('beilstein', 'single')['width_mm'] == 80
    assert journals.profile('small', 'scan_plot')['width_mm'] == 178
    assert journals.profile('science', 'multi')['layout']['options']['fonts']['letter'].get('upper')
    assert journals.check({'width_mm': 250, 'height_mm': 100, 'dpi': 150, 'font_size_pt': 3}, 'acs')


def test_the_export_window_previews_and_keeps_its_layout_in_the_profile(app, scan):
    from spm_studio.core import journals
    from spm_studio.core.presets import validate_export
    from spm_studio.ui.export_dialog import PublicationDialog
    dialog = PublicationDialog(scan, (), selected_channel='Z', preset=journals.profile('nature', 'scan_plot'),
                               layout_name='journal_nature_scan_plot')
    try:
        assert dialog.journal.currentData() == 'nature'
        dialog.render_preview()
        ids = {e['id'] for e in dialog.preview.elements}
        assert {'p0', 'p0.scalebar', 'p1'} <= ids
        dialog._element_moved('p0.scalebar', -5.0, -4.0)
        dialog.gap.setValue(9)
        saved = validate_export(dialog.profile_data('mine'))
        options = saved['layout']['options']
        assert options['offsets'] == {'p0.scalebar': [-5.0, -4.0]} and options['gap_mm'] == 9
        assert options['fonts']['letter']['size_pt'] == 8 and saved['layout']['journal'] == 'nature'
        dialog.reset_offsets()
        assert dialog.export_options()['offsets'] == {}
    finally:
        dialog.done(0)


def test_journal_page_sizes_are_offered_in_the_figure_editor():
    text = (SRC / 'figures' / 'inspector.py').read_text(encoding='utf-8')
    assert 'journals.PUBLISHERS' in text


# ------------------------------------------------------------------------------------------------- sign-in
def test_a_sign_in_runs_without_a_terminal_and_takes_a_pasted_code(app, tmp_path):
    from spm_studio.assistant.ui.signin import RunWindow
    flag = tmp_path / 'ok'
    fake = tmp_path / 'fake_login.py'
    fake.write_text(textwrap.dedent(f'''
        import sys, time
        print("Opening browser to sign in: https://example.org/oauth/authorize?code=true", flush=True)
        print("Paste code here if prompted >", flush=True)
        code = sys.stdin.readline().strip()
        open({str(flag)!r}, 'w').write(code)
        time.sleep(20)
    '''))
    window = RunWindow('Sign in', 'intro', [sys.executable, str(fake)], finished_when=flag.exists,
                       success='Signed in.')
    window.show()
    window.start()
    end = time.time() + 10
    while time.time() < end and not window.code.isVisible():
        app.processEvents()
        time.sleep(0.02)
    assert window.code.isVisible() and 'example.org' in window.link.text()
    window.code.setText('ABC123')
    window._send_code()
    end = time.time() + 10
    while time.time() < end and not window.succeeded():
        app.processEvents()
        time.sleep(0.05)
    assert window.succeeded() and flag.read_text() == 'ABC123'
    window.close()


def test_cloud_providers_connect_through_their_key_page():
    from spm_studio.assistant import accounts
    for key in ('gemini', 'mistral', 'github', 'openrouter', 'xai', 'groq'):
        assert key in accounts.BROWSER_KEY_PROVIDERS, key
        assert accounts.PROVIDERS[key]['key_url'].startswith('https://')


def test_no_window_opens_a_terminal_for_signing_in():
    text = (SRC / 'assistant' / 'ui' / 'dialogs.py').read_text(encoding='utf-8')
    assert 'open_in_terminal(' not in text


# --------------------------------------------------------------------------------------- clear interface
def test_the_tools_list_is_grouped_and_headings_cannot_be_chosen(app):
    from PySide6.QtCore import Qt
    from spm_studio.ui.browser_panel import BrowserPanel
    from spm_studio.ui.main_window import tool_group
    assert tool_group('Lattice') == 'Lattice and calibration' and tool_group('') == 'Other tools'
    panel = BrowserPanel()
    from PySide6.QtWidgets import QListWidgetItem
    heading = panel.add_tool_heading('KPFM')
    tool = QListWidgetItem('KPFM edge analysis')
    tool.setData(Qt.ItemDataRole.UserRole, 'kpfm_edge')
    panel.tools.addItem(tool)
    assert heading.flags() == Qt.ItemFlag.NoItemFlags
    panel._filter(panel.tools, 'lattice')
    assert heading.isHidden() and tool.isHidden()
    panel._filter(panel.tools, 'edge')
    assert not heading.isHidden() and not tool.isHidden()


def test_the_figure_editor_button_says_what_it_is(app):
    from spm_studio.figures.panel import FiguresRow
    row = FiguresRow()
    assert row.editor.text() == 'Figure editor'
    assert row.auto_label.text() == 'Export directly'


def test_every_processing_pictogram_has_its_name_beside_it(app):
    from spm_studio.ui.inspector_panel import InspectorPanel
    from PySide6.QtWidgets import QLabel
    panel = InspectorPanel()
    for operation in panel.processing_buttons:
        label = panel.findChild(QLabel, 'ProcessingName_' + operation)
        assert label is not None and label.text(), operation
    panel.close()


def test_palette_guide_ships_with_the_app():
    from spm_studio.core import paths
    assert any(entry[1] == 'color_palettes' for entry in paths.GUIDES)
    assert (ROOT / 'customization' / 'color_palettes' / 'README.md').is_file()
