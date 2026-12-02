"""Standalone Agent Hub (no host application): ``agent-hub`` / ``python -m agent_hub``."""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if argv and argv[0] in ('serve', 'pair', 'service'):
        from .engine.cli import main as engine_main      # headless: no Qt needed
        return engine_main(argv)
    if argv and argv[0] == 'install-desktop':
        return install_desktop()
    parser = argparse.ArgumentParser(prog='agent-hub', description='Agent Hub — AI assistant')
    parser.add_argument('--data', help='data folder (default: the per-user Agent Hub folder)')
    parser.add_argument('--version', action='store_true')
    parser.add_argument('--native', action='store_true', help='the native Qt interface')
    parser.add_argument('--web', action='store_true', help="the engine's web interface in a window")
    parser.add_argument('--connect', help='address of an Agent Hub server to use instead of a local engine')
    args, qt_args = parser.parse_known_args(argv)
    from . import __version__
    if args.version:
        print('agent-hub', __version__)
        return 0
    import os
    if args.data:
        os.environ['AGENT_HUB_DATA'] = args.data
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    app.setApplicationName('Agent Hub')
    app.setOrganizationName('SPM Studio')
    app.setDesktopFileName('agent-hub')
    from .host import current
    from . import settings as hubsettings
    interface = hubsettings.load(current().data_dir()).get('interface', 'native')
    if args.web or args.connect or (interface == 'web' and not args.native):
        from .shell import run_app
        return run_app(app, connect=args.connect)
    from .instance import acquire_shared
    mode, guard = acquire_shared(current().data_dir())
    if mode == 'connect':                        # one engine already serves this data folder: use it
        from .shell import run_app, webengine_available
        if webengine_available():
            return run_app(app)
        QMessageBox.information(None, 'Agent Hub', 'Agent Hub is already running on this computer (the background '
                                'service or another app). Its window needs Qt WebEngine (PySide6-Addons).')
        return 1
    if mode == 'incompatible':
        QMessageBox.information(None, 'Agent Hub', guard)
        return 1
    if mode == 'busy':
        QMessageBox.information(None, 'Agent Hub', 'Agent Hub is open in another program on this computer '
                                'and agents are working there, so it keeps the chats until they finish (brought to '
                                'the front). Try again when they are done.')
        return 1
    from .core import HubCore
    from .ui import theme
    from .ui.onboarding import maybe_run
    from .ui.window import HubWindow
    core = HubCore()
    theme.set_standalone(core.conf.get('standalone_theme', 'light'))
    window = HubWindow(core)
    guard.activateRequested.connect(lambda: (window.showNormal(), window.raise_(), window.activateWindow()))

    def hand_over(reply):
        """Another app on this computer (e.g. SPM Studio) opens Agent Hub: give it the folder when nothing runs."""
        if core.active_runs():
            reply(False)
            return
        window.hide()
        core.shutdown()
        guard.release()
        reply(True)
        app.quit()
    guard.handoffRequested.connect(hand_over)
    window.show()
    from PySide6.QtCore import QTimer
    QTimer.singleShot(300, lambda: maybe_run(core, window.hub))
    if core.conf.get('update_check_at_start', True) and not os.environ.get('AGENT_HUB_NO_AUTO_REFRESH'):
        check_updates_later(window.hub)
    notifier = start_reminders(core, window)
    code = app.exec()
    if notifier is not None:
        notifier.stop()
    guard.release()
    return code


def start_reminders(core, window):
    """Calendar reminders and meeting popups of the standalone app (a host runs its own)."""
    try:
        from .organizer import shared
        from .ui.organizer.notifier import Notifier
        notifier = Notifier(shared(), lambda: core.conf, notify=None, parent=window)
        notifier.start()
        return notifier
    except Exception:
        return None


def check_updates_later(hub):
    """Settings › Updates › Check at start: one look at the GitHub releases, in the background; a newer version is
    announced in the banner (nothing is downloaded without a click)."""
    import threading
    from PySide6.QtCore import QObject, Signal

    class Relay(QObject):
        found = Signal(str)
    relay = Relay(hub)
    relay.found.connect(lambda version: hub.show_banner(f'Agent Hub {version} is available: Settings › Updates '
                                                        'shows what is new and installs it.'))
    hub._update_relay = relay

    def work():
        from . import updates
        try:
            release = updates.check()
        except Exception:
            return
        if release.get('newer'):
            try:
                relay.found.emit(release['version'])
            except RuntimeError:
                pass
    threading.Thread(target=work, name='update-check', daemon=True).start()


if __name__ == '__main__':
    sys.exit(main())


def install_desktop() -> int:
    """Applications-menu entry and icon for this user (Linux freedesktop; macOS / Windows use the pipx shim)."""
    import shutil
    from pathlib import Path
    here = Path(__file__).resolve().parent / 'resources'
    apps = Path.home() / '.local' / 'share' / 'applications'
    icons = Path.home() / '.local' / 'share' / 'icons' / 'hicolor' / 'scalable' / 'apps'
    apps.mkdir(parents=True, exist_ok=True)
    icons.mkdir(parents=True, exist_ok=True)
    exe = shutil.which('agent-hub') or f'{sys.executable} -m agent_hub'
    text = (here / 'agent-hub.desktop').read_text(encoding='utf8').replace('Exec=agent-hub', f'Exec={exe}')
    (apps / 'agent-hub.desktop').write_text(text, encoding='utf8')
    shutil.copyfile(here / 'agent-hub.svg', icons / 'agent-hub.svg')
    print('Installed:', apps / 'agent-hub.desktop')
    return 0
