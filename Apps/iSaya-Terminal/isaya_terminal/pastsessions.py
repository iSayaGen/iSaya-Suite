r"""Sessions from before the install, added to the event log's archive after one yes (decision 0024).

  Past(provider, data, known, busy, stopping)     known(): the session ids that are never offered: those the log holds and those forgotten
    .state()           what the page shows: {"phase", "found", "archived", "read", "folder"}. phase: "" (nothing to add), "ask" (the popup),
                       "later" (a person said not now: a link in the Sessions list), "reading", "ready" (added at the next start)
    .look(folder)      count what the log does not know (background, at server start, or in a folder a person names)
    .decide(yes, folder, archived)   the person's answer; yes starts the reading, archived sessions only when asked for
    .read()            transcript by transcript into DATA\past\<id>.jsonl, with a rest after each, so nobody notices. Goes on after a restart
  merge(data)          at server start, before anything reads the log: the finished files go into the archive as one file

Why not at once: an event's id is its place in archive + log. Lines added to the archive shift every id, which an open page counts by.
Nothing here knows a harness: which sessions there are and what they hold comes from the provider (past_sessions, past_events).
"""
import json
import threading
import time
from contextlib import nullcontext
from pathlib import Path

from . import events
from . import vaultlib
from isaya_core import store

FOLDER, STATE = "past", "state.json"


def _state(data):
    got = store.read_lenient(Path(data) / FOLDER / STATE, {})
    return got if isinstance(got, dict) else {}


def _save(data, **new):
    folder = Path(data) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    store.write_whole(folder / STATE, {**_state(data), **new})


def merge(data, log=None):
    """The finished files into the archive. Returns how many sessions came in. Raises when that did not work: nothing is changed then."""
    state = _state(data)
    if state.get("phase") != "ready":
        return 0
    files = sorted((Path(data) / FOLDER).glob("*.jsonl"))
    if files:
        events.add_past(files, state["batch"], log)  # a second try with the same batch changes nothing
    for f in files:
        f.unlink()
    _save(data, phase="added", folder="")
    return len(files)


class Past:
    def __init__(self, provider, data, known, busy=nullcontext, stopping=lambda: False, rest=time.sleep):
        self.provider, self.data, self.known = provider, Path(data), known
        self.busy, self.stopping, self.rest = busy, stopping, rest
        self.todo, self.problem = [], ""
        self._lock = threading.Lock()

    def state(self):
        s = _state(self.data)
        phase = s.get("phase") or "ask"
        archived = sum(r["archived"] for r in self.todo)
        found = len(self.todo) - archived
        if phase in ("ask", "later", "added"):  # only archived ones: a line in the list, never a popup
            phase = "" if not self.todo else "ask" if phase == "ask" and found else "later"
        return {"phase": phase, "found": found, "archived": archived, "read": s.get("read", 0), "folder": s.get("folder", ""), "problem": self.problem}

    def look(self, folder=None):
        """ValueError when that folder holds no sessions."""
        skip = {*self.known(), *(_state(self.data).get("nothing") or ())}
        rows = {r["id"]: r for r in self.provider.past_sessions(folder)}  # by id: one session in two folders counts once
        self.todo = [r for sid, r in rows.items() if sid not in skip]
        return len(self.todo)

    def start(self):
        """At server start: what is there, and go on with a reading that was cut off."""
        s = _state(self.data)
        try:
            self.look(s.get("folder") or None)
        except (OSError, ValueError) as e:
            self.problem = str(e)
        if s.get("phase") == "reading":
            self.read()

    def decide(self, yes, folder=None, archived=False):
        if folder is not None:
            self.look(folder)
        if _state(self.data).get("phase") in ("reading", "ready"):
            return
        if not yes:
            _save(self.data, phase="later")
        elif self.todo:
            _save(self.data, phase="reading", read=0, folder=str(folder or ""), archived=bool(archived), batch=f"{time.time():.0f}")
            threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        if not self._lock.acquire(blocking=False):
            return  # one reading at a time
        try:
            s, home = _state(self.data), self.data / FOLDER
            nothing = set(s.get("nothing") or ())
            for n, row in enumerate([r for r in self.todo if s.get("archived") or not r["archived"]], 1):
                if self.stopping():
                    return
                out = home / f"{row['id']}.jsonl"
                if not out.exists():
                    t = time.monotonic()
                    with self.busy():
                        try:
                            got = self.provider.past_events(row["file"])
                        except OSError:
                            got = []  # gone or locked: left out
                        if got:
                            vaultlib.write_atomic(out, "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in got), bak=False)
                        else:
                            nothing.add(row["id"])
                    self.rest(min(2, time.monotonic() - t))  # as long a rest as the work took
                _save(self.data, read=n, nothing=sorted(nothing))
            _save(self.data, phase="ready", read=len(list(home.glob("*.jsonl"))))
        except (OSError, store.StoreError) as e:
            self.problem = f"Older sessions could not be read ({e.__class__.__name__}). Tried again at the next start."
        finally:
            self._lock.release()
