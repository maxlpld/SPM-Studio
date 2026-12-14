"""The use of each connected account, always visible under the chat list: one indicator per cloud account (the
Claude account, the ChatGPT account, each API-key provider), in that provider's colour.

* The outer ring is the 5-hour window, the inner ring the week, with both percentages beside them — exactly as the
  provider reports them; nothing is estimated. A dotted ring: not reported yet.
* A click opens the details: every window with its reset time, when it was last read, a Refresh button, the reason
  when nothing is reported, and what was used from SPM Studio on this computer.
"""
from __future__ import annotations

from .theme import scale_font

import html
import time

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from . import theme

LABELS = {'anthropic': 'Claude', 'openai': 'ChatGPT', 'api': 'API'}
LONG = {'anthropic': 'Claude account', 'openai': 'ChatGPT account', 'api': 'API keys'}
PREFERRED = ('five_hour', 'primary', 'tokens', 'requests', 'seven_day', 'secondary')
STALE_S = 15 * 60                         # per-minute API windows older than this are not shown as current


def accounts(core) -> list[dict]:
    """The connected cloud accounts, one entry per indicator: {'key', 'group', 'provider', 'label', 'long'}."""
    from .. import usage_refresh
    out = []
    for key in usage_refresh.ring_keys(core.backends):
        group, _, provider = key.partition(':')
        if group == 'api':
            label = provider.capitalize() if provider != 'openrouter' else 'OpenRouter'
            long_ = f'{label} API key'
        else:
            label, long_ = LABELS.get(group, group), LONG.get(group, group)
        out.append({'key': key, 'group': group, 'provider': provider, 'label': label, 'long': long_})
    return out


FIVE_HOUR = ('five_hour', 'primary')
WEEKLY = ('seven_day', 'secondary')


def window_of(limits: dict | None, names) -> dict | None:
    """The reported window among ``names`` (the 5-hour one, or the weekly one), or None."""
    wins = (limits or {}).get('windows') or {}
    for name in names:
        w = wins.get(name)
        if w and w.get('used') is not None:
            return w
    return None


def current_window(limits: dict | None, now: float | None = None):
    """(name, window) to draw: the 5-hour window when reported, else another fresh one; None when none."""
    if not limits:
        return None
    now = now or time.time()
    wins = limits.get('windows') or {}
    for name in PREFERRED:
        w = wins.get(name)
        if not w or w.get('used') is None:
            continue
        if w.get('window_s', 0) <= 120 and now - float(w.get('observed') or 0) > STALE_S:
            continue
        return name, w
    return None


class Ring(QWidget):
    """Two rings in the account's colour: the outer arc is the share of the 5-hour window that is used, the inner
    arc the share of the week. A dotted track: the provider has not reported it."""

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color = color
        self.fraction = None
        self.inner = None
        self.warn = False
        self.inner_warn = False
        self.setFixedSize(QSize(30, 30))

    def set_value(self, fraction, warn=False, inner=None, inner_warn=False):
        self.fraction = None if fraction is None else max(0.0, float(fraction))
        self.inner = None if inner is None else max(0.0, float(inner))
        self.warn, self.inner_warn = warn, inner_warn
        self.update()

    def _arc(self, p, rect, fraction, warn, width):
        t = theme.tokens()
        track = QPen(QColor(str(t.get('border', '#E2DDD3'))), width)
        if fraction is None:
            track.setStyle(Qt.PenStyle.DotLine)
            track.setColor(QColor(self.color))
            track.setWidthF(max(1.2, width - 1.2))
        p.setPen(track)
        p.drawEllipse(rect)
        if fraction is not None:
            pen = QPen(QColor(str(t.get('error', '#C94A3F'))) if warn else QColor(self.color), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            span = int(-min(1.0, fraction) * 360 * 16)
            if span:
                p.drawArc(rect, 90 * 16, span)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._arc(p, QRectF(3, 3, self.width() - 6, self.height() - 6), self.fraction, self.warn, 3)
        self._arc(p, QRectF(8.5, 8.5, self.width() - 17, self.height() - 17), self.inner, self.inner_warn, 2.6)
        p.end()


class Indicator(QFrame):
    """Ring + short text (‘Claude 64% · 2h11’); a click (or Enter / Space) opens the details."""
    opened = Signal(str)

    def __init__(self, account: dict, parent=None):
        super().__init__(parent)
        self.account = account
        self.setObjectName('aiUsageIndicator')
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.color = theme.provider_color(account['group'], account['provider'])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 6, 2)
        lay.setSpacing(4)
        self.ring = Ring(self.color)
        self.text = QLabel('')                     # 'Claude 64%'
        self.reset = QLabel('')                    # '2h 11m' (muted, second line)
        self.reset.setObjectName('aiMeta')
        f = QFont(self.text.font())
        scale_font(f, 0.86, 7.0)
        self.text.setFont(f)
        small = QFont(f)
        small = scale_font(QFont(f), 0.9, 6.5)
        self.reset.setFont(small)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.text)
        col.addWidget(self.reset)
        lay.addWidget(self.ring)
        lay.addLayout(col, 1)
        self.setAccessibleName(account['long'] + ' usage')

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.opened.emit(self.account['key'])

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.account['key'])
        else:
            super().keyPressEvent(e)

    def refresh(self, limits: dict | None, now: float | None = None):
        """'Claude' over '5 h 19 % · week 43 %': both windows as the provider reports them."""
        from ..limits import human_reset
        now = now or time.time()
        name = self.account['label']
        five, week = window_of(limits, FIVE_HOUR), window_of(limits, WEEKLY)
        other = current_window(limits, now)
        if five is None and week is None and other is None:
            self.ring.set_value(None)
            self.text.setText(name)
            self.reset.setText('not reported yet')
            self.setToolTip(f"{self.account['long']}: the provider has not reported a limit yet. Click for the "
                            'reason, a Refresh button and the use observed in SPM Studio.')
            return

        def share(w):
            return None if w is None else (0.0 if w.get('reset') else float(w['used']))

        def warn(w):
            return bool(w) and not w.get('reset') and (float(w['used']) >= 0.9 or w.get('status') == 'rejected')
        if five is None and week is None:           # an API key: its per-minute window
            w = other[1]
            self.ring.set_value(share(w), warn(w))
            self.text.setText(name)
            self.reset.setText(f"{round(100 * float(w['used']))} % of {w['label'].lower()}")
            self.setToolTip(f"{self.account['long']}: {round(100 * float(w['used']))} % of the {w['label'].lower()} "
                            f"used, {human_reset(w.get('resets_at'), now)}.")
            return
        self.ring.set_value(share(five), warn(five), share(week), warn(week))
        self.text.setText(name)

        def short(w, label):
            if w is None:
                return f'{label} –'
            return f'{label} reset' if w.get('reset') else f"{label} {round(100 * float(w['used']))} %"
        self.reset.setText(short(five, '5 h') + ' · ' + short(week, 'week'))
        lines = [self.account['long']]
        for w, label in ((five, '5-hour window (outer ring)'), (week, 'Week (inner ring)')):
            if w is None:
                lines.append(f'{label}: not reported')
            elif w.get('reset'):
                lines.append(f'{label}: has reset since the last report')
            else:
                lines.append(f"{label}: {round(100 * float(w['used']))} % used, {human_reset(w.get('resets_at'), now)}")
        lines.append((limits or {}).get('source', 'reported by the provider'))
        self.setToolTip('\n'.join(lines))


class UsagePopover(QFrame):
    """Details of one account (opened from its ring): the windows as reported, when they were updated, a Refresh
    button, the reason when nothing is reported, and the usage observed in SPM Studio. Text wraps; the popover sizes
    itself to its content and stays on screen at any window size and scaling."""

    MAX_W = 420

    def __init__(self, core, account: dict, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName('aiPopover')
        self.core, self.account = core, account
        t = theme.tokens()
        self.setStyleSheet(f"#aiPopover {{ background: {t['surface']}; border: 1px solid {t['border']}; "
                           f"border-radius: 10px; }} QLabel {{ color: {t['text']}; }} "
                           f"QLabel#aiMeta {{ color: {t['muted']}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        from PySide6.QtWidgets import QScrollArea
        self.scroll = QScrollArea()                 # taller than the screen (small screen, 200 %): it scrolls
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet('QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }')
        self.inner = QWidget()
        self.scroll.setWidget(self.inner)
        outer.addWidget(self.scroll)
        lay = QVBoxLayout(self.inner)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        ring = Ring(theme.provider_color(account['group'], account['provider']))
        head.addWidget(ring, 0, Qt.AlignmentFlag.AlignTop)
        title = QLabel(f"<b>{html.escape(account['long'])}</b>")
        title.setWordWrap(True)
        head.addWidget(title, 1)
        self.refresh_button = None
        if account['key'] in ('anthropic', 'openai'):
            from .widgets import icon_button
            tip = ('Refresh now: one tiny request (cheapest model, one word, no tools) reads the 5-hour and weekly '
                   'windows' if account['key'] == 'anthropic' else
                   'Refresh now: read the logs of the ChatGPT program again (no request is made)')
            self.refresh_button = icon_button('refresh', tip)
            self.refresh_button.clicked.connect(self.refresh_now)
            head.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)
        self.updated = QLabel('')
        self.updated.setObjectName('aiMeta')
        lay.addWidget(self.updated)
        self.body = QLabel('')
        self.body.setTextFormat(Qt.TextFormat.RichText)
        self.body.setWordWrap(True)
        self.body.setOpenExternalLinks(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        lay.addWidget(self.body)
        self.ring = ring
        self._width = self._fit_width()
        self.body.setFixedWidth(self._width)
        title.setFixedWidth(self._width - 70)
        self.fill()

    def _fit_width(self) -> int:
        """Width that fits the screen (any scaling): at most MAX_W, never wider than the screen minus a margin."""
        from PySide6.QtGui import QGuiApplication
        screen = (self.parent().screen() if self.parent() is not None else None) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry().width() if screen else 1024
        return max(220, min(self.MAX_W, avail - 60))

    def sizeHint(self):
        return QSize(self._width + 32 + self.scroll.verticalScrollBar().sizeHint().width(),
                     self.inner.sizeHint().height() + 4)

    def refresh_now(self):
        if self.refresh_button is not None:
            self.refresh_button.setEnabled(False)
        self.updated.setText('Refreshing…')

        def done(result, me=self):
            try:
                if me.refresh_button is not None:
                    me.refresh_button.setEnabled(True)
                me._last_error = '' if result.get('ok') else result.get('reason', '')
                me.fill()
            except RuntimeError:
                pass
        self.core.refresh_usage(self.account['key'], done)

    def fill(self, now: float | None = None):
        from ..limits import human_reset
        from ..usage import human
        from ..usage_refresh import REASONS, human_age
        now = now or time.time()
        t = theme.tokens()
        muted = t.get('muted', '#6F6A62')
        limits = self.core.limits.get(self.account['key'], now)
        five, week = window_of(limits, FIVE_HOUR), window_of(limits, WEEKLY)
        found = current_window(limits, now)
        if five is None and week is None:
            self.ring.set_value(found[1]['used'] if found and not found[1].get('reset') else None)
        else:
            self.ring.set_value(None if five is None else (0.0 if five.get('reset') else five['used']), False,
                                None if week is None else (0.0 if week.get('reset') else week['used']))
        error = getattr(self, '_last_error', '')
        self.updated.setText(human_age((limits or {}).get('observed'), now).capitalize() +
                             (f' · refresh failed: {error}' if error else ''))
        self.updated.setWordWrap(True)
        self.updated.setFixedWidth(self._width)
        rows = []
        if limits and limits.get('windows'):
            for name, w in sorted(limits['windows'].items(), key=lambda kv: PREFERRED.index(kv[0])
                                  if kv[0] in PREFERRED else 99):
                if w.get('used') is None:
                    continue
                if w.get('reset'):
                    value = 'has reset since the last report'
                else:
                    value = f"<b>{round(100 * float(w['used']))}% used</b> · {human_reset(w.get('resets_at'), now)}"
                    if w.get('limit'):
                        value += f" · {human(int(w.get('remaining') or 0))} of {human(int(w['limit']))} left"
                    if w.get('status') in ('allowed_warning', 'rejected'):
                        value += ' · ' + ('limit reached' if w['status'] == 'rejected' else 'near the limit')
                rows.append(f"{html.escape(w['label'])}: {value}")
            rows.append(f"<span style='color:{muted}'>Source: {html.escape(limits.get('source', 'reported by '
                                                                                        'provider'))}</span>")
        else:
            rows.append('Current window: <b>not reported yet</b>')
            reason = REASONS.get(self.account['group'], REASONS['api'])
            rows.append(f"<span style='color:{muted}'>{html.escape(reason)}</span>")
        summary = [r for r in self.core.ledger.summary(now) if self._mine(r)]
        tokens5 = sum(r['tokens_5h'] for r in summary)
        tokensw = sum(r['tokens_week'] for r in summary)
        turns5 = sum(r['turns_5h'] for r in summary)
        cost = [r['cost_usd_week'] for r in summary if r['cost_usd_week'] is not None]
        estimated = any(r['estimated'] for r in summary)
        models = sorted({m for r in summary for m in r['models']})
        rows.append('')
        rows.append(f"<b>Observed in SPM Studio</b> (this computer)"
                    f"{' — partly estimated from text length' if estimated else ''}")
        rows.append(f"Last 5 h: {human(tokens5)} tokens, {turns5} replies · last 7 days: {human(tokensw)} tokens")
        rows.append('Cost reported: ' + (f'${sum(cost):.2f} (7 days)' if cost else
                                         'not reported (subscriptions are not billed per token)'))
        if models:
            rows.append(f"<span style='color:{muted}'>Models: {html.escape(', '.join(models[:6]))}</span>")
        from ..usage import OFFICIAL_PAGES
        page = OFFICIAL_PAGES.get(self.account['key']) or {'anthropic': 'https://claude.ai/settings/usage',
                                                            'openai': 'https://chatgpt.com/codex/settings/usage'}.get(
            self.account['group'], '')
        if page:
            rows.append(f"<a href='{page}'>The provider's own usage page</a>")
        self.body.setText('<br>'.join(rows))
        self.inner.adjustSize()
        self.adjustSize()
        if self.isVisible() and getattr(self, '_anchor', None) is not None:
            from .model_picker import place_on_screen
            place_on_screen(self, self._anchor, prefer_above=True)

    def _mine(self, row: dict) -> bool:
        if self.account['group'] == 'api':
            return row['group'] == 'api' and (row['account'] or '').lower().startswith(self.account['provider'])
        return row['group'] == self.account['group']


class UsageRings(QFrame):
    """Row of indicators at the bottom of the sidebar (wraps onto two lines when needed)."""

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.core = core
        self.setObjectName('aiUsageRings')
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(4, 4, 4, 2)
        self.lay.setSpacing(0)
        self.rows = []
        self.indicators: dict[str, Indicator] = {}
        self.popover = None
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        core.backendsChanged.connect(self.rebuild)
        core.limitsChanged.connect(self.refresh)
        core.usageChanged.connect(self.refresh)
        core.settingsChanged.connect(self._visibility)
        self.timer = QTimer(self)
        self.timer.setInterval(30_000)                  # reset countdowns; no request is made
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.rebuild()

    narrow_only = False                 # the copy above the chat: shown only while the panel has no sidebar

    def _visibility(self):
        on = bool(self.core.conf.get('usage_rings', True)) and bool(self.indicators)
        if on and self.narrow_only:
            host = self.window_widget()
            on = bool(getattr(host, '_narrow', False))
        self.setVisible(on)

    def window_widget(self):
        w = self.parentWidget()
        while w is not None and not hasattr(w, '_narrow'):
            w = w.parentWidget()
        return w

    def rebuild(self):
        for ind in self.indicators.values():
            ind.setParent(None)
            ind.deleteLater()
        self.indicators.clear()
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.layout():
                while item.layout().count():
                    item.layout().takeAt(0)
        found = accounts(self.core)
        row = None
        for n, acc in enumerate(found):
            if n % 2 == 0:
                row = QHBoxLayout()
                row.setSpacing(2)
                row.setContentsMargins(0, 0, 0, 0)
                self.lay.addLayout(row)
            ind = Indicator(acc, self)
            ind.opened.connect(self.open_details)
            row.addWidget(ind, 1)
            self.indicators[acc['key']] = ind
        if row is not None and len(found) % 2:
            row.addStretch(1)
        self.refresh()
        self._visibility()

    def refresh(self):
        now = time.time()
        for key, ind in self.indicators.items():
            try:
                ind.refresh(self.core.limits.get(key, now), now)
            except RuntimeError:
                continue
        if self.popover is not None and self.popover.isVisible():
            self.popover.fill(now)

    def open_details(self, key: str):
        from PySide6.QtCore import QRect
        from .model_picker import place_on_screen
        ind = self.indicators.get(key)
        if ind is None:
            return
        self.popover = UsagePopover(self.core, ind.account, self.window())
        self.popover._anchor = QRect(ind.mapToGlobal(QPoint(0, 0)), ind.size())
        self.popover.adjustSize()
        place_on_screen(self.popover, self.popover._anchor, prefer_above=True)
        self.popover.show()
