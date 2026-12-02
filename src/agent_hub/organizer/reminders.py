"""Reminder scheduling (Qt-free): which reminders fall due in a time range, what was missed while the app was
closed, and what is coming up. The Qt layer (``ui/organizer/notifier.py``) shows desktop notifications.

A reminder is (event uid, instance start, minutes before). It fires once: fired keys are remembered in
``reminders.json`` for 14 days. Tasks with a due time remind at the due time (and with a due date only, at
9:00 that day) unless the task is done.

Meeting popups (``kind`` ``meeting``) are separate from these notifications: an event with a video-call link
(or of the type Meeting) gets one compact popup ``meeting_reminder_minutes`` before (Settings › Calendar,
default 5; the event's own ``meeting_reminder`` wins, -1 = none for that event). With "Also for events without
a link" every timed event gets one. A popup can be snoozed (it comes back after 1, 5 or 10 minutes) and one
missed while the app was closed is shown once at the next start. The engine sends the same reminder to the
phone as a push notification (``kind`` ``meeting-push``, so the desktop and the phone each get theirs once).
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import meetings
from .base import atomic_write, read_json
from .todo import parse_due

KEEP_DAYS = 14
MEETING_DEFAULT_MINUTES = 5
MEETING_CHOICES = (0, 1, 5, 10, 15, 30)
SNOOZE_CHOICES = (1, 5, 10)
MISSED_HOURS = 12


def key_of(r: dict) -> str:
    return f"{r['kind']}|{r['id']}|{r['instance']}|{r['minutes']}"


def due_between(organizer, start: dt.datetime, end: dt.datetime) -> list[dict]:
    """Every reminder whose firing time is in ``[start, end)`` (events and tasks), sorted by time."""
    out = []
    horizon = end + dt.timedelta(days=31)
    for o in organizer.calendar.occurrences(start - dt.timedelta(days=1), horizon):
        if (o.get('links') or {}).get('todo'):
            continue                                  # the task itself reminds
        begin = o['start'] if isinstance(o['start'], dt.datetime) else dt.datetime.combine(o['start'], dt.time(9))
        for minutes in o.get('reminders') or []:
            at = begin - dt.timedelta(minutes=int(minutes))
            if start <= at < end:
                out.append({'kind': 'event', 'id': o['uid'], 'instance': o['instance'], 'minutes': int(minutes),
                            'at': at, 'title': o['title'], 'start': begin, 'all_day': o['all_day'],
                            'location': o.get('location', '')})
    for t in organizer.todo.tasks(include_done=False):
        due = parse_due(t.get('due'))
        if due is None:
            continue
        at = due if isinstance(due, dt.datetime) else dt.datetime.combine(due, dt.time(9))
        if start <= at < end:
            out.append({'kind': 'task', 'id': t['id'], 'instance': t['due'], 'minutes': 0, 'at': at,
                        'title': t['title'], 'start': at, 'all_day': not isinstance(due, dt.datetime),
                        'location': ''})
    out.sort(key=lambda r: r['at'])
    return out


class ReminderLog:
    def __init__(self, root: Path):
        self.path = Path(root) / 'reminders.json'
        self.data = {}
        self.reload()

    def reload(self):
        """Read the log again (another window or the engine may have fired reminders meanwhile)."""
        disk = read_json(self.path, {})
        fired = {**dict(self.data.get('fired') or {}), **dict(disk.get('fired') or {})}
        snoozed = dict(disk.get('snoozed') or self.data.get('snoozed') or {})
        last = max(str(disk.get('last_run') or ''), str(self.data.get('last_run') or ''))
        self.data = {'fired': fired, 'snoozed': snoozed, 'last_run': last}

    def fired(self, r: dict) -> bool:
        return key_of(r) in self.data['fired']

    def mark(self, reminders: list[dict], now: dt.datetime | None = None):
        now = now or dt.datetime.now()
        self.reload()
        for r in reminders:
            self.data['fired'][key_of(r)] = now.isoformat(timespec='seconds')
        limit = (now - dt.timedelta(days=KEEP_DAYS)).isoformat()
        self.data['fired'] = {k: v for k, v in self.data['fired'].items() if v >= limit}
        self.save()

    # ---- snooze (meeting popups)
    def snooze(self, r: dict, minutes: int, now: dt.datetime | None = None):
        now = now or dt.datetime.now()
        self.reload()
        until = now + dt.timedelta(minutes=max(1, int(minutes)))
        self.data['snoozed'][key_of(r)] = {'until': until.isoformat(timespec='seconds'), 'reminder': to_json(r)}
        self.save()

    def snoozed_due(self, now: dt.datetime | None = None) -> list[dict]:
        """Snoozed popups whose time has come (removed from the snooze list)."""
        now = now or dt.datetime.now()
        self.reload()
        due, keep = [], {}
        for key, item in self.data['snoozed'].items():
            try:
                until = dt.datetime.fromisoformat(item['until'])
            except (KeyError, ValueError, TypeError):
                continue
            if until <= now:
                due.append(from_json(item['reminder']))
            else:
                keep[key] = item
        if len(keep) != len(self.data['snoozed']):
            self.data['snoozed'] = keep
            self.save()
        return due

    def last_run(self) -> dt.datetime | None:
        try:
            return dt.datetime.fromisoformat(self.data['last_run']) if self.data['last_run'] else None
        except ValueError:
            return None

    def set_last_run(self, when: dt.datetime):
        self.data['last_run'] = when.isoformat(timespec='seconds')
        self.save()

    def save(self):
        atomic_write(self.path, self.data)


def pending(organizer, log: ReminderLog, now: dt.datetime | None = None, lookback: dt.timedelta | None = None):
    """Reminders that should fire now: due since the last check (or ``lookback``) and not fired yet."""
    now = now or dt.datetime.now()
    log.reload()
    since = log.last_run() or (now - (lookback or dt.timedelta(minutes=5)))
    since = min(since, now - dt.timedelta(minutes=2))      # a second process may have moved last_run on
    since = max(since, now - dt.timedelta(days=7))
    return [r for r in due_between(organizer, since, now + dt.timedelta(seconds=1)) if not log.fired(r)]


# ------------------------------------------------------------------------------------------ meeting popups
def to_json(r: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, (dt.datetime, dt.date)) else v) for k, v in r.items()}


def from_json(r: dict) -> dict:
    out = dict(r)
    for key in ('at', 'start', 'end'):
        if isinstance(out.get(key), str) and out[key]:
            try:
                out[key] = dt.datetime.fromisoformat(out[key])
            except ValueError:
                pass
    return out


def meeting_settings(conf: dict) -> dict:
    """The meeting-popup settings with their defaults."""
    conf = conf or {}
    try:
        minutes = int(conf.get('meeting_reminder_minutes', MEETING_DEFAULT_MINUTES))
    except (TypeError, ValueError):
        minutes = MEETING_DEFAULT_MINUTES
    return {'on': bool(conf.get('meeting_reminders', True)), 'minutes': max(0, min(10080, minutes)),
            'all_events': bool(conf.get('meeting_reminder_all_events', False)),
            'sound': bool(conf.get('meeting_reminder_sound', True))}


def meeting_minutes(o: dict, conf: dict) -> int | None:
    """Minutes before ``o`` (an occurrence) for its meeting popup, or None when it gets none."""
    if o.get('all_day') or o.get('kind') in ('task', 'ooo') or (o.get('links') or {}).get('todo'):
        return None
    if str(o.get('status', '')).upper() in ('CANCELLED', 'DONE'):
        return None
    override = o.get('meeting_reminder')
    if override is not None:
        return None if int(override) < 0 else int(override)
    s = meeting_settings(conf)
    if not s['on']:
        return None
    if meetings.event_link(o) is None and o.get('kind') != 'meeting' and not s['all_events']:
        return None
    return s['minutes']


def meeting_due(organizer, conf: dict, start: dt.datetime, end: dt.datetime, kind: str = 'meeting') -> list[dict]:
    """Meeting popups whose time is in ``[start, end)``."""
    out = []
    for o in organizer.calendar.occurrences(start - dt.timedelta(days=1), end + dt.timedelta(days=8)):
        minutes = meeting_minutes(o, conf)
        if minutes is None or not isinstance(o['start'], dt.datetime):
            continue
        at = o['start'] - dt.timedelta(minutes=minutes)
        if start <= at < end:
            link = meetings.event_link(o)
            out.append({'kind': kind, 'id': o['uid'], 'instance': o['instance'], 'minutes': minutes, 'at': at,
                        'title': o['title'], 'start': o['start'], 'end': o['end'], 'all_day': False,
                        'location': o.get('location', ''), 'link': link, 'calendar': o.get('calendar_name', ''),
                        'event_kind': o.get('kind', 'event')})
    out.sort(key=lambda r: r['at'])
    return out


def pending_meetings(organizer, log: ReminderLog, conf: dict, now: dt.datetime | None = None,
                     kind: str = 'meeting') -> list[dict]:
    """Meeting popups to show now: due since the last check and not shown yet, plus snoozed ones whose time came."""
    now = now or dt.datetime.now()
    log.reload()
    since = min(log.last_run() or now, now - dt.timedelta(minutes=2))
    since = max(since, now - dt.timedelta(hours=MISSED_HOURS))
    found = [r for r in meeting_due(organizer, conf, since, now + dt.timedelta(seconds=1), kind)
             if not log.fired(r) and r['end'] > now]           # a meeting already over gets no popup
    if kind == 'meeting':
        found += [r for r in log.snoozed_due(now) if r.get('kind') == kind]
    return found


def missed_meetings(organizer, log: ReminderLog, conf: dict, now: dt.datetime | None = None) -> list[dict]:
    """At start: meeting popups that came due while the app was closed (at most ``MISSED_HOURS`` back), each
    marked ``missed``; shown once."""
    now = now or dt.datetime.now()
    log.reload()
    last = log.last_run()
    if last is None:
        return []
    since = max(last, now - dt.timedelta(hours=MISSED_HOURS))
    return [dict(r, missed=True) for r in meeting_due(organizer, conf, since, now) if not log.fired(r)]


def starts_in(r: dict, now: dt.datetime | None = None) -> str:
    """"starts in 5 min" · "starting now" · "started 3 min ago" · "ended" for a meeting popup."""
    now = now or dt.datetime.now()
    start, end = r['start'], r.get('end') or r['start']
    if isinstance(end, dt.datetime) and now >= end:
        return 'ended'
    minutes = round((start - now).total_seconds() / 60)
    if minutes >= 60:
        h, m = divmod(minutes, 60)
        return f'starts in {h} h' + (f' {m} min' if m else '')
    if minutes >= 1:
        return f'starts in {minutes} min'
    if minutes >= 0:
        return 'starting now'
    return f'started {-minutes} min ago'


def start_summary(organizer, log: ReminderLog, now: dt.datetime | None = None, hours_ahead: int = 24) -> dict:
    """On app start: reminders missed while closed (since the last run, at most 7 days) and what comes in the
    next ``hours_ahead`` hours (events and tasks), plus overdue tasks."""
    now = now or dt.datetime.now()
    last = log.last_run()
    missed = []
    if last is not None:
        since = max(last, now - dt.timedelta(days=7))
        missed = [r for r in due_between(organizer, since, now) if not log.fired(r)]
    upcoming = []
    for o in organizer.calendar.occurrences(now, now + dt.timedelta(hours=hours_ahead)):
        if (o.get('links') or {}).get('todo'):
            continue
        upcoming.append({'kind': 'event', 'title': o['title'], 'start': o['start'], 'all_day': o['all_day'],
                         'id': o['uid']})
    for t in organizer.todo.view('open'):
        due = parse_due(t.get('due'))
        if due is None:
            continue
        at = due if isinstance(due, dt.datetime) else dt.datetime.combine(due, dt.time(23, 59))
        if now <= at <= now + dt.timedelta(hours=hours_ahead):
            upcoming.append({'kind': 'task', 'title': t['title'], 'start': at,
                             'all_day': not isinstance(due, dt.datetime), 'id': t['id']})
    overdue = [t for t in organizer.todo.view('overdue')]
    upcoming.sort(key=lambda u: u['start'] if isinstance(u['start'], dt.datetime)
                  else dt.datetime.combine(u['start'], dt.time()))
    return {'missed': missed, 'upcoming': upcoming, 'overdue': overdue, 'last_run': last}
