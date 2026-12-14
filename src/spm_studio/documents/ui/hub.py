"""Where exported figures go besides a folder: Overleaf.

One :class:`DocumentHub` per application (:func:`hub`) delivers what SPM Studio exports to an Overleaf project.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from spm_studio.documents import settings as doc_settings, overleaf
from spm_studio.shared.dialogs import MessageDialog
from .common import run_in_thread

_HUB = None


def hub() -> 'DocumentHub':
    global _HUB
    if _HUB is None:
        _HUB = DocumentHub()
    return _HUB


class DocumentHub(QObject):
    windowsChanged = Signal()
    message = Signal(str)            # short status text for the main window's log

    def __init__(self):
        super().__init__()
        self.main_window = None

    def set_main_window(self, window):
        self.main_window = window
        self.message.connect(lambda text: self._log(text))

    def _log(self, text):
        try:
            self.main_window._log(text, important=True)
        except Exception:
            pass

    def windows(self, kind=None):
        return []

    def close_all(self) -> bool:
        return True

    def open_settings(self):
        if self.main_window is not None:
            self.main_window.open_settings('documents')

    def ask_assistant(self, text, send=False, source=None):
        if self.main_window is not None:
            return self.main_window.ask_ai(text)
        return None

    def ai_context_line(self) -> str:
        return ''

    # ---------------------------------------------------------------- delivery
    def send_files_dialog(self, files, parent=None, only=None):
        from .send_dialog import SendDialog
        dialog = SendDialog(self, parent or self.main_window, files=files, allow_folder=False, only=only)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        self.deliver(files, dialog.targets())

    def deliver(self, files, targets: dict, caption: str = '') -> list[str]:
        """Send exported ``files`` (the formats of one figure) to the chosen destinations."""
        files = [Path(f) for f in files if Path(f).is_file() and not str(f).endswith('.provenance.json')]
        notes = []
        if not files:
            return notes
        if targets.get('overleaf'):
            spec = targets['overleaf']
            upload = self._overleaf_files(files)
            conf = doc_settings.load()
            name = next((p.get('name') for p in conf['overleaf_projects'] if p['id'] == spec['project']), spec['project'])
            self.message.emit(f'Overleaf: uploading {", ".join(f.name for f in upload)} to {name}/{spec["folder"]}…')

            def done(result, error):
                if error:
                    MessageDialog.warning(self.main_window, 'Overleaf', error)
                    self.message.emit('Overleaf upload failed: ' + error)
                else:
                    self.message.emit(f'Overleaf: uploaded {", ".join(result)} to “{name}”')
            run_in_thread(lambda: overleaf.OverleafClient(conf).upload(spec['project'], upload, spec['folder']),
                          done, self.main_window)
            notes.append(f'Overleaf: upload to {name} started')
        for note in notes:
            self.message.emit(note)
        return notes

    def _overleaf_files(self, files):
        """What Overleaf gets: the exported formats, plus a vector PDF when only an SVG exists."""
        out = [f for f in files if f.suffix.lower() in ('.pdf', '.png', '.jpg', '.jpeg', '.svg', '.eps', '.gif')]
        if out and not any(f.suffix.lower() in ('.pdf', '.png', '.jpg', '.jpeg') for f in out):
            from spm_studio.core import paths
            from .common import svg_to_pdf
            svg = next(f for f in out if f.suffix.lower() == '.svg')
            folder = paths.cache_dir() / 'overleaf_converted'
            folder.mkdir(parents=True, exist_ok=True)
            out.append(svg_to_pdf(svg, folder / (svg.stem + '.pdf')))
        return out or files
