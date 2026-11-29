""""Keep running after I close the window": the engine as a background service of the current user.

Linux: a systemd user service (``~/.config/systemd/user/agent-hub.service``). macOS: a launchd agent
(``~/Library/LaunchAgents/io.github.maxlpld.agent-hub.plist``). Windows: a task started at log-on (``schtasks``).
The service runs ``python -m agent_hub serve`` on 127.0.0.1 only.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = 'io.github.maxlpld.agent-hub'


def command(port: int) -> list[str]:
    return [sys.executable, '-m', 'agent_hub', 'serve', '--port', str(port)]


def unit_text(port: int) -> str:
    cmd = ' '.join(f'"{c}"' if ' ' in c else c for c in command(port))
    return ('[Unit]\nDescription=Agent Hub engine (127.0.0.1 only)\nAfter=network-online.target\n\n'
            f'[Service]\nExecStart={cmd}\nRestart=on-failure\nRestartSec=5\n\n'
            '[Install]\nWantedBy=default.target\n')


def plist_text(port: int) -> str:
    args = ''.join(f'<string>{c}</string>' for c in command(port))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>'
            f'<key>Label</key><string>{LABEL}</string><key>ProgramArguments</key><array>{args}</array>'
            '<key>RunAtLoad</key><true/><key>KeepAlive</key><true/></dict></plist>\n')


def paths() -> dict:
    home = Path.home()
    return {'linux': home / '.config' / 'systemd' / 'user' / 'agent-hub.service',
            'darwin': home / 'Library' / 'LaunchAgents' / f'{LABEL}.plist'}


def platform() -> str:
    return 'windows' if os.name == 'nt' else ('darwin' if sys.platform == 'darwin' else 'linux')


def status() -> dict:
    p = platform()
    if p == 'windows':
        r = subprocess.run(['schtasks', '/Query', '/TN', 'AgentHub'], capture_output=True, text=True)
        return {'platform': p, 'installed': r.returncode == 0}
    path = paths()[p]
    return {'platform': p, 'installed': path.is_file(), 'file': str(path)}


def install(port: int, activate: bool = True) -> dict:
    p = platform()
    if p == 'windows':
        cmd = ' '.join(f'"{c}"' for c in command(port))
        r = subprocess.run(['schtasks', '/Create', '/F', '/SC', 'ONLOGON', '/TN', 'AgentHub', '/TR', cmd],
                           capture_output=True, text=True)
        return {'platform': p, 'installed': r.returncode == 0, 'output': (r.stdout or r.stderr)[-400:]}
    path = paths()[p]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(port) if p == 'linux' else plist_text(port), encoding='utf8')
    out = ''
    if activate:
        if p == 'linux' and shutil.which('systemctl'):
            for args in (['daemon-reload'], ['enable', '--now', 'agent-hub.service']):
                r = subprocess.run(['systemctl', '--user', *args], capture_output=True, text=True)
                out += (r.stdout + r.stderr)
        elif p == 'darwin':
            r = subprocess.run(['launchctl', 'load', '-w', str(path)], capture_output=True, text=True)
            out += r.stdout + r.stderr
    return {'platform': p, 'installed': True, 'file': str(path), 'output': out[-400:]}


def uninstall(activate: bool = True) -> dict:
    p = platform()
    if p == 'windows':
        r = subprocess.run(['schtasks', '/Delete', '/F', '/TN', 'AgentHub'], capture_output=True, text=True)
        return {'platform': p, 'installed': False, 'output': (r.stdout or r.stderr)[-400:]}
    path = paths()[p]
    if activate:
        if p == 'linux' and shutil.which('systemctl'):
            subprocess.run(['systemctl', '--user', 'disable', '--now', 'agent-hub.service'], capture_output=True)
        elif p == 'darwin' and path.is_file():
            subprocess.run(['launchctl', 'unload', '-w', str(path)], capture_output=True)
    if path.is_file():
        path.unlink()
    return {'platform': p, 'installed': False, 'file': str(path)}
