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
    from .instance import InstanceGuard
    guard = InstanceGuard(current().data_dir())
    if not guard.acquire():
        if guard.ask_owner_to_show():
            return 0
        QMessageBox.information(None, 'Agent Hub', 'Agent Hub is already open in another program (for example '
                                'SPM Studio) and owns the chats. Open it there, or close it and start again.')
        return 1
    from .core import HubCore
    from .ui import theme
    from .ui.onboarding import maybe_run
    from .ui.window import HubWindow
    core = HubCore()
    theme.set_standalone(core.conf.get('standalone_theme', 'light'))
    window = HubWindow(core)
    guard.activateRequested.connect(lambda: (window.showNormal(), window.raise_(), window.activateWindow()))
    window.show()
    from PySide6.QtCore import QTimer
    QTimer.singleShot(300, lambda: maybe_run(core, window.hub))
    code = app.exec()
    guard.release()
    return code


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
