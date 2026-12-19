"""Who changed a file: the `edit` lines of iSaya Terminal's event log, read only and one step at a time.

The log is JSON lines, appended to and rotated by the Terminal (format: its docs/events.md). This module remembers how far it
has read and the newest `edit` time per Markdown file, so a new look at the log reads only what was added. The Terminal moves
a full log into its archive and starts a new one, and a log can also be cut short: then the reading starts over, and what was
learned stays, because an edit that happened stays true. The archive is read at the first look and after a move, so a
young log loses nothing. A last line without its line break is an append in progress and is left for the next read; a complete
line that does not parse is skipped.

No log or no Terminal gives an empty answer, and that is a calm state: everything then counts as the person's own.
Memory stays bounded: one number per Markdown file, at most MAX_FILES of them (the oldest go first).
"""
import json
import math
import os
import stat
import threading

from isaya_core.ids import path_key as key

MAX_FILES = 20000
MAX_LINE = 1_000_000  # a longer line is not an event of ours: it is skipped, and never held in memory
CHUNK = 1 << 20
HEAD = 256  # bytes at the start of the log that tell it from a replaced one
ARCHIVE = "events-archive"  # beside the log: where the Terminal moves a full one


class Activity:
    """Newest `edit` time per Markdown file, read step by step from the Terminal's event log."""
    def __init__(self):
        self._lock = threading.Lock()
        self.version = 0  # moves when a new edit line was taken in
        self._reset(None)

    def _reset(self, path):
        self._path = path
        self._edits = {}
        self._names = {}  # path key -> the path as the log wrote it
        self._start()

    def _start(self):
        self._offset = 0
        self._ident = None
        self._head = b""
        self._skipping = False  # inside an over-long line, to its end

    def _moved(self):
        """The log was moved away or cut. The last lines of the old one may not have been read yet: the archive has them."""
        self._start()
        self.version += 1
        self._older()

    def _older(self):
        """The Terminal's archive: what the log can not say any more. Its files are only read here, once."""
        folder = os.path.join(os.path.dirname(self._path), ARCHIVE)
        try:
            names = sorted(n for n in os.listdir(folder) if n.endswith(".jsonl"))
        except OSError:
            return
        for name in names:
            try:
                with open(os.path.join(folder, name), "rb") as f:
                    for raw in f:
                        if len(raw) <= MAX_LINE and b".md" in raw and b"edit" in raw:  # most lines: no need to parse them
                            self._line(raw)
            except OSError:
                continue

    def last_edit(self, path_key):
        """Seconds since 1970 of the newest edit event for this file (an ids.path_key), or 0."""
        with self._lock:
            return self._edits.get(path_key, 0)

    def paths(self):
        """Every Markdown file an agent wrote or changed, as far as the log and its archive go."""
        with self._lock:
            return list(self._names.values())

    def refresh(self, path):
        """Reads what was added to the log at `path`. True when there is a log to read; None or a missing file gives False."""
        with self._lock:
            if path is None:
                if self._path is not None or self._edits:
                    self.version += 1
                self._reset(None)
                return False
            path = os.fspath(path)
            try:
                st = os.stat(path)
                if not stat.S_ISREG(st.st_mode):
                    raise OSError("not a file")
                if path != self._path:
                    self._reset(path)
                    self.version += 1
                    self._older()
                ident = st.st_ino or None
                if st.st_size < self._offset or (self._ident is not None and ident != self._ident):
                    self._moved()
                self._ident = ident
                if st.st_size > self._offset:
                    self._read(path)
                return True
            except OSError:
                if self._edits:
                    self.version += 1
                self._reset(None)
                return False

    def _read(self, path):
        with open(path, "rb") as f:
            head = f.read(HEAD)
            if self._offset and not head.startswith(self._head):  # the log only grows: this is another file, or a cut one
                self._moved()
            self._head = head
            self._ident = os.fstat(f.fileno()).st_ino or None
            f.seek(self._offset)
            pending = b""
            while chunk := f.read(CHUNK):
                if self._skipping:  # inside an over-long line: nothing counts up to its end
                    end = chunk.find(b"\n")
                    self._offset += len(chunk) if end < 0 else end + 1
                    if end < 0:
                        continue
                    chunk, self._skipping = chunk[end + 1:], False
                data = pending + chunk
                *lines, pending = data.split(b"\n")
                self._offset += len(data) - len(pending)  # the unfinished last line stays unread until its break arrives
                for line in lines:
                    self._line(line)
                if len(pending) > MAX_LINE:
                    self._offset += len(pending)
                    pending, self._skipping = b"", True

    def _line(self, raw):
        try:
            event = json.loads(raw.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            return
        if not isinstance(event, dict) or event.get("kind") != "edit":
            return
        file, ts = event.get("file"), event.get("ts")
        if not isinstance(file, str) or not file.lower().endswith(".md") or isinstance(ts, bool) or not isinstance(ts, (int, float)) or not math.isfinite(ts):
            return
        k = key(file)
        self._names.setdefault(k, file)
        if ts > self._edits.get(k, 0):
            self._edits[k] = ts
            self.version += 1
            if len(self._edits) > MAX_FILES:
                for old in sorted(self._edits, key=self._edits.get)[:MAX_FILES // 10]:
                    del self._edits[old]
                    self._names.pop(old, None)
