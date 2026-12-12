"""Where exported figures go besides a folder: Mona's LaTeX documents and presentations, and Overleaf.

v0.0.36: the LaTeX editor and the presentation editor moved to Mona (its LaTeX and Presentations pages, with the same
options, on every device). One :class:`DocumentHub` per application (:func:`hub`) still delivers what SPM Studio
exports: to Mona through the link with it (``main_window.mona``), and to Overleaf directly.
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

    # ---------------------------------------------------------------- the editors are Mona's now
    def windows(self, kind=None):
        return []

    def close_all(self) -> bool:
        return True

    def open_settings(self):
        if self.main_window is not None:
            self.main_window.open_settings('documents')

    def _mona(self):
        return getattr(self.main_window, 'mona', None) if self.main_window is not None else None

    def launch(self, kind, parent=None):
        """v0.0.36: LaTeX and presentations are Mona's pages: open Mona."""
        if self.main_window is not None:
            return self.main_window.open_mona()
        return None

    def open_todo(self):
        return self.launch('todo')

    def ask_assistant(self, text, send=False, source=None):
        if self.main_window is not None:
            return self.main_window.ask_mona(text)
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
        caption = targets.get('latex_caption') or caption
        for kind in ('latex', 'slides'):             # v0.0.36: Mona's LaTeX and Presentations pages
            target = targets.get(kind)
            if isinstance(target, tuple) and len(target) == 2 and target[0] == 'mona':
                notes.append(self._to_mona(files, kind, target[1], targets.get('slides_mode', 'new'), caption))
            elif kind in targets and target is None and self._mona() is not None:
                self._mona().export_failed(kind, 'No document was chosen')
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

    def _to_mona(self, files, kind, target, mode, caption) -> str:
        """Send the figure to a document of Mona in the background; Mona's page shows it at once."""
        bridge = self._mona()
        label = 'LaTeX' if kind == 'latex' else 'Presentation'
        if bridge is None or not target:
            if bridge is not None:
                bridge.export_failed(kind, 'No document was chosen')
            return f'{label}: Mona is not connected'
        asked = getattr(bridge, '_pending_export', None)
        insert = not (asked and asked[1] == kind)          # Mona's page asked: it inserts at its cursor itself
        slide = getattr(bridge, '_pending_slide', None) if not insert else None

        def work():
            return bridge.deliver(files, kind, target, mode, caption, insert=insert, slide=slide)

        def done(result, error):
            if error:
                self.message.emit(f'{label} (Mona): {error}')
                bridge.export_failed(kind, str(error))
                return
            note, figure = result
            self.message.emit(note + ' (Mona)')
            bridge.export_delivered(kind, note, figure if kind == 'latex' else '')
        run_in_thread(work, done, self.main_window)
        return f'{label}: sending the figure to Mona…'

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
