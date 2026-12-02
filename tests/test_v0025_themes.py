"""v0.0.25 themes: every built-in theme is public, renamed, logo-free and built from tokens; the space-saga pair and the
corrected Unibasel themes; saved choices of the old names follow; swatches in the theme lists; WCAG AA text contrast;
Theme Studio edits a copy of a built-in theme."""
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
THEMES = ROOT / 'customization' / 'themes'


def contrast(a: str, b: str) -> float:
    from spm_studio.shared.appearance import luminance
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + .05) / (lb + .05)


def builtin():
    from spm_studio.shared.design_system import BUILTIN
    return {stem: json.loads((THEMES / f'{stem}.json').read_text(encoding='utf8')) for stem in BUILTIN}


def test_every_builtin_theme_ships_with_its_short_name():
    from spm_studio.core.presets import validate_theme
    from spm_studio.shared.design_system import BUILTIN
    names = {stem: data['name'] for stem, data in builtin().items()}
    assert names == {stem: n for stem, (n, _mode) in BUILTIN.items()}
    assert all(1 <= len(n.split()) <= 2 for n in names.values() if not n.startswith('Unibasel'))
    assert not any('beta' in n.lower() for n in names.values())
    for stem, data in builtin().items():
        validate_theme(data)
    shipped = sorted(p.stem for p in THEMES.glob('*.json'))
    assert shipped == sorted(BUILTIN)                                     # the old file names are gone


def test_old_names_map_to_the_renamed_themes(tmp_path):
    from spm_studio.shared.design_system import BUILTIN, RENAMED, resolve_name
    expected = {'graphite': 'the_grid', 'dark_studio': 'ember', 'light_studio': 'apricot', 'porcelain': 'porcelain',
                'beta_clean_dark': 'monolith', 'beta_clean_light': 'clean_slate', 'beta_studio_dark': 'ember',
                'beta_studio_light': 'apricot', 'unibasel': 'unibasel_dark', 'default_dark': 'the_grid',
                'default_light': 'porcelain', 'dark': 'the_grid', 'light': 'porcelain'}
    for old, new in expected.items():
        assert resolve_name(old, tmp_path) == new, old
        assert new in BUILTIN
    assert set(RENAMED) <= set(expected)
    (tmp_path / 'beta_clean_dark.json').write_text('{}')                 # rewritten by an older beta extension
    assert resolve_name('beta_clean_dark', tmp_path) == 'monolith'
    (tmp_path / 'graphite.json').write_text('{}')                        # a theme you kept stays yours
    assert resolve_name('graphite', tmp_path) == 'graphite'
    assert resolve_name('studio_graphite_custom', tmp_path) == 'studio_graphite_custom'


def test_migration_retires_only_unchanged_factory_files(tmp_path, monkeypatch):
    from spm_studio.core import paths
    monkeypatch.setattr(paths, 'customization_dir', lambda: tmp_path)
    folder = tmp_path / 'themes'
    folder.mkdir()
    import subprocess
    old = subprocess.run(['git', 'show', '6928394:customization/themes/graphite.json'], cwd=ROOT, capture_output=True,
                         text=True)
    if old.returncode:
        pytest.skip('git history not available')
    (folder / 'graphite.json').write_text(old.stdout)
    (folder / 'dark_studio.json').write_text('{"schema_version": 1, "name": "mine"}')     # changed by the user
    (folder / 'beta_clean_dark.json').write_text('{"schema_version": 1}')
    (folder / 'studio_graphite_custom.json').write_text('{"schema_version": 1}')
    notes = paths.migrate_themes_v0025()
    assert not (folder / 'graphite.json').exists() and (folder / '.factory_backups_v0025' / 'graphite.json').exists()
    assert not (folder / 'beta_clean_dark.json').exists()
    assert (folder / 'dark_studio.json').exists() and (folder / 'studio_graphite_custom.json').exists()
    assert any('The Grid' in n for n in notes) and any('Monolith' in n for n in notes)


def test_the_template_holds_tokens_only_and_resolves_for_every_theme():
    from spm_studio.shared import design_system as ds
    template = ds.TEMPLATE
    assert not re.search(r'#[0-9A-Fa-f]{3,8}\b', template), 'a colour that is not a token'
    assert not re.search(r'(?<![\w$.{-])\d+px', template), 'a size that is not a token'
    s = ds.scales()
    for group in ('type', 'space', 'radius', 'border', 'control', 'focus', 'motion'):
        assert s[group], group
    c = s['control']
    assert c['inner'] == c['height'] - 2 * s['border']['width']
    for stem, data in builtin().items():
        qss = ds.overlay(data)
        assert '@' not in re.sub(r'url\([^)]*\)', '', qss) and '${' not in qss, stem
        assert qss.count('{') == qss.count('}'), stem
        allowed = set(ds.colours(data).values())
        assert set(re.findall(r'#[0-9A-Fa-f]{6}', qss)) <= allowed, stem


def test_wcag_aa_text_contrast_in_every_theme():
    from spm_studio.shared import design_system as ds
    for stem, data in builtin().items():
        c = ds.colours(data)
        for text in ('foreground', 'muted', 'subtle'):
            for surface in ('background', 'surface', 'raised', 'sidebar', 'input', 'hover'):
                assert contrast(c[text], c[surface]) >= 4.5, (stem, text, surface)
        assert contrast(c['foreground'], c['selection']) >= 4.5, stem
        assert contrast(c['accent_fg'], c['accent']) >= 4.5, stem
        assert contrast(c['accent_fg'], c['accent_hover']) >= 4.5, stem
        assert contrast(c['tooltip_fg'], c['tooltip']) >= 4.5, stem
        assert contrast(c['danger_fg'], c['danger']) >= 4.5, stem
        assert contrast(c['link'], c['background']) >= 4.5, stem
        assert contrast(c['ring'], c['background']) >= 3, stem


def test_unibasel_follows_the_online_design_manual():
    t = builtin()
    light, dark = t['unibasel_light'], t['unibasel_dark']
    palette = {'#A5D7D2', '#D2EBE9', '#D20537', '#2D373C', '#46505A', '#000000', '#FFFFFF', '#333333', '#666666',
               '#777777', '#C9C9C9', '#D9D9D9', '#EAEBEC'}
    assert light['link'] == light['accent'] == '#D20537'                  # red: links, primary action, marks
    assert light['selection'] == '#A5D7D2' and light['sidebar'] == '#D2EBE9'      # mint areas for structure
    assert light['background'] == '#FFFFFF' and light['foreground'] == '#2D373C'
    assert {light[k] for k in ('background', 'surface', 'sidebar', 'foreground', 'muted', 'subtle', 'border',
                               'border_strong', 'accent', 'selection')} <= palette
    assert dark['background'] == '#2D373C' and dark['foreground'] == '#FFFFFF' and dark['accent'] == '#A5D7D2'
    assert light['heading_family'] == dark['heading_family'] == 'PT Serif'
    assert light['font_family'] == 'Inter'


def test_space_saga_pair_and_their_fonts():
    t = builtin()
    imperial, rebel = t['imperial'], t['rebel']
    assert imperial['radius'] == 0 and imperial['border_width'] == 1 and imperial['heading_family'] == 'Orbitron'
    assert rebel['radius'] > 0 and rebel['heading_family'] == 'Saira Stencil One'
    assert imperial['font_family'] == rebel['font_family'] == 'Inter'    # readable body text
    fonts = ROOT / 'src' / 'spm_studio' / 'resources' / 'fonts'
    for font, licence in (('Orbitron-Variable.ttf', 'OFL-Orbitron.txt'), ('SairaStencilOne-Regular.ttf',
                                                                           'OFL-SairaStencilOne.txt'),
                          ('PTSerif-Regular.ttf', 'OFL-PTSerif.txt')):
        assert (fonts / font).is_file()
        assert 'SIL Open Font License' in (fonts / licence).read_text(encoding='utf8')


@pytest.fixture
def window(tmp_path, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME'):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('SPM_STUDIO_NO_UPDATE_CHECK', '1')
    (tmp_path / 'home').mkdir()
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / 'qt'))
    saved = QSettings('SPM Studio', 'SPM Studio AI 0.7')
    saved.setValue('theme', 'beta_clean_dark')                            # a private beta theme was in use
    saved.sync()
    from spm_studio.ui.main_window import MainWindow
    win = MainWindow()
    win.resize(1440, 900)
    win.show()
    app.processEvents()
    yield app, win
    win.close()
    app.processEvents()


def test_window_themes_have_no_logo_and_swatches(window):
    app, win = window
    from PySide6.QtGui import QFontDatabase
    from spm_studio.documents.ui.common import HeaderBar, Ribbon
    from spm_studio.shared import design_system as ds
    assert win.settings.value('theme') == 'monolith'                      # the beta theme's user lands here
    for stem in ('imperial', 'unibasel_light', 'the_grid'):
        win._apply_theme(stem)
        app.processEvents()
        assert not win.brand_mark.isVisible() and not win.brand_copy.isVisible()
        assert win.windowTitle().startswith('SPM Studio')
        assert 'Design system: every theme' in app.styleSheet()
        assert HeaderBar.quiet and Ribbon.compact == 'auto'
    win.set_brand_visible(True)                                           # an older extension asking for it
    assert not win.brand_mark.isVisible()
    families = set(QFontDatabase.families())
    assert {'Orbitron', 'Saira Stencil One', 'PT Serif', 'Inter'} <= families
    actions = [a for a in win._theme_menu.actions() if a.isCheckable()]
    labels = [a.text() for a in actions]
    assert labels[:len(ds.BUILTIN)] == [n for n, _m in ds.BUILTIN.values()]
    assert all(not a.icon().isNull() for a in actions)                    # a colour swatch beside each name
    from spm_studio.ui.settings_dialog import SettingsDialog
    dialog = SettingsDialog(win)
    dialog.show_page('appearance')
    dialog._fill_themes()
    combo = dialog.theme_combo
    assert [combo.itemText(i) for i in range(len(ds.BUILTIN))] == [n for n, _m in ds.BUILTIN.values()]
    assert all(not combo.itemIcon(i).isNull() for i in range(combo.count()))
    dialog.close()


def test_agent_hub_windows_follow_the_theme(window):
    app, win = window
    from agent_hub.organizer import shared
    from agent_hub.ui.organizer.windows import open_window
    from agent_hub.ui import theme as hub_theme
    from agent_hub import host as ah_host
    from spm_studio.assistant.host import SPMHost
    ah_host.set_host(SPMHost(win))                     # as when the assistant or the organizer has started
    todo = open_window('todo', parent=win, organizer=shared())
    win._apply_theme('unibasel_dark')
    app.processEvents()
    assert hub_theme.tokens()['window'].upper() == '#2D373C'
    assert '#2D373C' in todo.styleSheet().upper()
    win._apply_theme('porcelain')
    app.processEvents()
    assert '#F2F3F5' in todo.styleSheet().upper()
    todo.close()


def test_theme_studio_edits_a_copy_of_a_builtin_theme(window):
    app, win = window
    from spm_studio import theme_studio
    studio = theme_studio.ThemeStudio(win) if hasattr(theme_studio, 'ThemeStudio') else None
    if studio is None:
        pytest.skip('Theme Studio not available')
    ui = studio.open()
    app.processEvents()
    from PySide6.QtWidgets import QListWidget
    texts = []
    for lst in ui.findChildren(QListWidget):
        texts += [lst.item(i).text() for i in range(lst.count())]
    assert any(t.startswith('Imperial') and 'built in' in t for t in texts)
    ui._lib_selected = lambda: ('theme', 'imperial')
    ui.confirm_discard = lambda: True
    ui.lib_edit()
    app.processEvents()
    assert ui.profile['name'] == 'Imperial (custom)'
    ui.close()
