"""A tiny event loop with Qt-like helpers, without Qt.

* ``Loop`` — one thread runs posted callables in order; ``call_later`` replaces ``QTimer.singleShot``. A call
  bound to an ``owner`` is skipped when the owner was closed (``owner.closed`` true), like Qt's context object.
* ``Signal`` — a per-instance list of callbacks, called synchronously on the thread that emits (engine code
  always emits on the loop thread; worker threads post their emits to the loop).
* ``Process`` — a subprocess whose output, exit and errors arrive as signals on the loop.
* ``Worker`` — run a function on a thread, deliver its result on the loop.
"""
from __future__ import annotations

import heapq
import itertools
import os
import queue
import subprocess
import threading
import time
import traceback


class Signal:
    """Descriptor: ``obj.sig.connect(fn)``, ``obj.sig.emit(*args)``, ``obj.sig.disconnect(fn)``."""

    def __init__(self, *types):
        self.name = ''

    def __set_name__(self, owner, name):
        self.name = '_sig_' + name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        bound = obj.__dict__.get(self.name)
        if bound is None:
            bound = obj.__dict__[self.name] = BoundSignal()
        return bound


class BoundSignal:
    def __init__(self):
        self._slots = []
        self._lock = threading.Lock()

    def connect(self, fn):
        with self._lock:
            self._slots.append(fn)

    def disconnect(self, fn=None):
        with self._lock:
            if fn is None:
                self._slots.clear()
            elif fn in self._slots:
                self._slots.remove(fn)

    def emit(self, *args):
        with self._lock:
            slots = list(self._slots)
        for fn in slots:
            try:
                fn(*args)
            except Exception:                       # one failing listener never stops the others
                traceback.print_exc()


class Loop:
    def __init__(self, name: str = 'agent-hub-engine'):
        self._queue: queue.Queue = queue.Queue()
        self._timers: list = []
        self._count = itertools.count()
        self._lock = threading.Lock()
        self._stop = False
        self.thread = threading.Thread(target=self._run, name=name, daemon=True)
        self.thread.start()

    # ---- posting
    def call_soon(self, fn, *args, owner=None):
        self._queue.put((fn, args, owner))

    def call_later(self, ms: int, fn, *args, owner=None):
        with self._lock:
            heapq.heappush(self._timers, (time.monotonic() + max(0, ms) / 1000, next(self._count), fn, args, owner))
        self._queue.put(None)                       # wake up

    def in_loop(self) -> bool:
        return threading.current_thread() is self.thread

    def run_sync(self, fn, *args, timeout: float = 30.0):
        """Run ``fn`` on the loop and return its result (or raise its exception). From the loop: direct call."""
        if self.in_loop():
            return fn(*args)
        done = threading.Event()
        box = {}

        def call():
            try:
                box['value'] = fn(*args)
            except BaseException as exc:            # re-raised in the caller
                box['error'] = exc
            finally:
                done.set()
        self.call_soon(call)
        if not done.wait(timeout):
            raise TimeoutError('the engine did not answer in time')
        if 'error' in box:
            raise box['error']
        return box.get('value')

    def stop(self):
        self._stop = True
        self._queue.put(None)
        if not self.in_loop():
            self.thread.join(5)

    # ---- running
    def _due(self):
        now = time.monotonic()
        out = []
        with self._lock:
            while self._timers and self._timers[0][0] <= now:
                _, _, fn, args, owner = heapq.heappop(self._timers)
                out.append((fn, args, owner))
            wait = (self._timers[0][0] - now) if self._timers else 0.5
        return out, max(0.0, min(wait, 0.5))

    def _call(self, item):
        fn, args, owner = item
        if owner is not None and getattr(owner, 'closed', False):
            return
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()

    def _run(self):
        while not self._stop:
            due, wait = self._due()
            for item in due:
                self._call(item)
            try:
                item = self._queue.get(timeout=wait)
            except queue.Empty:
                continue
            if item is not None:
                self._call(item)


_LOOP = None
_LOOP_LOCK = threading.Lock()


def shared() -> Loop:
    global _LOOP
    with _LOOP_LOCK:
        if _LOOP is None or not _LOOP.thread.is_alive():
            _LOOP = Loop()
        return _LOOP


class Owner:
    """Base for engine objects: ``closed`` cancels the delayed calls bound to the object."""
    closed = False

    def close(self):
        self.closed = True


class Worker(Owner):
    """``Worker(loop, fn, on_done, on_error)`` runs ``fn()`` on a thread; callbacks run on the loop."""

    def __init__(self, loop: Loop, fn, on_done=None, on_error=None):
        self.loop = loop
        self.cancelled = False
        self.thread = threading.Thread(target=self._run, args=(fn, on_done, on_error), daemon=True)
        self.thread.start()

    def _run(self, fn, on_done, on_error):
        try:
            value = fn()
        except Exception as exc:
            if on_error is not None:
                self.loop.call_soon(on_error, exc)
            return
        if on_done is not None and not self.cancelled:
            self.loop.call_soon(on_done, value)

    def wait(self, timeout: float = 2.0):
        self.thread.join(timeout)

    def running(self) -> bool:
        return self.thread.is_alive()


class Process(Owner):
    """subprocess.Popen with signals delivered on the loop: started, stdout(bytes), stderr(bytes),
    finished(exit code), failed(message)."""
    started = Signal()
    stdout = Signal(bytes)
    stderr = Signal(bytes)
    finished = Signal(int)
    failed = Signal(str)

    def __init__(self, loop: Loop):
        self.loop = loop
        self.popen = None

    @property
    def running(self) -> bool:
        return self.popen is not None and self.popen.poll() is None

    def start(self, program: str, args: list, cwd=None, env=None, stdin_data: bytes | None = None):
        if self.running:
            return
        flags = 0
        if os.name == 'nt':
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            self.popen = subprocess.Popen([program, *args], cwd=str(cwd) if cwd else None, env=env,
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          bufsize=0, creationflags=flags)
        except OSError as exc:
            self.popen = None
            self.loop.call_soon(self.failed.emit, str(exc), owner=self)
            return
        popen = self.popen
        self.loop.call_soon(self.started.emit, owner=self)
        if stdin_data is not None:
            def feed():
                try:
                    popen.stdin.write(stdin_data)
                    popen.stdin.close()
                except OSError:
                    pass
            threading.Thread(target=feed, daemon=True).start()
        out = threading.Thread(target=self._pump, args=(popen.stdout, self.stdout), daemon=True)
        err = threading.Thread(target=self._pump, args=(popen.stderr, self.stderr), daemon=True)
        out.start()
        err.start()

        def wait():
            code = popen.wait()
            out.join(5)
            err.join(5)
            self.loop.call_soon(self.finished.emit, int(code), owner=self)
        threading.Thread(target=wait, daemon=True).start()

    def _pump(self, stream, signal):
        try:
            while True:
                chunk = stream.read1(65536) if hasattr(stream, 'read1') else stream.read(65536)
                if not chunk:
                    break
                self.loop.call_soon(signal.emit, bytes(chunk), owner=self)
        except (OSError, ValueError):
            pass

    def write(self, data: bytes):
        if self.running and self.popen.stdin:
            try:
                self.popen.stdin.write(data)
                self.popen.stdin.flush()
            except (OSError, ValueError):
                pass

    def close_write(self):
        if self.popen is not None and self.popen.stdin:
            try:
                self.popen.stdin.close()
            except OSError:
                pass

    def terminate(self):
        if self.running:
            try:
                self.popen.terminate()
            except OSError:
                pass

    def kill(self):
        if self.running:
            try:
                self.popen.kill()
            except OSError:
                pass
