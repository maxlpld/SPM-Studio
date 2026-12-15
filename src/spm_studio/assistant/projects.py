"""The built-in projects, and what an AI is told when it answers in a project (Qt-free).

Two projects are always there, so that someone who has just connected an AI can open one, start a chat and say
what they want — the AI is told where the files go, how they must be built and how to check them:

* **Scripts** — the folder of SPM Studio's analysis scripts (the Tools list). Its ``README.md`` is the complete
  guide for building or adapting a script.
* **Personalisation** — themes, colour maps, profiles, export profiles, plot styles, shortcuts; every sub-folder
  has its own ``README.md``.

An agent signed in with the browser works in the project's folder with its own file tools: it reads the guides
itself. An AI connected by API cannot open files: the guide is given to it with the conversation, and a file it
writes as a ``file:`` block is saved after the user's click.
"""
from __future__ import annotations

import re
from pathlib import Path

BUILTIN = [
    {'id': 'scripts', 'name': 'Scripts', 'folder': '@scripts', 'color': '#4C8DF6',
     'instructions': 'Analysis scripts of SPM Studio (the Tools list). Create a new script or adapt an existing '
                     'one, following the guide of the folder.'},
    {'id': 'personalisation', 'name': 'Personalisation', 'folder': '@personalisation', 'color': '#3BB273',
     'instructions': 'Personalisation files of SPM Studio: themes, colour maps, profiles, export profiles, plot '
                     'styles and keyboard shortcuts. Follow the guide of each sub-folder.'},
]
MAX_GUIDE = 60_000
FILE_BLOCK = re.compile(r'```[ \t]*file:[ \t]*([^\n`]+?)[ \t]*\n(.*?)\n```', re.S)


def folder_of(project: dict | None) -> Path | None:
    """The folder a project works in (None: a project without files)."""
    raw = str((project or {}).get('folder') or '').strip()
    if not raw:
        return None
    from spm_studio.core import paths
    if raw == '@scripts':
        return Path(paths.scripts_dir())
    if raw == '@personalisation':
        return Path(paths.customization_dir())
    folder = Path(raw).expanduser()
    return folder if folder.is_dir() else None


def workspace_for(project: dict | None) -> Path:
    """Where an agent runs for a chat of this project: the project's folder, else a private empty one."""
    folder = folder_of(project)
    if folder is not None:
        return folder
    from .paths import data_dir
    plain = data_dir() / 'workspace'
    plain.mkdir(parents=True, exist_ok=True)
    return plain


def guide_of(folder: Path) -> Path | None:
    try:
        from spm_studio.core import paths
        try:
            paths.ensure_guides()
        except OSError:
            pass
        return paths.guide_for(folder)
    except Exception:
        return None


def _listing(folder: Path, limit: int = 60) -> str:
    try:
        names = sorted(p.name + ('/' if p.is_dir() else '') for p in folder.iterdir() if not p.name.startswith('.'))
    except OSError:
        return ''
    more = f' … and {len(names) - limit} more' if len(names) > limit else ''
    return ', '.join(names[:limit]) + more


def instructions(project: dict | None, tools: bool, account_label: str = '') -> str:
    """What the AI is told before the conversation (plain text, English)."""
    from spm_studio.core import paths
    scripts, custom = Path(paths.scripts_dir()), Path(paths.customization_dir())
    lines = ['# You are the AI assistant inside SPM Studio',
             '',
             'SPM Studio is a desktop application for the analysis of scanning-probe-microscopy data (STM, AFM, '
             'KPFM): opening scans, processing and displaying images, exporting figures, and running analysis '
             'scripts. The user talks to you in its AI panel' + (f' (connected: {account_label})' if account_label
                                                                else '') + '.',
             'Answer in the language of the user. Be concrete and brief. Never invent a file, an option or a '
             'result: say what you do not know.',
             '',
             '## Where SPM Studio keeps what can be built or changed',
             f'- Analysis scripts (the Tools list): `{scripts}` — one sub-folder per script (`module.json` + '
             '`module.py` + `README.md`). The complete guide is `README.md` in that folder.',
             f'- Personalisation: `{custom}` — sub-folders `themes`, `colormaps`, `profiles`, `export_presets`, '
             '`plot_styles`, `figure_presets`, `shortcuts`; each has its own `README.md` guide.',
             '- SPM Studio reads these folders again by itself: a new or changed script is in the Tools list within '
             'a few seconds, without a restart.',
             '- Results of a script run go to `<work folder>/Script results/<Script name>/` (the work folder is the '
             'open project folder, else the folder of the scan). Never write results anywhere else.']
    folder = folder_of(project)
    if project:
        lines += ['', f'## This chat is in the project “{project.get("name", "")}”']
        if project.get('instructions'):
            lines.append(str(project['instructions']).strip())
        if folder is not None:
            lines.append(f'Project folder: `{folder}`')
            listed = _listing(folder)
            if listed:
                lines.append('It holds now: ' + listed)
    guide = guide_of(folder) if folder is not None else None
    if tools:
        lines += ['', '## How to work',
                  'You have file tools in the project folder. Before you create or change anything in a folder, read '
                  'its guide (`README.md`) completely, every time: it states the layout, the required keys, a full '
                  'example and the checks to run. Build the files exactly as the guide says, run its checks, fix '
                  'what they report, then tell the user where the file is and how to select it in SPM Studio.'
                  + (f' The guide of this project: `{guide}`.' if guide else ''),
                  'To adapt an existing script, copy its folder and change `id`, `name` and `version` in the copy, '
                  'unless the user asks to patch it in place. Keep every change as small as the request.']
    else:
        lines += ['', '## How to work',
                  'You cannot open or write files yourself. When a file must be created or changed, write it '
                  'completely in a block of this exact form, one block per file (path relative to the project '
                  'folder, forward slashes):',
                  '', '```file:my_script/module.py', '<the complete content of the file>', '```', '',
                  'SPM Studio shows a button under your answer; the files are saved when the user clicks it. '
                  'Always give whole files, never fragments or "the rest is unchanged". If you need to see an '
                  'existing file first, ask the user to attach it.']
        if guide is not None:
            try:
                text = guide.read_text(encoding='utf8', errors='replace')
            except OSError:
                text = ''
            if text:
                lines += ['', f'## The guide of this project ({guide.name}) — follow it exactly', '',
                          text[:MAX_GUIDE]]
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- files an AI wrote in its answer
def file_blocks(reply: str) -> list[tuple[str, str]]:
    """``[(relative path, content)]`` of the ``file:`` blocks of an answer (last version of each path)."""
    found = {}
    for raw, content in FILE_BLOCK.findall(reply or ''):
        path = raw.strip().strip('`"\'').replace('\\', '/')
        if path and len(path) < 200:
            found[path] = content
    return list(found.items())


def safe_target(folder: Path, relative: str) -> Path | None:
    """The file ``relative`` names inside ``folder``, or None when it would leave it."""
    rel = Path(relative)
    if rel.is_absolute() or any(part in ('..', '') for part in rel.parts) or not rel.parts:
        return None
    if any(part.startswith('.') for part in rel.parts) or re.search(r'[<>:"|?*\x00-\x1f]', relative):
        return None
    try:
        target = (folder / rel).resolve()
        root = folder.resolve()
    except OSError:
        return None
    return target if root in target.parents else None


def save_files(folder: Path, files: list[tuple[str, str]]) -> tuple[list[Path], list[str]]:
    """Writes the files (an existing file is first copied to ``<name>.bak``). ``(written, refused)``."""
    from .store import _atomic  # noqa: F401  (same atomic replace as chats)
    from .agents.security import replace_file
    import os
    import tempfile
    written, refused = [], []
    for relative, content in files:
        target = safe_target(folder, relative)
        if target is None:
            refused.append(relative)
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file():
                backup = target.with_name(target.name + '.bak')
                backup.write_bytes(target.read_bytes())
            fd, temp = tempfile.mkstemp(prefix='.' + target.name, dir=str(target.parent))
            with os.fdopen(fd, 'w', encoding='utf8', newline='\n') as handle:
                handle.write(content if content.endswith('\n') else content + '\n')
            replace_file(temp, target)
            written.append(target)
        except OSError:
            refused.append(relative)
    return written, refused
