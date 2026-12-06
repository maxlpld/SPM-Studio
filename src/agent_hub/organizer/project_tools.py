"""The assistant's file and project tools (Qt-free), run by :func:`agent_hub.organizer.tools.dispatch`.

``ctx`` comes from the engine: ``{'library': Library, 'project': project or None, 'chat': chat id,
'watches': WatchStore, 'search_roots': [folders]}``. Every handler returns text or ``{'text', 'card'?}``.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .. import files as filemod
from .. import fill as fillmod


def _lib(ctx):
    lib = ctx.get('library')
    if lib is None:
        raise ValueError('Project files are not available here')
    return lib


def _pid(ctx) -> str:
    return (ctx.get('project') or {}).get('id', '') or 'general'


def _resolve(ctx, path: str) -> Path:
    """A path the model gives: a project file (``templates/x.ods``) or a file on this computer."""
    text = str(path or '').strip()
    if not text:
        raise ValueError('a file path is needed')
    p = Path(text).expanduser()
    if not p.is_absolute():
        p = _lib(ctx).path(_pid(ctx), text)
    if filemod.is_sensitive(p):
        raise PermissionError(f'{p.name}: Agent Hub never reads key or password files')
    if not p.is_file():
        raise FileNotFoundError(f'No file at {text}')
    return p


def _output(ctx, request: dict, template: Path, suffix: str = '') -> Path:
    name = str(request.get('output') or '').strip()
    if name and Path(name).is_absolute():
        target = Path(name)
        if target.exists():
            raise FileExistsError(f'{target} exists already: choose another name')
        return target
    if not name:
        name = f'{template.stem} {dt.date.today().isoformat()}{suffix or template.suffix}'
    return _lib(ctx).output_path(_pid(ctx), Path(name).name)


def _file_card(path: Path, title: str) -> dict:
    return {'kind': 'file', 'title': title, 'name': path.name, 'path': str(path),
            'size': path.stat().st_size if path.exists() else 0, 'file_kind': filemod.kind_of(path.name)}


# ------------------------------------------------------------------------------------------ files
def files_find(r, org, ctx):
    where = r.get('where') or r.get('folder')
    roots = [where] if where else ctx.get('search_roots') or None
    kinds = [r['kind']] if r.get('kind') else None
    hits = filemod.find(r.get('query', ''), roots, min(int(r.get('limit', 20)), 100), kinds=kinds)
    return f"{len(hits)} file(s) for “{r.get('query', '')}”" + (f' in {where}' if where else '') + ' (newest first):\n' + \
        filemod.find_text(hits)


def files_read(r, org, ctx):
    p = _resolve(ctx, r.get('path') or r.get('file'))
    info = filemod.extract(p, int(r.get('limit', 60_000)))
    return filemod.prompt_block({'name': p.name, 'path': str(p)}, info, tools=False)


# ------------------------------------------------------------------------------------------ project files
def project_files(r, org, ctx):
    lib = _lib(ctx)
    pid = _pid(ctx)
    rows = [f"- {f['path']} ({filemod.LABELS[f['kind']]}, {filemod.human_size(f['size'])}"
            f"{', private' if f['private'] else ''})" for f in lib.files(pid)]
    values = lib.values(pid)
    missing = lib.missing(pid)
    return (f"Project folder: {lib.folder(pid)}\n" + '\n'.join(rows) +
            f"\nPrivate values: {', '.join(values) or 'none'}" + (f"\nMissing values: {', '.join(missing)}" if missing
                                                                  else ''))


def project_read(r, org, ctx):
    rel = str(r.get('file') or r.get('path') or 'instructions.md')
    return f'{rel}:\n' + _lib(ctx).read(_pid(ctx), rel)


def project_write(r, org, ctx):
    rel = str(r.get('file') or '')
    if not rel:
        raise ValueError('project.write needs "file" (instructions.md or playbooks/<name>.md)')
    content = str(r.get('content', ''))
    lib = _lib(ctx)
    pid = _pid(ctx)
    leaked = [k for k, v in lib.values(pid).items() if _identifying(v) and v.lower() in content.lower()]
    if leaked:
        raise ValueError('The text contains private values (' + ', '.join(leaked[:6]) + '). Write placeholders such '
                         'as {{' + leaked[0] + '}} instead, so the project can be shared.')
    meta = lib.write(pid, rel, content)
    return {'text': f"Saved {meta['path']}", 'card': {'kind': 'project_file', 'path': meta['path'],
                                                      'title': 'Project file saved', 'project': pid}}


def _identifying(value: str) -> bool:
    """A value that would identify the user if it ended up in a shared playbook: an e-mail address, a number of 5+
    characters, or several words (a name, an address) — not a single common word such as a city or a country."""
    v = str(value or '').strip()
    return '@' in v or (len(v) >= 5 and any(ch.isdigit() for ch in v)) or (len(v) >= 6 and ' ' in v)


def project_keep(r, org, ctx):
    src = _resolve(ctx, r.get('path') or r.get('file'))
    lib = _lib(ctx)
    pid = _pid(ctx)
    section = str(r.get('section') or 'templates')
    meta = lib.add_path(pid, src, section=section, name=str(r.get('as') or ''), replace=r.get('replace', True))
    return {'text': f"Kept {meta['path']} ({filemod.human_size(meta['size'])}) — an older file of that name was "
                    'archived' if meta else 'Kept',
            'card': dict(_file_card(Path(meta['full_path']), 'Kept in the project'), project=pid)}


def project_profile(r, org, ctx):
    values = r.get('values')
    if isinstance(values, str):
        values = json.loads(values)
    if not isinstance(values, dict) or not values:
        raise ValueError('project.profile needs "values": {"name": "value", …}')
    lib = _lib(ctx)
    pid = _pid(ctx)
    me = {k: v for k, v in values.items() if str(k).startswith('me.')}
    rest = {k: v for k, v in values.items() if not str(k).startswith('me.')}
    if me:
        lib.set_profile(pid, me, 'me')
    if rest:
        lib.set_profile(pid, rest, 'project')
    keys = sorted(values)
    return {'text': 'Saved privately: ' + ', '.join(keys),
            'card': {'kind': 'profile_saved', 'keys': keys, 'title': 'Saved to your private values', 'project': pid}}


def project_output(r, org, ctx):
    name = str(r.get('name') or 'output')
    return f'Write the file to: {_lib(ctx).output_path(_pid(ctx), Path(name).name)}'


# ------------------------------------------------------------------------------------------ filling
def fill_pdf(r, org, ctx):
    src = _resolve(ctx, r.get('template') or r.get('path'))
    values = r.get('values') or {}
    if not isinstance(values, dict):
        raise ValueError('fill.pdf needs "values": {"field name": "value"}')
    target = _output(ctx, r, src, '.pdf')
    result = fillmod.fill_pdf(src, target, values)
    text = f"Filled {result['filled']} field(s): {target}"
    if result['unknown']:
        text += '\nUnknown field names (not filled): ' + ', '.join(result['unknown'][:20])
    return {'text': text, 'card': _file_card(target, 'Filled PDF')}


def fill_cells(r, org, ctx):
    src = _resolve(ctx, r.get('template') or r.get('path'))
    cells = r.get('cells') or {}
    if not isinstance(cells, dict) or not cells:
        raise ValueError('fill.cells needs "cells": {"C14": "value"}')
    target = _output(ctx, r, src)
    result = fillmod.fill_cells(src, target, cells)
    return {'text': f"Wrote {result['filled']} cell(s): {target}", 'card': _file_card(target, 'Filled spreadsheet')}


def fill_doc(r, org, ctx):
    src = _resolve(ctx, r.get('template') or r.get('path'))
    items = r.get('items')
    if items is not None and not isinstance(items, list):
        raise ValueError('"items" must be a list of objects')
    target = _output(ctx, r, src)
    result = fillmod.fill_placeholders(src, target, r.get('values') or {}, items)
    text = f'Filled: {target}'
    if result['empty']:
        text += '\nPlaceholders without a value (left empty): ' + ', '.join(result['empty'])
    return {'text': text, 'card': _file_card(target, 'Filled document')}


def file_to_pdf(r, org, ctx):
    src = _resolve(ctx, r.get('path') or r.get('file'))
    target = fillmod.to_pdf(src)
    return {'text': f'PDF: {target}', 'card': _file_card(target, 'PDF')}


# ------------------------------------------------------------------------------------------ mail
def _account(r, org):
    from .tools import _mail_account
    return _mail_account(r, org)


def save_attachments(org, ctx, account: str, uid: str, folder: str, indexes=None) -> list[str]:
    from .mail import attachment_bytes
    client = org.mail.client(account)
    raw = client.raw(str(uid), folder) if hasattr(client, 'raw') else None
    message = client.message(str(uid), folder)
    lib, pid = _lib(ctx), _pid(ctx)
    saved = []
    for a in message.get('attachments') or []:
        if indexes is not None and a['index'] not in indexes:
            continue
        if raw is not None:
            name, data = attachment_bytes(raw, a['index'])
        elif hasattr(client, 'attachment'):
            name, data = client.attachment(str(uid), a['index'], folder)
        else:
            raise ValueError('This account cannot download attachments')
        meta = lib.add(pid, name, data, section='inbox/' + dt.date.today().isoformat(), replace=False)
        saved.append(meta['full_path'])
    return saved


def mail_save_attachment(r, org, ctx):
    acc = _account(r, org)
    index = r.get('index')
    indexes = None if index in (None, '', 'all') else [int(i) for i in (index if isinstance(index, list) else [index])]
    saved = save_attachments(org, ctx, acc['id'], str(r['uid']), r.get('folder', 'INBOX'), indexes)
    if not saved:
        return 'The message has no attachment.'
    return {'text': 'Saved:\n' + '\n'.join(f'- {p}' for p in saved),
            'card': dict(_file_card(Path(saved[0]), 'Saved from the e-mail'), more=len(saved) - 1)}


def mail_watch(r, org, ctx):
    store = ctx.get('watches')
    if store is None:
        raise ValueError('Watching for e-mails is not available here')
    if not org.mail.connected():
        raise ValueError('No e-mail account is connected (Settings › Email)')
    w = store.add(ctx.get('chat', ''), _pid(ctx), r.get('then', ''), sender=r.get('from', ''),
                  subject=r.get('subject', ''), contains=r.get('contains', ''), days=r.get('days', 60),
                  account=r.get('account', ''), label=r.get('label', ''))
    who = ', '.join(x for x in (f"from {w['from']}" if w['from'] else '', f"subject “{w['subject']}”" if w['subject']
                                else '', f"containing “{w['contains']}”" if w['contains'] else '') if x)
    return {'text': f"Watching for an e-mail {who} until {w['expires'][:10]} (id {w['id']}). When it arrives, this "
                    'chat continues with the next step.',
            'card': {'kind': 'watch', 'id': w['id'], 'title': 'Waiting for an e-mail', 'detail': who,
                     'until': w['expires'][:10]}}


def mail_watches(r, org, ctx):
    store = ctx.get('watches')
    items = store.items() if store else []
    return '\n'.join(f"- {w['id']}: from {w['from'] or 'anyone'} · subject {w['subject'] or 'any'} · then: "
                     f"{w['then'][:120]} (until {w['expires'][:10]})" for w in items) or 'No open watch.'


def mail_unwatch(r, org, ctx):
    store = ctx.get('watches')
    if store is None or not store.remove(str(r.get('id', ''))):
        raise KeyError(f"No watch {r.get('id', '')}")
    return f"Stopped watching ({r.get('id')})."


HANDLERS = {
    'files.find': files_find, 'files.read': files_read,
    'project.files': project_files, 'project.read': project_read, 'project.write': project_write,
    'project.keep': project_keep, 'project.profile': project_profile, 'project.output': project_output,
    'fill.pdf': fill_pdf, 'fill.cells': fill_cells, 'fill.doc': fill_doc, 'file.to_pdf': file_to_pdf,
    'mail.save_attachment': mail_save_attachment, 'mail.watch': mail_watch, 'mail.watches': mail_watches,
    'mail.unwatch': mail_unwatch,
}
