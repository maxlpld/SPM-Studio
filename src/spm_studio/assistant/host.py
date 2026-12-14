"""What the panel asks of the application around it: colours, icon, the open scan (Qt-free until asked)."""
from __future__ import annotations

from pathlib import Path


class Host:
    main_window = None

    def data_dir(self) -> Path:
        from .paths import data_dir
        return data_dir()

    def models_dir(self):
        return None

    def colors(self) -> dict:
        try:
            from spm_studio.shared.appearance import colors
            return colors()
        except Exception:
            return {}

    def window_icon(self):
        try:
            from PySide6.QtWidgets import QApplication
            return QApplication.instance().windowIcon()
        except Exception:
            return None

    def scan_context(self) -> str:
        """A few lines about what is open in SPM Studio now (attached to a message when the user asks)."""
        win = self.main_window
        scan = getattr(win, 'scan', None) if win is not None else None
        if scan is None:
            return ''
        lines = [f'Open scan: {scan.path}']
        try:
            key = win._selection_key()
            channel = scan.channels[key[1]]
            lines.append(f'Shown channel: {key[1]} ({key[2]}), unit {channel.unit}')
            geo = channel.geometry
            if getattr(geo, 'size_m', None):
                lines.append(f'Size: {geo.size_m[0] * 1e9:.3g} nm x {geo.size_m[1] * 1e9:.3g} nm, '
                             f'{geo.shape_px[1] if hasattr(geo, "shape_px") else ""} px'.rstrip(', px'))
            lines.append('Channels: ' + ', '.join(list(scan.channels)[:24]))
            steps = win.pipelines.get((str(scan.path), key[1], key[2])) or []
            if steps:
                lines.append('Processing steps: ' + ', '.join(str(getattr(s, 'name', s))[:40] for s in steps[:12]))
        except Exception:
            pass
        try:
            lines.append(f'Folder you work in: {win._work_folder()}')
        except Exception:
            pass
        return '\n'.join(lines)

    def extra_instructions(self) -> str:
        """Instructions an installed extension adds to the next messages (empty without extensions)."""
        api = getattr(self.main_window, 'extension_api', None)
        try:
            return str(api.assistant_instructions() or '') if api is not None else ''
        except Exception:
            return ''

    def extra_bin_dirs(self) -> list:
        return []

    def display_text(self, text: str) -> str:
        """What the chat shows of a reply: the panel has line icons only, never pictographs or font symbols."""
        import re
        from .textsafe import _PICTO
        return re.sub('(?:' + _PICTO.pattern + ')+ ?', '', text)

    def assistant_state(self, state: str):
        pass


_HOST = Host()


def current() -> Host:
    return _HOST
