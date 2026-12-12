#!/usr/bin/env python3
"""Download the newest Mona release that fits SPM Studio, verified (0.0.33).

    python tools/fetch_mona.py OUT_DIR             # agent_hub-<v>-py3-none-any.whl, agent_hub.pin.json, SHA256SUMS.txt,
                                                   # install-desktop.sh (v0.0.36: Mona's own app installer)
    python tools/fetch_mona.py OUT_DIR --pip       # and install the wheel into this Python (the test suite uses it)

The release workflow puts these three files in the ``mona/`` folder of the "with Mona" download, whose installer
installs the standalone Mona app from them without the network (v0.0.36: Mona is its own app, linked with SPM Studio). Mona's code is never copied into this repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from spm_studio.assistant import mona_module  # noqa: E402


def fetch(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rel = None
    needs = mona_module.LINK_NEEDS        # v0.0.36: a Mona that links with SPM Studio (falls back while none is out)
    for attempt in range(5):          # v0.0.35: a busy runner can hit GitHub's rate limit for a moment
        try:
            rel = mona_module.latest_release(needs=needs)
            break
        except mona_module.MonaError as exc:
            if 'no mona release' in str(exc).lower() and needs != mona_module.NEEDS:
                print(f'No Mona release with host contract {needs} yet: taking the newest that fits '
                      f'{mona_module.NEEDS}.', flush=True)
                needs = mona_module.NEEDS
                continue
            if attempt >= 3 or 'rate limit' not in str(exc).lower():
                raise
            print(f'{exc} Retrying in {30 * (attempt + 1)} s.', flush=True)
            time.sleep(30 * (attempt + 1))
    wheel = out / rel['wheel']
    wheel.write_bytes(mona_module._get(rel['wheel_url'], timeout=300))
    sums = mona_module._get(rel['sums_url'], timeout=30).decode('utf8', 'replace')
    expected = mona_module._expected_sha(sums, wheel.name)
    got = hashlib.sha256(wheel.read_bytes()).hexdigest()
    if not expected or got != expected or (rel['pin'].get('wheel_sha256') and rel['pin']['wheel_sha256'] != got):
        wheel.unlink(missing_ok=True)
        raise SystemExit(f'{wheel.name}: checksum mismatch, nothing kept')
    (out / 'agent_hub.pin.json').write_text(json.dumps(rel['pin'], indent=1) + '\n', encoding='utf8')
    (out / 'SHA256SUMS.txt').write_text(f'{got}  {wheel.name}\n', encoding='utf8')
    if rel.get('script_url'):                       # Mona's desktop installer, used with --wheel (no network)
        (out / 'install-desktop.sh').write_bytes(mona_module._get(rel['script_url'], timeout=60))
    return {'version': rel['version'], 'tag': rel['tag'], 'wheel': str(wheel)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('out')
    parser.add_argument('--pip', action='store_true', help='also install the wheel into this Python')
    args = parser.parse_args(argv)
    got = fetch(Path(args.out))
    print(f"Mona {got['version']} ({got['tag']}): {got['wheel']}")
    if args.pip:
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', got['wheel']], check=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
