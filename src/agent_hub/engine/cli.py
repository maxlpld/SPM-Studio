"""``agent-hub serve`` (headless engine), ``agent-hub pair`` (a pairing code for a phone or a PC),
``agent-hub service install|remove|status`` (keep running in the background), ``agent-hub tailscale``
(print the Tailscale Serve command)."""
from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import urllib.request

from .. import __version__


def _local_call(path: str, method: str = 'GET', body: dict | None = None):
    from .runner import connect_local
    info = connect_local()
    if info is None:
        raise SystemExit('No Agent Hub engine is running for this user (start it with: agent-hub serve)')
    req = urllib.request.Request(info['url'] + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + info['token'],
                                          'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def serve(args) -> int:
    from .runner import start
    from .diagnose import tailscale
    host = args.host
    if args.container:
        import os
        if os.environ.get('AGENT_HUB_CONTAINER') != '1':
            print('--container is only for the Docker image (its port is published on 127.0.0.1).', file=sys.stderr)
            return 2
        host = '0.0.0.0'                             # inside the container's own network namespace
    elif host not in ('127.0.0.1', '::1', 'localhost') and not args.i_understand_this_is_exposed:
        print('Refusing to listen on', host, '- Agent Hub listens on 127.0.0.1 and is reached through '
              'Tailscale Serve. Use --i-understand-this-is-exposed only if you really want this.', file=sys.stderr)
        return 2
    handle = start(host=host, port=args.port, vault=True)
    conf = dict(handle.engine.conf)
    import os
    extra = [h.strip().lower() for h in os.environ.get('AGENT_HUB_SERVE_HOSTS', '').split(',') if h.strip()]
    if extra and not set(extra) <= set(conf.get('serve_hosts', [])):
        conf['serve_hosts'] = sorted(set(conf.get('serve_hosts', [])) | set(extra))
        handle.engine.call(lambda: handle.engine.save_settings(conf))
    if args.tailscale:
        ts = tailscale()
        if ts.get('name') and ts['name'].lower() not in conf.get('serve_hosts', []):
            conf['serve_hosts'] = conf.get('serve_hosts', []) + [ts['name'].lower()]
            handle.engine.call(lambda: handle.engine.save_settings(conf))
    if not conf.get('mode'):
        handle.engine.call(lambda: handle.engine.save_settings(dict(handle.engine.conf, mode='remote')))
    print(f'Agent Hub {__version__} engine on {handle.url} (this machine only)', flush=True)
    names = handle.engine.conf.get('serve_hosts', [])
    if names:
        print('Tailscale names allowed:', ', '.join(names), flush=True)
    print(f'Tailscale: tailscale serve --bg --https=443 http://127.0.0.1:{handle.server.port}', flush=True)
    if args.pair:
        code = handle.server.devices.new_code('first device')
        base = ('https://' + names[0]) if names else handle.url
        print(f"Pairing code (5 minutes): {code['code']}  ·  {base}/#pair={code['code']}", flush=True)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):
            pass
    stop.wait()
    handle.stop()
    return 0


def pair(args) -> int:
    data = _local_call('/api/v1/devices/pairing', 'POST', {'name': args.name or ''})
    print(f"Pairing code: {data['code']} (valid {data['seconds'] // 60} minutes)")
    print('Open on the device:', data['link'])
    if args.qr:
        try:
            import segno
            segno.make(data['link'], error='m').terminal(compact=True)
        except ImportError:
            pass
    return 0


def service_cmd(args) -> int:
    from . import service
    if args.action == 'install':
        print(json.dumps(service.install(args.port), indent=1))
    elif args.action == 'remove':
        print(json.dumps(service.uninstall(), indent=1))
    else:
        print(json.dumps(service.status(), indent=1))
    return 0


def main(argv) -> int:
    parser = argparse.ArgumentParser(prog='agent-hub')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('serve', help='run the engine without a window (home server, VPS, background service)')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--tailscale', action='store_true', help="allow this machine's Tailscale name")
    p.add_argument('--pair', action='store_true', help='print a pairing code at start')
    p.add_argument('--data', help='data folder')
    p.add_argument('--i-understand-this-is-exposed', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--container', action='store_true', help=argparse.SUPPRESS)
    p = sub.add_parser('pair', help='a pairing code for a new device')
    p.add_argument('--name', default='')
    p.add_argument('--qr', action='store_true')
    p = sub.add_parser('service', help='background service (keep running after the window closes)')
    p.add_argument('action', choices=['install', 'remove', 'status'])
    p.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    if args.command == 'serve':
        import os
        os.environ['AGENT_HUB_HEADLESS'] = '1'          # the Update button restarts a headless engine itself
        if args.container:
            from .selfupdate import use_runtime
            use_runtime(argv)                           # a newer version installed by the Update button
    if getattr(args, 'data', None):
        import os
        os.environ['AGENT_HUB_DATA'] = args.data
    return {'serve': serve, 'pair': pair, 'service': service_cmd}[args.command](args)
