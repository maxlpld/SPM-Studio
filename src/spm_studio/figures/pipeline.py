"""From a script run to finished figure files.

A script saves each of its plots as the usual picture files and, beside them, as an editable figure
(``name.spmfig``). This module is what the *Auto* switch of the script panel drives:

* **Auto on** with a preset: every editable figure of the run is given the preset and its picture files are
  written again from it (:func:`restyle`), without showing anything;
* **Auto off**: the editable figures of the run are opened in the Figure editor, starting from the preset
  (:func:`run_documents` says which files those are).

The two settings are stored with the other settings of the application (:func:`auto`, :func:`preset_name`).
"""
from __future__ import annotations

from pathlib import Path

from . import model, presets

PICTURES = ('.svg', '.pdf', '.png', '.jpg', '.jpeg')
AUTO_KEY = 'figures/auto'
PRESET_KEY = 'figures/preset'


# ---------------------------------------------------------------------------------------------- settings
def _settings():
    from PySide6.QtCore import QSettings
    return QSettings('SPM Studio', 'SPM Studio AI 0.7')


def auto() -> bool:
    """Whether scripts export their figures directly (the default) or open the Figure editor first."""
    value = _settings().value(AUTO_KEY, True)
    return value if isinstance(value, bool) else str(value).lower() not in ('false', '0', 'no')


def set_auto(on: bool):
    _settings().setValue(AUTO_KEY, bool(on))


def preset_name() -> str:
    """The selected figure preset; ``''`` means "as the script draws it"."""
    name = str(_settings().value(PRESET_KEY, '') or '')
    return name if name in presets.names() else ''


def set_preset_name(name: str):
    _settings().setValue(PRESET_KEY, str(name or ''))


# ---------------------------------------------------------------------------------------------- files
def is_figure(path) -> bool:
    return Path(path).suffix.lower() == model.SUFFIX


def pictures_of(figure_path) -> list:
    """The picture files written from an editable figure: same folder, same name, picture extensions."""
    figure_path = Path(figure_path)
    return [p for p in (figure_path.with_suffix(s) for s in PICTURES) if p.is_file()]


def figure_of(picture_path):
    """The editable figure a picture was written from, or ``None``."""
    picture_path = Path(picture_path)
    if picture_path.suffix.lower() == model.SUFFIX:
        return picture_path if picture_path.is_file() else None
    if picture_path.suffix.lower() not in PICTURES:
        return None
    sibling = picture_path.with_suffix(model.SUFFIX)
    return sibling if sibling.is_file() else None


def run_documents(files) -> list:
    """The editable figures among the files of a run, in order, each once."""
    seen, out = set(), []
    for f in files:
        f = Path(f)
        if is_figure(f) and f.is_file() and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def formats_of(figure_path, fallback=('svg',)) -> list:
    """The formats a figure already exists in (so that writing it again replaces exactly those files)."""
    found = []
    for p in pictures_of(figure_path):
        fmt = p.suffix.lower().lstrip('.')
        fmt = 'jpg' if fmt == 'jpeg' else fmt
        if fmt not in found:
            found.append(fmt)
    return found or list(fallback)


class NotEditable(ValueError):
    """The figure is kept as a picture: there is nothing a preset could restyle."""


def is_editable(doc: dict) -> bool:
    """Whether a document holds plots, colour bars or scans (and not only the picture of a figure)."""
    return not doc.get('picture_only') and any(i['type'] in ('plot', 'colorbar', 'scan') for i in doc['items'])


# ---------------------------------------------------------------------------------------------- Auto on
def restyle(figure_path, preset, *, formats=None, dpi=None, transparent=None, save=True) -> list:
    """Give one editable figure a preset and write its pictures again. Returns the written files.

    ``preset`` is a name or a preset dictionary. The formats are those the figure already exists in unless
    given; resolution and transparency come from the preset unless given."""
    from . import layout, paint
    from .panels import PanelCache
    figure_path = Path(figure_path)
    if isinstance(preset, str):
        name, preset = preset, presets.load(preset)
        if preset is None:
            raise ValueError(f'there is no figure preset called “{name}”')
    doc = model.load(figure_path)
    if not is_editable(doc):
        raise NotEditable(' '.join(str(n) for n in doc.get('notes') or []) or 'it holds no plot')
    cache = PanelCache()
    layout.apply_preset(doc, preset, cache=cache)
    options = presets.export_options(preset)
    written = paint.export_formats(doc, figure_path.with_suffix(''), formats or formats_of(figure_path),
                                   dpi=int(dpi or options['dpi']),
                                   transparent=options['transparent'] if transparent is None else bool(transparent),
                                   cache=cache)
    if save:
        doc['preset'] = str(preset.get('name', ''))
        model.save(doc, figure_path)
    return written


def restyle_run(files, preset, *, log=None, **options) -> list:
    """:func:`restyle` for every editable figure of a run. A figure that fails keeps the pictures the script
    wrote; the reason goes to ``log``. Returns every written file."""
    written = []
    for figure_path in run_documents(files):
        try:
            written += restyle(figure_path, preset, **options)
        except NotEditable as error:
            if log is not None:
                log(f'{figure_path.name}: kept as the script drew it, the preset is not applied ({error})')
        except Exception as error:                       # one bad figure must not lose the others
            if log is not None:
                log(f'{figure_path.name}: the preset could not be applied ({error}); '
                    'the figure is kept as the script drew it')
    return written
