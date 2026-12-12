"""The twelve lessons of the basics tour, on the real KBr scans and the real controls of SPM Studio.

Each step names a target control (resolved on the live main window), what the user is expected to do, and a
check that reads the *real* state of the application (opened scan, selected channel, files written …). A step
with an expected action is finished only when its check is true or when the user presses **Skip step**; the
tutorial never clicks, types or changes data on the user's behalf.

The module is Qt-free: checks only call methods of the objects they are given, so they can be tested with
simple stand-ins.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import dataset


@dataclass
class Context:
    """What a step can read: the main window, a scratch dict filled at step setup, and helpers."""
    window: object
    memo: dict = field(default_factory=dict)
    started: float = field(default_factory=time.time)
    visible_window_types: Callable[[], set] = lambda: set()


@dataclass
class Step:
    id: str
    title: str
    text: str
    target: str = ''                     # attribute path on the main window, e.g. 'inspector.channel'
    action: str = ''                     # what the user has to do ('' = reading only, Next is enough)
    check: Callable[[Context], bool] | None = None
    setup: Callable[[Context], None] | None = None
    button: tuple[str, str] | None = None   # (label, main-window method) offered in the callout


def resolve(window, target: str):
    """``'inspector.channel'`` → the widget, or ``None`` when it does not exist (any more)."""
    obj = window
    for part in [p for p in target.split('.') if p]:
        obj = getattr(obj, part, None)
        if obj is None:
            return None
    return obj


# ------------------------------------------------------------------ helpers reading the real state
def scan_name(window) -> str:
    scan = getattr(window, 'scan', None)
    return Path(str(getattr(scan, 'path', ''))).name if scan is not None else ''


def listed_tutorial_files(window) -> set[str]:
    return {Path(p).name for p in getattr(window, '_source_paths', [])} & set(dataset.FILES)


def channel_and_trace(window) -> tuple[str, str]:
    inspector = getattr(window, 'inspector', None)
    try:
        return inspector.channel.currentText(), str(inspector.trace.currentData() or inspector.trace.currentText())
    except AttributeError:
        return '', ''


def counter(window, name: str) -> int:
    return int(getattr(window, 'tutorial_counters', {}).get(name, 0))


def module_id(window) -> str:
    module = getattr(getattr(window, 'module_panel', None), 'module', None)
    return str(getattr(module, 'id', '') or '')


def new_files(folder, since: float, pattern: str = '*') -> list[Path]:
    try:
        folder = Path(folder)
        found = [p for p in folder.glob(pattern) if p.is_file() and p.stat().st_mtime >= since - 1]
        found += [p for p in folder.glob('*/' + pattern) if p.is_file() and p.stat().st_mtime >= since - 1]
        return found
    except OSError:
        return []


def profile_files(since: float) -> list[Path]:
    try:
        from spm_studio.core import library
        folder = library.kind_dir('profiles')
    except Exception:
        return []
    return [p for p in new_files(folder, since, '*.json') if 'tutorial' in p.stem.lower()]


def assistant_open(window) -> bool:
    dock = getattr(window, 'ai_dock', None)
    try:
        return bool(dock.is_open())
    except AttributeError:
        return False


# ------------------------------------------------------------------ the course
def _memo_selection(ctx: Context):
    ctx.memo['selection'] = channel_and_trace(ctx.window)


def _memo_counter(name):
    def setup(ctx: Context):
        ctx.memo[name] = counter(ctx.window, name)
    return setup


def _memo_module(ctx: Context):
    ctx.memo['module'] = module_id(ctx.window)


def _z_and_trace_changed(ctx: Context) -> bool:
    channel, trace = channel_and_trace(ctx.window)
    first = ctx.memo.get('selection', ('', ''))
    try:
        single_trace = ctx.window.inspector.trace.count() <= 1
    except AttributeError:
        single_trace = False
    return channel == 'Z' and scan_name(ctx.window) == dataset.MAIN and (trace != first[1] or single_trace)


def basics() -> list[Step]:
    # v0.0.35: one or two short sentences per step; the controls do the explaining
    return [
        Step('welcome', 'Welcome',
             'Files and tools on the left, the scan in the middle, its settings on the right. '
             'This tour uses three KBr scans and works offline.',
             target='browser'),
        Step('dataset', 'Open the tutorial scans',
             'Copies the three KBr scans to a tutorial folder and lists them. The originals are not touched.',
             target='folder_button', action='Open the tutorial folder',
             check=lambda c: len(listed_tutorial_files(c.window)) == 3,
             button=('Open the KBr tutorial folder', 'open_tutorial_scans')),
        Step('import', 'Open a scan',
             f'Click {dataset.MAIN} in the list.',
             target='browser.files', action='Open 20261119-KBr001_008',
             check=lambda c: scan_name(c.window) == dataset.MAIN),
        Step('channel', 'Channel and trace',
             'Choose Z, then switch between forward and backward.',
             target='inspector.channel', action='Choose Z and change the trace',
             check=_z_and_trace_changed, setup=_memo_selection),
        Step('profile', 'Apply a profile',
             'A profile sets processing and colours in one click. Pick one at the top and press Apply. '
             'The data file is never changed.',
             target='profile_combo', action='Apply a profile to this scan',
             check=lambda c: counter(c.window, 'profile_applied') > c.memo.get('profile_applied', 0),
             setup=_memo_counter('profile_applied')),
        Step('library', 'Make your own profile',
             'Settings › Library › Profiles: select one, press Duplicate… and name the copy “tutorial”.',
             target='settings_button', action='Duplicate a profile as …tutorial…',
             check=lambda c: bool(profile_files(c.started))),
        Step('compare', 'Compare two scans',
             f'Open {dataset.UP_SCAN}: same area, scanned upwards.',
             target='browser.files', action='Open 20261119-KBr001_009',
             check=lambda c: scan_name(c.window) == dataset.UP_SCAN),
        Step('incomplete', 'An unfinished scan',
             f'Open {dataset.INCOMPLETE} and look at Z: the last lines were not measured and stay empty. '
             '“Auto-crop incomplete” crops them away.',
             target='browser.files', action='Open 20261119-KBr001_015 and show Z',
             check=lambda c: scan_name(c.window) == dataset.INCOMPLETE and channel_and_trace(c.window)[0] == 'Z'),
        Step('tool', 'Run a script',
             'Open Tools on the left and pick a script, e.g. Flake island height. Its options and Run appear on the '
             'right; results go to Script results in your folder.',
             target='browser.tools', action='Select a tool',
             check=lambda c: bool(module_id(c.window)) and module_id(c.window) != c.memo.get('module'),
             setup=_memo_module),
        Step('guides', 'The guides',
             'Every folder has a README that says how to build its files. Settings › Library › Guide opens it.',
             target='settings_button', action='Open a guide',
             check=lambda c: 'GuideDialog' in c.visible_window_types()),
        Step('assistant', 'Mona (optional)',
             'Opens Mona, the AI assistant app. It works with SPM Studio: it sees your scripts and results, also '
             'from your phone. Nothing is sent anywhere until you connect a model.',
             target='ai_toolbar_button', action='Open Mona',
             check=lambda c: assistant_open(c.window) or counter(c.window, 'mona') > c.memo.get('mona', 0),
             setup=_memo_counter('mona')),
        Step('export', 'Export a figure',
             'Press Export… and save the scan as SVG, PDF or PNG.',
             target='export_tool', action='Export the displayed scan',
             check=lambda c: bool(new_files(getattr(c.window, 'last_export_dir', ''), c.started))
                             or counter(c.window, 'export') > c.memo.get('export', 0),
             setup=_memo_counter('export')),
    ]
