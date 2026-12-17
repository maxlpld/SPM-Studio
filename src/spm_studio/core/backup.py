"""Where SPM Studio keeps its backup files: one ``backup/`` folder in the folder you work in (v0.0.41).

Before 0.0.41 the JSON backups were spread out: a ``.bak`` beside the project file, a ``.provenance.json`` beside
every exported picture, the history of figures and tables inside ``Workspace/History``. Now they are together,
sorted by what they are about::

    <working folder>/backup/
        project/    the previous state of the project file (restored automatically if the file is damaged)
        scan/       earlier states of the project: display, processing, crop and selections of each scan
        graph/      earlier states of figures and plots (Figure editor), and of edited script figures
        table/      earlier states of data tables
        export/     what produced each exported file (source scan, channel, processing, page): its provenance

*Working folder* is the project folder for the backups of a project, and the folder you exported to for the
provenance of an export. Backups of the unsaved session stay in the recovery folder of the account until the
session becomes a project.

Every file here is plain JSON text and can be deleted at any time; the app keeps working without it.
"""
from __future__ import annotations

from pathlib import Path

FOLDER = 'backup'
CATEGORIES = {
    'project': 'The previous state of the project file',
    'scan': 'Earlier states of the scans: display, processing, crop, selections',
    'graph': 'Earlier states of figures and plots',
    'table': 'Earlier states of data tables',
    'export': 'What produced each exported file (provenance)',
}
README = """Backups of SPM Studio (written automatically; safe to delete).

project/  previous state of the project file
scan/     earlier states of the scans (display, processing, crop, selections)
graph/    earlier states of figures and plots
table/    earlier states of data tables
export/   provenance of exported files: which scan, channel, processing and page produced them

Resume (top bar of SPM Studio) and History bring earlier states back.
"""


def root(folder) -> Path:
    return Path(folder) / FOLDER


def folder(working_folder, category: str) -> Path:
    if category not in CATEGORIES:
        raise ValueError(f'Unknown backup category: {category}')
    return root(working_folder) / category


def ensure(working_folder, category: str) -> Path:
    """The category folder, created (with a short README at the top) when it does not exist."""
    target = folder(working_folder, category)
    target.mkdir(parents=True, exist_ok=True)
    readme = root(working_folder) / 'README.txt'
    if not readme.exists():
        try:
            readme.write_text(README, encoding='utf-8')
        except OSError:
            pass
    return target


# ---------------------------------------------------------------------------------------- export provenance
def provenance_path(exported) -> Path:
    """Where the provenance of an exported file is written: ``<its folder>/backup/export/<file name>.provenance.json``.
    """
    exported = Path(exported)
    return folder(exported.parent, 'export') / (exported.name + '.provenance.json')


def write_provenance(exported, text: str) -> Path:
    exported = Path(exported)
    ensure(exported.parent, 'export')
    target = provenance_path(exported)
    target.write_text(text, encoding='utf-8')
    return target


def find_provenance(exported) -> Path | None:
    """The provenance of an exported file: in ``backup/export`` (0.0.41) or, for older exports, beside the file."""
    exported = Path(exported)
    for candidate in (provenance_path(exported), exported.with_name(exported.name + '.provenance.json')):
        if candidate.is_file():
            return candidate
    return None
