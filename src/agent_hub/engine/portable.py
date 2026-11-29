"""Moving a setup and sharing a profile.

* ``export_setup`` — "move my local setup to a server": chats, projects, settings, skills, calendar and to-do in
  one .zip, **without secrets** (they live in the keyring and never in these files) and without this machine's
  identity (paired devices, push keys, server addresses). ``import_setup`` copies it into the engine's data folder:
  chats and projects that already exist there are kept, never overwritten.
* ``export_profile`` — opt-in, shareable: routing profile, skill list and project templates; home paths, e-mail
  addresses, IP addresses, URLs with credentials and token-like strings are stripped automatically.
"""
from __future__ import annotations

import io
import json
import re
import time
import zipfile
from pathlib import Path

MACHINE_KEYS = {'serve_hosts', 'remote_url', 'listen_everywhere', 'listen_everywhere_acknowledged', 'keep_running',
                'server_port'}
PROFILE_KEYS = ('routing_profile', 'limits', 'when_busy', 'default_backend', 'local_for_small', 'preference',
                'brainstorm_backend', 'brainstorm_research', 'brainstorm_max_tool_calls', 'brainstorm_budget_tokens',
                'auto_sort', 'access_mode')
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
IPV4 = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}\b')
TOKENISH = re.compile(r'\b(?:sk-[\w-]{12,}|ghp_\w{20,}|gh[ousr]_\w{20,}|xox[bpa]-[\w-]{10,}|AKIA[0-9A-Z]{16}|'
                      r'AIza[\w-]{20,}|[A-Za-z0-9_-]{40,})\b')
CRED_URL = re.compile(r'(\w+://)[^/\s:@]+:[^/\s@]+@')
TAILNET = re.compile(r'\b[\w-]+\.[\w-]+\.ts\.net\b', re.I)


def scrub(value, home: str | None = None):
    """Remove personal and secret-looking parts from any JSON-like value."""
    home = home or str(Path.home())
    if isinstance(value, dict):
        return {k: scrub(v, home) for k, v in value.items() if not re.search(r'(?i)password|secret|token|api_?key', k)}
    if isinstance(value, list):
        return [scrub(v, home) for v in value]
    if not isinstance(value, str):
        return value
    out = value.replace(home, '~') if home and len(home) > 1 else value
    out = re.sub(r'(?:/home|/Users)/[^/\s"\']+', '~', out)
    out = re.sub(r'(?i)[A-Z]:\\Users\\[^\\\s"\']+', '~', out)
    out = CRED_URL.sub(r'\1', out)
    out = EMAIL.sub('[email]', out)
    out = IPV4.sub('[address]', out)
    out = TAILNET.sub('[tailnet name]', out)
    out = TOKENISH.sub('[removed]', out)
    return out


def _add_tree(z: zipfile.ZipFile, folder: Path, arc: str, skip=()):
    if not folder.is_dir():
        return
    for p in sorted(folder.rglob('*')):
        rel = p.relative_to(folder)
        if p.is_file() and not any(part in skip for part in rel.parts):
            z.write(p, f'{arc}/{rel.as_posix()}')


def export_setup(engine) -> bytes:
    root = Path(engine.root)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        conf = {k: v for k, v in engine.conf.items() if k not in MACHINE_KEYS}
        z.writestr('agent-hub-export.json', json.dumps({'format': 1, 'created': time.time(),
                                                        'contains': ['projects', 'chats', 'settings', 'skills',
                                                                     'organizer'],
                                                        'secrets': 'none (sign in again on the new machine)'}))
        z.writestr('settings.json', json.dumps(conf, indent=1))
        for name in ('projects.json',):
            if (root / name).is_file():
                z.write(root / name, name)
        _add_tree(z, root / 'chats', 'chats')
        _add_tree(z, root / 'skills', 'skills')
        org = Path(engine.organizer.root)
        _add_tree(z, org, 'organizer', skip={'mail-cache.json', 'cache', 'reminders.json'})
    return buf.getvalue()


def import_setup(engine, data: bytes) -> dict:
    root = Path(engine.root)
    added = {'chats': 0, 'projects': 0, 'skills': 0, 'organizer_files': 0, 'kept_existing': 0}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if 'agent-hub-export.json' not in names:
            raise ValueError('not an Agent Hub export')
        for name in names:
            if '..' in Path(name).parts or name.startswith('/'):
                raise ValueError('unsafe path in export')
        # projects: add the ones that do not exist yet
        if 'projects.json' in names:
            incoming = json.loads(z.read('projects.json'))
            incoming = incoming.get('projects', incoming) if isinstance(incoming, dict) else incoming
            known = {p['id'] for p in engine.store.projects()}
            projects = engine.store.projects()
            for p in incoming if isinstance(incoming, list) else []:
                if isinstance(p, dict) and p.get('id') and p['id'] not in known:
                    projects.append(p)
                    added['projects'] += 1
            engine.store._save_projects(projects)
        for name in names:
            target = None
            if name.startswith('chats/') and name.endswith('.json'):
                target = root / name
                key = 'chats'
            elif name.startswith('skills/') and not name.endswith('/'):
                target = root / name
                key = 'skills'
            elif name.startswith('organizer/') and not name.endswith('/'):
                target = Path(engine.organizer.root) / name[len('organizer/'):]
                key = 'organizer_files'
            if target is None:
                continue
            if target.exists():
                added['kept_existing'] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
            if key != 'skills' or name.endswith('SKILL.md'):
                added[key] += 1
        if 'settings.json' in names and not engine.conf.get('first_run_done'):
            incoming = json.loads(z.read('settings.json'))
            engine.save_settings(dict(engine.conf, **{k: v for k, v in incoming.items() if k not in MACHINE_KEYS}))
    try:
        engine.organizer.calendar.reload()
        engine.organizer.todo.reload()
    except Exception:
        pass
    engine.skills.sync()
    return added


def export_profile(engine) -> dict:
    conf = engine.conf
    profile = {'format': 'agent-hub-profile/1',
               'routing': {k: conf.get(k) for k in PROFILE_KEYS},
               'skills': [{'name': s['name'], 'source': s.get('source', ''), 'commit': s.get('commit', ''),
                           'description': s.get('description', '')} for s in engine.skills.list()],
               'project_templates': [{'name': p.get('name', ''), 'instructions': p.get('instructions', '')}
                                     for p in engine.store.projects() if not p.get('builtin')]}
    return scrub(profile)


def import_profile(engine, profile: dict) -> dict:
    if profile.get('format') != 'agent-hub-profile/1':
        raise ValueError('not an Agent Hub profile')
    routing = {k: v for k, v in (profile.get('routing') or {}).items() if k in PROFILE_KEYS and v is not None}
    engine.save_settings(dict(engine.conf, **routing))
    known = {p['name'].lower() for p in engine.store.projects()}
    added = 0
    for t in profile.get('project_templates') or []:
        if t.get('name') and t['name'].lower() not in known:
            engine.store.add_project(t['name'][:80], str(t.get('instructions', ''))[:20000])
            added += 1
    engine.chats_changed()
    return {'settings': sorted(routing), 'projects_added': added,
            'skills_to_install': [s for s in profile.get('skills') or [] if s.get('source')]}
