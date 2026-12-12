import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))

# Keep Qt's C++ application alive throughout Linux, Windows and macOS GUI test sessions.
# GUI tests can otherwise release the last QApplication reference before
# Python has finished disposing of Qt widgets and their deferred events.
import gc
import os
import pytest

# Tests never read or write the system keyring: a key stored there by the user (e.g. a Consensus sign-in) must not
# change what a test sees, and a locked keychain must not block a run.
os.environ['PYTHON_KEYRING_BACKEND'] = 'keyring.backends.fail.Keyring'
# v0.0.24: tests never refresh the usage rings: that sends a real request with the developer's Claude
# subscription (Agent Hub's own tests set the same switch)
os.environ['AGENT_HUB_NO_AUTO_REFRESH'] = '1'
# v0.0.35: the installers never stop at "Also install Mona? [Y/n]" in a test (on a desktop with a terminal they read
# the answer from /dev/tty, and a test with no input would wait until its timeout)
os.environ.setdefault('SPM_WITH_MONA', '0')
# Tests that compile LaTeX change HOME; TeX would then miss packages the user installed in ~/texmf. Keep the user's
# own TeX tree visible (it is read-only for the tests).
os.environ.setdefault('TEXMFHOME', str(Path.home() / 'texmf'))

@pytest.fixture(scope="session", autouse=True)
def _qt_session_lifetime():
    if sys.platform not in ("linux", "win32", "darwin") or not (
        os.environ.get("DISPLAY") or os.environ.get("QT_QPA_PLATFORM") == "offscreen"
    ):
        yield
        return
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        yield
        return
    app = QApplication.instance() or QApplication([])
    yield
    for widget in list(app.topLevelWidgets()):
        try:
            widget.close()
            widget.deleteLater()
        except RuntimeError:
            pass
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@pytest.fixture(autouse=True)
def _isolated_agent_hub(tmp_path_factory, monkeypatch):
    """v0.0.21: every test has its own Agent Hub folder (chats, calendar, to-do, mail, settings), so no test can
    read or write a real user's data, and the shared organizer / host never leak from one test to the next."""
    folder = tmp_path_factory.mktemp('agent-hub')
    monkeypatch.setenv('AGENT_HUB_DATA', str(folder))
    # v0.0.33: since Mona 0.11 the to-do list, the calendar and the panel open Mona's web pages (Qt WebEngine), which
    # cannot run on a headless test display (it crashes the test process). In-process Qt tests therefore use Mona's
    # native windows, as the smoke test does; the web panel is tested in its own process
    # (test_v0022::test_web_interface_in_the_docked_panel), which writes its own settings.
    (folder / 'hub').mkdir()                                   # Mona's settings folder (agent_hub.paths.hub_dir)
    (folder / 'hub' / 'settings.json').write_text('{"interface": "native"}', encoding='utf8')
    yield
    try:
        from agent_hub import host, organizer
        organizer.reset()
        host.set_host(host.Host())
        from agent_hub.ui.organizer import common, windows
        windows.close_all()
        common._bridge = None
    except Exception:
        pass


def pytest_report_header(config):
    """v0.0.33: which Mona the tests use (Mona is a module, installed in the test environment)."""
    try:
        from spm_studio.assistant import mona_module
        found = [(c['version'], c['source']) for c in mona_module.candidates(use_standalone=False)]
        return f'Mona for the tests: {found or "none (tests that need Mona fail)"}'
    except Exception as exc:                              # never stops the run
        return f'Mona for the tests: unknown ({exc})'
