"""SPM Studio design system (v0.0.25): one structure for every theme.

Every theme, built in or made with Theme Studio, gets the same structure: one type scale, one spacing scale, one
control height, flat sections with at most one card level, a visible focus ring, hairline rules, and no logo in the
header (the app name stays in the window title). It is the "Clean" design of the private beta, now public and
applied to every theme; only the colours, the fonts and the corner radius change from theme to theme.

* ``resources/design_tokens.json`` holds the shared scales (type, spacing, radii, borders, control sizes, focus,
  motion). :func:`overlay` fills :data:`TEMPLATE` from them and from the theme's colours; a value that is not a
  token never appears in the template (a test checks it).
* A theme file may set ``heading_family`` (a display font for titles and headings only; the body keeps
  ``font_family``), ``radius`` and ``border_width``. Missing colours (focus ring, tooltip, link …) are derived.
* :data:`BUILTIN` lists the themes SPM Studio ships, with their names and the stems of older themes they replace
  (``RENAMED``, used to migrate a saved choice).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TOKENS_FILE = Path(__file__).resolve().parents[1] / 'resources' / 'design_tokens.json'

# stem → (name shown in the theme list, light / dark)
BUILTIN = {
    'the_grid': ('The Grid', 'dark'),
    'porcelain': ('Porcelain', 'light'),
    'ember': ('Ember', 'dark'),
    'apricot': ('Apricot', 'light'),
    'monolith': ('Monolith', 'dark'),
    'clean_slate': ('Clean Slate', 'light'),
    'imperial': ('Imperial', 'dark'),
    'rebel': ('Rebel', 'dark'),
    'unibasel_light': ('Unibasel Light', 'light'),
    'unibasel_dark': ('Unibasel Dark', 'dark'),
}
# older theme stems (public and private beta) → the theme that replaces them
RENAMED = {
    'graphite': 'the_grid', 'default_dark': 'the_grid', 'dark': 'the_grid',
    'default_light': 'porcelain', 'light': 'porcelain',
    'dark_studio': 'ember', 'beta_studio_dark': 'ember',
    'light_studio': 'apricot', 'beta_studio_light': 'apricot',
    'beta_clean_dark': 'monolith', 'beta_clean_light': 'clean_slate',
    'unibasel': 'unibasel_dark',
}
DEFAULT = 'the_grid'
# files an older private beta extension may still write: always duplicates of a public theme now, never listed
RETIRED = ('beta_clean_dark', 'beta_clean_light', 'beta_studio_dark', 'beta_studio_light')


def resolve_name(name: str, folder: Path | None = None) -> str:
    """The theme to use for a saved choice: the same name while its file exists, else the theme that replaced it."""
    name = str(name or '').strip() or DEFAULT
    if name in RETIRED:
        return RENAMED[name]
    if folder is not None and (Path(folder) / f'{name}.json').is_file():
        return name
    return RENAMED.get(name, name)


def scales() -> dict:
    return json.loads(TOKENS_FILE.read_text(encoding='utf8'))


def _contrast(a: str, b: str) -> float:
    from .appearance import luminance
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + .05) / (lo + .05)


def colours(tokens: dict) -> dict:
    """Every colour the template uses: the theme's own, plus the derived focus ring, tooltip, link and the text
    colour on a danger button."""
    from .appearance import complete_tokens
    t = complete_tokens(tokens)
    out = {k: t[k] for k in ('background', 'surface', 'raised', 'sidebar', 'input', 'foreground', 'muted', 'subtle',
                             'border', 'border_strong', 'hover', 'pressed', 'accent', 'accent_hover', 'accent_fg',
                             'accent_soft', 'selection', 'danger', 'success', 'warning')}
    ring = t.get('ring') or (t['accent'] if _contrast(t['accent'], t['background']) >= 3 else t['muted'])
    out['ring'] = ring
    out['tooltip'] = t.get('tooltip') or t['foreground']
    out['tooltip_fg'] = t.get('tooltip_fg') or t['background']
    out['danger_fg'] = t.get('danger_fg') or ('#FFFFFF' if _contrast('#FFFFFF', t['danger']) >= 4.5 else '#0B0D10')
    out['link'] = t.get('link') or t['accent']
    out['scrim'] = '#000000'
    return out


def fonts(tokens: dict) -> dict:
    from .appearance import complete_tokens
    t = complete_tokens(tokens)
    family = str(t.get('font_family') or 'Inter')
    heading = str(t.get('heading_family') or family)
    try:
        weight = int(t.get('heading_weight') or (600 if heading == family else 400))
    except (TypeError, ValueError):
        weight = 600
    return {'family': family, 'heading': heading, 'heading_weight': weight}


def resolved_scales(tokens: dict) -> dict:
    """The shared scales, with the theme's corner radius, border width and text size."""
    from .appearance import complete_tokens
    t = complete_tokens(tokens)
    s = scales()
    r = int(t.get('radius', 6))
    s['radius'] = {'none': 0, 'sm': max(0, min(r, r - 2 if r > 2 else r)), 'md': r, 'lg': r + 2 if r else 0,
                   'xl': r + 6 if r else 0}
    try:
        s['border']['width'] = max(1, min(2, int(t.get('border_width') or 1)))
    except (TypeError, ValueError):
        s['border']['width'] = 1
    body = max(11, min(16, round(float(t.get('font_size') or 10) * 1.3)))
    s['type'].update(body=body, label=body, caption=body - 1, section=body + 1, heading=body + 4, title=body + 9,
                     display=body + 15)
    return s


TEMPLATE = '''
/* ---- Design system: every theme (SPM Studio 0.0.25) ---- */
QMainWindow, QDialog, QMessageBox, QWidget#workbenchRoot { background: @background; }
QLabel#heading, QLabel[role="heading"] { font-family: "${font.heading}"; font-size: ${type.heading}px;
    font-weight: ${font.heading_weight}; }
QLabel#hero, QLabel#aboutTitle { font-family: "${font.heading}"; font-size: ${type.title}px;
    font-weight: ${font.heading_weight}; }
QLabel#sectionTitle, QLabel#eyebrow, QLabel[role="section"], QLabel#panelTitle, QLabel#docKind {
    color: @muted; font-size: ${type.caption}px; font-weight: ${type.medium}; letter-spacing: ${space.0}px; }
QLabel#hint, QLabel[role="hint"] { color: @subtle; font-size: ${type.caption}px; }
QLabel#muted, QLabel[role="muted"] { color: @muted; }
QLabel[chip="true"] { background: @hover; color: @muted; border: 0; border-radius: ${radius.sm}px;
    padding: ${space.0}px ${space.2}px; font-size: ${type.caption}px; }
QLabel#badge, QLabel#BetaBadgeV0014 { background: @hover; color: @foreground; border: ${border.width}px solid @border;
    border-radius: ${radius.sm}px; padding: ${space.0}px ${space.1}px; font-size: ${type.caption}px;
    font-weight: ${type.medium}; }

/* header, toolbars, dock titles, status bar: one quiet surface with hairline rules */
QFrame#appHeader { background: @background; border: 0; border-bottom: ${border.width}px solid @border; }
QScrollArea#headerScroll, QScrollArea#headerScroll > QWidget, QScrollArea#headerScroll > QWidget > QWidget {
    background: @background; border: 0; }
QFrame#viewToolbar, QToolBar { background: transparent; border: 0; spacing: ${space.1}px; }
QFrame#vSeparator { background: @border; border: 0; max-width: ${border.width}px; min-width: ${border.width}px; }
QToolBar::separator { background: @border; width: ${border.width}px; margin: ${space.1}px ${space.1}px; }
QWidget#dockTitleBar { background: @background; border: 0; border-bottom: ${border.width}px solid @border; }
QDockWidget::title { background: @background; border: 0; border-bottom: ${border.width}px solid @border;
    padding: ${space.1}px ${space.2}px; }
QLabel#dockTitleLabel { font-size: ${type.label}px; font-weight: ${type.semibold}; color: @foreground; }
QToolButton#dockCloseButton { border: 0; border-radius: ${radius.sm}px; background: transparent; padding: ${space.0}px;
    min-width: ${control.inner_sm}px; min-height: ${control.inner_sm}px; }
QToolButton#dockCloseButton:hover { background: @hover; }
QStatusBar { background: @background; border: 0; border-top: ${border.width}px solid @border; color: @muted; }
QStatusBar QLabel { color: @muted; font-size: ${type.caption}px; }
QMainWindow::separator { background: @border; width: ${border.width}px; height: ${border.width}px; }
QSplitter::handle { background: @border; }
QSplitter::handle:horizontal { width: ${border.width}px; }
QSplitter::handle:vertical { height: ${border.width}px; }
QSplitter::handle:hover { background: @ring; }

/* buttons: one height for every control in a row, the main action filled */
QPushButton, QToolButton { background: @raised; color: @foreground; border: ${border.width}px solid @border;
    border-radius: ${radius.md}px; padding: ${space.0}px ${space.3}px; min-height: ${control.inner}px;
    font-weight: ${type.medium}; }
QToolButton { padding: ${space.0}px ${space.1}px; }
QToolButton[iconOnly="true"] { padding: ${space.0}px ${space.1}px; min-width: ${control.icon_box}px; }
QPushButton:hover, QToolButton:hover { background: @hover; }
QPushButton:pressed, QToolButton:pressed { background: @pressed; }
QPushButton:checked, QToolButton:checked { background: @selection; border-color: @border_strong; }
QPushButton:focus, QToolButton:focus { border: ${border.width}px solid @ring; }
QPushButton:disabled, QToolButton:disabled { color: @subtle; background: @surface; border-color: @border; }
QPushButton:default { border: ${border.width}px solid @border_strong; }
QPushButton#primaryAction, QPushButton[primary="true"], QToolButton[primary="true"] { background: @accent;
    color: @accent_fg; border: ${border.width}px solid @accent; }
QPushButton#primaryAction:hover, QPushButton[primary="true"]:hover, QToolButton[primary="true"]:hover {
    background: @accent_hover; border-color: @accent_hover; }
QPushButton[primary="true"]:focus, QToolButton[primary="true"]:focus { border: ${border.width}px solid @ring; }
QPushButton[primary="true"]:disabled, QToolButton[primary="true"]:disabled { background: @border;
    color: @subtle; border-color: @border; }
QPushButton[destructive="true"], QToolButton[destructive="true"] { background: @danger; color: @danger_fg;
    border: ${border.width}px solid @danger; }
QPushButton[destructive="true"]:hover, QToolButton[destructive="true"]:hover { background: @danger; }
QPushButton[flat="true"], QToolButton[flat="true"], QToolButton[autoRaise="true"] { background: transparent;
    border: ${border.width}px solid transparent; }
QPushButton[flat="true"]:hover, QToolButton[flat="true"]:hover, QToolButton[autoRaise="true"]:hover {
    background: @hover; }
QPushButton[flat="true"]:checked, QToolButton[flat="true"]:checked { background: @selection; }
QPushButton[segment="true"] { background: transparent; border: ${border.width}px solid transparent;
    border-radius: ${radius.sm}px; padding: ${space.0}px ${space.3}px; min-height: ${control.inner_sm}px; }
QPushButton[segment="true"]:hover { background: @hover; }
QPushButton[segment="true"]:checked { background: @raised; border-color: @border; }
QFrame#segmented { background: @hover; border: 0; border-radius: ${radius.md}px; padding: ${space.0}px; }
QDialogButtonBox QPushButton { min-width: ${control.button_min}px; }
QPushButton#ColorFieldSwatchV34 { min-height: ${control.swatch_inner}px; }
QScrollArea#headerScroll QPushButton, QScrollArea#headerScroll QToolButton { padding: ${space.0}px ${space.2}px; }
QScrollArea#headerScroll QScrollBar:horizontal { height: ${space.1}px; }
QTabBar QToolButton { min-height: ${space.0}px; min-width: ${space.0}px; padding: ${space.0}px; border: 0;
    background: @background; border-radius: ${radius.none}px; }
QToolButton::menu-indicator { image: none; width: ${space.0}px; }
QToolButton[popupMode="1"] { padding-right: ${space.6}px; }
QToolButton::menu-button { width: ${space.5}px; border: 0; border-left: ${border.width}px solid @border;
    border-top-right-radius: ${radius.md}px; border-bottom-right-radius: ${radius.md}px; }
QToolButton::menu-button:hover { background: @hover; }
QScrollArea#headerScroll QPushButton, QScrollArea#headerScroll QToolButton { max-height: ${control.inner}px; }

/* fields: the same height as the buttons beside them */
QLineEdit, QComboBox, QAbstractSpinBox, QDateEdit, QTimeEdit { background: @input; color: @foreground;
    border: ${border.width}px solid @border; border-radius: ${radius.md}px; padding: ${space.0}px ${space.2}px;
    min-height: ${control.inner}px; selection-background-color: @selection; selection-color: @foreground; }
QComboBox { padding-right: ${space.5}px; }
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover { border-color: @border_strong; }
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {
    border: ${border.width}px solid @ring; }
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled { background: @surface; color: @subtle; }
QComboBox::drop-down { border: 0; width: ${space.5}px; }
QComboBox QAbstractItemView { background: @raised; border: ${border.width}px solid @border;
    border-radius: ${radius.md}px; padding: ${space.1}px; selection-background-color: @hover;
    selection-color: @foreground; outline: 0; }
QComboBox QAbstractItemView::item { min-height: ${control.inner_sm}px; padding: ${space.0}px ${space.2}px;
    border-radius: ${radius.sm}px; }
QPlainTextEdit, QTextEdit, QTextBrowser { background: @input; color: @foreground;
    border: ${border.width}px solid @border; border-radius: ${radius.md}px; padding: ${space.2}px;
    selection-background-color: @selection; selection-color: @foreground; }
QCheckBox, QRadioButton { spacing: ${space.2}px; color: @foreground; }
QCheckBox::indicator, QRadioButton::indicator { width: ${control.indicator}px; height: ${control.indicator}px; }
QCheckBox::indicator { border-radius: ${radius.sm}px; }
QCheckBox::indicator:focus, QRadioButton::indicator:focus { border-color: @ring; }

/* sliders and progress */
QSlider::groove:horizontal { height: ${control.slider_groove}px; background: @hover; border: 0;
    border-radius: ${radius.sm}px; }
QSlider::sub-page:horizontal { background: @accent; border-radius: ${radius.sm}px; }
QSlider::handle:horizontal { width: ${control.slider_handle}px; height: ${control.slider_handle}px;
    margin: -${control.slider_offset}px ${space.0}px; background: @background; border: ${border.indicator}px solid @accent;
    border-radius: ${radius.lg}px; }
QSlider::groove:vertical { width: ${control.slider_groove}px; background: @hover; border: 0;
    border-radius: ${radius.sm}px; }
QSlider::handle:vertical { width: ${control.slider_handle}px; height: ${control.slider_handle}px;
    margin: ${space.0}px -${control.slider_offset}px; background: @background; border: ${border.indicator}px solid @accent;
    border-radius: ${radius.lg}px; }
QProgressBar { background: @hover; border: 0; border-radius: ${radius.sm}px; min-height: ${space.2}px;
    max-height: ${space.2}px; text-align: center; color: transparent; }
QProgressBar::chunk { background: @accent; border-radius: ${radius.sm}px; }

/* lists, trees, tables */
QListView, QListWidget, QTreeView, QTreeWidget, QTableView, QTableWidget { background: @raised;
    border: ${border.width}px solid @border; border-radius: ${radius.lg}px; alternate-background-color: @surface;
    selection-background-color: @selection; selection-color: @foreground; outline: 0; }
QAbstractItemView::item { padding: ${space.1}px ${space.2}px; border-radius: ${radius.sm}px; }
QAbstractItemView::item:hover:!selected { background: @hover; }
QAbstractItemView::item:selected { background: @selection; color: @foreground; }
QHeaderView { background: transparent; border: 0; }
QHeaderView::section { background: @surface; color: @muted; border: 0; border-bottom: ${border.width}px solid @border;
    padding: ${space.1}px ${space.2}px; font-size: ${type.caption}px; font-weight: ${type.medium}; }
QTableCornerButton::section { background: @surface; border: 0; }

/* sections and cards: at most one card level, a nested box is a plain titled section */
QGroupBox { background: @raised; border: ${border.width}px solid @border; border-radius: ${radius.lg}px;
    margin-top: ${space.6}px; padding: ${space.3}px ${space.2}px ${space.2}px ${space.2}px;
    font-weight: ${type.semibold}; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: ${space.0}px; top: ${space.0}px;
    padding: ${space.0}px; color: @foreground; font-size: ${type.label}px; }
QGroupBox QLabel, QGroupBox QCheckBox, QGroupBox QRadioButton, QGroupBox QPushButton, QGroupBox QToolButton,
QGroupBox QLineEdit, QGroupBox QComboBox { font-weight: ${type.regular}; }
QGroupBox QPushButton, QGroupBox QToolButton { font-weight: ${type.medium}; }
QGroupBox QGroupBox, QGroupBox[flat="true"] { background: transparent; border: 0;
    border-top: ${border.width}px solid @border; border-radius: ${radius.none}px; margin-top: ${space.5}px;
    padding: ${space.2}px ${space.0}px ${space.0}px ${space.0}px; }
QFrame#card, QFrame#cardPanel, QFrame#docPanel, QFrame#launcherCard, QFrame#choiceCard { background: @raised;
    border: ${border.width}px solid @border; border-radius: ${radius.lg}px; }
QFrame#launcherCard:hover, QFrame#choiceCard:hover { background: @hover; }
QFrame#choiceCard[selected="true"] { border: ${border.width}px solid @foreground; }
QFrame#activityStrip { background: @surface; border: 0; border-top: ${border.width}px solid @border;
    border-radius: ${radius.none}px; }

/* tabs: text tabs with an underline for the current one */
QTabWidget::pane { border: 0; border-top: ${border.width}px solid @border; top: -${border.width}px; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: @muted; border: 0; border-bottom: ${border.focus}px solid transparent;
    padding: ${space.0}px ${space.2}px; min-height: ${control.inner_sm}px; margin-right: ${space.0}px; }
QTabBar::tab:hover { color: @foreground; }
QTabBar::tab:selected { color: @foreground; border-bottom: ${border.focus}px solid @foreground; }
QTabBar::tab:disabled { color: @subtle; }
QTabBar#ProjectTabsV0020::tab { min-height: ${control.inner_sm}px; padding: ${space.0}px ${space.3}px; }

/* menus, tooltips, scroll bars */
QMenuBar { background: transparent; border: 0; }
QMenuBar::item { background: transparent; padding: ${space.1}px ${space.2}px; border-radius: ${radius.sm}px; }
QMenuBar::item:selected { background: @hover; }
QMenu { background: @raised; color: @foreground; border: ${border.width}px solid @border;
    border-radius: ${radius.lg}px; padding: ${space.1}px; }
QMenu::item { padding: ${space.1}px ${space.8}px ${space.1}px ${space.2}px; border-radius: ${radius.sm}px;
    min-height: ${control.inner_sm}px; }
QMenu::item:selected { background: @hover; color: @foreground; }
QMenu::item:disabled { color: @subtle; }
QMenu::separator { height: ${border.width}px; background: @border; margin: ${space.1}px ${space.0}px; }
QMenu::section { color: @muted; font-size: ${type.caption}px; padding: ${space.1}px ${space.2}px; }
QToolTip { background: @tooltip; color: @tooltip_fg; border: 0; border-radius: ${radius.md}px;
    padding: ${space.1}px ${space.2}px; font-size: ${type.caption}px; }
QScrollBar:vertical { width: ${control.scrollbar}px; background: transparent; margin: ${space.0}px; }
QScrollBar:horizontal { height: ${control.scrollbar}px; background: transparent; margin: ${space.0}px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: @border_strong;
    border-radius: ${radius.sm}px; min-height: ${space.6}px; min-width: ${space.6}px; margin: ${space.0}px; }
QScrollBar::handle:hover { background: @subtle; }
QScrollBar::add-line, QScrollBar::sub-line { width: ${space.0}px; height: ${space.0}px; border: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* settings, documents, editors */
QListWidget#SettingsNavigationV005 { background: @surface; border: 0; border-radius: ${radius.none}px;
    padding: ${space.2}px; }
QListWidget#SettingsNavigationV005::item { padding: ${space.1}px ${space.2}px; border-radius: ${radius.md}px;
    min-height: ${control.inner_sm}px; }
QListWidget#SettingsNavigationV005::item:hover:!selected { background: @hover; }
QListWidget#SettingsNavigationV005::item:selected { background: @selection; color: @foreground;
    font-weight: ${type.medium}; }
QFrame#docRibbon QToolButton, QFrame#docRibbon QPushButton, QFrame#docRibbon QComboBox,
QFrame#docRibbon QAbstractSpinBox, QFrame#docHeader QToolButton, QFrame#docHeader QPushButton {
    min-height: ${control.inner_sm}px; max-height: ${control.inner_sm}px; }
QFrame#docRibbon QToolButton { padding: ${space.0}px ${space.2}px; }
QFrame#docRibbon QToolButton[iconOnly="true"], QFrame#docHeader QToolButton[iconOnly="true"] {
    padding: ${space.0}px ${space.1}px; min-width: ${control.icon_box_sm}px; }
QFrame#docRibbon QToolButton[compact="true"], QScrollArea#headerScroll QToolButton[compact="true"],
QScrollArea#headerScroll QPushButton[compact="true"] { padding: ${space.0}px ${space.1}px;
    min-width: ${control.inner_sm}px; }
QToolButton[flat="true"], QToolButton[autoRaise="true"], QToolButton[iconOnly="true"], QToolButton[popupMode="1"],
QToolButton[popupMode="2"], QPushButton[flat="true"] { padding-top: ${space.0}px; padding-bottom: ${space.0}px; }
QFrame#docRibbon QScrollBar:horizontal { height: ${space.1}px; }
QFrame#docHeader, QFrame#docRibbon { background: @background; border: 0; border-bottom: ${border.width}px solid @border; }
QLabel#docTitle { font-family: "${font.heading}"; font-size: ${type.section}px; font-weight: ${font.heading_weight}; }
QListWidget#slideThumbs { background: @surface; border: 0; border-radius: ${radius.none}px; }
QListWidget#slideThumbs::item { border-radius: ${radius.md}px; padding: ${space.1}px; }
QListWidget#slideThumbs::item:selected { background: @selection; }
QListWidget#docOutline { background: @surface; border: 0; border-radius: ${radius.none}px; }
QPlainTextEdit#latexCode, QPlainTextEdit#speakerNotes { border-radius: ${radius.none}px; border: 0; }
QFrame#pdfPane { background: @surface; border: 0; }
QToolButton#SettingsGearV005 { border: ${border.width}px solid transparent; background: transparent; }
QToolButton#SettingsGearV005:hover { background: @hover; }
'''

_COLOR = re.compile(r'@([a-z_]+)')
_SCALE = re.compile(r'\$\{([a-z_]+)\.([a-z0-9_]+)\}')


def overlay(tokens: dict, template: str = TEMPLATE) -> str:
    """The structural stylesheet for a theme (added after SPM Studio's own stylesheet). Raises KeyError for a value
    that is not a token."""
    colour = colours(tokens)
    s = resolved_scales(tokens)
    s['font'] = fonts(tokens)

    def scale(m):
        return str(s[m.group(1)][m.group(2)])
    return _COLOR.sub(lambda m: colour[m.group(1)], _SCALE.sub(scale, template))


def label(stem: str, data: dict | None = None) -> str:
    """The name shown for a theme file: a built-in theme's name, the file's own ``name``, or its readable stem."""
    if stem in BUILTIN:
        return BUILTIN[stem][0]
    if data and str(data.get('name') or '').strip():
        return str(data['name']).strip()[:40]
    from .ui_strings import ui_label
    return ui_label(stem)


def swatch_icon(tokens: dict, size: int = 16):
    """A small colour swatch of a theme for the theme lists: its background with the accent and text colours."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
    c = colours(tokens)
    icon = QIcon()
    for px in (size, size * 2):
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        unit = px / 16
        p.setPen(QPen(QColor(c['border_strong']), unit))
        p.setBrush(QColor(c['background']))
        p.drawRoundedRect(QRectF(unit, unit, px - 2 * unit, px - 2 * unit), 3 * unit, 3 * unit)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c['accent']))
        p.drawRoundedRect(QRectF(3 * unit, 9 * unit, 10 * unit, 4 * unit), unit, unit)
        p.setBrush(QColor(c['foreground']))
        p.drawRect(QRectF(3 * unit, 4 * unit, 7 * unit, 2 * unit))
        p.end()
        icon.addPixmap(pm)
    return icon
