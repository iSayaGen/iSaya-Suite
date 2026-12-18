"""Recent files: `recent.json` in the data folder, newest first, at most MAX entries `{path, name, opened}`.

Only paths that passed the path gate and opened are added (App.open). The file is always written whole, through a temporary
file and `os.replace`, so a reader never sees half of it; with two writers the last one wins. A missing or broken file is an
empty list. Nothing here raises: a recent list that cannot be read or written never stops a file from opening.

The page never sees a path: it gets a handle (`handle(path)`, the same id the source of that file has) and the names of the
file and its folder. Opening an entry runs the path gate again.
"""
import json
import threading
import time
from pathlib import PureWindowsPath

from . import pathgate
from .source import SourceRef

FILE = "recent.json"
MAX = 12
KIND = "sqlite"


def handle(path):
    """The opaque id of a recent path: the id its source gets when it opens."""
    return SourceRef(KIND, path, {}).id


def _valid(entry):
    return (isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"]
            and isinstance(entry.get("opened"), (int, float)) and not isinstance(entry.get("opened"), bool))


class Recent:
    def __init__(self, home):
        self.file = home / FILE
        self._lock = threading.Lock()  # one writer at a time in this process; other processes: the last writer wins

    def entries(self):
        """The stored entries, newest first; [] when the file is missing or broken."""
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        out, seen = [], set()
        for entry in raw:
            if _valid(entry) and entry["path"].lower() not in seen:
                seen.add(entry["path"].lower())
                out.append({"path": entry["path"], "name": PureWindowsPath(entry["path"]).name, "opened": entry["opened"]})
        return out[:MAX]

    def _write(self, entries):
        """Writes the whole list. False when it could not be written (the list on disk then stays as it was)."""
        from isaya_core.store import StoreError, write_whole  # here, not at the top: run.py imports this module before the core is loaded
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            write_whole(self.file, entries)  # the core's atomic write: fsync, a temp name per thread, retries on Windows locks
            return True
        except (OSError, StoreError):
            return False

    def add(self, path, now=None):
        """Puts a path that passed the gate and opened at the top."""
        path = str(path)
        entry = {"path": path, "name": PureWindowsPath(path).name, "opened": round(time.time() if now is None else now, 3)}
        with self._lock:
            rest = [e for e in self.entries() if e["path"].lower() != path.lower()]
            self._write([entry, *rest][:MAX])

    def find(self, rid):
        """The stored path of a handle, or None."""
        for entry in self.entries():
            if handle(entry["path"]) == rid:
                return entry["path"]
        return None

    def remove(self, rid):
        with self._lock:
            entries = self.entries()
            rest = [e for e in entries if handle(e["path"]) != rid]
            if len(rest) != len(entries):
                self._write(rest)

    def listing(self):
        """[{id, name, folder, opened, missing}] for the page: names only, never a path. `missing`: the path gate refuses the
        path now (deleted, moved, or a link that now leads elsewhere); the gate reads links on paper, so nothing remote is
        contacted."""
        out = []
        for entry in self.entries():
            path = PureWindowsPath(entry["path"])
            try:
                pathgate.check(entry["path"])
                missing = False
            except pathgate.GateError:
                missing = True
            out.append({"id": handle(entry["path"]), "name": path.name, "folder": path.parent.name,
                        "opened": entry["opened"], "missing": missing})
        return out
