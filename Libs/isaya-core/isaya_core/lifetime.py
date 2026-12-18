"""When an app's server stops: with the app's last window (decision 0004, ecosystem decision 0016).

One `Lifetime` per server. The pages report to it, and it knows which of them are open:
  seen(page)     a heartbeat. `page` is an id the page made when it loaded; a page without one shares the id "".
  bye(page)      this page is closing or reloading. It never counts for another page, so a second window, a pop-out or a
                 hidden window (whose timers can slow down to one a minute) keeps the server alive.
  loading()      a browser asked for the page: its first heartbeat comes soon.
  hold()         a launcher is about to open a window. False when the server is stopping already.
  work()         `with lifetime.work():` around a save, a copy or a backup. The server never stops inside it.
  ping()         what /ping tells the launcher.

Only a server that a launcher started stops by itself: it calls start(stop). Without start() the pages are only counted.
check() decides, once a second:
  - after the last goodbye: `closing_seconds` without any page heard or loading, then stop;
  - after silence without a goodbye (the browser crashed): `silence_seconds`, and then only when window_open() is False too;
  - time the PC slept does not count;
  - running work is waited for, and a page that comes back meanwhile keeps the server.
Standard library only. Nothing here touches a file, a window or a port by itself.
"""
import re
import threading
import time
from contextlib import contextmanager

CLOSING_SECONDS = 5  # a reload is heard again well within this
SILENCE_SECONDS = 30 * 60  # no goodbye and no heartbeat for this long: the browser is gone
LOADING_SECONDS = 60  # from the page's request to its first heartbeat, on a slow start
HOLD_SECONDS = 20  # from a launcher's word to the page's request
CHECK_SECONDS = 1
SLEPT_SECONDS = 30  # a gap this long between two checks: the PC slept
PAGE_ID = re.compile(r"[A-Za-z0-9-]{1,64}", re.ASCII)


def page_id(value):
    """A page's id as it was sent, or "" for a page that sent none (or something else)."""
    return value if isinstance(value, str) and PAGE_ID.fullmatch(value) else ""


class Lifetime:
    """The open pages of one server, its running work, and when to stop."""

    def __init__(self, window_open=None, clock=time.monotonic):
        self.window_open = window_open or (lambda: False)  # asks Windows whether a window of this app is there
        self.clock = clock
        self.closing_seconds = CLOSING_SECONDS
        self.silence_seconds = SILENCE_SECONDS
        self._lock = threading.Condition()
        self._pages = {}  # page id -> when it was last heard
        self._loads = []  # until when each requested page may take for its first heartbeat
        self._held = None  # until when a launcher's window is expected
        self._last = None  # the last heartbeat of any page
        self._quiet_since = clock()  # since when no page is open (the start, or the last goodbye)
        self._said_bye = False  # the last page that was open said goodbye
        self._work = 0
        self._checked = None
        self._stop = None
        self.stopping = False

    # ---- what the pages and the launcher say

    def seen(self, page=None):
        page = page_id(page)
        with self._lock:
            if page not in self._pages and self._loads:
                self._loads.pop(0)
            self._last = self._pages[page] = self.clock()
            self._said_bye, self._held = False, None  # a window is there: nothing is expected any more

    def bye(self, page=None):
        page = page_id(page)
        with self._lock:
            if self._pages.pop(page, None) is None and self._loads:
                self._loads.pop(0)  # closed before its first heartbeat
            if not self._pages:
                self._quiet_since, self._said_bye = self.clock(), True

    def loading(self):
        with self._lock:
            self._held = None
            self._loads.append(self.clock() + LOADING_SECONDS)

    def hold(self):
        with self._lock:
            if self.stopping:
                return False
            self._held = self.clock() + HOLD_SECONDS
            return True

    def pages(self):
        """The ids of the pages that are open now."""
        with self._lock:
            return list(self._pages)

    def ping(self):
        """{since_poll[, closed][, stopping]}: seconds since the last heartbeat (None before the first one); `closed` when the last
        open page said goodbye; `stopping` when the server is on its way out (its port is free in a moment)."""
        with self._lock:
            out = {"since_poll": None if self._last is None else round(self.clock() - self._last, 1)}
            if self._said_bye:
                out["closed"] = True
            if self.stopping:
                out["stopping"] = True
            return out

    # ---- work that is finished before a stop

    @contextmanager
    def work(self):
        with self._lock:
            self._work += 1
        try:
            yield
        finally:
            with self._lock:
                self._work -= 1
                self._lock.notify_all()

    def wait_idle(self, timeout=None):
        """Waits until no work runs. False when `timeout` seconds were not enough."""
        with self._lock:
            return self._lock.wait_for(lambda: self._work == 0, timeout)

    # ---- stopping

    def check(self):
        """True when the server should stop now (said once: `stopping` is set then)."""
        with self._lock:
            now = self.clock()
            if self._checked is not None and now - self._checked > SLEPT_SECONDS:
                self._skip(now - self._checked)
            self._checked = now
            if self.stopping or self._open(now) or self._work:
                return False
            if now - self._quiet_since < (self.closing_seconds if self._said_bye else self.silence_seconds):
                return False
            silent = not self._said_bye
        if silent and self._window():  # outside the lock: it asks Windows
            with self._lock:
                self._quiet_since = self.clock()
            return False
        with self._lock:
            if self._open(self.clock()) or self._work or self.stopping:
                return False
            self.stopping = True
            return True

    def _open(self, now):
        """True while a page is open, loading or expected. A page silent for too long does not count any more."""
        self._loads = [t for t in self._loads if t > now]
        if self._held is not None and self._held <= now:
            self._held = None
        gone = [p for p, t in self._pages.items() if now - t >= self.silence_seconds]
        for p in gone:
            del self._pages[p]
        if gone and not self._pages:
            self._said_bye = False
            self._quiet_since = now - self.silence_seconds  # the silence is over already: only the window is still asked
        return bool(self._pages or self._loads or self._held is not None)

    def _skip(self, gap):
        """The PC slept for `gap` seconds: nothing of it counts as silence."""
        self._pages = {p: t + gap for p, t in self._pages.items()}
        self._loads = [t + gap for t in self._loads]
        self._quiet_since += gap
        if self._held is not None:
            self._held += gap

    def _window(self):
        try:
            return bool(self.window_open())
        except Exception:
            return False

    def start(self, stop, sleep=time.sleep):
        """Watch from now on, in the background. `stop()` is called once, when no page is left and no work runs."""
        self._stop = stop

        def loop():
            while not self.stopping:
                sleep(CHECK_SECONDS)
                if self.check():
                    stop()
        threading.Thread(target=loop, daemon=True, name="lifetime").start()

    def quit(self, stop):
        """A launcher asked for it (this server runs older code): finish the running work, then stop(). Never blocks."""
        with self._lock:
            self.stopping = True

        def run():
            self.wait_idle()
            stop()
        threading.Thread(target=run, daemon=True, name="quit").start()
