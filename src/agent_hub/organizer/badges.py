"""Badge counts of the sidebar entries Calendar, To-do and Email (Qt-free).

* Calendar: events left today. * To-do: open tasks due today or overdue. * Email: unread messages in the cache
of the connected accounts plus drafts waiting in the outbox. Never raises; 0 when nothing is set up.
"""
from __future__ import annotations

import datetime as dt


def counts(org, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now()
    out = {'calendar': 0, 'todo': 0, 'mail': 0}
    try:
        day_end = dt.datetime.combine(now.date(), dt.time.max)
        occ = org.calendar.occurrences(now, day_end)
        out['calendar'] = len(occ)
    except Exception:
        pass
    try:
        out['todo'] = len(org.todo.view('today', now.date()))
    except Exception:
        pass
    try:
        mail = org.mail
        unread = 0
        if mail.connected():
            unread = sum(1 for m in mail.cache()['messages'].values() if 'Seen' not in (m.get('flags') or [])
                         and '\\Seen' not in (m.get('flags') or []) and str(m.get('folder', 'INBOX')).upper() == 'INBOX')
        out['mail'] = unread + len(mail.outbox.items('pending'))
    except Exception:
        pass
    return out
