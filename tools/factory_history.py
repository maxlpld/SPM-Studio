#!/usr/bin/env python3
"""Record every version of every built-in script file ever released (v0.0.35).

    python tools/factory_history.py            # rewrites scripts/factory_history.json from the git history

SPM Studio updates a user's installed copy of a built-in script only when each of its files is one of these
released versions (never edited by the user). The release check (tests) verifies the current files are listed, so
run this after changing a built-in script and commit the JSON with it.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'scripts' / 'factory_history.json'


def digest(data: bytes) -> str:
    """SHA-256 of the file with Windows line endings made Unix ones (a git checkout on Windows changes them)."""
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def git(*args: str) -> bytes:
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout


def history() -> dict[str, dict[str, list[str]]]:
    table: dict[str, dict[str, set[str]]] = {}
    commits = git('log', '--format=%H', '--', 'scripts').decode().split()
    for commit in commits:
        for line in git('ls-tree', '-r', commit, '--', 'scripts').decode('utf8', 'replace').splitlines():
            meta, path = line.split('\t', 1)
            _mode, kind, blob = meta.split()
            parts = path.split('/')
            if kind != 'blob' or len(parts) < 3 or '__pycache__' in parts:
                continue
            module, rel = parts[1], '/'.join(parts[2:])
            table.setdefault(module, {}).setdefault(rel, set()).add(digest(git('cat-file', 'blob', blob)))
    # the working tree too, so the check passes before the commit is made
    for file in (ROOT / 'scripts').glob('*/**/*'):
        if file.is_file() and '__pycache__' not in file.parts:
            rel = file.relative_to(ROOT / 'scripts').parts
            table.setdefault(rel[0], {}).setdefault('/'.join(rel[1:]), set()).add(digest(file.read_bytes()))
    return {m: {f: sorted(v) for f, v in sorted(files.items())} for m, files in sorted(table.items())}


GUIDE_FILES = ('scripts/README.md', 'scripts/README_SCRIPT.md', 'customization/README_CUSTOMIZATION.md')


def guides() -> dict[str, list[str]]:
    """Every released version of the guides SPM Studio copies into the user's folders: an untouched old copy is
    replaced by the new one, an edited one is kept."""
    table: dict[str, set[str]] = {}
    paths = list(GUIDE_FILES) + [p.relative_to(ROOT).as_posix() for p in (ROOT / 'customization').glob('*/README.md')]
    for path in paths:
        for commit in git('log', '--format=%H', '--', path).decode().split():
            try:
                table.setdefault(path, set()).add(digest(git('show', f'{commit}:{path}')))
            except subprocess.CalledProcessError:
                continue
        if (ROOT / path).is_file():
            table.setdefault(path, set()).add(digest((ROOT / path).read_bytes()))
    return {k: sorted(v) for k, v in sorted(table.items())}


def main() -> int:
    data = {'format': 'spm-studio-factory-history', 'version': 1, 'modules': history(), 'guides': guides()}
    OUT.write_text(json.dumps(data, indent=0, sort_keys=True) + '\n', encoding='utf8')
    print(f'{OUT.relative_to(ROOT)}: {sum(len(v) for v in data["modules"].values())} files')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
