#!/usr/bin/env python3
"""Update the Agent Hub bundled in SPM Studio to a published release, verified, tested, then committed.

    python tools/update_agent_hub.py v0.4.0                 # fetch, verify, update the pin, CI, commit if green
    python tools/update_agent_hub.py v0.4.0 --no-commit     # stop after CI (changes left in the working tree)
    python tools/update_agent_hub.py v0.4.0 --skip-ci       # bundle only (the follow-agent-hub workflow tests)

1. Fetch the release's wheel, ``agent_hub.pin.json`` and ``SHA256SUMS.txt`` (``gh release download``, or the
   public download URL when gh is not available).
2. Verify: the wheel's SHA-256 against the checksum file and the release pin, then the SHA-256 of the package
   tree inside the wheel against the pin's ``tree_sha256`` (the web interface's built ``web/dist`` is left out:
   SPM Studio serves ``web/src``).
3. Replace ``src/agent_hub`` and write ``src/spm_studio/assistant/agent_hub.pin.json``.
4. Run SPM Studio's local CI (``~/github/tools/local-ci``; without it: ``python -m pytest -q``).
5. Commit only when it is green; otherwise the changes stay uncommitted for inspection and the exit code is 1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import vendor_agent_hub as vendor  # noqa: E402

LOCAL_CI = Path.home() / 'github' / 'tools' / 'local-ci'


def fetch(tag: str, repo: str, into: Path) -> dict:
    patterns = ['agent_hub-*.whl', 'agent_hub.pin.json', 'SHA256SUMS.txt']
    if shutil.which('gh'):
        cmd = ['gh', 'release', 'download', tag, '-R', repo, '-D', str(into), '--clobber']
        for p in patterns:
            cmd += ['-p', p]
        subprocess.run(cmd, check=True)
    else:
        base = f'https://github.com/{repo}/releases/download/{tag}/'
        for name in ('agent_hub.pin.json', 'SHA256SUMS.txt'):
            urllib.request.urlretrieve(base + name, into / name)
        pin = json.loads((into / 'agent_hub.pin.json').read_text())
        urllib.request.urlretrieve(base + pin['wheel'], into / pin['wheel'])
    pin = json.loads((into / 'agent_hub.pin.json').read_text(encoding='utf8'))
    wheel = into / pin['wheel']
    if not wheel.is_file():
        raise SystemExit(f'{pin["wheel"]} is not in the release')
    return {'pin': pin, 'wheel': wheel, 'sums': (into / 'SHA256SUMS.txt').read_text(encoding='utf8')}


def verify(got: dict, into: Path) -> Path:
    pin, wheel = got['pin'], got['wheel']
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    listed = {line.split()[1]: line.split()[0] for line in got['sums'].splitlines() if len(line.split()) == 2}
    if listed.get(wheel.name) != digest:
        raise SystemExit(f'{wheel.name}: SHA-256 does not match SHA256SUMS.txt — not installing')
    if pin.get('wheel_sha256') != digest:
        raise SystemExit(f'{wheel.name}: SHA-256 does not match the release pin — not installing')
    tree = into / 'tree'
    with zipfile.ZipFile(wheel) as z:
        for info in z.infolist():
            name = info.filename
            if not name.startswith('agent_hub/') or name.startswith('agent_hub/web/dist/') or name.endswith('/'):
                continue
            target = tree / name
            if tree.resolve() not in target.resolve().parents:
                raise SystemExit('unsafe path in the wheel: ' + name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
    package = tree / 'agent_hub'
    actual = vendor.tree_sha256(package)
    if actual != pin['tree_sha256']:
        raise SystemExit(f'package tree {actual} differs from the pin {pin["tree_sha256"]} — not installing')
    return package


def install(package: Path, got: dict, tag: str, repo: str) -> dict:
    if vendor.TARGET.exists():
        shutil.rmtree(vendor.TARGET)
    shutil.copytree(package, vendor.TARGET, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    pin = got['pin']
    spm_pin = {'package': 'agent-hub', 'version': pin['version'], 'contract': pin['contract'], 'commit': pin['commit'],
               'tree_sha256': pin['tree_sha256'], 'wheel_sha256': pin['wheel_sha256'], 'release': f'{repo}@{tag}'}
    vendor.PIN.write_text(json.dumps(spm_pin, indent=1) + '\n', encoding='utf8')
    return spm_pin


def run_ci(allow_dirty: bool) -> bool:
    if LOCAL_CI.is_file():
        cmd = [sys.executable, str(LOCAL_CI), str(ROOT), '--no-status'] + (['--allow-dirty'] if allow_dirty else [])
    else:
        cmd = [sys.executable, '-m', 'pytest', '-q']
    print('$', ' '.join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT).returncode == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('tag', help='release tag, e.g. v0.4.0')
    ap.add_argument('--repo', default='maxlpld/Agent-Hub')
    ap.add_argument('--no-commit', action='store_true')
    ap.add_argument('--skip-ci', action='store_true',
                    help='only fetch, verify and bundle (the follow-agent-hub workflow runs the tests itself)')
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix='agent-hub-update-') as tmp:
        tmp = Path(tmp)
        got = fetch(args.tag, args.repo, tmp)
        package = verify(got, tmp)
        pin = install(package, got, args.tag, args.repo)
    print(f"verified and installed Agent Hub {pin['version']} ({pin['commit'][:10]}, tree {pin['tree_sha256'][:12]})")
    if not vendor.check():
        return 1
    if args.skip_ci:
        print('bundled; tests skipped (--skip-ci), nothing committed.')
        return 0
    if not run_ci(allow_dirty=True):
        print('CI is red: nothing committed (the changes are left in the working tree).', file=sys.stderr)
        return 1
    if args.no_commit:
        print('CI green; not committed (--no-commit).')
        return 0
    subprocess.run(['git', '-C', str(ROOT), 'add', '-A', 'src/agent_hub', str(vendor.PIN.relative_to(ROOT))], check=True)
    message = (f"Agent Hub {pin['version']} (release {args.tag}, verified by hash)\n\n"
               f"Bundled from {args.repo} {args.tag}: wheel SHA-256 {pin['wheel_sha256']}, package tree "
               f"{pin['tree_sha256']}, commit {pin['commit']}. Local CI was green before this commit.")
    subprocess.run(['git', '-C', str(ROOT), 'commit', '-q', '-m', message], check=True)
    print('committed; recording the green run for this exact commit')
    return 0 if run_ci(allow_dirty=False) else 1


if __name__ == '__main__':
    sys.exit(main())
