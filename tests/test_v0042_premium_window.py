"""v0.0.42 — drawn tool icons, Profiles and Molecules inside the Image tools panel (live plot), no Keep lines,
lines of other channels stay visible, Ctrl+C / Ctrl+V anywhere, icon-only top bar, profile pill, windows drawn by
the app (no system title bar), closed lists ignore the mouse wheel, export profiles chosen in Export."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'spm_studio'
TUTORIAL = SRC / 'resources' / 'tutorial_scan' / '20261119-KBr001_008.sxm'


@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _own_settings(tmp_path, monkeypatch):
    for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'APPDATA', 'LOCALAPPDATA'):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    from PySide6.QtCore import QSettings
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / 'qsettings'))
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(tmp_path / 'qsettings'))


def _pump(app, seconds=0.2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def _wait(app, condition, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def window(app, tmp_path):
    from spm_studio.ui.main_window import MainWindow
    folder = tmp_path / 'Project'
    folder.mkdir()
    shutil.copy(TUTORIAL, folder / 'scan.sxm')
    win = MainWindow()
    win.resize(1400, 900)
    win.show()
    win.projects.open_folder(folder)
    assert _wait(app, lambda: win.scan is not None and win.viewer.geometry is not None)
    _pump(app, 0.5)
    yield win
    win.close()
    win.deleteLater()
    _pump(app, 0.1)


# ------------------------------------------------------------------------------------------------- icons
def test_every_tool_and_processing_step_has_a_drawn_icon(app):
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    from spm_studio.core.interactive_tools import TOOLS
    from spm_studio.core.processing import PROCESS_GROUPS
    from spm_studio.shared import appearance
    from spm_studio.shared.tool_icons import tool_icon_name, process_icon_name
    names = [tool_icon_name(t.identifier) for t in TOOLS]
    names += [process_icon_name(op) for commands in PROCESS_GROUPS.values() for _, op in commands]
    for name in names + ['molecule', 'win-min', 'win-max', 'win-restore', 'apply-profile']:
        assert name in appearance.ICONS, name
        assert QSvgRenderer(QByteArray(appearance._svg(name, '#ffffff').encode())).isValid(), name


def test_profiles_along_axes_is_gone_and_the_panel_has_the_former_toolbar_tools(app):
    from spm_studio.core.interactive_tools import TOOL_BY_ID
    from spm_studio.ui.interactive_tool_palette import InteractiveToolPalette
    assert 'axes_profile' not in TOOL_BY_ID
    palette = InteractiveToolPalette()
    for name in ('hand', 'region', 'profile', 'molecules'):
        assert name in palette.buttons
        assert not palette.buttons[name].icon().isNull() and palette.buttons[name].text()
    palette.select('hand')
    assert palette.current == 'hand'


# --------------------------------------------------------------------------------------- shared behaviour
def test_a_closed_list_ignores_the_mouse_wheel(app):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QComboBox, QScrollArea, QVBoxLayout, QWidget
    from spm_studio.shared import app_behaviour
    app_behaviour.install(app)
    area = QScrollArea()
    inner = QWidget()
    lay = QVBoxLayout(inner)
    combo = QComboBox()
    combo.addItems(['a', 'b', 'c'])
    lay.addWidget(combo)
    for _ in range(40):
        lay.addWidget(QComboBox())
    area.setWidget(inner)
    area.resize(200, 200)
    area.show()
    _pump(app, 0.1)
    event = QWheelEvent(QPointF(5, 5), QPointF(combo.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, -120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    app.sendEvent(combo, event)
    assert combo.currentIndex() == 0
    area.close()


def test_ctrl_c_and_ctrl_v_reach_the_lines_unless_typing(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QPushButton, QVBoxLayout, QWidget
    from spm_studio.shared import app_behaviour
    calls = []
    host = QWidget()
    lay = QVBoxLayout(host)
    button, field = QPushButton('x'), QLineEdit()
    lay.addWidget(button)
    lay.addWidget(field)
    app_behaviour.install(app).register_lines(host, lambda: calls.append('copy'), lambda: calls.append('paste'))
    host.show()
    _pump(app, 0.1)
    button.setFocus()
    _pump(app, 0.05)
    QTest.keyClick(button, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(button, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert calls == ['copy', 'paste']
    field.setFocus()
    _pump(app, 0.05)
    QTest.keyClick(field, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert calls == ['copy', 'paste']                 # a text field keeps its own copy
    host.close()


def test_a_dialog_gets_the_apps_own_title_bar(app):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout
    from spm_studio.shared import frameless
    from spm_studio.shared.dialogs import install_dialog_style
    install_dialog_style()
    dialog = QDialog()
    dialog.setWindowTitle('Something')
    lay = QVBoxLayout(dialog)
    inside = QLabel('content')
    lay.addWidget(inside)
    dialog.show()
    _pump(app, 0.1)
    assert dialog.property('spmFramed') is True
    assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert dialog.findChild(QLabel, 'WindowTitleV0042').text() == 'Something'
    assert frameless.content_layout(dialog) is lay and inside.isVisible()
    dialog.setWindowTitle('Renamed')
    _pump(app, 0.05)
    assert dialog.findChild(QLabel, 'WindowTitleV0042').text() == 'Renamed'
    buttons = dialog.findChild(frameless.WindowButtons)
    buttons.close.click()
    _pump(app, 0.05)
    assert not dialog.isVisible()


# ---------------------------------------------------------------------------------------------- main window
def test_the_top_bar_and_image_toolbar_are_icons_only(window, app):
    from spm_studio.shared import frameless
    assert not hasattr(window, 'keep_lines')
    for button in (window.folder_button, window.new_project_button, window.open_button, window.export_tool,
                   window.resume_tool, window.figures_tool, window.compare_tool, window.logs_toolbar_button):
        assert button.text() == '' and button.accessibleName()
    assert not window.export_preset_combo.isVisible()
    assert window.fit_button.isVisible() and window.crop_tool.isVisible()
    for hidden in (window.line_button, window.rect_button, window.hand_button, window.line_profiles_button,
                   window.manual_molecules_button):
        assert not hidden.isVisible()
    pill = window.findChild(type(window.profile_combo.parentWidget()), 'ProfilePillV0042')
    assert pill is not None and window.profile_combo.parentWidget() is pill
    if frameless.frameless_enabled():
        assert window.window_buttons is not None and window.window_buttons.isVisible()
    assert window.ai_dock is None or window.ai_dock.titleBarWidget() is not None


def test_profiles_open_in_the_panel_and_follow_the_lines_live(window, app):
    from spm_studio.core.models import ROI
    window.open_line_profiles()
    _pump(app, 0.3)
    panel = window._line_profile_dialog
    assert panel is not None and panel.embedded and panel.isVisible()
    assert window.right_tabs.currentWidget() is window.image_tools_scroll
    assert not panel.isWindow()
    for pts in (((20, 30), (200, 40)), ((30, 150), (220, 150))):
        roi = ROI('line', pts)
        window.viewer.roi = roi
        window.viewer.roiChanged.emit(roi)
        _pump(app, 0.3)
    assert len(window.viewer.extra_rois) == 2                  # every line is kept (no Keep lines switch)
    assert _wait(app, lambda: len(panel.lines) == 2)
    panel.preview_line(ROI('line', ((10, 10), (60, 60))))      # the plot follows a line being drawn
    assert len(panel.lines) == 2 and panel.figure is not None
    window.open_manual_molecules()
    _pump(app, 0.2)
    assert window._manual_molecule_dialog.isVisible() and not panel.isVisible()


def test_lines_of_another_channel_stay_visible(window, app):
    from spm_studio.core.models import ROI
    roi = ROI('line', ((20, 30), (200, 40)))
    window.viewer.roi = roi
    window.viewer.roiChanged.emit(roi)
    _pump(app, 0.2)
    first = window._current_channel
    other = next(n for n in window.scan.channels if n != first)
    index = window.inspector.channel.findText(other)
    window.inspector.channel.setCurrentIndex(index)
    assert _wait(app, lambda: window._current_channel == other)
    _pump(app, 0.3)
    assert window.viewer.extra_rois == []                      # not this channel's own line …
    assert len(window.viewer.ghost_rois) == 1                  # … but still drawn
    assert first in window.viewer.ghost_rois[0][2] or window.channel_title(first) in window.viewer.ghost_rois[0][2]


def test_export_profiles_are_chosen_in_export(app):
    from spm_studio.core import journals
    from spm_studio.core.io import read_scan
    from spm_studio.core.presets import DEFAULT_EXPORT
    from spm_studio.ui.export_dialog import PublicationDialog
    profiles = {'single_column': dict(DEFAULT_EXPORT), **journals.all_profiles()}
    dialog = PublicationDialog(read_scan(TUTORIAL), (), selected_channel='Z', profiles=profiles,
                               layout_name='single_column')
    try:
        chosen = []
        dialog.profileChosen.connect(chosen.append)
        assert dialog.profile_list.findData('journal_nature_multi') >= 0
        dialog.apply_profile('journal_nature_multi')
        assert dialog.page_width.value() == pytest.approx(183)
        assert dialog.journal.currentData() == 'nature' and chosen == ['journal_nature_multi']
    finally:
        dialog.done(0)
