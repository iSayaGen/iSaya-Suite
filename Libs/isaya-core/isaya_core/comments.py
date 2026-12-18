r"""Comments on Markdown blocks, shared by every iSaya app (format: formats\comments.md). A comment never touches the `.md`.

Files, in the shared data folder (`places.data_folder()`):
    comments.json   the store, format 2, keyed by device-neutral keys (keys.py)
    comments.lock   one OS lock (isaya_core.store) around every read-change-write

Command line:
    python -m isaya_core migrate [--report]    moves pins.json (format 1, iSaya-md's) into comments.json, see migrate()

Two kinds of users:
- A writer (iSaya-md's server and its `run.py pin`) uses `Comments`: every change takes the lock, reads the file again and
  writes it whole. A file that makes no sense is kept aside as `comments.broken-<time>.json` and the store starts empty, with a
  line for the person; a file that cannot be read right now is never overwritten (StoreError).
- A reader (the Terminal) uses `read()`: no lock, nothing created, renamed or written; a file it cannot use shows nothing and
  says why.

Both see a device-local view: entries keyed by `ids.path_key` of the local path, with the local `path`. The core turns the
stored neutral keys into local paths on read and back on write; an entry whose key has no path on this device (a `local:` key
of another device, a label this device does not know) is left out of the view and written back as it was.

A pin: `id` (8 hex), `text`, `state` (open, sent, done, needs, review), `el` (the block kind), `ts`, `x`/`y` (0), `anchor`
{hash, pos, heading, excerpt, sample, size} and, once an agent answered, `report`/`reason`; while handed to a session `before`
and `auto`. Unknown fields are kept when the file is written again. The anchor is the block as it was when it was pinned and
never changes on its own; where a pin is now is worked out by the page with the shared block parser (web\isaya-blocks.js).
`normalise` here must equal `normalise` there (tests\pins-vectors.json).

The old place: iSaya-md's `pins.json` (format 1, full local paths) in the same data folder. While a live pins.json FILE is
there, every call refuses with a line naming migrate (else the comments would look empty and the first new one would start a
second store). After migrate a folder named pins.json stands there (the tripwire), so an old writer fails loudly.
"""
import contextlib
import hashlib
import json
import math
import os
import re
import secrets
import threading
import time
from pathlib import Path

from . import ids, keys, places, store
from .store import StoreError

NAME = "comments.json"
LOCK_NAME = "comments.lock"
OLD_NAME = "pins.json"
OLD_LOCK = "pins.lock"
VERSION = 2
OLD_VERSION = 1
STATES = ("open", "sent", "done", "needs", "review")
ANSWERS = {"done": "done", "needs-you": "needs", "to-review": "review"}  # the words of `run.py pin`, and the states they mean
ID = re.compile(r"[0-9a-f]{8}")
MAX_TEXT = 2000
MAX_BLOCK = 2_000_000  # a block sent with a new pin
MAX_PER_FILE = 300  # only new pins are held to this; a moved file brings all of its own
MAX_EXCERPT = 120
MAX_HEADING = 200
SAMPLE = 2000  # how much of a block is kept: what a changed block is compared with, and what finds it in a moved file
TRASH_KEEP = 50  # deleted pins the undo can still reach
PROBE = 48  # characters of a block that are looked for first; the hash then decides

SPACE = re.compile(r"[ \t\n\r\f\v]+")  # ASCII only, spelled out: \s means something else in Python and in JavaScript
MIGRATE = "python -m isaya_core migrate"
NOT_MOVED = (f"Comments are still in pins.json, not yet in comments.json. Run: {MIGRATE}. Nothing was changed.")
SPLIT = (f"Comments are in two files: pins.json and comments.json. Run: {MIGRATE}. Nothing was changed.")


class Missing(Exception):
    """No pin with this id, or not one this change can work on."""


class Full(Exception):
    """This file has as many pins as a new pin may join."""


class NotDone(Exception):
    """This pin is not ticked off. state: what it is now."""

    def __init__(self, state):
        super().__init__(state)
        self.state = state


class NotSent(Exception):
    """This pin is not waiting for a session. state: what it is now."""

    def __init__(self, state):
        super().__init__(state)
        self.state = state


class TooLong(Exception):
    """A report longer than a pin keeps. It is refused, never cut."""


class _Broken(Exception):
    pass


# ---------- text

def normalise(text):
    """White space runs become one space, and the ends go. Line endings and indentation stop mattering."""
    return SPACE.sub(" ", text).strip(" ")


def digest(norm):
    """Short fingerprint of a normalised text, used to match a comment's anchor again."""
    return hashlib.sha256(norm.encode("utf-8", "replace")).hexdigest()[:32]


def make_anchor(block, pos, heading):
    """The block as it is now. pos: its number among the file's blocks. heading: the nearest heading above it."""
    norm = normalise(block)
    return {"hash": digest(norm), "pos": pos, "heading": normalise(heading)[:MAX_HEADING], "excerpt": norm[:MAX_EXCERPT],
            "sample": norm[:SAMPLE], "size": len(norm)}


def _whole(text, at, size):
    """True when text[at:at+size] does not start or end in the middle of a word."""
    end = at + size
    return end <= len(text) and (at == 0 or text[at - 1] == " ") and (end == len(text) or text[end] == " ")


def contains(text, norm):
    """Whether this normalised block lies in this normalised file."""
    at = text.find(norm)
    while at >= 0:
        if _whole(text, at, len(norm)):
            return True
        at = text.find(norm, at + 1)
    return False


def holds(text, anchor):
    """Whether this normalised file has the block of this anchor, word for word."""
    size, probe = anchor["size"], anchor["sample"][:PROBE]
    if not probe:
        return False
    at = text.find(probe)
    while at >= 0:
        if _whole(text, at, size) and digest(text[at:at + size]) == anchor["hash"]:
            return True
        at = text.find(probe, at + 1)
    return False


# ---------- the shape

def _empty():
    return {"v": VERSION, "files": {}, "trash": [], "aside": []}


def is_pin(pin):
    """True when `pin` has the shape of a pin: id, text, a known state and a valid anchor."""
    if not isinstance(pin, dict) or not isinstance(pin.get("id"), str) or not isinstance(pin.get("text"), str) or pin.get("state") not in STATES:
        return False
    a = pin.get("anchor")
    return (isinstance(a, dict) and all(isinstance(a.get(n), str) for n in ("hash", "heading", "excerpt", "sample"))
            and type(a.get("pos")) is int and type(a.get("size")) is int)


def valid(data, version=VERSION):
    """True for a whole store of this format number (2: comments.json; 1: iSaya-md's old pins.json)."""
    if not isinstance(data, dict) or type(data.get("v")) is not int or data["v"] != version or not isinstance(data.get("files"), dict):
        return False
    if not isinstance(data.get("trash", []), list) or not isinstance(data.get("aside", []), list):
        return False
    return all(isinstance(e, dict) and isinstance(e.get("path"), str) and isinstance(e.get("pins"), list) and all(is_pin(p) for p in e["pins"])
               for e in data["files"].values()) and all(isinstance(t, dict) and isinstance(t.get("path"), str) and is_pin(t.get("pin"))
                                                        for t in data.get("trash", []))


def _table():
    try:
        return keys.roots()
    except places.PlacesError as e:
        raise StoreError(f"Comments cannot name their files: {e}") from None


def to_view(raw, table):
    """(view, hidden): the stored store with local paths, and what has no path on this device (kept as it is)."""
    view = {k: v for k, v in raw.items() if k not in ("files", "trash")}
    view["files"], view["trash"] = {}, []
    hidden = {"files": {}, "trash": []}
    for k, entry in raw["files"].items():
        p = keys.local(entry["path"], table)
        if p is None:
            hidden["files"][k] = entry
            continue
        vk = ids.path_key(p)
        if vk in view["files"]:  # two keys of one file (e.g. written before a root was added): one entry, no pin dropped
            view["files"][vk]["pins"].extend(entry["pins"])
        else:
            view["files"][vk] = {**entry, "path": str(p), "pins": list(entry["pins"])}
    for t in raw.get("trash", []):
        p = keys.local(t["path"], table)
        if p is None:
            hidden["trash"].append(t)
        else:
            view["trash"].append({**t, "path": str(p)})
    view.setdefault("aside", [])
    return view, hidden


def _trash_time(t):
    """Sort key of a trash entry: its `at` (seconds); a missing or odd one counts as the oldest. Never raises."""
    at = t.get("at")
    ok = isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at)
    return (1, at) if ok else (0, 0)


def to_raw(view, hidden, table, keep_trash=False):
    """The view written back with neutral keys; hidden entries as they were. The trash keeps its newest TRASH_KEEP (all of it
    with keep_trash, for the move)."""
    raw = {k: v for k, v in view.items() if k not in ("files", "trash")}
    raw["v"] = VERSION
    files = {}
    for entry in view["files"].values():
        nk = keys.neutral(entry["path"], table)
        k = keys.fold(nk)
        if k in files:
            files[k]["pins"].extend(entry["pins"])
        else:
            files[k] = {**entry, "path": nk}
    for k, entry in hidden["files"].items():
        if k in files:
            files[k]["pins"].extend(entry["pins"])
        else:
            files[k] = entry
    raw["files"] = files
    raw["trash"] = hidden["trash"] + [{**t, "path": keys.neutral(t["path"], table)} for t in view["trash"]]
    raw["trash"].sort(key=_trash_time)  # oldest first, whichever device deleted it, so the cut below drops the oldest
    if not keep_trash:
        del raw["trash"][:-TRASH_KEEP]
    raw.setdefault("aside", [])
    return raw


def data_home():
    """(the shared data folder, "") or (None, why). Never raises."""
    try:
        return places.data_folder(), ""
    except places.PlacesError as e:
        return None, f"Comments have no folder: {e}"
    except Exception as e:
        return None, f"Comments have no folder ({e.__class__.__name__})."


def _old_live(home):
    """The refusal text while an old pins.json is a live FILE (in this folder, or in iSaya-md's own folder on a device where
    its step-1 move never ran), else ""."""
    if _sources(home):
        return SPLIT if os.path.lexists(os.path.join(home, NAME)) else NOT_MOVED
    return ""


# ---------- the writer

class Comments:
    """The comment store: reads and writes comments.json under a lock, with a cache keyed on the file's signature."""
    def __init__(self, home=None, why="", clock=time.time):
        """home: the folder of comments.json (the shared data folder), or None when it cannot be worked out (`why` says why).
        Comments() with no folder works out the shared data folder."""
        if home is None and not why:
            home, why = data_home()
        self.home = os.fspath(home) if home is not None else None
        self.path = os.path.join(self.home, NAME) if self.home is not None else None
        self._lock_path = os.path.join(self.home, LOCK_NAME) if self.home is not None else None
        self._why = why or "Comments have no folder."
        self._clock = clock
        self._state = threading.Lock()  # guards the fields below
        self._seen = self._signature(None)
        self._version = 1
        self._cached = None  # (signature, view): what the last read found
        self.trouble = ""  # why the store could not be read just now, for the person

    # ---- what moved

    def _signature(self, before):
        if self.path is None:
            return None
        try:
            st = os.stat(self.path)
            return st.st_mtime_ns, st.st_size, st.st_ino
        except FileNotFoundError:
            return None
        except OSError:
            return before

    def version(self):
        """Moves whenever the file changed, whoever changed it. Only a stat, so a heartbeat can ask every second."""
        with self._state:
            now = self._signature(self._seen)
            if now != self._seen:
                self._seen = now
                self._version += 1
            return self._version

    # ---- the file on disk (all of this runs under the lock)

    def _locked(self):
        if self.home is None:
            raise StoreError(self._why)
        try:
            os.makedirs(self.home, exist_ok=True)
        except OSError as e:
            raise StoreError(f"Comments could not be locked ({e.__class__.__name__}).") from None
        return store.locked(self._lock_path, "comments")

    def _load(self):
        """The stored file; None when there is none. StoreError: it could not be read. _Broken: it makes no sense."""
        raw = store._read_bytes(self.path)
        if raw is None:
            return None
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            raise _Broken from None
        if isinstance(data, dict) and isinstance(data.get("v"), int) and data["v"] > VERSION:
            raise StoreError(f"comments.json is format {data['v']}, newer than this isaya-core knows ({VERSION}). "
                             "Update isaya-core. Nothing was changed.")
        if not valid(data):
            raise _Broken
        data.setdefault("trash", [])
        data.setdefault("aside", [])
        return data

    def _fresh(self):
        """(view, hidden, table): a fresh read for a change. A broken file goes aside and the new empty store says so."""
        why = _old_live(self.home)
        if why:
            raise StoreError(why)
        table = _table()
        try:
            try:
                raw = self._load() or _empty()
            except _Broken:
                raw = _empty()
                raw["aside"].append(store._keep_aside(self.path, self._clock).name)  # the name only: a taken one is never used
                store.write_whole(self.path, raw)
        except OSError as e:
            raise StoreError(f"Comments could not be read ({e.__class__.__name__}). Nothing was changed.") from None
        view, hidden = to_view(raw, table)
        return view, hidden, table

    def _write(self, view, hidden, table):
        try:
            store.write_whole(self.path, to_raw(view, hidden, table))
        except StoreError:
            raise StoreError("Comments could not be saved. Nothing was changed.") from None

    def _change(self, fn):
        """fn(view) on a fresh read, then the whole file is written. What fn returns comes back."""
        with self._locked():
            view, hidden, table = self._fresh()
            result = fn(view)
            self._write(view, hidden, table)
            return result

    # ---- reading

    def data(self):
        """What is in the store (the local view), to read and not to change. A file that cannot be read gives the last good
        answer and sets `trouble`."""
        with self._state:
            now = self._signature(None)
            if self._cached and self._cached[0] == now:
                return self._cached[1]
        try:
            with self._locked():
                try:
                    view = self._fresh()[0]
                finally:
                    now = self._signature(None)
        except StoreError as e:
            self.trouble = str(e)
            return self._cached[1] if self._cached else _empty()
        self.trouble = ""
        with self._state:
            self._cached = (now, view)
        return view

    def gone(self, listed):
        """{key: entry} of the paths that are not in this set of listed keys."""
        return {k: e for k, e in self.data()["files"].items() if k not in listed and e["pins"]}

    # ---- changes

    @staticmethod
    def _find(data, pin_id):
        for k, entry in data["files"].items():
            for pin in entry["pins"]:
                if pin["id"] == pin_id:
                    return k, entry, pin
        raise Missing

    @staticmethod
    def _entry(data, path):
        return data["files"].setdefault(ids.path_key(path), {"path": str(path), "pins": []})

    @staticmethod
    def _new_id(data):
        taken = {p["id"] for e in data["files"].values() for p in e["pins"]} | {t["pin"]["id"] for t in data["trash"]}
        while True:
            pin_id = secrets.token_hex(4)
            if pin_id not in taken:
                return pin_id

    def add(self, path, text, block, pos, heading, kind):
        """A new pin on this block. Returns it."""
        anchor = make_anchor(block, pos, heading)

        def change(data):
            entry = self._entry(data, path)
            if len(entry["pins"]) >= MAX_PER_FILE:
                raise Full
            pin = {"id": self._new_id(data), "x": 0.0, "y": 0.0, "text": text[:MAX_TEXT], "el": str(kind)[:200], "ts": self._clock(), "state": "open",
                   "anchor": anchor}
            entry["pins"].append(pin)
            return pin
        return self._change(change)

    def set_text(self, pin_id, text):
        def change(data):
            self._find(data, pin_id)[2]["text"] = text[:MAX_TEXT]
        self._change(change)

    def set_state(self, pin_id, state, report=None, reason=None):
        """The pin's new state, and what the agent said, if it said anything. Returns the pin."""
        if state not in STATES:
            raise ValueError(state)

        def change(data):
            pin = self._find(data, pin_id)[2]
            pin["state"] = state
            if report is not None:
                pin["report"] = str(report)[:MAX_TEXT]
            if reason is not None:
                pin["reason"] = str(reason)[:MAX_TEXT]
            return pin
        return self._change(change)

    @staticmethod
    def _of_file(data, file_key, pin_ids):
        """{id: pin} of these pins of this file. Any pin that is not there raises Missing."""
        entry = data["files"].get(file_key)
        found = {p["id"]: p for p in entry["pins"]} if entry else {}
        if any(pin_id not in found for pin_id in pin_ids):
            raise Missing
        return found

    def require(self, file_key, pin_ids):
        """Raises Missing unless all of these pins are on this file. Only looks: for what must not start without them."""
        self._of_file(self.data(), file_key, pin_ids)

    def send(self, file_key, pin_ids, auto):
        """These pins of this file went to a session, in one write. auto: whether a `done` from the agent counts as done, kept on
        the pin because the agent reports from a process of its own. `before` is the state to go back to if no session comes of
        it, and what the last session said stays until a new report replaces it. Any pin that is not there stops it, and nothing
        changes."""
        def change(data):
            found = self._of_file(data, file_key, pin_ids)
            for pin_id in pin_ids:
                pin = found[pin_id]
                if pin["state"] != "sent":  # sent twice: what it goes back to is still what it was before the first time
                    pin["before"] = pin["state"]
                pin["state"], pin["auto"] = "sent", bool(auto)
        self._change(change)

    def reopen(self, pin_id):
        """No session came of it: the pin is what it was before it was sent, and a needs-you pin is back on Pick up."""
        def change(data):
            pin = self._find(data, pin_id)[2]
            if pin["state"] != "sent":
                raise NotSent(pin["state"])
            before = pin.pop("before", "open")
            pin["state"] = before if before in STATES and before != "sent" else "open"
            pin.pop("auto", None)
        self._change(change)

    def undone(self, pin_id):
        """A ticked-off pin is open again. Its text, report and reason stay."""
        def change(data):
            pin = self._find(data, pin_id)[2]
            if pin["state"] != "done":
                raise NotDone(pin["state"])
            pin["state"] = "open"
            pin.pop("before", None)
            pin.pop("auto", None)
        self._change(change)

    def answer(self, pin_id, word, text=""):
        """An agent's report on a pin: `word` is one of ANSWERS. Returns the pin. Only a pin that was handed to a session can be
        answered. With auto-tick off, a `done` waits for the person. The report replaces what the last session said."""
        if len(text) > MAX_TEXT:
            raise TooLong

        def change(data):
            pin = self._find(data, pin_id)[2]
            if pin["state"] != "sent":
                raise NotSent(pin["state"])
            state = ANSWERS[word]
            pin["state"] = "review" if state == "done" and pin.get("auto") is False else state
            pin.pop("before", None)
            pin.pop("report", None)
            pin.pop("reason", None)
            if text:
                pin["reason" if pin["state"] == "needs" else "report"] = text
            return pin
        return self._change(change)

    def repin(self, pin_id, path, block, pos, heading, kind):
        """The person put this pin on a block themselves: this is the one thing that gives a pin a new anchor."""
        anchor = make_anchor(block, pos, heading)

        def change(data):
            k, entry, pin = self._find(data, pin_id)
            pin["anchor"], pin["el"] = anchor, str(kind)[:200]
            if k != ids.path_key(path):
                entry["pins"].remove(pin)
                self._entry(data, path)["pins"].append(pin)
                self._tidy(data, k)
        self._change(change)

    def delete(self, pin_id):
        """Only the person does this. The pin waits in `trash`, for the undo."""
        def change(data):
            k, entry, pin = self._find(data, pin_id)
            entry["pins"].remove(pin)
            data["trash"].append({"path": entry["path"], "pin": pin, "at": self._clock()})
            del data["trash"][:-TRASH_KEEP]
            self._tidy(data, k)
        self._change(change)

    def restore(self, pin_id):
        """The undo of delete: the pin is back where it was, also when that path is gone by now."""
        def change(data):
            hit = next((t for t in data["trash"] if t["pin"]["id"] == pin_id), None)
            if hit is None:
                raise Missing
            data["trash"].remove(hit)
            self._entry(data, hit["path"])["pins"].append(hit["pin"])
        self._change(change)

    def attach(self, group, path, listed):
        """The person chose a file for the lost pins of one gone path. group: file_id of that path. Anchors stay as they are."""
        def change(data):
            k = next((k for k, e in data["files"].items() if ids.file_id(e["path"]) == group), None)
            if k is None or k in listed:
                raise Missing
            self._move(data, k, path)
        self._change(change)

    def follow(self, old, path):
        """A search found where the file of `old` went. Looked at once more on a fresh read: True when the pins moved."""
        def change(data):
            entry = data["files"].get(old)
            if entry is None or os.path.exists(entry["path"]) or not os.path.exists(path):
                return False
            self._move(data, old, path)
            return True
        return self._change(change)

    def _move(self, data, old, path):
        pins = data["files"].pop(old)["pins"]
        self._entry(data, path)["pins"].extend(pins)

    @staticmethod
    def _tidy(data, k):
        if not data["files"][k]["pins"]:
            del data["files"][k]

    def clear_aside(self):
        """The person has read the line about a file that was kept aside. The file itself stays where it is."""
        def change(data):
            data["aside"] = []
        self._change(change)


# ---------- the reader (read only: never locks, creates, renames or writes)

class Reader:
    """The comments for display in another app, read again only when comments.json changed (mtime, size)."""

    def __init__(self, home=None):
        self._home = home  # None: the shared data folder at each read
        self._lock = threading.Lock()
        self._cache = (None, None)  # (signature, raw store or None)

    def read(self):
        """{"files": {path_key: {"path", "pins"}}, "why": ""}: the local view. "why" says why nothing shows (no folder, not
        moved yet, a file this reader cannot use); it is never an exception."""
        if self._home is not None:
            home = os.fspath(self._home)
        else:
            folder, why = data_home()
            if folder is None:
                return {"files": {}, "why": why}
            home = os.fspath(folder)
        why = _old_live(home)
        if why:
            return {"files": {}, "why": why}
        p = os.path.join(home, NAME)
        try:
            st = os.stat(p)
            sig = (p, st.st_mtime_ns, st.st_size)
        except FileNotFoundError:
            return {"files": {}, "why": ""}
        except OSError as e:
            return {"files": {}, "why": f"comments.json could not be read ({e.__class__.__name__})."}
        with self._lock:
            hit = self._cache[1] if self._cache[0] == sig else None
        if hit is None:
            data = None
            try:
                raw = store._read_bytes(p)  # held for a moment while the writer swaps the file in: tried again
                if raw is not None:
                    data = json.loads(raw.decode("utf-8-sig"))
            except (StoreError, ValueError, RecursionError):
                pass
            if not valid(data):
                v = data.get("v") if isinstance(data, dict) else None
                return {"files": {}, "why": f"comments.json is format {v}, which this isaya-core does not know." if isinstance(v, int) and v != VERSION
                        else "comments.json could not be understood."}
            hit = data
            with self._lock:
                self._cache = (sig, hit)
        try:
            table = keys.roots()
        except places.PlacesError as e:
            return {"files": {}, "why": f"Comments cannot name their files: {e}"}
        return {"files": to_view(hit, table)[0]["files"], "why": ""}


# ---------- migrate: iSaya-md's pins.json (format 1, full paths) -> comments.json (format 2, neutral keys)
# The old file is in the shared data folder (iSaya-md's step-1 move), or, on a device where that move never ran, still in
# iSaya-md's own data folder (md_home()). One of them is moved; both live at once is refused.

TRIPWIRE_NOTE = "MOVED.txt"
TRIPWIRE_TEXT = ("pins.json moved into comments.json (python -m isaya_core migrate). This folder stands where the file was, so an "
                 "old program fails loudly instead of starting a new file here. Keep it until no device runs the old apps.\n")


def _read_exact(p, version):
    """(bytes, store) or (None, None) when missing. Anything that is not a valid store of that format: StoreError."""
    try:
        raw = Path(p).read_bytes()
    except FileNotFoundError:
        return None, None
    except OSError as e:
        raise StoreError(f"{p} could not be read ({e.__class__.__name__}). Nothing was moved.") from None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise StoreError(f"{p} is not valid JSON. Nothing was moved; fix or remove it by hand first.") from None
    if not valid(data, version):
        raise StoreError(f"{p} is not a format {version} comment store. Nothing was moved; fix or remove it by hand first.")
    data.setdefault("trash", [])
    data.setdefault("aside", [])
    return raw, data


def _pin_ids(data, p):
    ids_ = [pin["id"] for e in data["files"].values() for pin in e["pins"]] + [t["pin"]["id"] for t in data["trash"]]
    if len(set(ids_)) != len(ids_):
        raise StoreError(f"{p} holds one pin id twice. Nothing was moved; fix it by hand first.")
    return ids_


def _row(k, path, table, want_key):
    try:
        nk = keys.neutral(path, table)
    except ValueError:  # a relative path: it has no key
        return (k, path, "(no key: not an absolute path)", None, False)
    back = keys.local(nk, table)
    back_key = ids.path_key(back) if back is not None else None
    return (k, path, nk, back_key, back_key == ids.path_key(path) and (want_key is None or back_key == want_key))


def plan(old, table):
    """Per entry of the old store: (old key, path, neutral key, path_key of the key's local path, round trip ok)."""
    return ([_row(k, e["path"], table, k) for k, e in old["files"].items()]
            + [_row("(trash)", t["path"], table, None) for t in old["trash"]])


def _lost(view_files):
    """The keys of entries whose file is not on disk (iSaya-md's lost set, before the list is asked)."""
    return {k for k, e in view_files.items() if e["pins"] and not os.path.exists(e["path"])}


def _check(got, old, table, kept=frozenset()):
    """'' when the store `got` (format 2) holds every comment of `old` (format 1): per file the same pins, each byte-identical
    (anchors included), the deleted ones, and every comment whose file is gone still counted as such. `kept`: ids the new store
    already had (its pin wins; it must be there). Else what failed first."""
    if not valid(got):
        return "the new store is not a format 2 comment store"
    view, hidden = to_view(got, table)
    for k, entry in old["files"].items():
        mine = view["files"].get(k)
        if mine is None:
            return f"a file with {len(entry['pins'])} comments is missing in the new comments.json"
        have = {p["id"]: p for p in mine["pins"]}
        for pin in entry["pins"]:
            if pin["id"] in kept:
                if not any(pin["id"] in {q["id"] for q in e["pins"]} for e in view["files"].values()):
                    return f"pin {pin['id']} is missing in the new comments.json"
                continue
            if pin["id"] not in have or json.dumps(have[pin["id"]], sort_keys=True) != json.dumps(pin, sort_keys=True):
                return f"pin {pin['id']} is not the same, or not on the same file, in the new comments.json"
    trash = {t["pin"]["id"]: t for t in view["trash"] + hidden["trash"]}
    for t in old["trash"]:
        if t["pin"]["id"] in kept:
            continue
        if t["pin"]["id"] not in trash or json.dumps(trash[t["pin"]["id"]]["pin"], sort_keys=True) != json.dumps(t["pin"], sort_keys=True):
            return f"deleted pin {t['pin']['id']} is not in the new trash as it was"
    if not _lost(old["files"]) <= _lost(view["files"]):  # the new store may add lost ones of its own, never drop the old ones
        return "a comment whose file is gone is not counted as such any more"
    return ""


def _say_plan(rows, say):
    for _old_key, path, nk, back_key, ok in rows:
        say(f"  {'ok ' if ok else 'BAD'} {nk}   (was {path}; back: {back_key})")


def md_home():
    """iSaya-md's own data folder, where pins.json lived before its step-1 move: $ISAYA_MD_HOME, else %APPDATA%\\iSaya-md.
    Under pytest only the override (never the real folder). None when it cannot be worked out."""
    override = places._env("ISAYA_MD_HOME")
    if override is not None:
        return Path(override)
    if places._under_pytest():
        return None
    appdata = places._env("APPDATA")
    return Path(appdata) / "iSaya-md" if appdata else None


def _sources(home):
    """The live old pins.json files: in the shared data folder and in iSaya-md's own folder (when that is another folder)."""
    found = [Path(home) / OLD_NAME]
    mh = md_home()
    if mh is not None and not places._key(mh) == places._key(home):
        found.append(mh / OLD_NAME)
    return [p for p in found if p.is_file()]


def _tripwire(old_path):
    old_path.mkdir()
    (old_path / TRIPWIRE_NOTE).write_text(TRIPWIRE_TEXT, encoding="utf-8")  # an empty folder may not sync; one with a file does


def migrate(report=False, say=print):
    """Moves pins.json (format 1) into comments.json (format 2) in the shared data folder. Safe to run again. report=True only
    says what is where and what the move would do, and changes nothing (no lock file is made). Returns a summary dict; raises
    StoreError (nothing moved, or pins.json left in place)."""
    home, why = data_home()
    if home is None:
        raise StoreError(why)
    home = Path(home)
    new_path = home / NAME
    date = time.strftime("%Y%m%d")
    live = _sources(home)
    if len(live) > 1:
        raise StoreError(f"Comments are in two old files: {live[0]} and {live[1]}. Nothing was moved: keep the one with the "
                         "comments you want (rename the other aside), then run migrate again.")
    if not live:
        shared = home / OLD_NAME
        if shared.is_dir():
            say("Comments: already moved (pins.json is the tripwire folder).")
            return {"state": "already"}
        if not shared.exists() and any(home.glob(f"{OLD_NAME}.moved-*")):
            if report:
                say("Comments: already moved, but the tripwire folder pins.json is missing: migrate makes it.")
                return {"state": "already"}
            try:
                _tripwire(shared)
            except OSError as e:
                raise StoreError(f"The tripwire folder {shared} could not be made ({e.__class__.__name__}).") from None
            say("Comments: already moved; the missing tripwire folder pins.json was made.")
            return {"state": "already"}
        say("Comments: no pins.json: nothing to move.")
        return {"state": "nothing"}
    old_path = live[0]
    old_dir = old_path.parent
    table = _table()
    say(f"Comments: {old_path} -> {new_path}")
    say(f"Roots: {', '.join(f'{k} = {v}' for k, v in sorted(table.items())) or '(none)'}")
    from .notes import no_home
    if report:
        _, old = _read_exact(old_path, OLD_VERSION)
        _pin_ids(old, old_path)
        _, new = _read_exact(new_path, VERSION)
        rows = plan(old, table)
        _say_plan(rows, say)
        n = sum(len(e["pins"]) for e in old["files"].values())
        say(f"Would move {n} comment{'s' if n != 1 else ''} on {len(old['files'])} file{'s' if len(old['files']) != 1 else ''} "
            f"and {len(old['trash'])} deleted one{'s' if len(old['trash']) != 1 else ''}"
            + (f", merged into the {sum(len(e['pins']) for e in new['files'].values())} already in comments.json" if new else "") + ".")
        local = sum(1 for r in rows if str(r[2]).startswith(keys.LOCAL + ":"))
        if local:
            say(f"  {local} path{'s' if local != 1 else ''} in no root: device-only keys (local:), shown only on this device.")
        bad = [r for r in rows if not r[4]]
        if bad:
            say(f"REFUSED: {len(bad)} path{'s' if len(bad) != 1 else ''} would not come back as the same file (BAD above).")
        if no_home(table):
            say("REFUSED: " + no_home(table))
        return {"state": "report", "rows": rows, "bad": len(bad) + bool(no_home(table))}
    if no_home(table):
        raise StoreError(no_home(table))

    locks = sorted({places._key(p): p for p in (old_dir / OLD_LOCK, home / LOCK_NAME)}.values(), key=places._key)
    from .notes import _backup, _free, _sha  # the Later move's recipe: one backup folder with hashes.txt
    with contextlib.ExitStack() as held:
        for lock in locks:
            held.enter_context(store.locked(lock, "comments"))
        old_raw, old = _read_exact(old_path, OLD_VERSION)
        if old_raw is None:
            raise StoreError(f"{old_path} went away while the move started. Nothing was moved; run migrate again.")
        new_raw, new = _read_exact(new_path, VERSION)
        old_ids = _pin_ids(old, old_path)
        new_ids = set(_pin_ids(new, new_path)) if new else set()
        rows = plan(old, table)
        bad = [r for r in rows if not r[4]]
        if bad:
            _say_plan(rows, say)
            raise StoreError(f"{len(bad)} path{'s' if len(bad) != 1 else ''} would not come back as the same file. Nothing was moved.")
        files = {"old-pins.json": old_raw}
        if new_raw is not None:
            files["new-comments.json"] = new_raw
        backup = _backup(files, home, old_dir, time.strftime("%Y%m%d-%H%M%S"))
        hashes = {name: _sha(raw) for name, raw in files.items()}
        say(f"Backup: {backup} ({len(files)} file{'s' if len(files) > 1 else ''} and hashes.txt)")

        view, hidden = to_view(new, table) if new else (_empty(), {"files": {}, "trash": []})
        kept = frozenset(i for i in old_ids if i in new_ids)
        for k, entry in old["files"].items():
            pins = [p for p in entry["pins"] if p["id"] not in new_ids]
            target = view["files"].setdefault(k, {**{n: v for n, v in entry.items() if n != "pins"}, "pins": []})
            target["pins"].extend(pins)
        view["trash"] = view["trash"] + [t for t in old["trash"] if t["pin"]["id"] not in new_ids]
        view["aside"] = list(dict.fromkeys(old["aside"] + view["aside"]))
        merged = to_raw(view, hidden, table, keep_trash=True)  # the move keeps every deleted pin; later writes trim to 50
        why = _check(merged, old, table, kept)
        if why:
            raise StoreError(f"check failed before writing: {why}. Nothing was moved.")
        store.write_whole(new_path, merged)
        _, got = None, None
        try:
            got = json.loads(new_path.read_bytes().decode("utf-8-sig"))
        except (OSError, ValueError):
            pass
        why = _check(got, old, table, kept) if got is not None else "the new comments.json cannot be read back"
        if not why and hashlib.sha256(old_path.read_bytes()).hexdigest() != hashes["old-pins.json"]:
            why = f"{old_path} changed during the move (its bytes differ from the backup)"
        if why:
            lost = store._put_back(new_path, new_raw)
            raise StoreError(f"check failed: {why}. comments.json was put back as it was; pins.json is still live.{lost}")
        n = sum(len(e["pins"]) for e in old["files"].values())
        copied = sum(1 for e in old["files"].values() for p in e["pins"] if p["id"] not in new_ids)
        say(f"Copied {copied} comment{'s' if copied != 1 else ''} on {len(old['files'])} file{'s' if len(old['files']) != 1 else ''}"
            f" and {len(old['trash'])} deleted one{'s' if len(old['trash']) != 1 else ''}"
            + (f"; already in comments.json, kept as they were: {', '.join(sorted(kept))}" if kept else "") + ".")
        say("Checked: every comment per file (anchors byte for byte), the deleted ones, the lost set and the old file's bytes.")
        try:
            moved = _free(old_dir / f"{OLD_NAME}.moved-{date}")
            os.rename(old_path, moved)
            _tripwire(old_path)
        except OSError as e:
            raise StoreError(f"The comments were copied and checked, but the tripwire could not be set "
                             f"({e.__class__.__name__}). Run migrate again.") from None
        say(f"Tripwire: {moved.name} and a folder pins.json in {old_dir}.")
    return {"state": "moved", "files": len(old["files"]), "pins": n, "backup": str(backup)}
