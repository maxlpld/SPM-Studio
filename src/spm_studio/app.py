"""Application entrypoint with persistent crash diagnostics, no hardware connections."""
from __future__ import annotations
import faulthandler
import sys
import traceback


def _ensure_streams():
    """pythonw.exe (Windows Start-menu launch) and .app bundles have no console:
    sys.stdout/stderr are None and any print() would raise."""
    import os
    for name in ('stdout', 'stderr'):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, 'w', encoding='utf-8'))


def prepare_qt_for_webengine():
    """v0.0.35: call before the QApplication exists. Mona's panel is a Qt WebEngine view, which keeps Qt Quick items
    inside. With PySide6 6.12, an application-wide Python event filter (SPM Studio has several: shortcuts, themes,
    tutorial, dialogs) that receives an event for such an item whose Python type is unknown crashes the whole
    process (native segfault, the window just closes). Importing QtQuick makes the type known, so nothing crashes.
    Sharing OpenGL contexts is what Qt WebEngine asks for when it is loaded after the application starts."""
    try:
        from PySide6.QtCore import QCoreApplication, Qt
        if QCoreApplication.instance() is None:
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    except Exception:
        pass
    try:
        import PySide6.QtQuick  # noqa: F401
    except Exception:          # PySide6-Essentials without Addons: no WebEngine either, nothing to protect
        return False
    return True


def main():
    _ensure_streams()
    if '--check-update' in sys.argv or '--update' in sys.argv:
        # Terminal updater: same launcher on every OS (spm-studio --update)
        from .core.updates import main as update_main
        raise SystemExit(update_main(['--update'] if '--update' in sys.argv else ['--check']))
    smoke_test = "--smoke-test" in sys.argv
    if smoke_test:
        # Tested headless by the clean installer; no real hardware involved.
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ["SPM_STUDIO_AUTOMATED"] = "1"      # v0.0.20: no session restore, no freeze recorder
        sys.argv = [a for a in sys.argv if a != "--smoke-test"]
    from .core.paths import cache_dir
    crash_dir = cache_dir()
    crash_dir.mkdir(parents=True, exist_ok=True)
    log_path = crash_dir / 'crash.log'
    crash_log = log_path.open('a', buffering=1, encoding='utf-8')
    crash_log.write('\nSPM Studio startup\n')
    # Native Qt/NumPy faults otherwise simply close the GUI. Preserve a Python
    # traceback/all-thread dump on disk for instrument-specific fault reports.
    faulthandler.enable(file=crash_log, all_threads=True)
    original_hook = sys.excepthook

    def excepthook(t, value, tb):
        traceback.print_exception(t, value, tb, file=crash_log)
        traceback.print_exception(t, value, tb, file=sys.stderr)

    sys.excepthook = excepthook
    # v0.0.24: the newest Agent Hub that fits (bundled, user-installed from its Updates page, or the standalone app),
    # chosen before anything imports it; a copy that fails falls back to the bundled one (one line in the log)
    from .assistant import hub_versions
    hub_versions.activate(log=lambda line: crash_log.write(line + '\n'))
    if sys.platform.startswith('win'):
        try:  # own taskbar group + icon instead of the generic Python one
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('SPMStudio.SPMStudio')
        except Exception:
            pass
    prepare_qt_for_webengine()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QIcon
    from pathlib import Path
    from .ui.main_window import MainWindow
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('SPM Studio')
    app.setOrganizationName('SPM Studio')  # Keep existing user settings
    icon_path = Path(__file__).resolve().parent / 'resources' / 'spm-studio.png'
    if smoke_test:
        print('SPM Studio smoke test on', sys.platform, flush=True)
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    if sys.platform.startswith('linux'):
        app.setDesktopFileName('org.spmstudio.SPMStudio')
    win = MainWindow()
    win.show()
    note = hub_versions.info().get('note')
    if not smoke_test:
        _keep_mona_for_its_users(crash_log)
    if note and hasattr(win, 'log'):
        try:
            win.log(note)
        except Exception:
            pass
    if smoke_test:
        from PySide6.QtCore import QTimer
        from .smoke import run as smoke_run
        QTimer.singleShot(300, lambda: app.exit(smoke_run(win)))
    try:
        return app.exec()
    finally:
        faulthandler.disable()
        sys.excepthook = original_hook
        crash_log.close()


if __name__ == '__main__':
    raise SystemExit(main())


def _keep_mona_for_its_users(log):
    """v0.0.36: Mona is its own app. Someone who used Mona inside SPM Studio (the module of 0.0.33–0.0.35) and updated
    SPM Studio without the installer gets the app installed in the background (it links at the next start). Nothing
    happens when Mona was turned off, is installed, or was never used."""
    import threading
    from .assistant import mona_app, mona_module
    if mona_app.installed() or mona_module.choice() is False or not (mona_module.choice() or mona_module.used_before()):
        return

    def work():
        result = mona_app.ensure(log=lambda line: log.write(f'Mona: {line}\n'))
        try:
            log.write(f"Mona app: {'installed' if result.get('installed') else 'not installed'}\n")
        except Exception:
            pass
    threading.Thread(target=work, name='mona-app', daemon=True).start()
