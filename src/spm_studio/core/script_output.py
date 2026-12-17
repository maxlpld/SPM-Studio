"""Where script results go and what they are called (v0.0.35) — Qt-free.

Every script run publishes its results flat into one folder per script, inside the folder you work in::

    <work folder>/Script results/<Script name>/<scan>_<script>_<result>.<ext>

* **work folder**: the open project's folder, otherwise the folder of the scan.
* **one folder per script**, no deeper levels. Running again adds ``_2``, ``_3`` … to every file of that run, so
  the files of one run keep the same number and nothing is ever overwritten.
* only what the script **registered** with ``ctx.result_file`` (or ``ctx.save_figure`` / ``ctx.save_table``) is
  published, figures only in the formats chosen next to the Run button, and never the same content twice.
  Run inputs (``context.json``, ``arrays.npz``), logs, ``*.provenance.json`` and helper files stay in the run's
  private folder (SPM Studio's data folder), where the history of runs and "reuse a saved result" find them.

Scripts written before 0.0.35 keep working unchanged: their files get the same names and the same folder.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

RESULTS_FOLDER = 'Script results'
FIGURES = ('.svg', '.pdf', '.png')
EDITABLE = '.spmfig'                        # v0.0.39: the editable document of a figure (see spm_studio.figures)
PUBLISHABLE = FIGURES + ('.csv', '.json', '.npy', '.gwy', '.txt', '.md', '.tif', '.tiff', '.gif', '.mp4', '.xyz',
                         '.jpg', '.jpeg', EDITABLE)
INTERNAL_NAMES = {'context.json', 'arrays.npz', 'run.log', 'published.json', 'stdout.log', 'stderr.log'}
INTERNAL_SUFFIXES = ('.provenance.json', '.table.json')
MANIFEST = 'published.json'


# ------------------------------------------------------------------ names
def clean(text: str, *, keep_case: bool = True) -> str:
    """A file-name part: letters, digits, ``-`` and ``_`` only (works on Windows, macOS and Linux)."""
    out = re.sub(r'[^\w\-]+', '_', str(text or ''), flags=re.UNICODE).strip('_')
    out = re.sub(r'_+', '_', out)
    return out if keep_case else out.lower()


def script_slug(module_id: str, short_name: str = '') -> str:
    return clean(short_name or module_id, keep_case=False) or 'script'


def folder_name(script_name: str) -> str:
    """Folder of one script: its display name, made safe for every OS."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', ' ', str(script_name or '')).strip(' .')
    return re.sub(r'\s+', ' ', name) or 'Script'


def result_label(stem: str, *, scan_stem: str = '', slug: str = '', module_id: str = '') -> str:
    """What a file says about itself, without repeating the scan or the script: ``07_reference_scan_overlay`` →
    ``reference_scan_overlay``; ``calibration_statistics`` of ``microscope_calibration`` → ``statistics``."""
    label = re.sub(r'^\d{1,3}_', '', clean(stem, keep_case=False))      # numbered engine outputs: 07_…
    names = [p for p in (slug, clean(module_id, keep_case=False)) if p]
    prefixes = [clean(scan_stem, keep_case=False)] + names
    for part in names:                                   # 'calibration_statistics' of 'microscope_calibration'
        words = part.split('_')
        prefixes += ['_'.join(words[i:]) for i in range(1, len(words))] + ['_'.join(words[:i]) for i in
                                                                          range(1, len(words))]
    changed = True
    while changed and label:
        changed = False
        for prefix in sorted({p for p in prefixes if p}, key=len, reverse=True):
            if label == prefix:
                return ''
            if label.startswith(prefix + '_'):
                label = label[len(prefix) + 1:]
                changed = True
                break
    return label.strip('_')


def target_name(prefix: str, slug: str, label: str, ext: str, run_suffix: str = '') -> str:
    parts = [p for p in (clean(prefix), slug, label) if p]
    return '_'.join(parts) + run_suffix + ext.lower()


# ------------------------------------------------------------------ folders
def work_folder(scan_path, project_folder=None) -> Path:
    """The folder you work in: the open project's, otherwise the scan's."""
    if project_folder:
        return Path(project_folder)
    return Path(scan_path).parent


def results_root(work) -> Path:
    return Path(work) / RESULTS_FOLDER


def script_folder(work, script_name: str) -> Path:
    return results_root(work) / folder_name(script_name)


# ------------------------------------------------------------------ publishing
def _internal(path: Path) -> bool:
    name = path.name.lower()
    if 'backup' in path.parts[:-1] or (name == 'readme.txt' and path.parent.name == 'backup'):
        return True                                   # v0.0.41: backup/ (provenance of exports) is never published
    return name in INTERNAL_NAMES or name.endswith(INTERNAL_SUFFIXES)


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _referenced(run_dir: Path) -> set[str]:
    """Files named by the run's own JSON manifests (other tools read them later): never moved away."""
    names: set[str] = set()

    def walk(value):
        if isinstance(value, str) and len(value) < 4096:
            names.add(Path(value).name)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
    for manifest in run_dir.rglob('*.json'):
        try:
            walk(json.loads(manifest.read_text(encoding='utf-8')))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
    return names


def choose(run_dir: Path, registered, formats) -> list[Path]:
    """The files of a run worth keeping: registered ones (all public files for a pre-0.0.35 script that registered
    none), figures in the chosen formats only, each content once."""
    run_dir = Path(run_dir)
    formats = ['.' + str(f).lower().lstrip('.') for f in (formats or ('svg',))]
    files: list[Path] = []
    for item in registered or []:
        p = Path(item)
        if not p.is_absolute():
            p = run_dir / p
        try:
            p = p.resolve()
        except OSError:
            continue
        if p.is_file() and p not in files:
            files.append(p)
    if not files:
        files = sorted(p.resolve() for p in run_dir.rglob('*') if p.is_file())
    files = [p for p in files if p.suffix.lower() in PUBLISHABLE and not _internal(p)]
    # one figure, several formats: keep the chosen ones; a figure that exists only in another format is kept once
    by_stem: dict[Path, list[Path]] = {}
    for p in files:
        if p.suffix.lower() in FIGURES:
            by_stem.setdefault(p.with_suffix(''), []).append(p)
    keep: list[Path] = []
    for p in files:
        if p.suffix.lower() not in FIGURES:
            keep.append(p)
            continue
        siblings = by_stem[p.with_suffix('')]
        wanted = [s for s in siblings if s.suffix.lower() in formats]
        if wanted:
            if p in wanted:
                keep.append(p)
        else:
            best = sorted(siblings, key=lambda s: FIGURES.index(s.suffix.lower()))[0]
            if p == best:
                keep.append(p)
    seen: set[str] = set()
    unique = []
    for p in keep:
        try:
            digest = _digest(p)
        except OSError:
            continue
        if digest in seen:
            continue
        seen.add(digest)
        unique.append(p)
    return unique


def plan(files, *, dest: Path, prefix: str, slug: str, scan_stem: str = '', module_id: str = '') -> dict[Path, Path]:
    """Source → destination for one run. Labels that collide get the source folder's name; the whole run gets one
    ``_2`` / ``_3`` … suffix when any of its names is already taken in ``dest``."""
    labels: dict[Path, tuple[str, str]] = {}
    used: set[tuple[str, str]] = set()
    for p in files:
        label = result_label(p.stem, scan_stem=scan_stem, slug=slug, module_id=module_id)
        key = (label, p.suffix.lower())
        if key in used:
            label = '_'.join(x for x in (label, clean(p.parent.name, keep_case=False)) if x)
            key = (label, p.suffix.lower())
            n = 2
            while key in used:
                key = (f'{label}_{n}', p.suffix.lower())
                n += 1
            label = key[0]
        used.add(key)
        labels[p] = key
    n = 1
    while True:
        suffix = '' if n == 1 else f'_{n}'
        mapping = {p: Path(dest) / target_name(prefix, slug, label, ext, suffix) for p, (label, ext) in labels.items()}
        if not any(t.exists() for t in mapping.values()):
            return mapping
        n += 1


def publish(run_dir, registered=None, *, scan_path, module_id: str, script_name: str, work, formats=('svg',),
            short_name: str = '', multi_scan: bool = False) -> dict:
    """Publish one finished run; returns ``{'files': [...], 'folder': Path, 'moved': {old: new}}``.

    Figures not referenced by the run's manifests are moved (no second copy on disk); everything else is copied so
    tools reading the run folder later still find their inputs."""
    run_dir = Path(run_dir).resolve()
    dest = script_folder(work, script_name)
    slug = script_slug(module_id, short_name)
    scan_stem = Path(scan_path).stem
    prefix = (Path(work).name or scan_stem) if multi_scan else scan_stem
    files = choose(run_dir, registered, formats)
    if not files:
        _write_manifest(run_dir, dest, [])
        return {'files': [], 'folder': dest, 'moved': {}}
    dest.mkdir(parents=True, exist_ok=True)
    mapping = plan(files, dest=dest, prefix=prefix, slug=slug, scan_stem=scan_stem, module_id=module_id)
    referenced = _referenced(run_dir)
    moved: dict[str, str] = {}
    out: list[str] = []
    for src, target in mapping.items():
        if src.suffix.lower() in FIGURES and src.name not in referenced and src.is_relative_to(run_dir):
            shutil.move(str(src), str(target))
        else:
            shutil.copy2(src, target)
        moved[str(src)] = str(target)
        out.append(str(target))
    _write_manifest(run_dir, dest, out)
    return {'files': out, 'folder': dest, 'moved': moved}


def _write_manifest(run_dir: Path, dest: Path, files: list[str]):
    try:
        (Path(run_dir) / MANIFEST).write_text(json.dumps({'folder': str(dest), 'files': files}, indent=1) + '\n',
                                              encoding='utf-8')
    except OSError:
        pass


def published(run_dir) -> list[Path] | None:
    """The files a run published, ``None`` for runs made before 0.0.35."""
    manifest = Path(run_dir) / MANIFEST
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [Path(f) for f in data.get('files', []) if Path(f).is_file()]


def figures(files) -> list[Path]:
    """One entry per figure (SVG first, then PDF, then PNG), for the result preview."""
    best: dict[tuple, Path] = {}
    for p in map(Path, files):
        if p.suffix.lower() not in FIGURES:
            continue
        key = (p.parent, p.stem)
        if key not in best or FIGURES.index(p.suffix.lower()) < FIGURES.index(best[key].suffix.lower()):
            best[key] = p
    return list(best.values())


def find_previous(results_dir, scan_path, module_id: str, label: str, ext: str = '.json',
                  short_name: str = '', slugs: dict | None = None) -> Path | None:
    """The newest published result ``label`` of ``module_id`` for this scan, e.g. the lattice of a scan for the
    molecule placement. Looks in every script folder of ``results_dir``."""
    root = Path(results_dir) if results_dir else None
    if root is None or not root.is_dir():
        return None
    slug = script_slug(module_id, short_name or (slugs or {}).get(module_id, ''))
    stem = clean(Path(scan_path).stem)
    pattern = re.compile(re.escape(f'{stem}_{slug}_{label}') + r'(_\d+)?' + re.escape(ext) + '$')
    found = [p for p in root.glob('*/*' + ext) if pattern.fullmatch(p.name)]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None
