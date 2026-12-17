"""v0.0.38: the Export button, end to end, in the real window — on every operating system.

The export engine was tested function by function; the way from the button to the files on disk (dialog, save name,
background task, log) was not, and that is where an export "acted as done" on Windows and wrote nothing."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import shutil
import time
from pathlib import Path

import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
SCANS = ROOT / 'src' / 'spm_studio' / 'resources' / 'tutorial_scan'


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv('SPM_STUDIO_HOME', str(tmp_path / 'studio-home'))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'home'))
    (tmp_path / 'home').mkdir()
    return tmp_path


def wait_until(condition, timeout=60.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return bool(condition())


def dispose(win):
    from PySide6.QtCore import QCoreApplication, QEvent
    win.close()
    win.deleteLater()
    QApplication.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QApplication.processEvents()


@pytest.mark.parametrize('folder_name', ['scans', 'Scans of Zoé (µm)'])
def test_the_export_button_writes_the_files(app, home, monkeypatch, folder_name):
    from spm_studio.ui import main_window as mw
    folder = home / folder_name
    folder.mkdir()
    scan = folder / '20261119-KBr001_008.sxm'
    shutil.copy(SCANS / scan.name, scan)
    win = mw.MainWindow()
    log = []
    plain_log = win._log
    monkeypatch.setattr(win, '_log', lambda text, *a, **k: (log.append(str(text)), plain_log(text, *a, **k))[1])
    try:
        win.resize(1400, 900)
        win.show()
        win._add_file(scan)
        assert wait_until(lambda: win.scan is not None), log
        sizes = []

        def shown_then_accepted(self):
            # as a user sees it: the dialog opens, the size of the files is estimated in the background, then Export
            self.show()
            self.schedule_size_estimate()
            wait_until(lambda: self.size_label.text() not in ('', 'Not estimated yet.') and
                       not self.size_label.text().startswith('Estimating'), timeout=90)
            sizes.append(self.size_label.text())
            self.done(self.DialogCode.Accepted)
            return self.DialogCode.Accepted
        monkeypatch.setattr(mw.PublicationDialog, 'exec', shown_then_accepted)
        asked = []

        def save_name(parent, title, suggested, filters='', *a, **k):
            asked.append((title, suggested, filters))
            return str(Path(suggested)), filters.split(';;')[0]
        monkeypatch.setattr(mw.QFileDialog, 'getSaveFileName', staticmethod(save_name))
        for formats in (['svg'], ['pdf', 'png', 'svg', 'jpg']):
            monkeypatch.setattr(mw.PublicationDialog, 'formats', lambda self, f=formats: list(f))
            before = len(log)
            win.export_current()
            suggested = Path(asked[-1][1])
            assert suggested.parent == folder, 'the folder you work in is proposed'
            done = lambda: any('Export failed' in t for t in log[before:]) or \
                sum(t.startswith('Exported ') for t in log[before:]) == len(formats)   # noqa: E731
            assert wait_until(done), log[before:]
            assert not [t for t in log[before:] if 'Export failed' in t], log[before:]
            for fmt in formats:
                written = suggested.with_suffix('.' + fmt)
                assert written.is_file() and written.stat().st_size > 500, written
                from spm_studio.core.backup import provenance_path
                assert provenance_path(written).is_file()   # v0.0.41: in backup/export/
        assert sizes and all('not available' not in t and ('SVG' in t or 'PDF' in t) for t in sizes[:2]), sizes
        # a single channel as numbers, the same way
        monkeypatch.setattr(mw.QFileDialog, 'getSaveFileName', staticmethod(
            lambda parent, title, suggested, filters='', *a, **k: (str(Path(suggested).with_suffix('.csv')), 'Numerical CSV (*.csv)')))
        monkeypatch.setattr(mw.PublicationDialog, 'formats', lambda self: ['svg'])
        before = len(log)
        win.export_current()
        assert wait_until(lambda: any(('Export failed' in t) or t.startswith('Exported ') for t in log[before:])), log[before:]
        assert not [t for t in log[before:] if 'Export failed' in t], log[before:]
        assert list(folder.glob('*.csv'))
    finally:
        win.projects.timer.stop()
        dispose(win)
