"""Printing the edition — on the engine's computer, or on a paired desktop.

* Printers are listed through CUPS (``lpstat``) on Linux and macOS, and with PowerShell's ``Get-Printer`` on
  Windows. Printing uses ``lp`` with the chosen printer, copies, duplex and paper size (Windows: the system's
  print verb, which uses the printer's own defaults for duplex).
* Where it prints: (a) the engine prints itself (the server sees the printer through CUPS, e.g. a network printer at
  home); (b) a paired desktop prints: the engine prepares the PDF and, at the print time, a paired desktop app that
  said it can print (``Devices.announce``) receives a ``newspaper.print`` event and prints locally. With no such
  device online, the edition is printed when one comes online later the same day, or skipped (a setting).
* Scheduled printing is a local action the user set up once in settings; it sends nothing away, so it needs no
  daily approval card. The settings page says what is printed and when.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ONLINE_SECONDS = 150          # a desktop that announced itself within this time counts as online


def list_printers(run=subprocess.run, platform: str = sys.platform) -> dict:
    """{'printers': [names], 'default': name, 'system': 'cups' | 'windows' | '', 'error': ''}"""
    if platform == 'win32':
        try:
            r = run(['powershell', '-NoProfile', '-Command', 'Get-Printer | Select-Object -ExpandProperty Name'],
                    capture_output=True, text=True, timeout=20)
            names = [n.strip() for n in r.stdout.splitlines() if n.strip()]
            return {'printers': names, 'default': '', 'system': 'windows', 'error': '' if r.returncode == 0 else
                    (r.stderr or '')[-200:]}
        except (OSError, subprocess.SubprocessError) as exc:
            return {'printers': [], 'default': '', 'system': 'windows', 'error': str(exc)[:200]}
    if not shutil.which('lpstat') and run is subprocess.run:
        return {'printers': [], 'default': '', 'system': '', 'error': 'CUPS is not installed (no lpstat)'}
    try:
        r = run(['lpstat', '-e'], capture_output=True, text=True, timeout=20)
        names = [n.strip() for n in r.stdout.splitlines() if n.strip()]
        d = run(['lpstat', '-d'], capture_output=True, text=True, timeout=20)
        default = d.stdout.split(':', 1)[1].strip() if ':' in d.stdout else ''
        return {'printers': names, 'default': default, 'system': 'cups',
                'error': '' if r.returncode == 0 else (r.stderr or '')[-200:]}
    except (OSError, subprocess.SubprocessError) as exc:
        return {'printers': [], 'default': '', 'system': 'cups', 'error': str(exc)[:200]}


def lp_command(path: Path, printer: str, copies: int = 1, duplex: bool = True, paper: str = 'A4') -> list[str]:
    cmd = ['lp']
    if printer:
        cmd += ['-d', printer]
    cmd += ['-n', str(max(1, min(10, int(copies)))),
            '-o', 'sides=two-sided-long-edge' if duplex else 'sides=one-sided',
            '-o', 'media=' + ('A4' if paper == 'A4' else 'Letter'), '-t', 'The Daily Paper', str(path)]
    return cmd


def print_file(path: Path, conf: dict, run=subprocess.run, platform: str = sys.platform) -> dict:
    """Sends ``path`` (a PDF) to the chosen printer. {'ok', 'command', 'output'}"""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError('nothing to print')
    if platform == 'win32':
        cmd = ['powershell', '-NoProfile', '-Command',
               f"Start-Process -FilePath '{path}' -Verb PrintTo -ArgumentList '\"{conf.get('printer', '')}\"' -Wait"]
    else:
        cmd = lp_command(path, conf.get('printer', ''), conf.get('copies', 1), conf.get('duplex', True),
                         conf.get('paper', 'A4'))
    r = run(cmd, capture_output=True, text=True, timeout=120)
    return {'ok': r.returncode == 0, 'command': cmd[0], 'output': (r.stdout or r.stderr or '').strip()[-300:]}


TEST_PAGE = ('The Daily Paper — test page\n\nIf you can read this, Agent Hub can print the Daily Paper on this '
             'printer.\nPrinter: {printer}\nPaper: {paper}, duplex: {duplex}, copies: {copies}\n')


def test_page(conf: dict, run=subprocess.run, platform: str = sys.platform) -> dict:
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf8') as f:
        f.write(TEST_PAGE.format(printer=conf.get('printer') or '(default)', paper=conf.get('paper', 'A4'),
                                 duplex='on' if conf.get('duplex', True) else 'off', copies=conf.get('copies', 1)))
        name = f.name
    try:
        if platform == 'win32':
            cmd = ['powershell', '-NoProfile', '-Command',
                   f"Get-Content '{name}' | Out-Printer -Name '{conf.get('printer', '')}'"]
        else:
            cmd = lp_command(Path(name), conf.get('printer', ''), 1, False, conf.get('paper', 'A4'))
        r = run(cmd, capture_output=True, text=True, timeout=60)
        return {'ok': r.returncode == 0, 'output': (r.stdout or r.stderr or '').strip()[-300:]}
    finally:
        Path(name).unlink(missing_ok=True)


class Devices:
    """Paired desktop apps that can print: they announce themselves while running (heartbeat)."""

    def __init__(self):
        self.seen: dict[str, dict] = {}

    def announce(self, device_id: str, name: str = '', printers: list[str] | None = None):
        self.seen[device_id] = {'id': device_id, 'name': name, 'printers': list(printers or []), 'ts': time.time()}

    def online(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        return [d for d in self.seen.values() if now - d['ts'] <= ONLINE_SECONDS]
