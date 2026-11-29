"""Event log with sequence numbers: every client sees the same events in the same order, and a client that
reconnects asks for everything after the last sequence number it saw (``since``)."""
from __future__ import annotations

import collections
import secrets
import threading
import time


class EventLog:
    def __init__(self, keep: int = 20000):
        self.epoch = secrets.token_hex(6)           # changes when the engine restarts: clients resync
        self.seq = 0
        self._events = collections.deque(maxlen=keep)
        self._cond = threading.Condition()
        self._listeners = []

    def publish(self, event_type: str, /, **payload) -> dict:
        with self._cond:
            self.seq += 1
            event = {'seq': self.seq, 'epoch': self.epoch, 'type': event_type, 'time': round(time.time(), 3), **payload}
            self._events.append(event)
            self._cond.notify_all()
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(event)
            except Exception:
                pass
        return event

    def since(self, seq: int) -> tuple[list[dict], bool]:
        """Events after ``seq``; the flag is False when some were dropped (the client must reload its state)."""
        with self._cond:
            events = [e for e in self._events if e['seq'] > seq]
            complete = not self._events or self._events[0]['seq'] <= seq + 1 or seq >= self.seq
            return events, complete

    def wait(self, seq: int, timeout: float) -> list[dict]:
        with self._cond:
            if self.seq <= seq:
                self._cond.wait(timeout)
            return [e for e in self._events if e['seq'] > seq]

    def listen(self, fn):
        with self._cond:
            self._listeners.append(fn)

    def unlisten(self, fn):
        with self._cond:
            if fn in self._listeners:
                self._listeners.remove(fn)
