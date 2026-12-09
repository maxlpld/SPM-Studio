"""The Qt shell of the web interface: the engine's pages in a QWebEngineView, with a QWebChannel bridge for what a
browser cannot do — docking / detach / re-dock, native file pickers, the active scan as context (host), theme
colours, desktop notifications. Used by the standalone ``agent-hub`` window and by hosts such as SPM Studio
(``HubWebDock``). The engine is started embedded, or an engine already running for this data folder (another
window, the background service) is used, or a remote server (mode 3).
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QDockWidget, QFileDialog, QMainWindow, QMessageBox, QVBoxLayout, QWidget

from .host import current as current_host

MAX_ATTACH = 50_000_000


def webengine_available() -> bool:
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
        from PySide6.QtWebChannel import QWebChannel  # noqa: F401
        return True
    except ImportError:
        return False


class _UiDispatcher(QObject):
    """Created on the GUI thread; ``run.emit(fn)`` from the engine thread runs ``fn`` on the GUI thread."""
    run = Signal(object)

    def __init__(self):
        super().__init__()
        self.run.connect(self._call, Qt.ConnectionType.QueuedConnection)

    def _call(self, fn):
        try:
            fn()
        except Exception:
            import traceback
            traceback.print_exc()


SERVER_TOKEN_PREFIX = 'agent-hub-server:'


def _server_key(url: str) -> str:
    from urllib.parse import urlsplit
    parts = urlsplit(url.strip())
    return SERVER_TOKEN_PREFIX + f'{parts.scheme}://{parts.netloc}'.lower()


def server_token(url: str) -> str:
    """This computer's device token for a server, kept in the keyring (never in plain JSON). Every Agent Hub window
    on this computer — the app and the panel inside SPM Studio — reads the same one, so pairing once is enough."""
    if not url:
        return ''
    try:
        from .agents.security import CredentialStore
        return CredentialStore().get(_server_key(url)) or ''
    except Exception:
        return ''


def remember_server_token(url: str, token: str) -> bool:
    if not url:
        return False
    try:
        from .agents.security import CredentialStore
        store = CredentialStore()
        if token:
            store.put(_server_key(url), token)
        else:
            store.clear(_server_key(url))
        return True
    except Exception:
        return False


class EngineLink:
    """Where the interface comes from: an embedded engine, a running local engine, or a remote server."""

    def __init__(self, remote: str = ''):
        self.handle = None
        self.remote = remote.rstrip('/')
        self.url = ''
        self.token = ''

    def open(self) -> 'EngineLink':
        if self.remote:
            self.url = self.remote
            self.token = server_token(self.remote)       # paired once: the app and SPM Studio share it (0.9.2)
            return self
        from .engine.runner import open_shared, start_embedded
        shared = open_shared()                       # one engine per data folder: connect when one runs
        if shared['mode'] == 'incompatible':
            raise RuntimeError(shared['message'])
        if shared['mode'] == 'connect':
            self.url, self.token = shared['url'], shared['token']
            return self
        from .engine.lock import owner
        from .engine.runner import data_root
        if owner(data_root()):                       # a native window owns the folder: ask it to hand it over
            import time
            from .instance import InstanceGuard
            if InstanceGuard(data_root()).request_handoff():
                end = time.time() + 10
                while owner(data_root()) and time.time() < end:
                    time.sleep(0.1)
        self.handle = start_embedded()
        self.dispatcher = _UiDispatcher()               # host hooks (handle_reply, assistant_state) on the GUI thread
        self.handle.engine.ui = self.dispatcher.run.emit
        self.handle.engine.notifiers.append(self._engine_notify)
        self.url, self.token = self.handle.url, self.handle.token()
        return self

    def _engine_notify(self, kind, title, text, data):
        """Engine thread: a meeting reminder becomes the desktop popup (unless a native notifier shows them)."""
        if kind != 'meeting' or not (data or {}).get('reminder'):
            return
        self.dispatcher.run.emit(lambda r=data['reminder']: show_meeting_popup(r))

    @property
    def engine(self):
        return self.handle.engine if self.handle else None

    def active_runs(self) -> int:
        if self.handle is None:
            return 0
        return self.handle.engine.call(lambda: len([r for r in self.handle.engine.runs.values()
                                                    if r.busy or r.state == 'queued']))

    def close(self):
        if self.handle is not None:
            self.handle.stop()
            self.handle = None


def show_meeting_popup(reminder: dict):
    from .organizer.reminders import from_json, meeting_settings
    from .ui.organizer import notifier
    if notifier.ACTIVE:
        return                                       # the native notifier of this process shows them
    from .ui.organizer.meeting import show_popup
    try:
        conf = __import__('agent_hub.settings', fromlist=['load']).load(current_host().data_dir())
    except Exception:
        conf = {}
    r = from_json(reminder)

    def snooze(rem, minutes):
        QTimer.singleShot(int(minutes) * 60_000, lambda: show_popup(rem, meeting_settings(conf)['sound'],
                                                                      on_snooze=snooze))
    show_popup(r, meeting_settings(conf)['sound'], on_snooze=snooze)


class Bridge(QObject):
    """The ``host`` object of the page (qwebchannel)."""
    themeChanged = Signal(str)
    askAssistant = Signal(str, bool)
    updateProgress = Signal(str)          # 0.11: JSON {state, percent, message, version, error} of this app's update

    def __init__(self, view: 'HubWebView'):
        super().__init__(view)
        self.view = view
        self._updating = False

    # ---- 0.11: one Update button — this desktop app updates itself too (the server through the API)
    @Slot(result=str)
    def appUpdateInfo(self) -> str:
        """This app's own version and whether it can update itself (the standalone app; a host updates Mona its
        own way)."""
        from . import __version__
        return json.dumps({'version': __version__, 'can': current_host().name == 'standalone'})

    @Slot(result=bool)
    def updateApp(self) -> bool:
        """Download, verify and install the latest release into this app's environment, in the background; the
        page follows ``updateProgress`` and then asks for ``restartApp``."""
        if self._updating or current_host().name != 'standalone':
            return False
        self._updating = True
        dispatcher = _UiDispatcher()
        self._dispatcher = dispatcher

        def emit(**kw):
            text = json.dumps(kw)
            dispatcher.run.emit(lambda: self.updateProgress.emit(text))

        def go():
            from . import updates
            from .paths import data_dir
            try:
                emit(state='running', percent=3, message='Checking')
                release = updates.check()
                if release.get('error'):
                    raise RuntimeError(release['error'])
                if not release.get('newer'):
                    emit(state='done', percent=100, message='Already up to date', version=release.get('version', ''))
                    return
                wheel = updates.download(release, data_dir() / 'updates',
                                         progress=lambda pct: emit(state='running', percent=pct,
                                                                   message='Downloading' if pct < 66 else 'Checking',
                                                                   version=release['version']))
                emit(state='running', percent=72, message='Installing', version=release['version'])
                ok, log = updates.install(wheel)
                if not ok:
                    raise RuntimeError(log[-400:] or 'the installation failed')
                emit(state='running', percent=94, message='Menu entry and icons', version=release['version'])
                import subprocess
                import sys
                subprocess.run([sys.executable, '-c', 'from agent_hub.app import refresh_desktop_entry as r; r()'],
                               capture_output=True, timeout=60, check=False)
                emit(state='done', percent=100, message='Installed', version=release['version'])
            except Exception as exc:
                emit(state='failed', percent=0, message='Not installed', error=str(exc)[:400])
            finally:
                self._updating = False
        import threading
        threading.Thread(target=go, daemon=True, name='mona-app-update').start()
        return True

    @Slot(result=str)
    def token(self) -> str:
        # only the local engine's pages get this computer's device token
        page = self.view.url().toString()
        return self.view.link.token if self.view.link.token and page.startswith(self.view.link.url) else ''

    @Slot(str, result=bool)
    def rememberToken(self, token: str) -> bool:
        """The page paired with the server (or found an older pairing): keep the token for every window here."""
        link = self.view.link
        page = self.view.url().toString()
        if not link.remote or not page.startswith(link.url):
            return False
        link.token = token or ''
        return remember_server_token(link.remote, link.token)

    @Slot(result=str)
    def theme(self) -> str:
        return json.dumps(self.view.theme_tokens())

    @Slot(result=str)
    def pickFiles(self) -> str:
        """Files of any type: their paths (the page asks the engine to read them, or reads them with readFile
        when the engine runs on another computer)."""
        files, _ = QFileDialog.getOpenFileNames(self.view, 'Attach files')
        out = []
        for name in files[:20]:
            p = Path(name)
            try:
                out.append({'name': p.name, 'path': str(p), 'size': p.stat().st_size})
            except OSError:
                continue
        return json.dumps(out)

    @Slot(str, result=str)
    def readFile(self, path: str) -> str:
        """A file the user picked, base64-encoded (for an engine on a server)."""
        import base64
        from .files import is_sensitive
        p = Path(path)
        try:
            if is_sensitive(p) or not p.is_file() or p.stat().st_size > MAX_ATTACH:
                return ''
            return base64.b64encode(p.read_bytes()).decode('ascii')
        except OSError:
            return ''

    @Slot(result=str)
    def scanContext(self) -> str:
        try:
            return current_host().scientific_context() or ''
        except Exception:
            return ''

    @Slot(str, str, result=bool)
    def notify(self, title: str, text: str) -> bool:
        try:
            if current_host().notify(title, text):
                return True
        except Exception:
            pass
        window = self.view.window()
        if window is not None and not window.isActiveWindow():
            QTimer.singleShot(0, window, lambda: None)
        return False

    @Slot(str)
    def assistantState(self, state: str):
        try:
            current_host().assistant_state(state)
        except Exception:
            pass

    @Slot()
    def toggleDock(self):
        self.view.toggleDockRequested.emit()

    @Slot(str, result=bool)
    def connectTo(self, url: str) -> bool:
        self.view.reconnect(url)
        return True

    @Slot()
    def ready(self):
        """The page is laid out and listens: deliver what the host asked before (e.g. an editor's question)."""
        self.view.page_ready = True
        pending, self.view.pending_asks = self.view.pending_asks, []
        for text, send in pending:
            self.askAssistant.emit(text, send)

    # ---- 0.5: the host's own settings page and update action (contract 1.2), shown in the web settings
    @Slot(result=str)
    def hostPages(self) -> str:
        host = current_host()
        if host.name == 'standalone':
            return json.dumps({'label': '', 'pages': []})
        try:
            pages = [{'title': str(e[0]), 'place': e[3] if len(e) > 3 else 'page',
                      'icon': e[4] if len(e) > 4 else '', 'intro': e[5] if len(e) > 5 else ''}
                     for e in host.settings_pages() or []]
        except Exception:
            pages = []
        return json.dumps({'label': host.label, 'pages': pages})

    @Slot(str)
    def openHostPage(self, title: str):
        """Open one of the host's settings pages (a Qt widget) in a dialog; its saver runs on Save."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QScrollArea, QVBoxLayout
        try:
            entry = next(e for e in current_host().settings_pages() or [] if e[0] == title)
        except (StopIteration, Exception):
            return
        dialog = QDialog(self.view.window())
        dialog.setWindowTitle(title)
        dialog.resize(760, 620)
        lay = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        try:
            page = entry[1](dialog)
        except Exception as exc:
            from PySide6.QtWidgets import QLabel
            page = QLabel(f'This page could not be built: {exc}')
        scroll.setWidget(page)
        lay.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        saver = entry[2] or getattr(page, 'save', None)

        def save():
            if saver is not None:
                try:
                    saver({})
                except Exception:
                    pass
            dialog.accept()
        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        lay.addWidget(buttons)
        dialog.exec()

    @Slot(result=str)
    def hostUpdate(self) -> str:
        host = current_host()
        if host.name == 'standalone':
            return json.dumps({})
        try:
            action = host.update_action() or {}
        except Exception:
            action = {}
        out = {'host': host.label, 'label': host.label, 'action': action.get('label', '')}
        try:
            info = host.agent_hub_versions() or None
        except Exception:
            info = None
        if info:
            from . import versions
            active = str(info.get('active') or '')
            previous = next((i['version'] for i in versions.installed() if i['version'] != active), '')
            out['versions'] = {k: info.get(k) for k in ('bundled', 'host_version', 'active', 'source', 'note')}
            out['versions'].update(needs=list(info.get('needs') or []), previous=previous)
        return json.dumps(out)

    @Slot(str)
    def useAgentHubVersion(self, choice: str):
        """Inside a host: 'bundled' (the version that comes with the host) or a user-installed version; used from
        the host's next start."""
        from . import versions
        if choice == 'bundled' or any(i['version'] == choice for i in versions.installed()):
            versions.set_choice(choice)

    @Slot()
    def openHostUpdate(self):
        try:
            action = current_host().update_action() or {}
            if action.get('open'):
                action['open'](self.view.window())
        except Exception:
            pass

    @Slot(str)
    def openExternal(self, url: str):
        if url.startswith(('https://', 'http://')):
            QDesktopServices.openUrl(QUrl(url))

    @Slot(result=bool)
    def restartApp(self) -> bool:
        """After an update installed on this computer: start the app again once this one has exited."""
        import os
        import subprocess
        import sys
        cmd = [sys.executable, '-m', 'agent_hub.updates', '--wait-pid', str(os.getpid()), '--',
               sys.executable, '-m', 'agent_hub', *sys.argv[1:]]
        try:
            subprocess.Popen(cmd, start_new_session=True) if os.name != 'nt' else subprocess.Popen(cmd)
        except OSError:
            return False
        QTimer.singleShot(300, QApplication.instance().quit)
        return True

    # ---- the Daily Paper (0.9): this desktop opens and prints PDFs, and signs in to the library
    @Slot(str, str, result=bool)
    def openFile(self, data: str, name: str) -> bool:
        """A PDF from the engine (base64), opened with this computer's PDF viewer (from a private temp folder)."""
        import base64
        import tempfile
        safe = ''.join(c for c in str(name) if c.isalnum() or c in '._-')[:60] or 'paper.pdf'
        folder = Path(tempfile.mkdtemp(prefix='agent-hub-paper-'))
        target = folder / safe
        try:
            target.write_bytes(base64.b64decode(data))
        except (ValueError, OSError):
            return False
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    @Slot(result=str)
    def printers(self) -> str:
        from .newspaper.printing import list_printers
        return json.dumps(list_printers().get('printers', []))

    @Slot(str, str, result=bool)
    def printFile(self, data: str, options: str) -> bool:
        """Prints the edition the engine sent (``newspaper.print``) on this computer's printer. The user set this
        up once in Settings › Daily Paper › Printing; nothing is sent anywhere else."""
        import base64
        import tempfile
        from .newspaper.printing import print_file
        try:
            opts = json.loads(options or '{}')
            with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
                f.write(base64.b64decode(data))
                name = f.name
        except (ValueError, OSError):
            return False
        try:
            return bool(print_file(Path(name), opts).get('ok'))
        finally:
            QTimer.singleShot(120_000, lambda: Path(name).unlink(missing_ok=True))

    @Slot(str, result=str)
    def librarySignIn(self, url: str) -> str:
        """Opens the library's sign-in page in a window (single sign-on and two-factor work there) and returns the
        session cookies of that host when the window is closed; the page sends them to the engine's vault."""
        if not url.startswith('https://'):
            return ''
        from .ui.library_signin import sign_in
        return sign_in(url, self.view.window())


class HubWebView(QWidget):
    """The web interface in a widget. ``link`` decides where it comes from."""
    toggleDockRequested = Signal()
    handedOff = Signal()                 # our engine gave the data folder to a newer Agent Hub: reconnect to it

    def __init__(self, link: EngineLink, parent=None, theme=None):
        super().__init__(parent)
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
        from PySide6.QtWebEngineWidgets import QWebEngineView
        self.link = link
        self.handedOff.connect(self._after_handoff)
        self._watch_handoff()
        self._theme = theme
        self.page_ready = False
        self.pending_asks = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        root = Path(current_host().data_dir()) / 'web-profile'
        self.profile = QWebEngineProfile('agent-hub', self)
        self.profile.setPersistentStoragePath(str(root / 'storage'))
        self.profile.setCachePath(str(root / 'cache'))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        script = QWebEngineScript()
        source = QFile(':/qtwebchannel/qwebchannel.js')
        if source.open(QIODevice.OpenModeFlag.ReadOnly):
            script.setSourceCode(bytes(source.readAll()).decode('utf8'))
            source.close()
        script.setName('qwebchannel')
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        self.profile.scripts().insert(script)
        view_self = self

        class Page(QWebEnginePage):
            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                target = url.toString()
                if is_main_frame and not target.startswith(view_self.link.url) and target.startswith(('http', 'mailto')):
                    QDesktopServices.openUrl(url)             # links open in the system browser
                    return False
                return True

            def createWindow(self, _type):
                return None

        self.view = QWebEngineView(self)
        self.page = Page(self.profile, self.view)
        if hasattr(self.page, 'permissionRequested'):            # Qt 6.8+: microphone for voice input
            self.page.permissionRequested.connect(self._permission)
        self.view.setPage(self.page)
        self.channel = QWebChannel(self.page)
        self.bridge = Bridge(self)
        self.channel.registerObject('host', self.bridge)
        self.page.setWebChannel(self.channel)
        layout.addWidget(self.view)
        self.load()

    def _permission(self, permission):
        if permission.origin().toString().startswith(self.link.url):
            permission.grant()
        else:
            permission.deny()

    def url(self) -> QUrl:
        return self.view.url()

    def load(self):
        self.page_ready = False
        self.view.setUrl(QUrl(self.link.url + '/'))

    def reconnect(self, remote: str):
        self.link.close()
        self.link = EngineLink(remote).open()
        self._watch_handoff()
        self.load()

    def _watch_handoff(self):
        handle = getattr(self.link, 'handle', None)
        if handle is not None:
            handle.on_handoff.append(self.handedOff.emit)     # from the engine's thread: queued to the GUI

    def _after_handoff(self, tries: int = 0):
        """Find the newer engine that took the data folder and show its pages (same chats, settings, skills)."""
        from .engine.runner import connect_local
        found = connect_local()
        if found is None and tries < 40:
            QTimer.singleShot(250, self, lambda: self._after_handoff(tries + 1))
            return
        self.link.handle = None
        self.link = EngineLink(self.link.remote)
        if found is not None:
            self.link.url, self.link.token = found['url'], found['token']
        else:
            self.link.open()
            self._watch_handoff()
        self.load()

    def theme_tokens(self) -> dict:
        if callable(self._theme):
            try:
                return dict(self._theme())
            except Exception:
                pass
        try:
            tokens = dict(current_host().colors() or {})
        except Exception:
            tokens = {}
        if tokens:
            from PySide6.QtGui import QColor
            tokens['dark'] = QColor(tokens.get('window', '#ffffff')).lightness() < 128
        return tokens

    def push_theme(self):
        self.bridge.themeChanged.emit(json.dumps(self.theme_tokens()))

    def ask(self, text: str, send: bool = True):
        if not self.page_ready:                       # delivered by Bridge.ready() once the page listens
            self.pending_asks.append((text, send))
            return
        self.bridge.askAssistant.emit(text, send)


class HubWebWindow(QMainWindow):
    """The standalone app window. Closing it while agents still run keeps the engine alive (hidden) until they
    finish, so a run is never cut off by closing a window."""

    def __init__(self, link: EngineLink):
        super().__init__()
        self.setWindowTitle('Mona')
        icon = Path(__file__).resolve().parent / 'resources' / 'agent-hub.svg'
        self.setWindowIcon(QIcon(str(icon)))
        self.web = HubWebView(link, self)
        self.setCentralWidget(self.web)
        self.resize(1280, 820)
        self._waiting = None

    def closeEvent(self, event):
        link = self.web.link
        try:
            busy = link.active_runs()
        except Exception:
            busy = 0
        if busy:
            self.hide()
            event.ignore()
            self._waiting = QTimer(self)
            self._waiting.timeout.connect(self._quit_when_idle)
            self._waiting.start(2000)
            return
        link.close()
        event.accept()
        from PySide6.QtWidgets import QApplication
        QTimer.singleShot(0, QApplication.quit)

    def _quit_when_idle(self):
        try:
            if self.web.link.active_runs():
                return
        except Exception:
            pass
        self._waiting.stop()
        self.web.link.close()
        from PySide6.QtWidgets import QApplication
        QApplication.quit()


class HubWebDock(QDockWidget):
    """For a host main window (SPM Studio): docked by default, detach / re-dock with the same page and state.
    Offers the methods of the native ``HubDock`` that hosts call (open / close / toggle / detach / redock …)."""
    shownChanged = Signal(bool)

    def __init__(self, link: EngineLink, main_window, theme=None, shortcut: str = 'Ctrl+Alt+A'):
        super().__init__('Mona', main_window)
        self.setObjectName('AgentHubWebDock')
        self.web = HubWebView(link, self, theme=theme)
        self.setWidget(self.web)
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable |
                         QDockWidget.DockWidgetFeature.DockWidgetMovable |
                         QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        main_window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self)
        self.setMinimumWidth(340)
        main_window.resizeDocks([self], [460], Qt.Orientation.Horizontal)      # a usable width on first show
        self.web.toggleDockRequested.connect(self.toggle_floating)
        if shortcut:
            self.shortcut = QShortcut(QKeySequence(shortcut), main_window)
            self.shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            self.shortcut.activated.connect(self.toggle_visible)
        self.resize(460, 700)

        self.visibilityChanged.connect(self.shownChanged.emit)

    # ---- the native HubDock's interface
    def open_panel(self):
        self.setFloating(False)
        self.show()
        self.raise_()
        self.web.view.setFocus()

    def close_panel(self):
        self.hide()

    def toggle(self):
        self.close_panel() if self.is_open() else self.open_panel()

    def is_open(self) -> bool:
        return self.isVisible()

    def detached(self) -> bool:
        return self.isFloating()

    def detach(self, show: bool = True):
        self.setFloating(True)
        if self.width() < 700:
            self.resize(980, 760)
        if show:
            self.show()
            self.raise_()
        return self

    def panel_window(self):
        return self if self.isFloating() else None

    def restore_saved(self):
        pass

    def ask(self, text: str, send: bool = False):
        self.open_panel()
        self.web.ask(text, send)

    def open_settings(self, page: str = ''):
        self.open_panel()
        self.web.page.runJavaScript(f"location.hash = '#/settings/{page}'")

    PAGES = ('chat', 'calendar', 'todo', 'notes', 'mail', 'paper', 'settings')

    def open_page(self, page: str, detach: bool = False):
        """Show one page of the web interface (0.9.2): the calendar, the to-do list, the notes, the mail, the Daily
        Paper … — the same pages as on the phone, from the same engine."""
        name = page if page in self.PAGES else 'chat'
        self.detach() if detach else self.open_panel()
        if self.web.page_ready:
            self.web.page.runJavaScript(f"location.hash = '#/{name}'")
        else:
            self.web.view.setUrl(QUrl(self.web.link.url + '/#/' + name))

    def shutdown(self):
        self.web.link.close()

    def toggle_floating(self):
        self.setFloating(not self.isFloating())
        if self.isFloating():
            self.resize(max(self.width(), 900), max(self.height(), 700))

    def redock(self):
        self.setFloating(False)

    def toggle_visible(self):
        if self.isVisible() and self.web.view.hasFocus():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.web.view.setFocus()


def run_app(app, connect: str | None = None) -> int:
    if not webengine_available():
        QMessageBox.information(None, 'Agent Hub', 'The web interface needs Qt WebEngine (PySide6-Addons). '
                                'Starting the native interface instead.')
        return -1
    from . import settings as hubsettings
    remote = connect or hubsettings.load(current_host().data_dir()).get('remote_url', '') or ''
    try:
        link = EngineLink(remote).open()
    except RuntimeError as exc:
        QMessageBox.warning(None, 'Agent Hub', str(exc))
        return 1
    app.setQuitOnLastWindowClosed(False)
    window = HubWebWindow(link)
    window.show()
    code = app.exec()
    link.close()
    return code
