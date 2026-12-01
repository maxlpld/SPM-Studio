"""Understand whatever a user pastes into "Add a skill" (Qt-free; nothing is ever executed).

Accepted, as copied from a skills website or a README:

* a GitHub address: a repository, a sub-folder (``…/tree/<ref>/<folder>``), a ``SKILL.md`` page
  (``…/blob/<ref>/<folder>/SKILL.md``) or its raw file (``raw.githubusercontent.com/…``);
* ``owner/repo`` (optionally ``owner/repo/folder``, ``owner/repo@skill`` or ``owner/repo#ref``);
* an install command: ``npx skills add <repo> [--skill name …]`` (also ``npx skills@latest``, ``pnpm dlx``,
  ``bunx``, ``yarn dlx``, ``-s name``, ``--skill=name``, ``--all``), ``/plugin marketplace add owner/repo``,
  ``claude plugin marketplace add owner/repo``. The command is only *read*: Agent Hub does the same install itself
  (fetch, show the preview card, install after you confirm). No pasted command is ever run;
* the text of a ``SKILL.md`` (front matter with a ``name``);
* any other git URL, a local folder, or a ``.zip`` / ``.skill`` file.

``parse(text)`` returns ``{'kind', 'source', 'skills', 'ref', 'subdir', 'command', 'text'}`` or raises ValueError
with a sentence the user can act on.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

OWNER_REPO = re.compile(r'^([A-Za-z0-9][\w.-]*)/([\w.-]+?)(?:\.git)?(?:/([\w./-]+?))?/?(?:@([\w.:-]+))?(?:#([\w./-]+))?$')
GH_TREE = re.compile(r'^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?'
                     r'(?:/(tree|blob)/([^/\s]+)(?:/([^\s?#]*?))?)?/?(?:[?#].*)?$')
GH_RAW = re.compile(r'^https?://raw\.githubusercontent\.com/([\w.-]+)/([\w.-]+)/([^/\s]+)/([^\s?#]+)$')
RUNNERS = {'npx', 'pnpx', 'bunx'}
TWO_WORD_RUNNERS = {('pnpm', 'dlx'), ('yarn', 'dlx'), ('npm', 'exec'), ('pnpm', 'exec'), ('bun', 'x')}
KNOWN_COMMANDS = 'npx skills add …, /plugin marketplace add …'


def _github(owner: str, repo: str, ref: str = '', subdir: str = '') -> str:
    url = f'https://github.com/{owner}/{repo}'
    if ref or subdir:
        url += f'/tree/{ref or "HEAD"}' + (f'/{subdir.strip("/")}' if subdir.strip('/') else '')
    return url


def _from_github_url(url: str) -> dict | None:
    m = GH_RAW.match(url)
    if m:
        owner, repo, ref, path = m.groups()
        folder = path.rsplit('/', 1)[0] if path.lower().endswith('skill.md') and '/' in path else (
            '' if path.lower().endswith('skill.md') else path)
        return {'owner': owner, 'repo': repo, 'ref': ref, 'subdir': folder}
    m = GH_TREE.match(url)
    if not m:
        return None
    owner, repo, kind, ref, path = m.groups()
    path = (path or '').strip('/')
    if kind == 'blob' and path:                      # a file page: its folder (SKILL.md or any file of the skill)
        path = path.rsplit('/', 1)[0] if '/' in path else ''
    return {'owner': owner, 'repo': repo, 'ref': ref or '', 'subdir': path}


def _repo_spec(spec: str) -> dict | None:
    """A repository given in a command or on its own: a GitHub URL, ``owner/repo[...]`` or another git URL."""
    spec = spec.strip().strip('"\'')
    if not spec:
        return None
    if spec.startswith(('http://', 'https://')):
        gh = _from_github_url(spec)
        if gh:
            return gh
        return {'url': spec}
    if spec.startswith(('git@', 'ssh://', 'git://')):
        return {'url': spec}
    m = OWNER_REPO.match(spec)
    if m and not spec.startswith(('.', '/', '~')):
        owner, repo, sub, skill, ref = m.groups()
        return {'owner': owner, 'repo': repo, 'subdir': sub or '', 'ref': ref or '', 'skill': skill or ''}
    return None


def _result(spec: dict, skills: list[str] | None = None, command: str = '') -> dict:
    skills = [s for s in (skills or []) if s]
    if spec.get('skill'):
        skills.append(spec['skill'])
    if 'url' in spec:
        return {'kind': 'git', 'source': spec['url'], 'skills': skills, 'ref': '', 'subdir': '', 'command': command,
                'text': ''}
    return {'kind': 'github', 'source': _github(spec['owner'], spec['repo'], spec.get('ref', ''),
                                                 spec.get('subdir', '')),
            'repo': f"{spec['owner']}/{spec['repo']}", 'skills': skills, 'ref': spec.get('ref', ''),
            'subdir': spec.get('subdir', ''), 'command': command, 'text': ''}


def _command(words: list[str]) -> dict | None:
    """The install a known command would do, or None when ``words`` is not a skills command."""
    low = [w.lower() for w in words]
    i = 0
    if low and low[0].lstrip('/') == 'plugin' or low[:2] == ['claude', 'plugin']:
        i = 1 if low[0].lstrip('/') == 'plugin' else 2
        rest, lrest = words[i:], low[i:]
        if lrest[:2] == ['marketplace', 'add'] and len(rest) > 2:
            spec = _repo_spec(rest[2])
            if spec:
                return _result(spec, command='plugin marketplace add')
        if lrest[:1] == ['install'] and len(rest) > 1 and '@' in rest[1]:
            raise ValueError('"/plugin install name@marketplace" needs the marketplace\'s address. Paste the '
                             '"/plugin marketplace add owner/repo" line (or the GitHub address) instead.')
        return None
    if low and low[0] in RUNNERS:
        i = 1
    elif tuple(low[:2]) in TWO_WORD_RUNNERS:
        i = 2
    while i < len(low) and low[i].startswith('-'):    # npx -y skills add …
        i += 1
    if i >= len(low):
        return None
    tool = low[i].split('@', 1)[0] if not low[i].startswith('@') else low[i]
    if tool not in ('skills', 'add-skill', '@vercel/skills') and not tool.endswith('/skills'):
        return None
    args, largs = words[i + 1:], low[i + 1:]
    if tool == 'add-skill':
        args, largs = ['add'] + args, ['add'] + largs
    if not largs or largs[0] not in ('add', 'install', 'i'):
        raise ValueError('Only "skills add" can be done from here. Paste the GitHub address of the skill instead.')
    repo, skills = '', []
    j = 1
    while j < len(args):
        a, la = args[j], largs[j]
        if la in ('--skill', '-s') and j + 1 < len(args):
            skills += [s for s in re.split(r'[,\s]+', args[j + 1]) if s]
            j += 2
            continue
        if la.startswith('--skill='):
            skills += [s for s in re.split(r'[,\s]+', a.split('=', 1)[1]) if s]
        elif la.startswith('-'):
            if la in ('--agent', '-a', '--dir', '--path') and j + 1 < len(args):
                j += 1                                  # an option with a value we do not need
        elif not repo:
            repo = a
        j += 1
    spec = _repo_spec(repo) if repo else None
    if spec is None:
        raise ValueError('The command names no repository. Expected e.g. "npx skills add owner/repo".')
    return _result(spec, skills, command='skills add')


def parse(text: str) -> dict:
    raw = str(text or '').strip()
    if not raw:
        raise ValueError('Paste a GitHub address, owner/repo, an install command or the text of a SKILL.md.')
    if raw.startswith('---') and re.search(r'(?im)^name\s*:', raw.split('---', 2)[1] if raw.count('---') >= 2 else raw):
        return {'kind': 'text', 'source': 'pasted SKILL.md', 'skills': [], 'ref': '', 'subdir': '', 'command': '',
                'text': raw}
    first = raw.splitlines()[0].strip()
    line = re.sub(r'^\s*(?:\$|>|%)\s+', '', first)     # a shell prompt copied with the command
    try:
        words = shlex.split(line, posix=True)
    except ValueError:
        words = line.split()
    if len(words) > 1:
        found = _command(words)
        if found:
            return found
        raise ValueError(f'This command is not a skill install Agent Hub knows ({KNOWN_COMMANDS}). Commands are '
                         'never run as they are: paste the GitHub address of the skill instead.')
    spec = _repo_spec(line)
    if spec:
        return _result(spec)
    path = Path(line).expanduser()
    if path.suffix.lower() in ('.zip', '.skill') or path.exists():
        if not path.exists():
            raise ValueError(f'No such file: {line}')
        return {'kind': 'zip' if path.is_file() else 'folder', 'source': str(path), 'skills': [], 'ref': '',
                'subdir': '', 'command': '', 'text': ''}
    raise ValueError('Not recognised. Paste a GitHub address (repository, folder or SKILL.md), owner/repo, an '
                     '"npx skills add …" command or the text of a SKILL.md.')
