"""What the person has already seen: one small file, `visits.json`, in the data folder.

Per file (keyed with isaya_core.ids.path_key) it holds the mtime last seen and when. It also holds the time of the last sign of life
and the current session: a session is one stretch of the window being open, and it ends when the window has been gone
for SESSION_GAP seconds. A session keeps its baseline (`base`, the last sign of life of the session before) for as long
as it lasts, so a reload or a second window never resets "since your last visit".

The rule for Changed: a file counts as changed when its mtime is newer than the mtime last seen; a file never seen counts
when it is newer than the baseline. No baseline (the very first session) means nothing counts.

A missing or broken file is an empty start, never a crash. A failed write is dropped; the memory still has the answer.
The file is written whole, to a temp file in the same folder and then os.replace, so a crash never leaves half of it.
"""
import json
import math
import os
import threading
import time

from isaya_core.store import StoreError, write_whole

SESSION_GAP = 300.0  # seconds without a sign of life that end a session
SAVE_EVERY = 60.0  # the sign of life is written at most this often when nothing else was worth a write
MAX_FILES = 20000  # records kept: the oldest looks go first
NAME = "visits.json"
VERSION = 1


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _day(ts):
    t = time.localtime(ts)
    return t.tm_year, t.tm_yday


def _clean(raw):
    """(last_visit, session, files) from whatever was in the file; empty parts for anything unusable."""
    if not isinstance(raw, dict):
        return None, None, {}
    last = raw["last_visit"] if _num(raw.get("last_visit")) else None
    session = raw.get("session")
    if isinstance(session, dict) and (session.get("base") is None or _num(session.get("base"))):
        away = session.get("away")
        session = {"base": session.get("base"), "first_run": session.get("first_run") is True, "first_day": session.get("first_day") is True,
                   "away": away if _num(away) else None, "handed": session.get("handed") is True}
    else:
        session = None
    files = {}
    if isinstance(raw.get("files"), dict):
        for k, v in raw["files"].items():
            if isinstance(k, str) and isinstance(v, dict) and _num(v.get("mtime")) and _num(v.get("at")):
                files[k] = {"mtime": v["mtime"], "at": v["at"]}
    if last is None:
        session = None
    return last, session, files


class Visits:
    """What the person has already seen: per file the mtime last seen, kept in visits.json."""
    def __init__(self, home, clock=time.time):
        self.path = os.path.join(os.fspath(home), NAME)
        self._clock = clock
        self._lock = threading.Lock()
        self.version = 0  # moves whenever the answer to "what changed" could have moved
        self._saved = 0.0
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                raw = json.load(f)
        except (OSError, ValueError, RecursionError):
            raw = None
        self._last, self._session, self._files = _clean(raw)

    # ---- the session

    def _begin(self, now):
        """Makes sure there is a session for this moment: continues the running one or starts a new one."""
        last = self._last
        if self._session is not None and last is not None and now - last <= SESSION_GAP:  # also when the clock went back
            return
        first_run = last is None
        self._session = {"base": last, "first_run": first_run, "first_day": first_run or _day(last) != _day(now),
                         "away": None if first_run else max(0.0, now - last), "handed": False}
        self._last = now
        self.version += 1
        self._save(now)

    def touch(self, now=None):
        """A sign of life (the page's heartbeat). Cheap: it writes at most once in SAVE_EVERY seconds."""
        now = self._clock() if now is None else now
        with self._lock:
            self._begin(now)
            self._last = now
            if now - self._saved >= SAVE_EVERY:
                self._save(now)

    def session(self, now=None):
        """A copy of the session's facts: base, first_run, first_day, away, handed."""
        now = self._clock() if now is None else now
        with self._lock:
            self._begin(now)
            return dict(self._session)

    def take_start(self, now=None):
        """What the page needs to decide whether to open Pick up on its own: handed out once per session, then None."""
        now = self._clock() if now is None else now
        with self._lock:
            self._begin(now)
            s = self._session
            if s["handed"]:
                return None
            s["handed"] = True
            self._last = now
            self._save(now)
            return {"first_run": s["first_run"], "first_day": s["first_day"], "away": s["away"]}

    # ---- the files

    def look(self, key, mtime, now=None):
        """The person was shown this file, as it was at `mtime`."""
        now = self._clock() if now is None else now
        with self._lock:
            self._begin(now)
            self._files[key] = {"mtime": float(mtime), "at": now}
            if len(self._files) > MAX_FILES:
                for k in sorted(self._files, key=lambda k: self._files[k]["at"])[:MAX_FILES // 10]:
                    del self._files[k]
            self._last = now
            self.version += 1
            self._save(now)

    def changed(self, key, mtime):
        """(changed, since): whether the file is new to the person, and from when."""
        with self._lock:
            seen = self._files.get(key)
            if seen:
                return mtime > seen["mtime"], seen["at"]
            base = self._session["base"] if self._session else None
            return base is not None and mtime > base, base

    # ---- the file on disk

    def save(self):
        """Writes the last sign of life now: a page is closing. Nothing before the first one."""
        with self._lock:
            if self._last is not None:
                self._save(self._clock())

    def _save(self, now):
        data = {"v": VERSION, "last_visit": self._last, "session": self._session, "files": self._files}
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            write_whole(self.path, data)  # the core's atomic write: temp name per thread, fsync, retries on Windows locks
            self._saved = now
        except (OSError, ValueError, StoreError):
            pass
