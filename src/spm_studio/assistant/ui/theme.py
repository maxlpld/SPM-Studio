"""Semantic theme tokens for SPM Studio (one schema for every view).

Embedded in a host (SPM Studio), the assistant follows the host's live tokens (``Host.colors()``: the same names as
SPM Studio / Theme Studio themes). Standalone, it uses a built-in light or dark theme, or a theme JSON file
(the SPM Studio theme format: ``{"name", "tokens": {...}}`` or a flat token dict) chosen in Settings ›
Appearance. Tokens missing from an older theme get the defaults below, so old themes keep working.

Assistant-specific tokens (all optional in a theme file):
``ai_user_bubble``, ``ai_user_text``, ``ai_code_bg``, ``ai_composer_bg``, ``ai_sidebar_bg``,
``ai_status_running``, ``ai_status_approval``, ``ai_status_done``, ``ai_status_error``, ``ai_graph_1``,
``ai_graph_2``, ``ai_radius`` (px).
"""
from __future__ import annotations

import json
from pathlib import Path

LIGHT = {  # warm paper, inspired by calm reading interfaces (our own palette)
    'window': '#F7F5F0', 'surface': '#FFFFFF', 'surface_alt': '#F1EEE7', 'border': '#E2DDD3',
    'text': '#2A2723', 'muted': '#6F6A62', 'subtle': '#9A948A', 'accent': '#C8673A', 'accent_fg': '#FFFFFF',
    'selection': '#F3D9C9', 'warning': '#D69A2D', 'error': '#C94A3F', 'success': '#3E9A62',
    'ai_user_bubble': '#EFE9DE', 'ai_user_text': '#2A2723', 'ai_code_bg': '#F4F1EA',
    'ai_composer_bg': '#FFFFFF', 'ai_sidebar_bg': '#F1EEE7', 'ai_status_running': '#4C8DF6',
    'ai_status_approval': '#E8A33D', 'ai_status_done': '#3BB273', 'ai_status_error': '#E5534B',
    'ai_graph_1': '#C8673A', 'ai_graph_2': '#4C8DF6', 'ai_radius': 12, 'font_family': '', 'font_size': 13,
}
DARK = {
    'window': '#1F1E1C', 'surface': '#262523', 'surface_alt': '#2D2B28', 'border': '#3A3834',
    'text': '#ECE8E1', 'muted': '#A59F95', 'subtle': '#7E786F', 'accent': '#E0895C', 'accent_fg': '#1F1E1C',
    'selection': '#4A3428', 'warning': '#E8B54D', 'error': '#E5675B', 'success': '#5DC28A',
    'ai_user_bubble': '#33302C', 'ai_user_text': '#ECE8E1', 'ai_code_bg': '#1A1917',
    'ai_composer_bg': '#2D2B28', 'ai_sidebar_bg': '#1A1917', 'ai_status_running': '#6EA4FF',
    'ai_status_approval': '#F0B355', 'ai_status_done': '#5DC28A', 'ai_status_error': '#F0716A',
    'ai_graph_1': '#E0895C', 'ai_graph_2': '#6EA4FF', 'ai_radius': 12, 'font_family': '', 'font_size': 13,
}
BUILTIN = {'light': LIGHT, 'dark': DARK}


def system_dark() -> bool:
    """Is the system dark (Qt 6.5+ colour scheme, else the palette)?"""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
            return scheme == Qt.ColorScheme.Dark
        from PySide6.QtGui import QPalette
        return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    except Exception:
        return False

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


ALIASES = {  # SPM Studio / Theme Studio token → assistant token (only when the assistant token is absent)
    'background': 'window', 'foreground': 'text', 'raised': 'surface_alt', 'sidebar': 'ai_sidebar_bg',
    'input': 'ai_composer_bg', 'danger': 'error', 'accent_soft': 'selection',
}


def normalize(found: dict) -> dict:
    """Accept SPM Studio theme names (background, foreground, …) as well as assistant names."""
    out = {k: v for k, v in (found or {}).items() if isinstance(v, (str, int, float)) and v not in ('', None)}
    for spm, assistant in ALIASES.items():
        if spm in out and assistant not in out:
            out[assistant] = out[spm]
    if 'radius' in out and 'ai_radius' not in out:
        try:
            out['ai_radius'] = max(6, min(20, int(out['radius']) + 6))
        except (TypeError, ValueError):
            pass
    return out


def load_theme_file(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding='utf8'))
    found = data.get('tokens', data) if isinstance(data, dict) else {}
    return normalize(found)


def set_standalone(name_or_path: str):
    """Outside SPM Studio's own theme (tests, tools): 'auto', 'light', 'dark' or a theme JSON path."""
    global _override
    if name_or_path in ('auto', ''):
        _override = dict(DARK if system_dark() else LIGHT)
    elif name_or_path in BUILTIN:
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
        if 'ai_user_bubble' not in host:
            base['ai_user_bubble'] = host.get('surface_alt') or host.get('selection') or base['ai_user_bubble']
        if 'ai_code_bg' not in host and 'ai_composer_bg' in host:
            base['ai_code_bg'] = host['ai_composer_bg']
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
    radius = int(t.get('ai_radius', 12))
    return f"""
#aiSettings {{ background: {t['window']}; color: {t['text']}; }}
#aiSettings QScrollArea, #aiSettings QScrollArea > QWidget > QWidget#aiSettingsPage {{ background: {t['window']}; }}
QLabel#aiHeading {{ font-size: 17px; font-weight: 600; color: {t['text']}; }}
#aiSettings QLabel#aiHint {{ color: {t['muted']}; }}
#aiSettings QLabel#aiError {{ color: {t['error']}; }}
#aiSettings QGroupBox#aiSection {{ background: transparent; border: 0; margin-top: 30px; padding: 6px 0 0 0;
    font-weight: 600; }}
#aiSettings QGroupBox#aiSection::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 0;
    top: 4px; padding: 0; color: {t['text']}; }}
#aiSettings QGroupBox#aiSection QLabel, #aiSettings QGroupBox#aiSection QCheckBox,
#aiSettings QGroupBox#aiSection QRadioButton, #aiSettings QGroupBox#aiSection QPushButton,
#aiSettings QGroupBox#aiSection QToolButton, #aiSettings QGroupBox#aiSection QComboBox,
#aiSettings QGroupBox#aiSection QLineEdit {{ font-weight: 400; }}
#aiSettings QGroupBox QGroupBox {{ background: transparent; border: 0; border-top: 1px solid {t['border']};
    border-radius: 0; margin-top: 16px; padding: 10px 0 0 0; }}
#aiSettings QLabel#aiSectionTitle {{ font-weight: 600; font-size: 14px; color: {t['text']}; padding-top: 4px; }}
#aiSettings QFrame#aiCard {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: {radius - 2}px; }}
#aiSettings QFrame#aiCard QFrame#aiCard {{ background: transparent; border: 0; }}
#aiSettings QLabel#aiCardTitle {{ font-weight: 600; font-size: 14px; color: {t['text']}; }}
#aiSettings QLabel#aiRowTitle {{ font-weight: 600; color: {t['text']}; }}
#aiSettings QLabel#aiStatus {{ color: {t['text']}; }}
#aiSettings QFrame#aiListRow {{ border: 0; border-bottom: 1px solid {t['border']}; }}
#aiSettings QToolButton#aiCollapsibleHeader {{ background: transparent; border: 0; padding: 4px 0;
    color: {t['text']}; text-align: left; font-weight: 500; }}
#aiSettings QToolButton#aiCollapsibleHeader:hover {{ color: {t['accent']}; }}
#aiSettings QToolButton#aiCollapsibleHeader:focus {{ outline: 0; border-bottom: 1px solid {t['accent']}; }}
#aiSettings QPushButton {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: 6px; padding: 5px 12px; }}
#aiSettings QPushButton:hover {{ background: {t['surface_alt']}; }}
#aiSettings QPushButton:pressed {{ background: {t['border']}; }}
#aiSettings QPushButton:focus {{ border-color: {t['accent']}; }}
#aiSettings QPushButton:disabled {{ color: {t['subtle']}; background: {t['surface_alt']}; }}
#aiSettings QLineEdit, #aiSettings QSpinBox, #aiSettings QPlainTextEdit, #aiSettings QTextBrowser,
#aiSettings QListWidget#aiFileList, #aiSettings QListWidget#aiSearchResults {{ background: {t['surface']};
    color: {t['text']}; border: 1px solid {t['border']}; border-radius: 6px; selection-background-color:
    {t['selection']}; selection-color: {t['text']}; }}
#aiSettings QListWidget {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: 6px; }}
#aiSettings QLineEdit {{ padding: 4px 6px; }}
#aiSettings QLineEdit:focus, #aiSettings QSpinBox:focus {{ border-color: {t['accent']}; }}
#aiSettings QComboBox {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    border-radius: 6px; padding: 4px 8px; }}
#aiSettings QComboBox:focus {{ border-color: {t['accent']}; }}
#aiSettings QComboBox::drop-down {{ border: 0; width: 20px; }}
#aiSettings QComboBox::down-arrow {{ image: url({_icon_file('chevron-down', t)}); width: 12px; height: 12px; }}
#aiSettings QComboBox QAbstractItemView {{ background: {t['surface']}; color: {t['text']};
    selection-background-color: {t['selection']}; selection-color: {t['text']}; border: 1px solid {t['border']}; }}
#aiSettings QCheckBox, #aiSettings QRadioButton {{ color: {t['text']}; spacing: 8px; }}
#aiSettings QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {t['subtle']}; border-radius: 4px;
    background: {t['surface']}; }}
#aiSettings QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']};
    image: url({_icon_file('check', dict(t, muted=t['accent_fg'], text=t['accent_fg']))}); }}
#aiSettings QCheckBox::indicator:disabled {{ background: {t['surface_alt']}; border-color: {t['border']}; }}
#aiSettings QLabel, #aiSettings QToolButton {{ color: {t['text']}; }}
#aiSettings QLabel#hint {{ color: {t['muted']}; }}
#aiSettings QToolTip {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; }}
#aiSettings QPushButton[primary="true"] {{ background: {t['accent']}; color: {t['accent_fg']};
    border: 1px solid {t['accent']}; border-radius: 6px; padding: 5px 14px; }}
#aiSettings QPushButton[primary="true"]:hover {{ border-color: {t['text']}; }}
#aiSettings QPushButton[primary="true"]:disabled {{ background: {t['border']}; color: {t['muted']};
    border-color: {t['border']}; }}
#aiSettings QPlainTextEdit#aiSkillInput {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: 8px; padding: 6px 8px; }}
#aiSettings QPlainTextEdit#aiSkillInput:focus {{ border-color: {t['accent']}; }}
QListWidget#aiSettingsNav {{ background: {t.get('ai_sidebar_bg', t['surface_alt'])}; border: 0;
    border-radius: {radius - 2}px; padding: 6px 4px; outline: 0; }}
QListWidget#aiSettingsNav::item {{ padding: 4px 10px; margin: 1px 2px; border: 0; border-radius: 7px;
    color: {t['text']}; }}
QListWidget#aiSettingsNav::item:hover:!selected {{ background: {t['surface']}; }}
QListWidget#aiSettingsNav::item:selected {{ background: {t['selection']}; color: {t['text']}; font-weight: 600; }}
QListWidget#aiSearchResults {{ background: {t['surface']}; border: 1px solid {t['border']};
    border-radius: {radius - 2}px; padding: 4px; }}
QListWidget#aiSearchResults::item {{ padding: 6px 8px; border-radius: 6px; color: {t['text']}; }}
QListWidget#aiSearchResults::item:selected, QListWidget#aiSearchResults::item:hover {{ background: {t['surface_alt']}; }}
#aiSettings QTabWidget::pane {{ border: 0; }}
"""


def stylesheet(t: dict | None = None) -> str:
    """QSS of the AI panel only (object names start with ``ai``); never changes SPM Studio's own widgets."""
    t = t or tokens()
    radius = int(t.get('ai_radius', 12))
    font = f"font-family: '{t['font_family']}';" if t.get('font_family') else ''
    return f"""
#aiRoot {{ background: {t['window']}; color: {t['text']}; {font} }}
#aiRoot QLabel {{ color: {t['text']}; }}
#aiSidebar {{ background: {t.get('ai_sidebar_bg', t['surface_alt'])}; border-right: 1px solid {t['border']}; }}
#aiSidebar QTreeWidget {{ background: transparent; border: none; }}
#aiSidebar QTreeWidget::item {{ padding: 4px 2px; border-radius: 6px; }}
#aiSidebar QTreeWidget::item:selected {{ background: {t['selection']}; color: {t['text']}; }}
#aiSearch {{ border: 1px solid {t['border']}; border-radius: 8px; padding: 5px 8px; background: {t['surface']}; }}
#aiConversation {{ background: {t['window']}; border: none; }}
#aiComposer {{ background: {t.get('ai_composer_bg', t['surface'])}; border: 1px solid {t['border']};
               border-radius: {radius}px; }}
#aiComposer QPlainTextEdit {{ background: transparent; border: none; color: {t['text']}; }}
#aiComposer[recording="true"] {{ border: 2px solid {t['error']}; }}
QToolButton#aiIcon {{ border: none; border-radius: 8px; padding: 4px; }}
QToolButton#aiIcon:hover {{ background: {t['surface_alt']}; }}
QToolButton#aiIcon:checked {{ background: {t['selection']}; }}
QToolButton#aiFullAccess {{ border: 1px solid transparent; border-radius: 8px; padding: 4px; }}
QToolButton#aiFullAccess:hover {{ background: {t['surface_alt']}; }}
QToolButton#aiFullAccess:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
#aiSidebarTree {{ background: transparent; border: none; outline: none; }}
#aiSidebarTree::item {{ border: none; }}
#aiSidebarTree::item:selected, #aiSidebarTree::item:hover {{ background: transparent; }}
#aiUsageIndicator {{ border: none; border-radius: 8px; }}
#aiUsageIndicator:hover, #aiUsageIndicator:focus {{ background: {t['surface']}; }}
#aiCard[kind="mail"] {{ border-color: {t['accent']}; border-width: 2px; }}
#aiCard[kind="result"] {{ border-color: {t['border']}; }}
#aiCard[kind="form"] {{ border-color: {t['warning']}; }}
#aiMailBody {{ background: {t.get('ai_code_bg', t['surface_alt'])}; border: 1px solid {t['border']};
               border-radius: 6px; }}
QPushButton#aiAttachment {{ text-align: left; padding: 4px 8px; border: 1px solid {t['border']}; border-radius: 6px;
                            background: {t['surface']}; }}
QPushButton#aiSend {{ background: {t['accent']}; color: {t['accent_fg']}; border: none; border-radius: 8px;
                      padding: 5px 12px; font-weight: 600; }}
QPushButton#aiSend:disabled {{ background: {t['border']}; color: {t['muted']}; }}
#aiCard {{ border: 1px solid {t['accent']}; border-radius: {radius - 2}px; background: {t['surface']}; }}
#aiCard[kind="approval"] {{ border-color: {t['warning']}; }}
#aiCard:focus {{ border-width: 2px; }}
#aiHint {{ color: {t['muted']}; }}
#aiMeta {{ color: {t['subtle']}; }}
#aiStrip {{ background: {t['surface_alt']}; border-top: 1px solid {t['border']}; }}
#aiModeBadge {{ color: {t['accent_fg']}; background: {t['warning']}; border-radius: 6px; padding: 1px 6px; }}
QTabBar#aiTabs::close-button {{ image: url({_close(t)}); subcontrol-position: right; border-radius: 5px;
                                 padding: 2px; margin: 2px 2px 2px 4px; width: 12px; height: 12px; background: transparent; }}
QTabBar#aiTabs::close-button:hover {{ background: {t['surface_alt']}; }}
QTabBar#aiTabs::close-button:pressed {{ background: {t['border']}; }}
QToolButton#aiIcon::menu-indicator {{ image: none; width: 0; }}
QComboBox#aiProfile::drop-down {{ border: 0; width: 18px; }}
QComboBox#aiProfile::down-arrow {{ image: url({_icon_file('chevron-down', t)}); width: 12px; height: 12px; }}
QToolButton#aiSideLink {{ border: none; border-radius: 6px; padding: 4px 6px; text-align: left; color: {t['text']}; }}
QToolButton#aiSideLink:hover, QToolButton#aiSideLink:focus {{ background: {t['surface']}; }}
QLabel#aiBadge {{ background: {t['surface']}; color: {t['muted']}; border: 1px solid {t['border']};
                  border-radius: 8px; padding: 0 6px; min-width: 10px; }}
#aiToolbar QComboBox#aiProfile {{ border: 1px solid {t['border']}; border-radius: 13px; padding: 2px 10px;
                                   background: {t['surface']}; color: {t['text']}; }}
QToolButton#aiModelPill {{ border: 1px solid {t['border']}; border-radius: 13px; padding: 3px 10px 3px 8px;
                           background: {t['surface']}; color: {t['text']}; }}
QToolButton#aiModelPill:hover, QToolButton#aiModelPill:focus {{ background: {t['surface_alt']}; }}
"""


def html_css(t: dict | None = None) -> str:
    """Inline styles for the conversation HTML (QTextBrowser supports a CSS subset)."""
    t = t or tokens()
    return (f"body {{ color: {t['text']}; }} pre {{ background: {t.get('ai_code_bg', t['surface_alt'])}; "
            f"padding: 8px; }} code {{ background: {t.get('ai_code_bg', t['surface_alt'])}; }} "
            f"table {{ border-collapse: collapse; }} td, th {{ border: 1px solid {t['border']}; padding: 3px 6px; }} "
            f"a {{ color: {t['accent']}; }}")
