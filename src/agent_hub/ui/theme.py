"""Semantic theme tokens for Agent Hub (one schema for every view).

Embedded in a host (SPM Studio), the hub follows the host's live tokens (``Host.colors()``: the same names as
SPM Studio / Theme Studio themes). Standalone, it uses a built-in light or dark theme, or a theme JSON file
(the SPM Studio theme format: ``{"name", "tokens": {...}}`` or a flat token dict) chosen in Settings ›
Appearance. Tokens missing from an older theme get the defaults below, so old themes keep working.

Hub-specific tokens (all optional in a theme file):
``hub_user_bubble``, ``hub_user_text``, ``hub_code_bg``, ``hub_composer_bg``, ``hub_sidebar_bg``,
``hub_status_running``, ``hub_status_approval``, ``hub_status_done``, ``hub_status_error``, ``hub_graph_1``,
``hub_graph_2``, ``hub_radius`` (px).
"""
from __future__ import annotations

import json
from pathlib import Path

LIGHT = {  # warm paper, inspired by calm reading interfaces (our own palette)
    'window': '#F7F5F0', 'surface': '#FFFFFF', 'surface_alt': '#F1EEE7', 'border': '#E2DDD3',
    'text': '#2A2723', 'muted': '#6F6A62', 'subtle': '#9A948A', 'accent': '#C8673A', 'accent_fg': '#FFFFFF',
    'selection': '#F3D9C9', 'warning': '#D69A2D', 'error': '#C94A3F', 'success': '#3E9A62',
    'hub_user_bubble': '#EFE9DE', 'hub_user_text': '#2A2723', 'hub_code_bg': '#F4F1EA',
    'hub_composer_bg': '#FFFFFF', 'hub_sidebar_bg': '#F1EEE7', 'hub_status_running': '#4C8DF6',
    'hub_status_approval': '#E8A33D', 'hub_status_done': '#3BB273', 'hub_status_error': '#E5534B',
    'hub_graph_1': '#C8673A', 'hub_graph_2': '#4C8DF6', 'hub_radius': 12, 'font_family': '', 'font_size': 13,
}
DARK = {
    'window': '#1F1E1C', 'surface': '#262523', 'surface_alt': '#2D2B28', 'border': '#3A3834',
    'text': '#ECE8E1', 'muted': '#A59F95', 'subtle': '#7E786F', 'accent': '#E0895C', 'accent_fg': '#1F1E1C',
    'selection': '#4A3428', 'warning': '#E8B54D', 'error': '#E5675B', 'success': '#5DC28A',
    'hub_user_bubble': '#33302C', 'hub_user_text': '#ECE8E1', 'hub_code_bg': '#1A1917',
    'hub_composer_bg': '#2D2B28', 'hub_sidebar_bg': '#1A1917', 'hub_status_running': '#6EA4FF',
    'hub_status_approval': '#F0B355', 'hub_status_done': '#5DC28A', 'hub_status_error': '#F0716A',
    'hub_graph_1': '#E0895C', 'hub_graph_2': '#6EA4FF', 'hub_radius': 12, 'font_family': '', 'font_size': 13,
}
BUILTIN = {'light': LIGHT, 'dark': DARK}

# One colour per provider / account group, used everywhere a provider is shown: usage rings, the model picker,
# the model line under each reply. Readable on the light and the dark theme.
PROVIDER_COLORS = {
    'anthropic': '#D97757',      # Claude subscription (Claude Code)
    'openai': '#10A37F',         # ChatGPT subscription (Codex)
    'pi': '#8B6CEF',             # Pi accounts
    'local': '#4C8DF6',          # this computer
    'api': '#E0A030',            # API keys (generic)
    'api:openai': '#10A37F', 'api:anthropic': '#D97757', 'api:gemini': '#4285F4', 'api:openrouter': '#6467F2',
    'api:mistral': '#FA520F', 'api:deepseek': '#4D6BFE', 'api:groq': '#F55036', 'api:xai': '#9AA0A6',
    'api:together': '#0F6FFF', 'api:custom': '#E0A030',
}


def scale_font(font, factor: float, minimum: float = 7.0):
    """``font`` scaled by ``factor`` — works for fonts set in points or in pixels (host themes use pixels)."""
    if font.pointSizeF() > 0:
        font.setPointSizeF(max(minimum, font.pointSizeF() * factor))
    elif font.pixelSize() > 0:
        font.setPixelSize(max(int(minimum * 1.33), round(font.pixelSize() * factor)))
    return font


def provider_color(group: str, provider: str = '') -> str:
    if provider and f'api:{provider}' in PROVIDER_COLORS:
        return PROVIDER_COLORS[f'api:{provider}']
    return PROVIDER_COLORS.get(group, PROVIDER_COLORS.get(group.split(':')[0], '#9AA0A6'))


def dot_icon(color: str, size: int = 12):
    """A small filled circle (QIcon) in a provider colour — vector-drawn, no glyph."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(size * 0.5, size * 0.5, size, size))
    p.end()
    return QIcon(pix)

_override: dict | None = None


ALIASES = {  # SPM Studio / Theme Studio token → hub token (only when the hub token is absent)
    'background': 'window', 'foreground': 'text', 'raised': 'surface_alt', 'sidebar': 'hub_sidebar_bg',
    'input': 'hub_composer_bg', 'danger': 'error', 'accent_soft': 'selection',
}


def normalize(found: dict) -> dict:
    """Accept SPM Studio theme names (background, foreground, …) as well as hub names."""
    out = {k: v for k, v in (found or {}).items() if isinstance(v, (str, int, float)) and v not in ('', None)}
    for spm, hub in ALIASES.items():
        if spm in out and hub not in out:
            out[hub] = out[spm]
    if 'radius' in out and 'hub_radius' not in out:
        try:
            out['hub_radius'] = max(6, min(20, int(out['radius']) + 6))
        except (TypeError, ValueError):
            pass
    return out


def load_theme_file(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding='utf8'))
    found = data.get('tokens', data) if isinstance(data, dict) else {}
    return normalize(found)


def set_standalone(name_or_path: str):
    """Standalone theme: 'light', 'dark' or a theme JSON path."""
    global _override
    if name_or_path in BUILTIN:
        _override = dict(BUILTIN[name_or_path])
    else:
        try:
            base = DARK if 'dark' in str(name_or_path).lower() else LIGHT
            _override = {**base, **load_theme_file(Path(name_or_path))}
        except (OSError, ValueError):
            _override = dict(LIGHT)


def tokens() -> dict:
    """The live tokens: host theme if it provides one, else the standalone theme; defaults fill gaps."""
    from ..host import current
    try:
        host = current().colors() or {}
    except Exception:
        host = {}
    if host:
        host = normalize(host)
        dark = _is_dark(host.get('window') or host.get('surface') or '#FFFFFF')
        base = dict(DARK if dark else LIGHT)
        base.update(host)
        if 'hub_user_bubble' not in host:
            base['hub_user_bubble'] = host.get('surface_alt') or host.get('selection') or base['hub_user_bubble']
        if 'hub_code_bg' not in host and 'hub_composer_bg' in host:
            base['hub_code_bg'] = host['hub_composer_bg']
        return base
    return dict(_override or LIGHT)


def _is_dark(color: str) -> bool:
    c = str(color).lstrip('#')
    if len(c) < 6:
        return False
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except ValueError:
        return False
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def _icon_file(name: str, t: dict) -> str:
    try:
        from .svg_icons import icon_file
        return icon_file(name, str(t.get('muted', '#6F6A62')))
    except Exception:
        return ''


def _close(t: dict) -> str:
    """The line ``close`` icon in the muted text colour, as a file for the tab bar's style sheet."""
    try:
        from .svg_icons import icon_file
        return icon_file('close', str(t.get('muted', '#6F6A62')))
    except Exception:
        return ''


def palette(t: dict | None = None):
    """A QPalette from the theme tokens, so plain buttons, lists, check boxes and fields follow light or dark even
    when the system theme differs (the settings window, skill preview)."""
    from PySide6.QtGui import QColor, QPalette
    t = t or tokens()
    pal = QPalette()
    role = QPalette.ColorRole
    for r, key in ((role.Window, 'window'), (role.WindowText, 'text'), (role.Base, 'surface'),
                   (role.AlternateBase, 'surface_alt'), (role.Text, 'text'), (role.Button, 'surface'),
                   (role.ButtonText, 'text'), (role.ToolTipBase, 'surface'), (role.ToolTipText, 'text'),
                   (role.PlaceholderText, 'subtle'), (role.Highlight, 'accent'), (role.HighlightedText, 'accent_fg'),
                   (role.Link, 'accent'), (role.Mid, 'border'), (role.Midlight, 'surface_alt'),
                   (role.Light, 'surface'), (role.Dark, 'border')):
        pal.setColor(r, QColor(t[key]))
    for r in (role.Text, role.WindowText, role.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, r, QColor(t['subtle']))
    return pal


def settings_stylesheet(t: dict | None = None) -> str:
    """The settings window, in SPM Studio's style: page list on the left, heading, one-sentence intro, titled
    sections (surface cards), muted help lines."""
    t = t or tokens()
    radius = int(t.get('hub_radius', 12))
    return f"""
#hubSettings {{ background: {t['window']}; color: {t['text']}; }}
#hubSettings QScrollArea, #hubSettings QScrollArea > QWidget > QWidget#hubSettingsPage {{ background: {t['window']}; }}
QLabel#hubHeading {{ font-size: 17px; font-weight: 600; color: {t['text']}; }}
#hubSettings QLabel#hubHint {{ color: {t['muted']}; }}
#hubSettings QLabel#hubError {{ color: {t['error']}; }}
#hubSettings QGroupBox#hubSection {{ background: transparent; border: 0; margin-top: 30px; padding: 6px 0 0 0;
    font-weight: 600; }}
#hubSettings QGroupBox#hubSection::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 0;
    top: 4px; padding: 0; color: {t['text']}; }}
#hubSettings QGroupBox#hubSection QLabel, #hubSettings QGroupBox#hubSection QCheckBox,
#hubSettings QGroupBox#hubSection QRadioButton, #hubSettings QGroupBox#hubSection QPushButton,
#hubSettings QGroupBox#hubSection QToolButton, #hubSettings QGroupBox#hubSection QComboBox,
#hubSettings QGroupBox#hubSection QLineEdit {{ font-weight: 400; }}
#hubSettings QGroupBox QGroupBox {{ background: transparent; border: 0; border-top: 1px solid {t['border']};
    border-radius: 0; margin-top: 16px; padding: 10px 0 0 0; }}
#hubSettings QLabel#hubSectionTitle {{ font-weight: 600; font-size: 14px; color: {t['text']}; padding-top: 4px; }}
#hubSettings QFrame#hubCard {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: {radius - 2}px; }}
#hubSettings QFrame#hubCard QFrame#hubCard {{ background: transparent; border: 0; }}
#hubSettings QLabel#hubCardTitle {{ font-weight: 600; font-size: 14px; color: {t['text']}; }}
#hubSettings QLabel#hubRowTitle {{ font-weight: 600; color: {t['text']}; }}
#hubSettings QLabel#hubStatus {{ color: {t['text']}; }}
#hubSettings QFrame#hubListRow {{ border: 0; border-bottom: 1px solid {t['border']}; }}
#hubSettings QToolButton#hubCollapsibleHeader {{ background: transparent; border: 0; padding: 4px 0;
    color: {t['text']}; text-align: left; font-weight: 500; }}
#hubSettings QToolButton#hubCollapsibleHeader:hover {{ color: {t['accent']}; }}
#hubSettings QToolButton#hubCollapsibleHeader:focus {{ outline: 0; border-bottom: 1px solid {t['accent']}; }}
#hubSettings QPushButton {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: 6px; padding: 5px 12px; }}
#hubSettings QPushButton:hover {{ background: {t['surface_alt']}; }}
#hubSettings QPushButton:pressed {{ background: {t['border']}; }}
#hubSettings QPushButton:focus {{ border-color: {t['accent']}; }}
#hubSettings QPushButton:disabled {{ color: {t['subtle']}; background: {t['surface_alt']}; }}
#hubSettings QLineEdit, #hubSettings QSpinBox, #hubSettings QPlainTextEdit, #hubSettings QTextBrowser,
#hubSettings QListWidget#hubFileList, #hubSettings QListWidget#hubSearchResults {{ background: {t['surface']};
    color: {t['text']}; border: 1px solid {t['border']}; border-radius: 6px; selection-background-color:
    {t['selection']}; selection-color: {t['text']}; }}
#hubSettings QListWidget {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: 6px; }}
#hubSettings QLineEdit {{ padding: 4px 6px; }}
#hubSettings QLineEdit:focus, #hubSettings QSpinBox:focus {{ border-color: {t['accent']}; }}
#hubSettings QComboBox {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: 6px; padding: 4px 8px; }}
#hubSettings QComboBox:focus {{ border-color: {t['accent']}; }}
#hubSettings QComboBox::drop-down {{ border: 0; width: 20px; }}
#hubSettings QComboBox::down-arrow {{ image: url({_icon_file('chevron-down', t)}); width: 12px; height: 12px; }}
#hubSettings QComboBox QAbstractItemView {{ background: {t['surface']}; color: {t['text']};
    selection-background-color: {t['selection']}; selection-color: {t['text']}; border: 1px solid {t['border']}; }}
#hubSettings QCheckBox, #hubSettings QRadioButton {{ color: {t['text']}; spacing: 8px; }}
#hubSettings QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {t['subtle']}; border-radius: 4px;
    background: {t['surface']}; }}
#hubSettings QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']};
    image: url({_icon_file('check', dict(t, muted=t['accent_fg'], text=t['accent_fg']))}); }}
#hubSettings QCheckBox::indicator:disabled {{ background: {t['surface_alt']}; border-color: {t['border']}; }}
#hubSettings QLabel, #hubSettings QToolButton {{ color: {t['text']}; }}
#hubSettings QLabel#hint {{ color: {t['muted']}; }}
#hubSettings QToolTip {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; }}
#hubSettings QPushButton[primary="true"] {{ background: {t['accent']}; color: {t['accent_fg']};
    border: 1px solid {t['accent']}; border-radius: 6px; padding: 5px 14px; }}
#hubSettings QPushButton[primary="true"]:hover {{ border-color: {t['text']}; }}
#hubSettings QPushButton[primary="true"]:disabled {{ background: {t['border']}; color: {t['muted']};
    border-color: {t['border']}; }}
#hubSettings QPlainTextEdit#hubSkillInput {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: 8px; padding: 6px 8px; }}
#hubSettings QPlainTextEdit#hubSkillInput:focus {{ border-color: {t['accent']}; }}
QListWidget#hubSettingsNav {{ background: {t.get('hub_sidebar_bg', t['surface_alt'])}; border: 0;
    border-radius: {radius - 2}px; padding: 6px 4px; outline: 0; }}
QListWidget#hubSettingsNav::item {{ padding: 4px 10px; margin: 1px 2px; border: 0; border-radius: 7px;
    color: {t['text']}; }}
QListWidget#hubSettingsNav::item:hover:!selected {{ background: {t['surface']}; }}
QListWidget#hubSettingsNav::item:selected {{ background: {t['selection']}; color: {t['text']}; font-weight: 600; }}
QListWidget#hubSearchResults {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: {radius - 2}px; padding: 4px; }}
QListWidget#hubSearchResults::item {{ padding: 6px 8px; border-radius: 6px; color: {t['text']}; }}
QListWidget#hubSearchResults::item:selected, QListWidget#hubSearchResults::item:hover {{ background: {t['surface_alt']}; }}
#hubSettings QTabWidget::pane {{ border: 0; }}
"""


def stylesheet(t: dict | None = None) -> str:
    """Hub-scoped QSS (object names start with ``hub``); never changes the host's own widgets."""
    t = t or tokens()
    radius = int(t.get('hub_radius', 12))
    font = f"font-family: '{t['font_family']}';" if t.get('font_family') else ''
    return f"""
#hubRoot {{ background: {t['window']}; color: {t['text']}; {font} }}
#hubSidebar {{ background: {t.get('hub_sidebar_bg', t['surface_alt'])}; border-right: 1px solid {t['border']}; }}
#hubSidebar QTreeWidget {{ background: transparent; border: none; }}
#hubSidebar QTreeWidget::item {{ padding: 4px 2px; border-radius: 6px; }}
#hubSidebar QTreeWidget::item:selected {{ background: {t['selection']}; color: {t['text']}; }}
#hubSearch {{ border: 1px solid {t['border']}; border-radius: 8px; padding: 5px 8px; background: {t['surface']}; }}
#hubConversation {{ background: {t['window']}; border: none; }}
#hubComposer {{ background: {t.get('hub_composer_bg', t['surface'])}; border: 1px solid {t['border']};
               border-radius: {radius}px; }}
#hubComposer QPlainTextEdit {{ background: transparent; border: none; color: {t['text']}; }}
#hubComposer[brainstorm="true"] {{ border: 2px solid {t['warning']}; }}
#hubComposer[recording="true"] {{ border: 2px solid {t['error']}; }}
QToolButton#hubIcon {{ border: none; border-radius: 8px; padding: 4px; }}
QToolButton#hubIcon:hover {{ background: {t['surface_alt']}; }}
QToolButton#hubIcon:checked {{ background: {t['selection']}; }}
QToolButton#hubFullAccess {{ border: 1px solid transparent; border-radius: 8px; padding: 4px; }}
QToolButton#hubFullAccess:hover {{ background: {t['surface_alt']}; }}
QToolButton#hubFullAccess:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
#hubSidebarTree {{ background: transparent; border: none; outline: none; }}
#hubSidebarTree::item {{ border: none; }}
#hubSidebarTree::item:selected, #hubSidebarTree::item:hover {{ background: transparent; }}
#hubUsageIndicator {{ border: none; border-radius: 8px; }}
#hubUsageIndicator:hover, #hubUsageIndicator:focus {{ background: {t['surface']}; }}
#hubCard[kind="mail"] {{ border-color: {t['accent']}; border-width: 2px; }}
#hubCard[kind="result"] {{ border-color: {t['border']}; }}
#hubCard[kind="form"] {{ border-color: {t['warning']}; }}
#hubMailBody {{ background: {t.get('hub_code_bg', t['surface_alt'])}; border: 1px solid {t['border']};
               border-radius: 6px; }}
QPushButton#hubAttachment {{ text-align: left; padding: 4px 8px; border: 1px solid {t['border']}; border-radius: 6px;
                            background: {t['surface']}; }}
QPushButton#hubSend {{ background: {t['accent']}; color: {t['accent_fg']}; border: none; border-radius: 8px;
                      padding: 5px 12px; font-weight: 600; }}
QPushButton#hubSend:disabled {{ background: {t['border']}; color: {t['muted']}; }}
#hubCard {{ border: 1px solid {t['accent']}; border-radius: {radius - 2}px; background: {t['surface']}; }}
#hubCard[kind="approval"] {{ border-color: {t['warning']}; }}
#hubCard:focus {{ border-width: 2px; }}
#hubHint {{ color: {t['muted']}; }}
#hubMeta {{ color: {t['subtle']}; }}
#hubStrip {{ background: {t['surface_alt']}; border-top: 1px solid {t['border']}; }}
#hubModeBadge {{ color: {t['accent_fg']}; background: {t['warning']}; border-radius: 6px; padding: 1px 6px; }}
QTabBar#hubTabs::close-button {{ image: url({_close(t)}); subcontrol-position: right; border-radius: 5px;
                                 padding: 2px; margin: 2px 2px 2px 4px; width: 12px; height: 12px; background: transparent; }}
QTabBar#hubTabs::close-button:hover {{ background: {t['surface_alt']}; }}
QTabBar#hubTabs::close-button:pressed {{ background: {t['border']}; }}
QToolButton#hubIcon::menu-indicator {{ image: none; width: 0; }}
QComboBox#hubProfile::drop-down {{ border: 0; width: 18px; }}
QComboBox#hubProfile::down-arrow {{ image: url({_icon_file('chevron-down', t)}); width: 12px; height: 12px; }}
QToolButton#hubSideLink {{ border: none; border-radius: 6px; padding: 4px 6px; text-align: left; color: {t['text']}; }}
QToolButton#hubSideLink:hover, QToolButton#hubSideLink:focus {{ background: {t['surface']}; }}
QLabel#hubBadge {{ background: {t['surface']}; color: {t['muted']}; border: 1px solid {t['border']};
                  border-radius: 8px; padding: 0 6px; min-width: 10px; }}
#hubToolbar QComboBox#hubProfile {{ border: 1px solid {t['border']}; border-radius: 13px; padding: 2px 10px;
                                   background: {t['surface']}; color: {t['text']}; }}
QToolButton#hubModelPill {{ border: 1px solid {t['border']}; border-radius: 13px; padding: 3px 10px 3px 8px;
                           background: {t['surface']}; color: {t['text']}; }}
QToolButton#hubModelPill:hover, QToolButton#hubModelPill:focus {{ background: {t['surface_alt']}; }}
"""


def html_css(t: dict | None = None) -> str:
    """Inline styles for the conversation HTML (QTextBrowser supports a CSS subset)."""
    t = t or tokens()
    return (f"body {{ color: {t['text']}; }} pre {{ background: {t.get('hub_code_bg', t['surface_alt'])}; "
            f"padding: 8px; }} code {{ background: {t.get('hub_code_bg', t['surface_alt'])}; }} "
            f"table {{ border-collapse: collapse; }} td, th {{ border: 1px solid {t['border']}; padding: 3px 6px; }} "
            f"a {{ color: {t['accent']}; }}")
