"""One git worktree per chat that changes a repository, so several agents work in parallel without touching
each other's files.

* ``<worktrees root>/<repo>/<chat-slug>`` on branch ``agent/<chat-slug>`` (root: ``~/github/.worktrees`` by
  default, setting ``worktrees_root``), created from the repository's current branch the first time the chat
  runs in that repository.
* A virtual environment per worktree (``.venv``) is created on demand (``ensure_venv``, or by local-ci).
* ``review`` commits what the agent left uncommitted, brings the base branch into the worktree (conflicts are
  given to the agent to resolve there), runs the CI command on that exact commit and returns the review card:
  diff, CI result, and the actions Merge (only when green) / Open PR / Keep working / Discard.
* ``merge`` fast-forwards the base branch to the green commit (the same commit that CI tested), then removes the
  worktree and the branch. Nothing is pushed: pushing stays the user's action (or a PR from the card).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path


MAX_DIFF = 400_000


def _git(cwd, *args, check=True, timeout=120) -> subprocess.CompletedProcess:
    r = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:500]}")
    return r


def slug(text: str, chat_id: str) -> str:
    base = re.sub(r'[^a-z0-9]+', '-', (text or 'chat').lower()).strip('-')[:40].strip('-') or 'chat'
    return f'{base}-{chat_id[-6:].lower()}'


def repo_of(folder) -> Path | None:
    """The top folder of the git repository containing ``folder`` (None if it is not in one)."""
    if not folder:
        return None
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        return None
    try:
        r = _git(folder, 'rev-parse', '--show-toplevel', check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def default_ci_command() -> list[str]:
    tool = Path.home() / 'github' / 'tools' / 'local-ci'
    if tool.is_file():
        return [sys.executable, str(tool), '--no-status']
    return []


class Worktrees:
    def __init__(self, engine):
        self.engine = engine

    @property
    def root(self) -> Path:
        return Path(self.engine.conf.get('worktrees_root') or Path.home() / 'github' / '.worktrees').expanduser()

    def enabled(self) -> bool:
        return bool(self.engine.conf.get('worktrees', True))

    # ---- create / find
    def info(self, chat_id: str) -> dict:
        chat = self.engine.store.get_chat(chat_id) or {}
        return dict(chat.get('worktree') or {})

    def ensure(self, chat_id: str, folder) -> dict:
        """The chat's worktree for the repository that contains ``folder`` (created when missing)."""
        current = self.info(chat_id)
        if current.get('path') and Path(current['path']).is_dir():
            return current
        repo = repo_of(folder)
        if repo is None or not self.enabled():
            return {}
        if self.root in repo.parents or repo == self.root:
            return {}                                    # already a worktree
        chat = self.engine.store.get_chat(chat_id) or {}
        name = slug(chat.get('title', ''), chat_id)
        path = self.root / repo.name / name
        branch = 'agent/' + name
        base = _git(repo, 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
        if base == 'HEAD':
            base = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
        path.parent.mkdir(parents=True, exist_ok=True)
        exists = _git(repo, 'rev-parse', '--verify', '--quiet', 'refs/heads/' + branch, check=False).returncode == 0
        if exists:
            _git(repo, 'worktree', 'add', str(path), branch)
        else:
            _git(repo, 'worktree', 'add', '-b', branch, str(path), base)
        self._exclude(path)
        info = {'repo': str(repo), 'path': str(path), 'branch': branch, 'base': base, 'created': time.time(),
                'state': 'working'}
        self._save(chat_id, info)
        return info

    @staticmethod
    def _exclude(path: Path):
        """Keep the venv out of git in this worktree (info/exclude of the main repository is shared)."""
        try:
            common = Path(_git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
            exclude = common / 'info' / 'exclude'
            exclude.parent.mkdir(parents=True, exist_ok=True)
            text = exclude.read_text(encoding='utf8') if exclude.is_file() else ''
            missing = [p for p in ('.venv/', '__pycache__/') if p not in text.split()]
            if missing:
                exclude.write_text(text.rstrip('\n') + ('\n' if text else '') + '\n'.join(missing) + '\n',
                                   encoding='utf8')
        except (OSError, RuntimeError):
            pass

    def _save(self, chat_id: str, info: dict):
        self.engine.store.set_meta(chat_id, worktree=info)
        self.engine.events.publish('worktree.changed', chat=chat_id, worktree=info)

    def ensure_venv(self, chat_id: str) -> str:
        info = self.info(chat_id)
        if not info.get('path'):
            raise ValueError('this chat has no worktree')
        venv = Path(info['path']) / '.venv'
        if not venv.is_dir():
            subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True, capture_output=True, timeout=300)
        return str(venv)

    # ---- review
    def review(self, chat_id: str, run_ci: bool = True) -> dict:
        info = self.info(chat_id)
        path = Path(info.get('path', ''))
        if not info or not path.is_dir():
            raise ValueError('this chat has no worktree')
        repo = Path(info['repo'])
        if _git(path, 'status', '--porcelain').stdout.strip():
            _git(path, 'add', '-A')
            title = (self.engine.store.get_chat(chat_id) or {}).get('title', 'chat')
            _git(path, 'commit', '-q', '-m', f'Agent Hub: {title[:60]}')
        conflicts = []
        merge = _git(path, 'merge', '--no-edit', info['base'], check=False)
        if merge.returncode != 0:
            conflicts = [line[3:] for line in _git(path, 'status', '--porcelain').stdout.splitlines()
                         if line[:2] in ('UU', 'AA', 'DU', 'UD', 'AU', 'UA', 'DD')]
            if not conflicts:
                raise RuntimeError('merging the base branch failed: ' + (merge.stderr or merge.stdout)[:300])
        sha = _git(path, 'rev-parse', 'HEAD').stdout.strip()
        base_sha = _git(repo, 'rev-parse', info['base']).stdout.strip()
        diff = _git(path, 'diff', f'{base_sha}...HEAD' if not conflicts else 'HEAD').stdout
        stat = _git(path, 'diff', '--stat', f'{base_sha}...HEAD').stdout.strip() if not conflicts else ''
        card = {'chat': chat_id, 'sha': sha, 'branch': info['branch'], 'base': info['base'], 'repo': repo.name,
                'path': str(path), 'diff': diff[:MAX_DIFF], 'truncated': len(diff) > MAX_DIFF, 'stat': stat,
                'conflicts': conflicts, 'ci': None, 'empty': not diff.strip() and not conflicts}
        if conflicts:
            info['state'] = 'conflict'
            self._save(chat_id, info)
            self.engine.events.publish('worktree.review', chat=chat_id, card=card)
            run = self.engine.run_for(chat_id)
            if not run.busy and run.state != 'queued':
                run.send('[Agent Hub] Merging the base branch into your worktree produced conflicts in: ' +
                         ', '.join(conflicts) + '. Resolve them in this worktree, then commit. The review runs again '
                         'afterwards.', (self.engine.store.get_chat(chat_id) or {}).get('backend', 'auto'),
                         kind='conflict')
            return card
        if run_ci:
            card['ci'] = self.run_ci(path, sha)
        info.update(state='review', reviewed_sha=sha, ci=card['ci'])
        self._save(chat_id, info)
        self.engine.events.publish('worktree.review', chat=chat_id, card=card)
        return card

    def run_ci(self, path: Path, sha: str) -> dict:
        command = self.engine.conf.get('ci_command') or default_ci_command()
        shell = isinstance(command, str)            # a command line: the system shell (cmd on Windows)
        if not command:
            return {'sha': sha, 'ok': False, 'ran': False, 'summary': 'No CI command is set up '
                    '(Settings › Worktrees › CI command).', 'log': ''}
        started = time.time()
        try:
            r = subprocess.run(command, cwd=str(path), capture_output=True, text=True, timeout=3600, shell=shell)
            out = (r.stdout + r.stderr)
            ok = r.returncode == 0
        except (OSError, subprocess.SubprocessError) as exc:
            ok, out = False, str(exc)
        last = [line for line in out.strip().splitlines() if line.strip()][-1:] or ['']
        return {'sha': sha, 'ok': ok, 'ran': True, 'summary': last[0][:300], 'log': out[-6000:],
                'seconds': round(time.time() - started, 1)}

    # ---- actions
    def merge(self, chat_id: str) -> dict:
        info = self.info(chat_id)
        path = Path(info.get('path', ''))
        if not info or not path.is_dir():
            raise ValueError('this chat has no worktree')
        sha = _git(path, 'rev-parse', 'HEAD').stdout.strip()
        ci = info.get('ci') or {}
        if not (ci.get('ok') and ci.get('sha') == sha and info.get('reviewed_sha') == sha):
            raise PermissionError('Merge needs a green CI result for the current commit: review again first.')
        repo = Path(info['repo'])
        if _git(repo, 'status', '--porcelain', '--untracked-files=no').stdout.strip():
            raise RuntimeError(f'{repo.name} has uncommitted changes: commit or stash them first.')
        current = _git(repo, 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
        if current != info['base']:
            raise RuntimeError(f"{repo.name} is on {current}, not on {info['base']}: switch back first.")
        r = _git(repo, 'merge', '--ff-only', sha, check=False)
        if r.returncode != 0:
            raise RuntimeError('the base branch moved since the review: review again. ' + r.stderr[:200])
        self._remove(info, force=False)
        info.update(state='merged', merged_sha=sha, path='')
        self._save(chat_id, info)
        return {'merged': sha, 'into': info['base'], 'repo': repo.name}

    def open_pr(self, chat_id: str) -> dict:
        """Push the branch and open a pull request with gh (the user's click on the card is the approval)."""
        info = self.info(chat_id)
        path = Path(info.get('path', ''))
        if not info or not path.is_dir():
            raise ValueError('this chat has no worktree')
        title = (self.engine.store.get_chat(chat_id) or {}).get('title', 'Agent Hub changes')
        _git(path, 'push', '-u', 'origin', info['branch'], timeout=300)
        r = subprocess.run(['gh', 'pr', 'create', '--head', info['branch'], '--base', info['base'], '--title', title,
                            '--body', 'Changes made in an Agent Hub chat (worktree review).'],
                           cwd=str(path), capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip()[:400])
        info.update(state='pr', pr=r.stdout.strip())
        self._save(chat_id, info)
        return {'url': r.stdout.strip()}

    def keep_working(self, chat_id: str) -> dict:
        info = self.info(chat_id)
        info['state'] = 'working'
        self._save(chat_id, info)
        return info

    def discard(self, chat_id: str) -> dict:
        info = self.info(chat_id)
        if not info:
            raise ValueError('this chat has no worktree')
        self._remove(info, force=True)
        info.update(state='discarded', path='')
        self._save(chat_id, info)
        return info

    def _remove(self, info: dict, force: bool):
        repo = Path(info['repo'])
        path = Path(info.get('path') or '')
        if path and path.is_dir():
            _git(repo, 'worktree', 'remove', '--force', str(path))
        _git(repo, 'worktree', 'prune', check=False)
        _git(repo, 'branch', '-D' if force else '-d', info['branch'], check=False)
        try:
            if path.parent.is_dir() and not any(path.parent.iterdir()):
                path.parent.rmdir()
        except OSError:
            pass

    def all(self) -> list[dict]:
        out = []
        for chat in self.engine.store.chats(archived=None):
            full = self.engine.store.get_chat(chat['id']) or {}
            if full.get('worktree'):
                out.append(dict(full['worktree'], chat=chat['id'], title=full.get('title', '')))
        return out

