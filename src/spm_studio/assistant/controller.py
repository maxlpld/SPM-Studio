"""What the main window holds as ``ai_dock``: nothing is imported or started until the assistant is first
opened (no start-up cost, no AI anywhere for someone who never opens it). Then it creates the Agent Hub engine
and its **docked panel** (detachable into its own window and back, without stopping anything).

It keeps the small interface the rest of SPM Studio used with the classic panel (``first_open``, ``is_open``,
``close_panel``, ``setup``, ``ask``, ``agentState`` …), so the editors, the to-do list, the tutorial and
extensions keep working."""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal


class AssistantController(QObject):
    agentState = Signal(str)            # idle · working · listening · success · error (for decorations)
    shownChanged = Signal(bool)

    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self.core = None
        self.dock = None
        self.guard = None
        self.host = None
        self.web = False                # the web interface (Agent Hub › Settings › General › Interface)
        self.problem = ''               # why the assistant cannot be shown (shown instead of the panel)
        self.migration = {}
        self.conf = {'configured': True}

    # ---- engine, created on first use
    def ensure(self):
        if self.core is not None:
            return self.core
        from spm_studio.app import prepare_qt_for_webengine
        prepare_qt_for_webengine()              # v0.0.35: before any web view exists (see app.py)
        from agent_hub import host as ah_host
        from . import CONTRACT_RANGE
        from .host import SPMHost
        if not ah_host.compatible(*CONTRACT_RANGE):
            return self._incompatible(f'This SPM Studio supports Mona host contract 1.x; the bundled Mona '
                                      f'provides {".".join(map(str, ah_host.CONTRACT))}.')
        try:
            self.host = ah_host.set_host(SPMHost(self.main_window))
        except RuntimeError as exc:                       # IncompatibleHost (a RuntimeError) in Agent Hub 0.4+
            return self._incompatible(str(exc))
        if self._wants_web():
            return self._ensure_web()
        # one engine for Agent Hub and SPM Studio, whichever was installed first (Agent Hub 0.5): connect to the
        # engine that runs (background service or the Agent Hub app), or take the folder over from an idle window
        mode, guard = self._acquire_shared()
        if mode == 'connect':
            try:
                from agent_hub.shell import webengine_available
                web_ok = webengine_available()
            except ImportError:
                web_ok = False
            if web_ok:
                return self._ensure_web()
            return self._incompatible('Mona already runs on this computer (its app or the background service); '
                                      'showing it here needs Qt WebEngine (PySide6-Addons).')
        if mode == 'incompatible':
            return self._incompatible(guard)
        if mode != 'native':
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self.main_window, 'AI assistant', 'The assistant is open in its own Mona '
                                    'window on this computer and agents are working there, so it keeps the chats '
                                    'until they finish (brought to the front). Open it here again afterwards.')
            return None
        self.guard = guard
        guard.handoffRequested.connect(self._hand_over)
        from agent_hub.core import HubCore
        from agent_hub.ui.window import HubDock
        self.core = HubCore(parent=self.main_window)
        self.dock = HubDock(self.core, self.main_window)
        self.dock.setWindowTitle('AI assistant')
        try:
            from spm_studio.shared.appearance import style_dock_titlebar
            style_dock_titlebar(self.dock, keep_floatable=True)   # same large close button as the other panels
        except Exception:
            pass
        guard.activateRequested.connect(self.open_panel)
        self.dock.shownChanged.connect(self._shown)
        self.dock.restore_saved()
        from . import migrate
        try:
            self.migration = migrate.run(self.core, self.host, getattr(self.main_window, 'settings', None))
        except Exception:
            self.migration = {}
        if self.migration.get('chats'):
            self.dock.hub.show_banner(f"{self.migration['chats']} conversation(s) of the classic assistant were "
                                      'copied here (the originals are unchanged).')
        return self.core

    def _acquire_shared(self):
        try:
            from agent_hub.instance import acquire_shared
        except ImportError:                                # an older bundled Agent Hub
            from agent_hub.instance import InstanceGuard
            guard = InstanceGuard(self.host.data_dir())
            return ('native', guard) if guard.acquire() else ('busy', guard)
        return acquire_shared(self.host.data_dir())

    def _hand_over(self, reply):
        """The Mona app opens on this computer: give it the chats when no agent works here."""
        if self.core is None or self.web or self.core.active_runs():
            reply(False)
            return
        try:
            self.dock.close_panel()
            self.main_window.removeDockWidget(self.dock)
            self.dock.deleteLater()
        except (AttributeError, RuntimeError):
            pass
        self.dock = None
        self.core.shutdown()
        self.core = None
        if self.guard is not None:
            self.guard.release()
            self.guard = None
        reply(True)
        self.shownChanged.emit(False)

    def _shown(self, shown):
        self.shownChanged.emit(bool(shown))

    # ---- the web interface: the same pages as the Agent Hub app, browser and iPhone, with SPM's bridge
    def _choice(self) -> tuple[bool, str]:
        """The window the Agent Hub app opens, so this panel opens the same (Agent Hub 0.9.2+): the user's server
        when "My server" is chosen, otherwise the web interface of this computer unless the native one was chosen.
        With an older bundled Agent Hub: its "interface" setting and server address, as before."""
        from agent_hub import settings as hub_settings
        conf = hub_settings.load(self.host.data_dir())
        if hasattr(hub_settings, 'interface_choice'):
            return hub_settings.interface_choice(conf)
        return conf.get('interface') == 'web', str(conf.get('remote_url', '') or '')

    def _wants_web(self) -> bool:
        try:
            from agent_hub.shell import webengine_available
            return self._choice()[0] and webengine_available()
        except ImportError:
            return False

    def _ensure_web(self):
        from agent_hub.shell import EngineLink, HubWebDock
        remote = self._choice()[1]
        try:
            link = EngineLink(remote).open()
        except RuntimeError as exc:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self.main_window, 'AI assistant', str(exc))
            return None
        self.web = True
        self.dock = HubWebDock(link, self.main_window, theme=self.host.colors, shortcut='')  # SPM binds Ctrl+Alt+A
        self.dock.setWindowTitle('AI assistant')
        self.dock.shownChanged.connect(self._shown)
        engine = link.engine
        self.core = engine if engine is not None else link      # remote / shared engine: only the pages here
        if engine is not None:
            from . import migrate
            try:
                self.migration = engine.call(lambda: migrate.run(engine, self.host,
                                                                 getattr(self.main_window, 'settings', None)))
            except Exception:
                self.migration = {}
        return self.core

    def _incompatible(self, reason: str):
        """SPM Studio keeps working; the assistant's place shows why it cannot open."""
        self.problem = reason
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDockWidget, QLabel
        if self.dock is None:
            dock = QDockWidget('AI assistant', self.main_window)
            label = QLabel('The AI assistant cannot start:\n\n' + reason)
            label.setWordWrap(True)
            label.setMargin(16)
            label.setAlignment(Qt.AlignmentFlag.AlignTop)
            dock.setWidget(label)
            self.main_window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            self._problem_dock = dock
        self._problem_dock.show()
        return None

    # ---- open / close
    def first_open(self):
        return self.open_panel()

    def open_panel(self):
        if self.ensure() is None:
            self.shownChanged.emit(False)
            return None
        conf = getattr(self.core, 'conf', {}) or {}
        if conf.get('open_mode') == 'window':
            self.dock.detach()
        else:
            self.dock.open_panel()
        if not self.web and not self.core.backends:
            QTimer.singleShot(200, self._first_run_hint)
        return self.dock

    def _first_run_hint(self):
        if self.dock is not None and not self.core.backends:
            self.dock.hub.show_banner('No model is connected yet: open the settings (gear button) › AI Providers & '
                                      'Accounts, or SPM Studio assistant & Pi setup.')

    def close_panel(self):
        if self.dock is not None:
            self.dock.close_panel()

    def toggle(self):
        if self.is_open():
            self.dock.toggle()
        else:
            self.open_panel()

    def is_open(self) -> bool:
        return self.dock is not None and self.dock.is_open()

    def detached(self) -> bool:
        return self.dock is not None and self.dock.detached()

    def undock_panel(self, geometry=None, show=True):
        if self.ensure() is None:
            return None
        return self.dock.detach(show=show)

    def dock_panel(self):
        if self.dock is not None:
            self.dock.redock()

    def panel_window(self):
        return self.dock.panel_window() if self.dock is not None else None

    def isAncestorOf(self, widget) -> bool:
        """True when ``widget`` is part of the assistant (docked or detached)."""
        if self.web:
            try:
                return self.dock is not None and (self.dock is widget or self.dock.isAncestorOf(widget))
            except RuntimeError:
                return False
        hub = self.dock.hub if self.dock is not None else None
        try:
            return hub is not None and (hub is widget or hub.isAncestorOf(widget))
        except RuntimeError:
            return False

    def isVisible(self) -> bool:
        return self.is_open()

    def show(self):
        self.open_panel()

    def hide(self):
        self.close_panel()

    def uses_server(self) -> bool:
        """True when the assistant shows the user's server (its calendar, to-do list and notes live there)."""
        try:
            return bool(self._choice()[1]) if self.host is not None else bool(_choice_without_host()[1])
        except Exception:
            return False

    def open_page(self, page: str, detach: bool = False):
        """One page of the Agent Hub web interface (calendar, todo, notes, mail, paper): the same pages and data as
        the app and the phone. None when the web panel cannot show it (native interface or an older Agent Hub)."""
        if self.ensure() is None or not self.web or not hasattr(self.dock, 'open_page'):
            return None
        self.dock.open_page(page, detach=detach)
        return self.dock

    def setup(self, page: str = ''):
        """The assistant's settings (Mona › Settings): every AI option is there."""
        if self.ensure() is None:
            return
        if not self.is_open():
            self.open_panel()
        if self.web:
            self.dock.open_settings(page)
            return
        self.dock.hub.open_settings(page)

    # ---- the editors, the to-do list and extensions ask the assistant
    @property
    def input(self):
        if self.web:
            return None                 # the web panel's message box lives in the page
        hub = self.dock.hub if self.dock is not None else None
        panel = hub.panels.get(hub.current) if hub is not None else None
        return panel.input if panel is not None else None

    def ask(self, text: str, send: bool = False, source=None):
        """Open the assistant (beside ``source``) with ``text`` in a new chat; send it when ``send``."""
        if self.open_panel() is None:
            return None
        if self.web:
            self.dock.ask(text, send)
            return self.dock
        hub = self.dock.hub
        chat = hub.new_chat()
        panel = hub.panels.get(chat['id'])
        if panel is None:
            return None
        panel.input.setPlainText(text)
        if send:
            QTimer.singleShot(0, panel.send)
        else:
            panel.focus_input()
        return panel

    def prefill(self, text: str):
        self.ask(text, send=False)

    def send_prompt(self):
        if self.web:
            return
        hub = self.dock.hub if self.dock is not None else None
        panel = hub.panels.get(hub.current) if hub is not None else None
        if panel is not None:
            panel.send()

    def _open_backend(self):
        """Classic name kept for older callers: the hub reads changed settings at the next message."""
        if self.core is not None and hasattr(self.core, 'refresh_backends'):
            if self.web:
                self.core.call(self.core.refresh_backends, timeout=60)
            else:
                self.core.refresh_backends()

    # ---- stop
    def save_state(self):
        if self.dock is not None and not self.web:
            self.dock.hub.save_state()

    def shutdown(self):
        if self.dock is not None:
            try:
                self.dock.shutdown()
                self.dock.deleteLater()
            except RuntimeError:
                pass
            self.dock = None
        if self.core is not None:
            if not self.web:                 # the web panel's engine stopped with its dock (runs → interrupted)
                try:
                    self.core.shutdown()
                except RuntimeError:
                    pass
            self.core = None
            self.web = False
        if self.guard is not None:
            self.guard.release()
            self.guard = None


def _choice_without_host() -> tuple[bool, str]:
    """The same choice before the assistant was opened (the shared Mona data folder)."""
    from agent_hub import settings as hub_settings
    from agent_hub.paths import hub_dir
    conf = hub_settings.load(hub_dir())
    if hasattr(hub_settings, 'interface_choice'):
        return hub_settings.interface_choice(conf)
    return conf.get('interface') == 'web', str(conf.get('remote_url', '') or '')
