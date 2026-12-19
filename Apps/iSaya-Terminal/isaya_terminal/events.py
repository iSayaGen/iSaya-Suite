"""The iSaya event format (v0) in code: check an event, append to the log, move old lines into the archive.

The format itself is described in docs/events.md. Every adapter (hook.py for Claude Code, adapters/replay)
writes through append(), so the log always has one shape no matter which harness produced it.
Stdlib only and never raises from append(): hook.py calls it on every Claude event.

The archive has one writer path: both moves (a log past MAX_BYTES, on append; lines older than KEEP_DAYS, at server
start) run under one operating-system lock on events.lock, which every append also takes. So two hooks never rotate
at once, no append lands between reading and replacing the log, and meta.json's archived count (the base of every
event id) stays right. Lines are split on b"\n" only, as the server counts them.
"""
import contextlib
import json
import os
import re
import time

from . import paths

VERSION = 0
ARCHIVE_NAME = "events-archive"
# None when the data folder is unknown (APPDATA unset): the import must still work, and nothing is written.
LOG = paths.DATA / "events.jsonl" if paths.DATA else None
ARCHIVE = paths.DATA / ARCHIVE_NAME if paths.DATA else None
MAX_BYTES = 5_000_000  # rotate the log at ~5 MB
MAX_LINE = 64_000
KEEP_DAYS = 30  # the live log holds this many days; older lines move to monthly archive files at server start

KINDS = {"start", "prompt", "plan", "read", "edit", "run", "search", "web", "browser", "agent", "skill",
         "artifact", "tool", "fail", "wait", "stop", "done", "other"}
PREVIEW_EXT = {".html", ".htm", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".md"}
PLAN_STATES = {"pending", "in_progress", "completed"}
HARNESS = re.compile(r"^[a-z0-9-]{1,40}$")
SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")  # a session id or harness name safe to join into paths and command lines


def ts_of(e):
    """An event's time as a number, or 0 when it has none (a raw line another adapter wrote, or not an object)."""
    t = e.get("ts") if isinstance(e, dict) else None
    return t if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0 else 0


def _str(rec, key, problems, maxlen=None, required=False):
    val = rec.get(key)
    if val is None:
        if required:
            problems.append(f"{key} missing")
        return
    if not isinstance(val, str):
        problems.append(f"{key} must be text")
    elif maxlen and len(val) > maxlen:
        problems.append(f"{key} longer than {maxlen}")


def validate(rec):
    """List of problems with one event ([] = valid v0 event)."""
    if not isinstance(rec, dict):
        return ["not an object"]
    p = []
    if rec.get("v") != VERSION:
        p.append(f"v must be {VERSION}")
    if not isinstance(rec.get("harness"), str) or not HARNESS.match(rec["harness"]):
        p.append("harness must be lower case a-z, 0-9, -")
    if not isinstance(rec.get("ts"), (int, float)) or isinstance(rec.get("ts"), bool) or rec["ts"] <= 0:
        p.append("ts must be a positive number")
    _str(rec, "session", p, 64, required=True)
    if rec.get("session") == "":
        p.append("session is empty")
    _str(rec, "cwd", p, required=True)
    _str(rec, "summary", p, 300, required=True)
    if rec.get("kind") not in KINDS:
        p.append(f"unknown kind {rec.get('kind')!r}")
    for key in ("file", "preview", "recap", "event", "tool", "url"):
        _str(rec, key, p)
    _str(rec, "cmd", p, 300)
    if rec.get("preview") and os.path.splitext(rec["preview"])[1].lower() not in PREVIEW_EXT:
        p.append("preview is not a viewable file type")
    if "plan" in rec:
        plan = rec["plan"]
        if not isinstance(plan, list) or not all(
                isinstance(s, dict) and isinstance(s.get("t"), str) and s.get("s") in PLAN_STATES for s in plan):
            p.append("plan must be [{t: text, s: pending|in_progress|completed}]")
    for key in ("advance", "sub"):
        if key in rec and not isinstance(rec[key], bool):
            p.append(f"{key} must be true/false")
    if rec.get("done") is not None and not (isinstance(rec["done"], list) and all(type(n) is int for n in rec["done"])):
        p.append("done must be a list of step numbers")
    if rec.get("start") is not None and type(rec["start"]) is not int:
        p.append("start must be a step number")
    if "id" in rec:
        p.append("id is added by the server, adapters must not write it")
    return p


def _locked(log):
    """The event log's lock (isaya-core's store.locked: threads and processes). Raises when it cannot be had."""
    from isaya_core import store  # only here: hook.py imports this module on every event, before any lock is needed
    return store.locked(log.with_name("events.lock"), "event log")


def _meta_plus(archive, n):
    """meta.json's content with n more archived lines. Read before anything moves: a broken file stops the move."""
    meta = archive / "meta.json"
    m = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    if not isinstance(m, dict) or not isinstance(m.get("archived", 0), int):
        raise ValueError("events-archive/meta.json is not readable")
    return {**m, "archived": m.get("archived", 0) + n}


def _meta_tmp(archive, m):
    """meta.json's new content in a temp file, written before anything moves (a full disk stops the move early)."""
    tmp = archive / f"meta.json.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(m), encoding="utf-8")
    return tmp


def _replace(src, dst):
    """os.replace, tried again while Windows says the file is busy (a reader or a virus scanner holding it for a
    moment), as isaya-core's store.write_whole does. Raises after the last try."""
    from isaya_core import store  # only reached under the lock, which already needs isaya-core
    for attempt in range(store.RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == store.RETRIES - 1:
                raise
            time.sleep(store.RETRY_SLEEP)


def _drop(*files):
    for f in files:
        if f is not None:
            with contextlib.suppress(OSError):
                os.remove(f)


def _cut_back(sizes):
    """Undo archive_old's appends: each month file back to its old size; one this run made is removed."""
    for f, size in sizes.items():
        with contextlib.suppress(OSError):
            if size is None:
                os.remove(f)
            else:
                with open(f, "r+b") as fh:
                    fh.truncate(size)


def _unique(folder, stem):
    """folder/stem.jsonl, or stem-2, stem-3 ... when that name is taken (never overwrite archived history)."""
    out, n = folder / f"{stem}.jsonl", 1
    while out.exists():
        n += 1
        out = folder / f"{stem}-{n}.jsonl"
    return out


def _rotate(log):
    """Inside the lock: move a log past MAX_BYTES into the archive whole (size checked again here)."""
    if not log.exists() or log.stat().st_size <= MAX_BYTES:
        return
    archive = log.parent / ARCHIVE_NAME
    archive.mkdir(parents=True, exist_ok=True)
    meta_tmp = _meta_tmp(archive, _meta_plus(archive, log.read_bytes().count(b"\n")))
    out = _unique(archive, time.strftime("overflow-%Y%m%d-%H%M%S"))
    try:
        _replace(log, out)
    except Exception:
        _drop(meta_tmp)
        raise
    try:
        _replace(meta_tmp, archive / "meta.json")
    except Exception:  # put the log back (no append can land in between: we hold the lock), so the count stays right
        _drop(meta_tmp)
        with contextlib.suppress(OSError):
            _replace(out, log)
        raise


def append(rec, log=None):
    """Add one event to the log (rotating a full log into the archive first). Never raises.
    A rotation that fails (a broken meta.json, the log open elsewhere) is tried again on the next append; the event is
    still written. Without the lock (isaya-core missing, held too long) the event is written unlocked, never dropped."""
    log = log or LOG
    if log is None:
        return False
    try:
        line = json.dumps(rec, ensure_ascii=False)
        if len(line) > MAX_LINE:
            return False
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(_locked(log))
                held = True
            except Exception:
                held = False
            if held:
                try:
                    _rotate(log)
                except Exception:
                    pass
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        return True
    except Exception:
        return False


def add_past(files, batch, log=None):
    """Sessions from before the install (pastsessions.py): the lines of these files become one file of the archive. Only at server start,
    before anything reads the log: meta.json grows by as many lines, so every event id moves up once. The file's name sorts before the
    months, so whatever came later wins wherever the reading order decides. `batch` is noted in meta.json: the same one never comes in
    twice. All or nothing; raises when it did not work. Returns the number of lines."""
    log = log or LOG
    with _locked(log):
        archive = log.parent / ARCHIVE_NAME
        archive.mkdir(parents=True, exist_ok=True)
        out = archive / f"0-past-{batch}.jsonl"
        if batch in _meta_plus(archive, 0).get("past", []):
            return 0
        tmp, n = archive / f"past.{os.getpid()}.tmp", 0
        meta_tmp = None
        try:
            with open(tmp, "wb") as fh:
                for f in files:
                    raw = f.read_bytes()
                    fh.write(raw)
                    n += raw.count(b"\n")
            m = _meta_plus(archive, n)
            meta_tmp = _meta_tmp(archive, {**m, "past": [*m.get("past", []), batch]})
            _replace(tmp, out)
            try:
                _replace(meta_tmp, archive / "meta.json")
            except Exception:
                _drop(out)
                raise
        except Exception:
            _drop(tmp, meta_tmp)
            raise
        return n


def archive_old(log=None, keep_days=KEEP_DAYS, now=None):
    """Move the log's leading lines older than keep_days into monthly files events-archive/YYYY-MM.jsonl (server start).
    A line that does not parse or has no time counts as old. Runs under the log's lock (raises StoreError when busy).
    Returns the number of lines moved; meta.json grows by that many, so event ids stay the same."""
    log = log or LOG
    if log is None:
        return 0
    with _locked(log):
        if not log.exists():
            return 0
        lines = log.read_bytes().split(b"\n")  # the last item is b"" or a half-written line: never moved
        cutoff = (time.time() if now is None else now) - keep_days * 86400
        stamps = []
        for line in lines[:-1]:  # the log is in time order: count the leading old lines
            try:
                t = ts_of(json.loads(line))
            except Exception:
                t = 0
            if t >= cutoff:
                break
            stamps.append(t)
        old = len(stamps)
        if not old:
            return 0
        archive = log.parent / ARCHIVE_NAME
        archive.mkdir(parents=True, exist_ok=True)
        meta = _meta_plus(archive, old)
        by_month = {}
        for line, t in zip(lines[:old], stamps):
            m = time.strftime("%Y-%m", time.localtime(t)) if t else "unknown"
            by_month.setdefault(m, []).append(line)
        # All or nothing: a failure leaves the log, the month files and meta.json as they were, so the next start
        # never appends the same lines twice and event ids (counted from meta.json) never drift.
        tmp, meta_tmp = log.with_name(log.name + ".tmp"), None
        sizes = {}  # month file -> its size before this run (None: this run made it)
        try:
            meta_tmp = _meta_tmp(archive, meta)
            tmp.write_bytes(b"\n".join(lines[old:]))
            for m, ls in by_month.items():
                f = archive / f"{m}.jsonl"
                sizes[f] = f.stat().st_size if f.exists() else None
                with open(f, "ab") as out:
                    out.write(b"\n".join(ls) + b"\n")
            _replace(tmp, log)
        except Exception:  # the log still holds the old lines: take them out of the archive again
            _cut_back(sizes)
            _drop(tmp, meta_tmp)
            raise
        try:
            _replace(meta_tmp, archive / "meta.json")
        except Exception:  # the log no longer holds the old lines: put it back first, only then shrink the archive
            _drop(meta_tmp)
            back = log.with_name(log.name + ".back.tmp")
            try:
                back.write_bytes(b"\n".join(lines))
                _replace(back, log)
            except Exception:  # keep the archive: the count is off, but no line is lost
                _drop(back)
                raise
            _cut_back(sizes)
            raise
        return old
