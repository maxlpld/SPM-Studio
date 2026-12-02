"""Meeting reminder popup and Join (Qt).

The popup is a small window of its own, on top of every other window, also while Agent Hub (or the host) is
minimised: title, time, "starts in 5 min", the provider's line icon, and Join · Snooze (1 / 5 / 10 min) ·
Open event · Dismiss. Several popups stack from the bottom-right corner of the screen.

:func:`join` opens the meeting: the provider's desktop app when it is installed (``zoommtg://``, ``msteams:`` …),
the https link in the default browser when that fails or there is no app.
"""
from __future__ import annotations

import datetime as dt
import html

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout

from ...organizer import meetings
from ...organizer.reminders import SNOOZE_CHOICES, starts_in
from ..svg_icons import icon
from .common import t

_open: list = []                                   # popups on screen (stacking, and kept alive)


def join(url: str, opener=None) -> str:
    """Open a meeting link: the app first when installed, then the https link. Returns what was opened."""
    opener = opener or (lambda target: QDesktopServices.openUrl(QUrl(target)))
    return meetings.open_join(url, opener)


class MeetingPopup(QFrame):
    joined = Signal(dict)
    snoozed = Signal(dict, int)
    dismissed = Signal(dict)
    openEvent = Signal(dict)

    def __init__(self, reminder: dict, sound: bool = True, parent=None):
        flags = (Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                 Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(parent, flags)
        self.r = reminder
        self.setObjectName('hubMeetingPopup')
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('Meeting reminder')
        self.setAccessibleName('Meeting reminder: ' + reminder.get('title', ''))
        self.setStyleSheet(f"""
#hubMeetingPopup {{ background: {t('surface')}; border: 1px solid {t('border')}; border-radius: 10px; }}
#hubMeetingPopup QLabel {{ color: {t('text')}; background: transparent; }}
#hubMeetingPopup QLabel#meetMuted {{ color: {t('muted')}; }}
#hubMeetingPopup QPushButton {{ padding: 5px 12px; border-radius: 6px; border: 1px solid {t('border')};
    background: {t('surface')}; color: {t('text')}; }}
#hubMeetingPopup QPushButton:hover {{ background: {t('surface_alt')}; }}
#hubMeetingPopup QPushButton#meetJoin {{ background: {t('accent')}; color: {t('accent_fg')}; border-color: {t('accent')};
    font-weight: 600; }}
#hubMeetingPopup QToolButton {{ border: none; background: transparent; padding: 2px; border-radius: 6px; }}
#hubMeetingPopup QToolButton:hover {{ background: {t('surface_alt')}; }}
""")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 12, 12)
        lay.setSpacing(6)
        link = reminder.get('link') or None
        head = QHBoxLayout()
        head.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icon((link or {}).get('icon') or 'calendar', t('accent')).pixmap(QSize(22, 22)))
        ic.setFixedSize(24, 24)
        ic.setAccessibleName((link or {}).get('label') or 'Event')
        head.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = QLabel(f"<b>{html.escape(reminder.get('title') or 'Event')}</b>")
        self.title.setWordWrap(True)
        self.title.setTextFormat(Qt.TextFormat.RichText)
        texts.addWidget(self.title)
        self.when = QLabel('')
        self.when.setObjectName('meetMuted')
        self.when.setWordWrap(True)
        texts.addWidget(self.when)
        head.addLayout(texts, 1)
        close = QToolButton()
        close.setIcon(icon('close', t('muted')))
        close.setIconSize(QSize(14, 14))
        close.setToolTip('Dismiss')
        close.setAccessibleName('Dismiss')
        close.clicked.connect(self.dismiss)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.join_button = QPushButton('Join')
        self.join_button.setObjectName('meetJoin')
        self.join_button.setIcon(icon('video', t('accent_fg')))
        self.join_button.setToolTip(f"Join on {link['label']}" if link and link['provider'] != 'link' else 'Join')
        self.join_button.clicked.connect(self.do_join)
        self.join_button.setVisible(bool(link))
        row.addWidget(self.join_button)
        self.snooze_button = QPushButton('Snooze')
        self.snooze_button.setIcon(icon('clock'))
        menu = QMenu(self.snooze_button)
        for m in SNOOZE_CHOICES:
            menu.addAction(f'{m} min', lambda m=m: self.snooze(m))
        self.snooze_button.setMenu(menu)
        row.addWidget(self.snooze_button)
        self.open_button = QPushButton('Open event')
        self.open_button.clicked.connect(lambda: (self.openEvent.emit(self.r), self._close()))
        row.addWidget(self.open_button)
        self.dismiss_button = QPushButton('Dismiss')
        self.dismiss_button.clicked.connect(self.dismiss)
        row.addWidget(self.dismiss_button)
        row.addStretch(1)
        lay.addLayout(row)
        self.setMinimumWidth(380)
        self.setMaximumWidth(480)
        self._timer = QTimer(self)
        self._timer.setInterval(20_000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()
        if sound:
            QApplication.beep()

    def refresh(self, now: dt.datetime | None = None):
        r = self.r
        start, end = r['start'], r.get('end')
        span = f"{start:%H:%M}" + (f"–{end:%H:%M}" if isinstance(end, dt.datetime) else '')
        link = r.get('link') or {}
        bits = [span, starts_in(r, now)]
        if link:
            bits.append(link['label'])
        elif r.get('location'):
            bits.append(r['location'])
        self.when.setText(' · '.join(bits))

    def do_join(self):
        link = self.r.get('link') or {}
        if link.get('url'):
            join(link['url'])
        self.joined.emit(self.r)
        self._close()

    def snooze(self, minutes: int):
        self.snoozed.emit(self.r, int(minutes))
        self._close()

    def dismiss(self):
        self.dismissed.emit(self.r)
        self._close()

    def _close(self):
        self.close()

    def closeEvent(self, e):
        if self in _open:
            _open.remove(self)
        super().closeEvent(e)
        _restack()


def _restack():
    screen = QApplication.primaryScreen()
    if screen is None:
        return
    area = screen.availableGeometry()
    y = area.bottom() - 16
    for popup in list(_open):
        try:
            popup.adjustSize()
            y -= popup.height()
            popup.move(area.right() - popup.width() - 16, y)
            y -= 10
        except RuntimeError:
            _open.remove(popup)


def show_popup(reminder: dict, sound: bool = True, on_snooze=None, on_dismiss=None, on_open=None) -> MeetingPopup:
    """Show one meeting popup on top of everything (stacked with the others)."""
    popup = MeetingPopup(reminder, sound)
    if on_snooze:
        popup.snoozed.connect(on_snooze)
    if on_dismiss:
        popup.dismissed.connect(on_dismiss)
        popup.joined.connect(on_dismiss)
    if on_open:
        popup.openEvent.connect(on_open)
    _open.append(popup)
    _restack()
    popup.show()
    popup.raise_()
    return popup


def open_popups() -> list:
    return list(_open)

