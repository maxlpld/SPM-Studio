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
# Tests never read the usage rings or the model lists by themselves: with a developer's own sign-in that would send
# a real request. A test that needs them asks for them itself, with a stand-in for the provider's program.
os.environ['SPM_ASSISTANT_NO_AUTO_REFRESH'] = '1'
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
def _isolated_ai_panel(tmp_path_factory, monkeypatch):
    """Every test has its own folder for the AI panel (chats, projects, connections, usage), so no test can read or
    write a real user's data."""
    folder = tmp_path_factory.mktemp('ai-panel')
    monkeypatch.setenv('SPM_ASSISTANT_DATA', str(folder))
    yield
