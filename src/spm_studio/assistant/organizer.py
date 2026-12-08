"""Calendar, to-do, notes and e-mail in SPM Studio — available without any AI connected.

They are Agent Hub's: with the web interface (the default since Agent Hub 0.9.2) the Agent Hub panel shows the same
pages as the app and the phone, from the same engine (your server when "My server" is chosen); otherwise the windows
come from the Agent Hub organizer (shared data with the assistant and the standalone app). Reminders
run in the background while SPM Studio is open (started a few seconds after start-up, so opening the app stays
fast), with a “missed / upcoming” summary at start. E-mail is checked only when an account is connected."""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer


class Organizer(QObject):
    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self.notifier = None

    def _ensure_host(self):
        """The organizer needs a host for its data folder and theme; the assistant's host is set when it opens."""
        from agent_hub import host as ah_host
        current = ah_host.current()
        if current.name == 'standalone' or getattr(current, 'main_window', None) is not self.main_window:
            from .host import SPMHost
            ah_host.set_host(SPMHost(self.main_window))

    def organizer(self):
        self._ensure_host()
        from agent_hub.organizer import shared
        org = shared()
        try:
            org.options['todo_on_calendar'] = bool(self._conf().get('todo_on_calendar', True))
        except Exception:
            pass
        return org

    def _conf(self) -> dict:
        from agent_hub import host as ah_host, settings as hubsettings
        return hubsettings.load(ah_host.current().data_dir())

    WEB_PAGES = {'calendar': 'calendar', 'todo': 'todo', 'notes': 'notes', 'mail': 'mail', 'paper': 'paper'}

    def _web_wanted(self) -> bool:
        """The same interface as the Agent Hub app and the phone (Agent Hub 0.9.2+): the web pages, from the
        engine the assistant uses — your server when "My server" is chosen, so the phone's to-dos and notes are here."""
        try:
            from agent_hub import settings as hub_settings
            from agent_hub.shell import HubWebDock, webengine_available
        except ImportError:
            return False
        if not hasattr(hub_settings, 'interface_choice') or not hasattr(HubWebDock, 'open_page'):
            return False                                   # an older bundled Agent Hub: its own windows, as before
        try:
            return self._choice()[0] and webengine_available()
        except Exception:
            return False

    def _choice(self):
        from agent_hub import settings as hub_settings
        return hub_settings.interface_choice(self._conf())

    def open(self, which: str, ident: str = ''):
        """The calendar, the to-do list, the notes or the mail. With the web interface (the default): the Agent Hub
        panel shows that page — the calendar opens in its own large window. Otherwise Agent Hub's native windows."""
        page = self.WEB_PAGES.get(which)
        ai = getattr(self.main_window, 'ai_dock', None)
        if page and ai is not None and hasattr(ai, 'open_page') and self._web_wanted():
            shown = ai.open_page(page, detach=page in ('calendar', 'mail'))
            if shown is not None:
                return shown
        from agent_hub.ui.organizer.windows import open_window
        if which == 'notes':
            which = 'todo'                                 # the native to-do window holds the Notes page
        return open_window(which, ident, parent=self.main_window, organizer=self.organizer())

    def start_background(self, delay_ms: int = 4000):
        QTimer.singleShot(delay_ms, self._start)

    def _start(self):
        try:
            if self._web_wanted() and self._choice()[1]:
                # your server keeps the calendar and reminds you on every device (notifications); the copy on this
                # computer is not the one you use, so it does not remind you here
                return
        except Exception:
            pass
        try:
            from agent_hub.ui.organizer.notifier import Notifier
            self.notifier = Notifier(self.organizer(), self._conf, notify=None, parent=self)
            self.notifier.summaryReady.connect(self._summary)
            self.notifier.adminFound.connect(self._admin)
            self.notifier.start()
        except Exception as exc:
            try:
                self.main_window.log('Calendar reminders not started: ' + str(exc))
            except Exception:
                pass

    def _summary(self, summary: dict):
        from .start_summary import StartSummary
        dialog = StartSummary(summary, self.main_window)
        dialog.openCalendar.connect(lambda: self.open('calendar'))
        dialog.openTodo.connect(lambda: self.open('todo'))
        dialog.show()

    def _admin(self, card: dict):
        """An administrative e-mail arrived: its to-do exists; the form card waits in the e-mail window."""
        try:
            win = self.open('mail')
            from agent_hub.ui.organizer.cards import AdminFormCard
            widget = AdminFormCard(win.org, card, win)
            widget.closed.connect(widget.deleteLater)
            widget.outboxed.connect(lambda _i: win.show_outbox())
            win.cards_box.addWidget(widget)
        except Exception:
            pass

    def stop(self):
        if self.notifier is not None:
            self.notifier.stop()
        try:
            from agent_hub.ui.organizer.windows import close_all
            close_all()
        except Exception:
            pass
