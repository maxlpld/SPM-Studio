"""Background work of the engine, every 30 s: calendar reminders and to-do deadlines (as notifications, which
also reach the iPhone through web push), subscription / two-way calendar sync, and mail checks that turn
administrative e-mails into to-dos with a form card. Same logic as the native ``ui.organizer.notifier``. The Daily
Paper's schedule (``newspaper.job``) is checked here too, in its own thread."""
from __future__ import annotations

import datetime as dt
import time

from .loop import Owner, Worker


def reminder_text(r: dict) -> tuple[str, str]:
    if r['kind'] == 'task':
        return 'To-do due', r['title']
    minutes = r['minutes']
    when = 'now' if minutes == 0 else (f'in {minutes} min' if minutes < 60 else f'in {minutes // 60} h'
                                       if minutes < 1440 else f'in {minutes // 1440} day(s)')
    start = 'all day' if r['all_day'] else r['start'].strftime('%H:%M')
    return 'Calendar', f"{r['title']} — {start} ({when})" + (f" · {r['location']}" if r.get('location') else '')


def meeting_text(r: dict, now: dt.datetime | None = None) -> tuple[str, str]:
    from ..organizer.reminders import starts_in
    link = r.get('link') or {}
    when = f"{r['start']:%H:%M}–{r['end']:%H:%M}" if isinstance(r.get('end'), dt.datetime) else f"{r['start']:%H:%M}"
    return r['title'], f"{when} · {starts_in(r, now)}" + (f" · {link['label']}" if link else '')


class Ticker(Owner):
    INTERVAL_MS = 30_000

    def __init__(self, engine):
        from ..organizer import reminders
        self.engine = engine
        self.loop = engine.loop
        self.log = reminders.ReminderLog(engine.organizer.root)
        self._mail_next = 0.0
        self._sync_next = 0.0
        self._workers = []
        self.summary = {}
        self._arrived = []                  # watched e-mails waiting for their chat to be free
        from .paper import Ticking
        self._paper = Ticking(engine)       # the Daily Paper: schedule, catch-up, printing, retention

    def start(self):
        from ..organizer import reminders
        org = self.engine.organizer
        if self.engine.conf.get('calendar_start_summary', True):
            summary = reminders.start_summary(org, self.log)
            if summary['missed']:
                self.log.mark(summary['missed'])
            self.summary = {k: len(v) for k, v in summary.items() if isinstance(v, list)}
        self.log.set_last_run(dt.datetime.now())
        self.loop.call_later(4000, self.tick, owner=self)

    def tick(self):
        from ..organizer import reminders
        conf = self.engine.conf
        org = self.engine.organizer
        now = dt.datetime.now()
        try:
            if conf.get('calendar_notifications', True):
                fire = reminders.pending(org, self.log, now)
                for r in fire:
                    title, text = reminder_text(r)
                    self.engine.notify('reminder', title, text, item={'kind': r['kind'], 'id': r['id']})
                if fire:
                    self.log.mark(fire, now)
            meetings = reminders.pending_meetings(org, self.log, conf, now, kind='meeting-push')
            for r in meetings:
                self.push_meeting(r, now)
            if meetings:
                self.log.mark(meetings, now)
            self.log.set_last_run(now)
            try:
                self._paper()
            except Exception:
                pass
            if time.time() >= self._sync_next:
                self._sync_next = time.time() + 300
                self._sync()
            self._deliver_arrivals()
            accounts = org.mail.connected() if conf.get('mail_poll', True) else []
            if accounts and time.time() >= self._mail_next:
                self._mail_next = time.time() + 60 * min(int(a.get('poll_minutes') or 5) for a in accounts)
                self._check_mail(accounts, dict(conf))
        finally:
            self.loop.call_later(self.INTERVAL_MS, self.tick, owner=self)

    def push_meeting(self, r: dict, now: dt.datetime | None = None):
        """The meeting popup for the phone (web push, with a Join action) and for open web pages."""
        from ..organizer import meetings
        title, text = meeting_text(r, now)
        link = r.get('link') or {}
        join = meetings.web_link(link['url']) if link.get('url') else ''
        from ..organizer.reminders import to_json
        self.engine.notify('meeting', title, text, item={'kind': 'event', 'id': r['id']}, join=join,
                           event=r['id'], instance=r['instance'], provider=link.get('label', ''),
                           start=r['start'].isoformat(timespec='minutes'), reminder=to_json(r))

    def _run(self, kind, fn):
        self._workers = [w for w in self._workers if w.running()]
        self._workers.append(Worker(self.loop, fn, lambda result, k=kind: self._done(k, result),
                                    lambda exc: None))

    def _sync(self):
        from ..organizer import sync
        store = self.engine.organizer.calendar
        for cid in sync.due_subscriptions(store):
            self._run('calendar', lambda c=cid: sync.refresh_subscription(store, c))
        for cid in sync.sync_due(store):
            self._run('calendar', lambda c=cid: sync.two_way(store, c, sync.remote_for(store, c)))

    def _check_mail(self, accounts, conf):
        from ..organizer import admin
        org = self.engine.organizer
        watches = getattr(self.engine, 'watches', None) if conf.get('mail_watches', True) else None

        def work():
            found = []
            for acc in accounts:
                client = org.mail.client(acc['id'])
                for folder in acc.get('folders') or ['INBOX']:
                    msgs = client.recent(folder, days=3, limit=40)
                    org.mail.remember(msgs)
                    if watches is not None and watches.items():
                        found.extend(self._watched(watches, msgs, acc, folder))
                    if not (conf.get('admin_mail_detection', True) and acc.get('admin_detection', True)):
                        continue
                    for m in msgs:
                        key = m.get('message_id') or f"{m['account']}|{m['uid']}"
                        if org.mail.processed(key):
                            continue
                        hit = admin.detect(m)
                        org.mail.mark_processed(key, 'admin' if hit else '')
                        if hit:
                            task, _created = admin.start(org, m, hit)
                            found.append({'kind': 'admin_form', 'account': m['account'], 'uid': m['uid'],
                                          'folder': folder, 'task': task['id'],
                                          'found': {k: v for k, v in hit.items() if k != 'pdf_attachments'},
                                          'pdfs': [a['index'] for a in hit.get('pdf_attachments') or []],
                                          'subject': m.get('subject', '')})
            return found
        self._run('mail', work)

    def _watched(self, watches, msgs, acc, folder) -> list[dict]:
        """Messages answering a watch: their attachments are saved into the watch's project (worker thread)."""
        from ..organizer.project_tools import save_attachments
        out, seen = [], []
        for m in msgs:
            key = 'watch|' + (m.get('message_id') or f"{m['account']}|{folder}|{m['uid']}")
            if watches.seen(key):
                continue
            seen.append(key)
            w = watches.first_match(m)
            if w is None:
                continue
            full = m
            try:
                full = org_message = self.engine.organizer.mail.client(acc['id']).message(str(m['uid']), folder)
                ctx = {'library': self.engine.library, 'project': {'id': w.get('project') or 'general'}}
                saved = save_attachments(self.engine.organizer, ctx, acc['id'], str(m['uid']), folder) \
                    if org_message.get('attachments') else []
            except Exception as exc:                       # the chat still continues and can retry the download
                saved = [f'(could not save the attachments: {str(exc)[:160]})']
            watches.mark_done(w['id'], key)
            out.append({'kind': 'watch', 'watch': w, 'message': dict(full, folder=folder), 'saved': saved})
        watches.mark_seen(seen)
        return out

    def _deliver_arrivals(self):
        from ..organizer.watches import arrival_text
        waiting, self._arrived = self._arrived, []
        for hit in waiting:
            w = hit['watch']
            chat = self.engine.store.get_chat(w.get('chat', ''))
            if chat is None:
                continue
            run = self.engine.run_for(chat['id'])
            if run.state == 'interrupted':
                run.set_state('idle')
            text = arrival_text(w, hit['message'], hit['saved'])
            if run.send(text, chat.get('backend') or 'auto', kind='watch'):
                self.engine.notify('reminder', 'The answer arrived', hit['message'].get('subject', '') or
                                   w.get('label', ''), chat=chat['id'])
            else:
                self._arrived.append(hit)                 # the chat is busy: next tick

    def _done(self, kind, result):
        self.engine.events.publish('organizer.changed', kind=kind)
        if kind == 'mail':
            watched = [c for c in result or [] if c.get('kind') == 'watch']
            if watched:
                self._arrived.extend(watched)
                self._deliver_arrivals()
            result = [c for c in result or [] if c.get('kind') != 'watch']
            for card in result or []:
                self.engine.events.publish('admin.found', card=card)
                self.engine.notify('reminder', 'Administrative e-mail', card.get('subject', ''), item={
                    'kind': 'task', 'id': card['task']})
