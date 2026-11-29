""""Test connection": what the engine sees about itself, Tailscale and the agents (shown in the server guide)."""
from __future__ import annotations

import json
import shutil
import subprocess

from .. import __version__


def _run(args, timeout=8) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)


def tailscale() -> dict:
    exe = shutil.which('tailscale')
    if not exe:
        return {'installed': False, 'hint': 'Install Tailscale on this machine and run: sudo tailscale up'}
    code, out = _run([exe, 'status', '--json'])
    info = {'installed': True}
    if code == 0:
        try:
            data = json.loads(out)
            self_ = data.get('Self') or {}
            info.update(running=data.get('BackendState') == 'Running', name=str(self_.get('DNSName', '')).rstrip('.'))
        except ValueError:
            info['running'] = False
    else:
        info.update(running=False, hint='Tailscale is installed but not connected: sudo tailscale up')
    code, out = _run([exe, 'serve', 'status'])
    info['serve'] = out[:600] if code == 0 else ''
    info['serving'] = code == 0 and 'http://127.0.0.1' in out
    info['funnel'] = 'Funnel on' in out or 'funnel on' in out.lower()
    return info


def report(server) -> dict:
    engine = server.engine
    checks = []

    def check(name, ok, text, fix=''):
        checks.append({'name': name, 'ok': bool(ok), 'text': text, 'fix': fix})
    local_only = server.host in ('127.0.0.1', '::1', 'localhost')
    check('Engine', True, f'Agent Hub {__version__} answering on {server.url}')
    check('Not exposed to the internet', local_only,
          'Listening on this computer only (127.0.0.1)' if local_only else f'Listening on {server.host}',
          '' if local_only else 'Settings › Server › Listen on this computer only')
    ts = tailscale()
    check('Tailscale', ts.get('installed') and ts.get('running'),
          f"Connected as {ts['name']}" if ts.get('running') and ts.get('name') else
          ('Not installed' if not ts.get('installed') else 'Not connected'), ts.get('hint', ''))
    if ts.get('installed'):
        port = server.port
        check('Tailscale Serve', ts.get('serving'),
              'Forwarding the tailnet address to the engine' if ts.get('serving') else 'Not set up',
              f'tailscale serve --bg --https=443 http://127.0.0.1:{port}')
        check('No Funnel', not ts.get('funnel'), 'Funnel is off (nothing is public)' if not ts.get('funnel') else
              'Funnel is ON: the engine is reachable from the internet', 'tailscale funnel reset')
        names = engine.conf.get('serve_hosts', [])
        check('Tailscale name allowed', bool(names) and (not ts.get('name') or ts['name'].lower() in names),
              ', '.join(names) or 'none yet', 'Settings › Server › Tailscale name (or agent-hub serve --tailscale)')
    found = {b['kind'] for b in engine.backends}
    for kind, label in (('claude-code', 'Claude Code'), ('codex', 'Codex'), ('pi', 'Pi')):
        check(label, kind in found, 'found' if kind in found else 'not found on this machine',
              {'claude-code': 'npm install -g @anthropic-ai/claude-code, then run: claude (and sign in)',
               'codex': 'npm install -g @openai/codex, then run: codex login',
               'pi': 'npm install -g @mariozechner/pi-coding-agent, then run: pi (and sign in)'}[kind])
    check('Web push', server.push is not None, 'available' if server.push is not None else 'unavailable',
          'pip install cryptography (in the engine environment)')
    check('Paired devices', True, f"{len(server.devices.list())} (including this computer)")
    return {'ok': all(c['ok'] for c in checks if c['name'] in ('Engine', 'Not exposed to the internet', 'No Funnel')),
            'checks': checks, 'version': __version__}
