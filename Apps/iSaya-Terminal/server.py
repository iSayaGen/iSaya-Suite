"""iSaya Terminal server: serves the dashboard, the event log and the "vault" on http://127.0.0.1:8765.

The core knows only iSaya events (docs/events.md). Everything else (skills, mods, memories, token usage,
session names) comes from the harness's provider (providers.py; Claude Code: adapters/claude_code/provider.py).

Local only. /file serves only viewable file types (html, svg, images, md; never a database) that a session wrote
(a "preview" in the event log) or that sit in a known project folder ("All files"), and never anything inside the vault
(viewable()). /file, /thumb and /pins name a file by its preview id, never by a path (viewable_id). Every /file answer carries `Content-Security-Policy: sandbox allow-scripts`: a previewed page runs in an
origin of its own, so it cannot read the dashboard or its token, and its requests here count as cross-site (refused).

Mod toggles (POST /mods/toggle) are never written while a session is mid-turn:
they are queued and handed to the provider once every session is idle (atomic write + backup there).
The request must carry the per-run token the page was served with, so other websites cannot toggle mods.
Every request must also name this server as its Host and must not be cross-site (Handler._trusted),
so a website open in the browser cannot read the events or the page token (DNS rebinding).

Started by launch.py (`--stop-with-window`) the server stops with the last window (isaya_core.lifetime, LIFE here): running work
(a vault copy, a backup, a save) is finished first, and switches that still wait are kept in mods-pending.json.
`python server.py [port]` by hand keeps running.
"""
import bisect
import json
import mimetypes
import re
import os
import secrets
import sys
import threading
import subprocess
import time
import unicodedata
from html import escape as html_escape
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from isaya_terminal import paths  # where code, your data, caches and Claude's folder live (rules from isaya-core)

if paths.CORE is None:  # no usable isaya-core: refuse to start and say why (the console, when run by hand)
    print(paths.CORE_ERROR, file=sys.stderr, flush=True)
    raise SystemExit(1)

if __name__ == "__main__":  # started as the Terminal (an import, as in the tests, creates nothing)
    # Make the data folders first (decision 0006): the modules below take paths.DATA / CACHE when they are imported.
    for _what, _path, _action, _note in paths.ensure_folders():
        if _action != "exists":
            print(f"{_what} folder {_action}: {_path}" + (f" ({_note})" if _note else ""), flush=True)

from isaya_terminal import events as events_fmt  # the iSaya event format (docs/events.md); "events" is a common local name here
from isaya_terminal import providers  # the harness the dashboard asks for skills, mods, usage, session names
from isaya_terminal import notes  # preview pins (the Terminal's own)
from isaya_core import notes as later  # the Later inbox (isaya-core, shared Data folder)
from isaya_core.store import StoreError  # what a store that cannot be read or saved raises
from isaya_terminal import cheatsheet  # the mods' commands: your cheat sheet in the shared Data folder (docs/cheatsheet.md)
from isaya_terminal import thumbs  # still pictures for HTML previews
from isaya_terminal import projects_registry  # the project registry (projects.json in the shared data folder)
from isaya_terminal import pastsessions  # sessions from before the install
from isaya_terminal import groups_store  # the groups a person picked for sessions
from isaya_terminal import grouping  # which group a session belongs to (shared with the Projects panel)
from isaya_terminal import vault_backup  # vault: robocopy backup of store\ + its state for the Disk window and /status
from isaya_terminal import vault_forget  # vault: the Forget list (tombstones)
from isaya_terminal import lastfiles  # the files listed last, shown at the next start until the fresh lists are there
from isaya_terminal import vaultlib  # vault: atomic writes, strict reads
import launch  # the launcher's names: what /ping answers, the window, the code's fingerprint
from isaya_terminal import design_state  # publishing the live design state other iSaya apps follow (docs/design-state.md)
from isaya_core import ids  # the short id made from a path
from isaya_core import displayname  # the name the person gave the apps ("Nova Terminal"), in the shared Data folder
from isaya_core import comments  # iSaya-md's comments on .md files: read only here (comments.Reader)
from isaya_core import places  # where the other iSaya apps live (app_folder)
from isaya_core import settings as core_settings  # the shared per-device settings (device.json)
from isaya_core import webfiles  # the /core/ route's file gate (isaya-core's tokens and fonts)
from isaya_core import design  # reading and checking that state, shared with other iSaya apps
from isaya_core import walk  # the "All files" rules, shared with other iSaya apps
from isaya_core import labels  # where a project folder lives (workspace / repo / folder), the same words iSaya-md shows
from isaya_core import lifetime  # which pages are open, and when to stop
from isaya_core import launchkit  # the flag a launcher starts this server with
from isaya_core import windowplace  # where the window was closed, for launch.py
from isaya_core.walk import OPEN_ONLY_EXT, VIEW_EXT  # the same objects: /file security uses VIEW_EXT

HERE = paths.APP
LOG = paths.DATA / "events.jsonl"
PORT = int(sys.argv[1]) if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1].isdigit() else 8765
STARTED = time.time()
LIFE = lifetime.Lifetime()  # counts the open pages; stops the server only after LIFE.start (serve)
CODE = None  # this code's fingerprint, taken once when the server starts (serve), shown in /ping
last_poll = {}  # app window name ("main") -> time of its last poll
_vault_cache = (0.0, None)
_vault_scan = threading.Lock()  # one scan at a time: whoever asks meanwhile gets its answer
TOKEN = secrets.token_urlsafe(18)
RUN = secrets.token_hex(4)  # this run of the server; the page gets its new token when it changes
pending = {}        # mod id -> wanted enabled state, waiting for every session to be idle (kept in PENDING_FILE)
PENDING_FILE = paths.DATA / "mods-pending.json"  # only there while a switch waits
mod_log = []        # last few toggle messages for the UI
lock = threading.Lock()
IDLE_KINDS = {"stop", "start", "done"}  # a session's last event of this kind means its turn is over
STALE = 300         # a session silent for 5 min counts as idle (interrupted or closed)
QUIET = 3           # and nothing at all may have happened in the last 3 s


# sessions that ran in the wrong folder: their events count for the project they really belong to
# (the log itself is never rewritten)
# Personal settings live in local.json (never in git); local.example.json shows the format.
try:
    LOCAL = json.loads((paths.DATA / "local.json").read_text(encoding="utf-8-sig"))
except Exception:
    LOCAL = {}
SESSION_CWD = LOCAL.get("session_cwd", {})
_build = LOCAL.get("usage_build_skills")
BUILD_SKILLS = tuple(s for s in _build if isinstance(s, str)) if isinstance(_build, list) else ()  # yours, on top of the provider's (build_skills)


# ---------- event log: read incrementally, keep it small, never lose history ----------
# events.jsonl holds the last KEEP_DAYS days; older lines move to events-archive/YYYY-MM.jsonl at server start.
# A log that outgrows 5 MB moves there whole as overflow-*.jsonl at any moment (events.py), so the archive changes while we run.
# Event ids stay stable across archiving: id = lines archived so far + line number in events.jsonl.
# A page that asks from an id below the archived count (a reload, a restart) also gets the archive's last KEEP_DAYS days
# (_recent), so an overflow does not empty the dashboard; polls from the live part never touch the archive.
ARCHIVE = paths.DATA / "events-archive"
META = ARCHIVE / "meta.json"
KEEP_DAYS = 30
_lock = threading.Lock()
_live = {"pos": 0, "lines": 0, "recs": [], "ids": []}
_archive = {"recs": None, "sig": None}
_recent_lock = threading.Lock()  # one build of it at a time
_recent = {"got": None}  # the archive's newest part with ids, oldest first (see recent_archived)
_archive_lock = threading.Lock()  # its own lock: _lock is a plain Lock and a full re-read should not hold up the live log
_allowed = set()  # preview paths (lower case) that /file may serve
_pids = {}  # preview id -> resolved path, for every preview an event named


_meta = {"got": None}  # (key, archived count) as one tuple: meta.json is read again only when it changed


def _base():
    """meta.json's archived line count (0 when missing or broken). Polls ask twice per /events: re-read only on a change."""
    try:
        st = META.stat()
        key = (str(META), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return 0
    got = _meta["got"]
    if got is None or got[0] != key:
        m = load_json(META, {})
        got = (key, m.get("archived", 0) if isinstance(m, dict) else 0)
        _meta["got"] = got
    return got[1]


_real = {}  # preview path as an event names it -> (resolved, its id): each is looked up on disk once, not once per event


def _fix(rec):
    if rec.get("session") in SESSION_CWD:
        rec["cwd"] = SESSION_CWD[rec["session"]]
    if rec.get("preview"):
        known = _real.get(rec["preview"])
        if known is None:
            real = Path(rec["preview"]).resolve()
            known = _real[rec["preview"]] = str(real), preview_id(real)
        real, pid = known
        _allowed.add(real.lower())
        rec["pid"] = pid  # the page names a file by this id when it asks for something done to it
        _pids[rec["pid"]] = real
    return rec


def list_file(path):
    """Let the page's viewer show one of iSaya's own files that no event named (the cheat sheet). Returns its preview id."""
    real = Path(path).resolve()
    pid = preview_id(real)
    _allowed.add(str(real).lower())
    _pids[pid] = str(real)
    return pid


def preview_id(path, real=None):
    """A short id for a listed file: the page sends it instead of a path, and the server looks the real path up itself.
    isaya-core's file id (the same as iSaya-md's: sha256 of the case-folded path, 16 hex), on the resolved path.
    `real`: a places.RealPaths, for many files of one walk."""
    return ids.file_id(real(path) if real else Path(path).resolve())


def _refresh():
    """Read only what was appended to events.jsonl since the last call."""
    with _lock:
        size = LOG.stat().st_size if LOG.exists() else 0
        if size < _live["pos"]:  # the file was replaced (archived or rotated): start over
            _live.update(pos=0, lines=0, recs=[], ids=[])
        if size == _live["pos"]:
            return
        with open(LOG, "rb") as f:
            f.seek(_live["pos"])
            data = f.read()
        cut = data.rfind(b"\n") + 1  # only complete lines; a half-written one is picked up next time
        _live["pos"] += cut
        base = _base()
        for line in data[:cut].decode("utf-8", "replace").split("\n")[:-1]:  # "\n" only, as events.py counts: splitlines() also splits on U+2028 and shifts ids
            try:
                rec = json.loads(line)
                rec["id"] = base + _live["lines"]
                _live["recs"].append(_fix(rec))
                _live["ids"].append(rec["id"])
            except Exception:
                pass
            _live["lines"] += 1


def archived_events():
    """Everything moved to events-archive/. Files appear (overflow) and grow (monthly) while the server runs, so the
    list is rebuilt when a file's name, size or mtime changed. If the archive cannot be read right now, the list stays
    as it was (empty if nothing was ever read) and the next call tries again."""
    with _archive_lock:
        try:
            files = sorted(ARCHIVE.glob("*.jsonl"))
            sig = [(f.name, st.st_size, st.st_mtime_ns) for f, st in ((f, f.stat()) for f in files)]
            if sig != _archive["sig"]:
                recs = []
                for f in files:
                    for line in f.read_text(encoding="utf-8", errors="replace").split("\n"):
                        try:
                            recs.append(_fix(json.loads(line)))
                        except Exception:
                            pass
                _archive.update(recs=recs, sig=sig)
        except OSError:
            pass
        return [] if _archive["recs"] is None else _archive["recs"]


def recent_archived(since, base):
    """Archived events from the last KEEP_DAYS days with id >= since, oldest first, at most about one full log
    (events_fmt.MAX_BYTES) of them, newest kept. Ids count back from base (the archived line count in meta.json):
    every archive file is a slice of the log in time order, so sorted by time the newest archived event had id base - 1.
    Rebuilt only when the archive or base changed; copies, so the shared archive list never carries ids."""
    with _recent_lock:
        return _recent_archived(since, base)


def _recent_archived(since, base):
    with _archive_lock:
        recs, sig = _archive["recs"], _archive["sig"]
    if recs is None or since >= base:
        return []
    key = (tuple(sig or ()), base)
    got = _recent["got"]  # (key, times, ids, events) as one tuple: a concurrent request never mixes two builds
    if got is None or got[0] != key:
        when = events_fmt.ts_of  # a line without a numeric time sorts first
        order = sorted(recs, key=when)  # stable: lines with the same time keep their file order
        first = base - len(order)
        out, size = [], 0
        for i in range(len(order) - 1, -1, -1):
            if first + i < 0 or size > events_fmt.MAX_BYTES:  # meta.json lost or reset: no negative ids
                break
            size += len(json.dumps(order[i], ensure_ascii=False))
            out.append({**order[i], "id": first + i})
        out.reverse()
        got = (key, [when(e) for e in out], [e["id"] for e in out], out)
        _recent["got"] = got
    _, ts, ids, out = got
    start = bisect.bisect_left(ts, time.time() - KEEP_DAYS * 86400)
    return out[max(start, bisect.bisect_left(ids, since)):]


def read_events(since, archive=True):
    """Events with id >= since, plus the id the next call should ask for. Live events only, unless since lies in the
    archived part (a fresh page asks from 0): then the archive's recent days come first (recent_archived).
    archive=False: the live log only (busy_sessions, which runs on every /vault poll and only needs the last minutes)."""
    _refresh()
    base = _base()
    start = bisect.bisect_left(_live["ids"], since)  # ids skip unreadable lines, so look the position up
    old = []
    if archive and since < base:
        archived_events()  # cached: re-read only when an archive file changed
        old = recent_archived(since, base)
    return old + _live["recs"][start:], base + _live["lines"]


def all_events():
    _refresh()
    return archived_events() + _live["recs"]


# ---------- every session ever, one small row each (the Sessions list's "show older"), details only on request ----------
# The archive part is folded once per archive change, in the background (build_index); the live log is folded fresh on each
# /sessions call (at most ~5 MB, asked about once per page load). The archive is read anyway for the file sphere (scan_vault),
# so the index lives in memory only. Never built from read_events(0): that already holds copies of the archive's recent days.
IDLE_ROW_KINDS = {"wait": "stop"}  # an old session never "needs you" now: the page would show it as waiting
_index = {"got": None, "t": 0.0}  # got = (key, base, {sid: row}) as one tuple
_build_lock = threading.Lock()  # one build at a time


def _fold(rows, e):
    sid = e.get("session")
    ts = events_fmt.ts_of(e)
    if not isinstance(sid, str) or not sid or not ts:
        return
    r = rows.get(sid)
    if r is None:
        r = rows[sid] = {"id": sid, "cwd": None, "harness": "claude-code", "first": ts, "last": 0, "kind": "start",
                         "count": 0, "now": "", "recap": None}
    r["count"] += 1
    r["first"] = min(r["first"], ts)
    if e.get("cwd"):
        r["cwd"] = e["cwd"]
    if e.get("harness"):
        r["harness"] = e["harness"]
    if ts >= r["last"]:  # files are read month by month, not strictly in time order: the newest event decides
        r["last"], r["kind"] = ts, IDLE_ROW_KINDS.get(e.get("kind"), e.get("kind") or "other")
        if e.get("kind") not in ("stop", "plan") and isinstance(e.get("summary"), str):
            r["now"] = e["summary"]
    if e.get("kind") == "done" and (r["recap"] is None or ts >= r["recap"]["ts"]):
        r["recap"] = {k: e[k] for k in ("ts", "session", "cwd", "kind", "summary", "recap", "harness") if k in e}


def build_index(block=True):
    """Fold the archive into one row per session, if it changed since the last build. One build at a time: block=False
    (the background) gives up when one runs, block=True waits for it and then checks again. A failed build goes to the
    health list and the next request tries again. Returns True when an index is ready."""
    if not _build_lock.acquire(blocking=block):
        return _index["got"] is not None
    try:
        recs = archived_events()
        base = _base()
        key = (tuple(_archive["sig"] or ()), base)
        got = _index["got"]
        if got is None or got[0] != key:
            rows = {}
            for e in recs:
                _fold(rows, e)
            _index["got"] = (key, base, rows)
        return True
    except Exception as e:
        _report(("index", e.__class__.__name__), f"session index: could not be built ({e.__class__.__name__}); retried on the next request")
        return _index["got"] is not None
    finally:
        _index["t"] = time.time()
        _build_lock.release()


def all_sessions(wait=False):
    """{sid: row} for every session in the archive and the live log, or None while the first build still runs.
    wait=True builds now (tests, and a request that cannot do without it); otherwise a stale index is answered at once
    and a background build checks the archive again at most every 10 s."""
    if wait:
        build_index()
    elif not _build_lock.locked() and (_index["got"] is None or time.time() - _index["t"] > 10):
        threading.Thread(target=build_index, args=(False,), daemon=True).start()
    got = _index["got"]
    if got is None:
        return None
    key, base, old = got
    _refresh()
    memo = (key, _live["pos"], len(_live["recs"]))  # /groups asks every 15 s: fold again only when something changed
    last = _index.get("merged")
    if last and last[0] == memo:
        return last[1]
    live = {}
    start = bisect.bisect_left(_live["ids"], base)  # live lines the archive part has not seen (all of them, normally)
    for e in _live["recs"][start:]:
        _fold(live, e)
    rows = dict(old)
    for sid, r in live.items():
        o = rows.get(sid)
        if o is None:
            rows[sid] = r
            continue
        m = dict(r) if r["last"] >= o["last"] else dict(o)
        m["cwd"], m["now"] = r["cwd"] or o["cwd"], m["now"] or o["now"]  # the log's latest cwd wins, as in session_index
        m["count"], m["first"] = o["count"] + r["count"], min(o["first"], r["first"])
        recaps = [x for x in (o["recap"], r["recap"]) if x]
        m["recap"] = max(recaps, key=lambda x: x["ts"]) if recaps else None
        rows[sid] = m
    _index["merged"] = (memo, rows)
    return rows


SESSION_EVENTS_MAX = 20000


def session_events(sid):
    """Every event of one session (archive + live log), oldest first, at most the newest SESSION_EVENTS_MAX.
    Archived events carry no id (the timeline does not need one)."""
    _refresh()
    evs = [e for e in archived_events() if e.get("session") == sid] + [e for e in _live["recs"] if e.get("session") == sid]
    evs.sort(key=events_fmt.ts_of)
    return evs[-SESSION_EVENTS_MAX:]


def allowed_previews():
    all_events()
    return _allowed


# ---------- the history vault (paths.open_vault). Not the dashboard catalog: that is vault() / scan_vault() / "/vault" ----------
_home = {"asked": False, "path": None, "reason": ""}
_home_lock = threading.Lock()


def vault_home():
    """(vault folder or None, reason it is off). The first call makes store\\; later calls reuse the answer."""
    with _home_lock:
        if not _home["asked"]:
            _home["path"], _home["reason"] = paths.open_vault()
            _home["asked"] = True
        return _home["path"], _home["reason"]


_sweep = {"last": None}  # the last copier report (vault_copy.sweep)
_nagged = set()  # backup reminders already shown in this server run
SWEEP_FIRST, SWEEP_EVERY = 20, 600  # seconds: after the start, then between rounds
BACKUP_NAG_DAYS = 3  # the server backs up daily by itself (decision 0011): 3 days old means that keeps failing


def vault_round():
    """One copy of the harness's sessions into the vault, the daily backup when it is due, then the backup reminder.
    Never raises; errors go to the health list. The server never stops in the middle of it (LIFE.work)."""
    with LIFE.work():
        _vault_round()


def _vault_round():
    try:
        vp, _ = vault_home()
        if vp is None or "vault" not in PROVIDER.capabilities:
            return
        rep = PROVIDER.sweep_vault(vp)
        if not rep:
            return
        _sweep["last"] = rep
        if rep.get("errors") and not rep.get("locked"):  # a run that found another copier busy is not an error
            health_add("server", f"vault sweep: {rep['errors'][0]}")
        backup_round(vp)
        backup_nag(vp)
    except Exception as e:
        health_add("server", f"vault sweep: {e.__class__.__name__}")


def backup_round(vp):
    """The daily backup to the target the user chose before (vault_backup.due). A failure goes to the health list."""
    if not vault_backup.due(vp):
        return None
    code, lines = vault_backup.backup(vp)
    if code:
        health_add("server", "vault backup: " + " ".join(ln.strip() for ln in lines[:2])[:300])
    return code


def backup_nag(vp):
    """Once per server run: a health entry when the last backup is older than BACKUP_NAG_DAYS days."""
    days = vault_backup.days_since(vp)
    if days is not None and days > BACKUP_NAG_DAYS and vp not in _nagged:
        _nagged.add(vp)
        health_add("server", f"vault: last backup {days} days ago (the daily backup keeps failing); "
                             "run python isaya.py vault backup to see why")


def vault_offer():
    """The vault for the settings window: {"on", "folder": where it is, or while it is off the one it had or a suggestion, "reason"};
    {"none": true} for a harness without one."""
    if "vault" not in PROVIDER.capabilities:
        return {"none": True}
    vp, why = vault_home()
    if vp is not None:
        return {"on": True, "folder": str(vp), "reason": ""}
    import isaya  # the installer's own rules for that folder; lazy: only while the vault is off
    was = load_json(paths.DATA / "local.json", {}).get("vault_was")
    return {"on": False, "folder": was if isinstance(was, str) and was else str(isaya.default_vault() or ""), "reason": why if paths.vault_setting() else ""}


def turn_vault_off():
    """No new copies from now on -> (HTTP status, JSON body). Nothing in the vault is touched, and its folder is kept as the suggestion."""
    import isaya
    if os.environ.get("ISAYA_VAULT"):
        return 409, {"error": "ISAYA_VAULT is set on this computer and turns the vault on. Change it there."}
    f = paths.DATA / "local.json"
    try:
        old = isaya.read_local(f)
        new = {k: v for k, v in old.items() if k != "vault"}
        if old.get("vault"):
            new["vault_was"] = old["vault"]
            vaultlib.write_atomic(f, json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    except (OSError, ValueError) as e:
        return 503, {"error": f"Not turned off: {e}"}
    with _home_lock:
        _home["asked"] = False
    return 200, vault_offer()


def turn_vault_on(folder):
    """The Turn on button -> (HTTP status, JSON body). The same checks and the same write as `isaya.py install`."""
    import isaya
    if os.environ.get("ISAYA_VAULT"):
        return 409, {"error": "ISAYA_VAULT is set on this computer and decides the folder. Change it there."}
    p, why = isaya.vault_answer(folder)
    if p is None:
        return 400, {"error": f"Not this folder: {why}."}
    f = paths.DATA / "local.json"
    try:
        vp, why = isaya.set_vault(p, isaya.read_local(f), f)
    except (OSError, ValueError) as e:
        return 503, {"error": f"Not turned on: {e}"}
    with _home_lock:
        _home["asked"] = False  # ask again: every reader sees the vault from now on
    if vp is None:
        return 503, {"error": why}
    threading.Thread(target=vault_round, daemon=True).start()  # the first copy now, not in ten minutes
    return 200, vault_offer()


def vault_loop():
    time.sleep(SWEEP_FIRST)
    while not LIFE.stopping:
        vault_round()
        time.sleep(SWEEP_EVERY)


def last_sweep():
    r = _sweep["last"]
    return {"ts": r.get("ts"), "copied": r.get("copied", 0), "errors": len(r.get("errors") or [])} if r else None


def in_vault(p):
    """True for a path inside the configured vault, even if the vault was refused: the dashboard never shows it."""
    v = paths.vault_setting()  # read each time (cheap), so a changed setting counts at once
    return v is not None and paths.is_inside(p, v)


def _listed(p):
    """True for a path the dashboard lists: a session preview, else a row of the last "All files" walk (one set lookup each;
    a walk is started only when the path is in no list yet)."""
    low = str(p).lower()
    if low in _allowed or low in _pf_rows()[1] or low in _last["low"]:  # known already: right after a start nobody waits for the log
        return True
    return low in allowed_previews() or low in _pf_lookup()[1]


def viewable(p):
    """True for a file the dashboard may show: a session preview, or a viewable file in a project folder."""
    if p.suffix.lower() not in VIEW_EXT:  # never .env, keys, code... even if an event names them
        return False
    if in_vault(p):  # the vault's raw transcripts and metadata, even if an event or a project scan names them
        return False
    return _listed(p) and p.is_file() and not is_database_bytes(p)


def viewable_id(pid):
    """The real path of a viewable, listed file named by its preview id (/file, /thumb, /pins), else None."""
    p = preview_path(pid)
    return p if p is not None and viewable(p) else None


# A database's own bytes start with these (SQLite file format), whatever the name: a hard link or a renamed copy under a
# viewable name (x.png) is still never shown or served. WAL files: 0x377f0682 / 0x377f0683.
DB_MAGIC = (b"SQLite format 3\x00", b"\x37\x7f\x06\x82", b"\x37\x7f\x06\x83")


def is_database_bytes(p):
    """True when the file starts like a SQLite database or WAL file (only the first 16 bytes are read), or cannot be read."""
    try:
        with open(p, "rb") as f:
            head = f.read(16)
    except OSError:
        return True
    return head.startswith(DB_MAGIC)


def listed_openable(p):
    """True for a file another iSaya app may open: what viewable() allows, or a listed open-only file (a database).
    Only open_app uses it; the dashboard itself never shows or serves an open-only file (/file and /thumb use viewable)."""
    if p.suffix.lower() not in OPEN_ONLY_EXT:
        return viewable(p)
    return not in_vault(p) and _listed(p) and p.is_file()


# ---------- music visualizer: a helper process captures the system sound (audio_capture.py) ----------
# It runs only while at least one page listens on /audio, and stops ~10 s after the last one left.
AUDIO_PY = HERE / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
AUDIO_SCRIPT = HERE / "isaya_terminal" / "audio_capture.py"
AUDIO = {"proc": None, "line": None, "seq": 0, "used": 0.0, "lock": threading.Lock()}


def audio_start():
    with AUDIO["lock"]:
        if AUDIO["proc"] and AUDIO["proc"].poll() is None:
            return True
        if not AUDIO_PY.exists():
            return False
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        proc = subprocess.Popen([str(AUDIO_PY), str(AUDIO_SCRIPT)], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, bufsize=1, creationflags=flags)
        AUDIO["proc"] = proc

        def read():
            for line in proc.stdout:
                AUDIO["line"] = line.strip()
                AUDIO["seq"] += 1
        threading.Thread(target=read, daemon=True).start()
        return True


def audio_watchdog():
    while True:
        time.sleep(3)
        proc = AUDIO["proc"]
        if proc and proc.poll() is None and time.time() - AUDIO["used"] > 10:
            proc.terminate()
            AUDIO["proc"] = None


threading.Thread(target=audio_watchdog, daemon=True).start()


def audio_stop():
    """Ends the sound helper with the server, so it never outlives it."""
    proc, AUDIO["proc"] = AUDIO["proc"], None
    if proc is not None and proc.poll() is None:
        proc.terminate()


load_json = vaultlib.load_json  # missing or unreadable -> default (shared with the provider)


# project names and the sub-folder roll-up live in grouping.py (shared with the Projects panel and vault search)
project_name, project_root = grouping.project_name, grouping.project_root


PROVIDER = providers.load(project_name, SESSION_CWD)  # Claude Code (or nothing): skills, mods, usage, names


def skill_flow(text):
    """A SKILL.md as a flow for the Skill flows popup: each ## / ### heading is a stage,
    its numbered or bulleted lines are the steps (shortened). Text before the first heading is the intro."""
    body = text.replace("\r\n", "\n")
    if body.startswith("---\n"):  # skip the front matter
        end = body.find("\n---", 4)
        body = body[end + 4:] if end > 0 else body
    stages, cur, fence = [], None, False
    for line in body.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        h = re.match(r"^#{2,3}\s+(.*)", line)
        if h:
            cur = {"title": h.group(1).strip()[:80], "steps": []}
            stages.append(cur)
            continue
        s = re.match(r"^\s{0,3}(?:\d+[.)]|[-*])\s+(.*)", line)
        if s and cur is not None and len(cur["steps"]) < 8:
            step = re.sub(r"[*`]", "", s.group(1)).strip()  # keep "_": names like can_proceed
            cur["steps"].append(step[:110] + ("…" if len(step) > 110 else ""))
    return stages[:12]


# ---------- health: errors from the page (POST /health) and from the server itself ----------
HEALTH = []  # newest first: {ts, where: "page" | "server", msg, at}


def health_add(where, msg, at=""):
    with lock:
        HEALTH.insert(0, {"ts": time.time(), "where": where, "msg": str(msg)[:400], "at": str(at)[:200]})
        del HEALTH[50:]


# ---------- session groups: you (groups.json) > Claude's sidebar > project (projects.json) > General ----------
# The decision itself is grouping.compute(), shared with the Projects panel (grouping.project_list).
SAFE_ID, SOURCES, gkey = grouping.SAFE_ID, grouping.SOURCES, grouping.gkey
_gl = threading.Lock()  # session index
_sess = {"next": 0, "map": {}}  # session id -> (latest cwd, harness), read incrementally from the event log
_reg = {"data": None, "reg": None}
_users = {}  # groups.json path -> ((mtime_ns, size), parsed or None)
_metas = {}  # harness.json path -> ((mtime_ns, size), parsed or None)
_oldg = {"key": None, "t": 0.0, "out": {}}  # session_groups' pass over old sessions, kept while its inputs stay the same
_reported = set()  # problems already sent to the health badge (once each, /groups is polled every 15 s)


def _report(key, msg):
    if key not in _reported:
        _reported.add(key)
        health_add("server", msg)


def fold_cwds(evs, into):
    """{sid: (latest cwd, harness)} from events in log order, added to into (a session keeps its last known cwd)."""
    for e in evs:
        sid = e.get("session")
        if sid:
            into[sid] = (e.get("cwd") or into.get(sid, (None,))[0], e.get("harness") or "claude-code")
    return into


def session_index():
    with _gl:
        evs, nxt = read_events(_sess["next"])
        if nxt < _sess["next"]:  # the log started over: read it again
            _sess["map"].clear()
            evs, nxt = read_events(0)
        fold_cwds(evs, _sess["map"])
        _sess["next"] = nxt
        return dict(_sess["map"])


def project_home():
    """(the data folder with the project list and the picked groups, "") or (None, why not). Says why once in the health list."""
    try:
        return projects_registry.open_home(vault_home()[0], paths.vault_setting()), ""
    except places.PlacesError as e:
        return None, str(e)  # not set up yet: the panels say so
    except Exception as e:
        _report(("home", str(e)), f"projects: {e}; sessions are grouped by folder until it is fixed")
        return None, str(e)


def registry():
    """The project registry (projects_registry.py), or None without a data folder."""
    data, _ = project_home()
    if data is None:
        return None
    if _reg["data"] != data:
        _reg.update(data=data, reg=projects_registry.Registry(data, project_name))
    return _reg["reg"]


def user_groups():
    """{(harness, session id): group} the person picked. An unreadable file is skipped and reported once."""
    data, _ = project_home()
    return groups_store.read_all(data, _users, _report) if data else {}


def vault_metas(vp):
    """{(harness, session id): harness.json} of the vault's sessions, minus forgotten ones (re-read only when changed)."""
    try:
        forgotten = vault_forget.read_tombstones(vp)
    except Exception as e:
        forgotten = frozenset()
        _report(("tombstones", e.__class__.__name__), f"vault: tombstones.json unreadable ({e.__class__.__name__}); "
                                                     "vault sweeps stop until it is fixed")
    return grouping.harness_metas(vp, _metas, _report, forgotten)


def side_groups():
    """The harness's sidebar groups right now ({} without the capability)."""
    return PROVIDER.groups() if "groups" in PROVIDER.capabilities else {}


_folders = {"t": 0.0, "by": None, "rows": []}


def harness_folders():
    """The provider's folder rows (Projects panel, memories), re-read at most every 10 s."""
    if "projects" not in PROVIDER.capabilities:
        return []
    if _folders["by"] is not PROVIDER or time.time() - _folders["t"] > 10:
        _folders.update(t=time.time(), by=PROVIDER, rows=PROVIDER.folders())
    return _folders["rows"]


def folder_hints(reg):
    """What the harness's folders add to the grouping decision (grouping.harness_hints): the same for /groups,
    and the Projects panel, so they always agree."""
    folders = harness_folders()
    return grouping.harness_hints(folders, reg, PROVIDER.folder_key, PROVIDER.name) if folders else {}


def session_groups(extra=()):
    """{sid: {group, source, auto: {group, source}}} for every session in the event log (+ sidebar-only ones, + extra).
    auto = the group without the user's own choice. The vault's sessions (their cwd and recorded sidebar group) take
    part in the decision too, so this always matches the Projects panel; they are listed only when the log knows them."""
    idx = session_index()
    side = side_groups()
    vp, _ = vault_home()
    reg = registry()
    if reg and reg.data() is None:
        _report(("projects", reg.error), f"projects: {reg.error}; sessions are grouped by folder until it is fixed")
    users = user_groups()
    metas = vault_metas(vp) if vp else {}
    hints = folder_hints(reg)
    allg = grouping.compute(idx, side, metas, reg, users, extra, hints)
    out = {sid: {k: v for k, v in allg[sid].items() if k not in ("project", "pid")} for sid in set(idx) | set(side) | set(extra)}
    # Sessions only the all-time index knows (older than the log's recent days): looked up, never registered, so an old
    # folder does not turn into a new project. Their group names take the spelling the main decision already shows.
    old = {sid: (r["cwd"], r["harness"]) for sid, r in (all_sessions() or {}).items() if sid not in idx and sid not in side}
    # /groups is polled every 15 s and this pass grows with every session ever (~80 ms at 400): kept while its inputs stay
    # the same, at most 60 s (the registry may change without a sign here)
    key = (str(vp), frozenset(old.items()), frozenset(idx.items()), frozenset(users.items()), frozenset(side.items()))
    if old and _oldg["key"] == key and time.time() - _oldg["t"] < 60:
        out.update(_oldg["out"])
    elif old:
        spell = {}
        for g in allg.values():
            for name in (g["group"], g["auto"]["group"]):
                spell.setdefault(gkey(name), name)
        oldg = grouping.compute({**old, **idx}, side, metas, reg, users, (), hints, register=False)  # idx too: its folders roll old ones up
        mine = {}
        for sid in old:
            g = oldg[sid]
            mine[sid] = {"group": spell.get(gkey(g["group"]), g["group"]), "source": g["source"],
                         "auto": {"group": spell.get(gkey(g["auto"]["group"]), g["auto"]["group"]), "source": g["auto"]["source"]}}
        _oldg.update(key=key, t=time.time(), out=mine)
        out.update(mine)
    return out


USAGE_SUMS = ("new", "write", "read", "out", "total", "calls", "helpers")


def usage_board(days):
    """The provider's token totals (it also reads the vault's copies), plus the same rows added up per project, by the
    decision the Projects panel uses. Looking only: this never registers a project."""
    vp, _ = vault_home()
    board = PROVIDER.usage_board(days, vp, (*PROVIDER.build_skills, *BUILD_SKILLS))
    rows = board["sessions"]
    if not rows:
        return {**board, "projects": []}
    events = {r["key"]: (r["cwd"] or None, "claude-code") for r in rows}
    events.update(session_index())
    reg = registry()
    found = grouping.compute(events, side_groups(), vault_metas(vp) if vp else {}, reg, user_groups(), (),
                             folder_hints(reg), register=False)
    projects = {}
    for r in rows:
        r["project"] = found.get(r["key"], {}).get("project") or "Scratch"
        p = projects.setdefault(gkey(r["project"]), {"key": r["project"], **dict.fromkeys(USAGE_SUMS, 0)})
        for k in USAGE_SUMS:
            p[k] += r[k]
    return {**board, "projects": sorted(projects.values(), key=lambda p: -p["total"])}


def set_group(sid, group):
    """The user's group for one session (None clears it) -> (HTTP status, JSON body)."""
    if not isinstance(sid, str) or not SAFE_ID.fullmatch(sid):
        return 400, {"error": "bad id"}
    if group is not None:
        if not isinstance(group, str):
            return 400, {"error": "bad group"}
        group = group.strip()
        if not 1 <= len(group) <= 60 or any(unicodedata.category(c) == "Cc" for c in group) or not gkey(group):
            return 400, {"error": "bad group", "reason": "1-60 characters, no control characters"}
    data, why = project_home()
    if data is None:
        return 409, {"error": "no data folder", "reason": why}
    idx = session_index()
    harness = idx[sid][1] if sid in idx else ((all_sessions() or {}).get(sid) or {}).get("harness", "claude-code")  # an old session keeps its own harness
    if not isinstance(harness, str) or not SAFE_ID.fullmatch(harness):
        return 400, {"error": "bad harness"}
    try:
        groups_store.put(data, harness, sid, group)
    except StoreError as e:
        return 503, {"error": "not saved", "reason": str(e)}
    except (ValueError, OSError) as e:  # never overwrite a file we cannot read
        return 409, {"error": "unreadable groups.json", "reason": f"{groups_store.file_of(data, harness)} could not be read ({e.__class__.__name__}); fix or remove it"}
    _users.clear()
    return 200, session_groups(extra=(sid,))[sid]


# ---------- "All files": viewable files inside the project folders, not only the ones a session wrote ----------
_pf_cache = {"t": 0, "data": None, "busy": False}
_pf_lock = threading.Lock()
_pf_walk = threading.Lock()  # held during a walk
PF_FRESH = 15  # seconds a walk of the project folders counts as fresh. Only files made outside a session need it (session
# files arrive as events at once). Listing the folders is the cheap part; the costly per-file work is done once per file.
_pf_pid = {}  # path -> preview id, worked out once per file: preview_id looks the path up on disk


PREVIEWS = paths.DATA / "previews"


def project_files():
    """Every viewable file in each known project folder (hidden folders, dependencies and browser profiles skipped).
    The folders are walked again when the list is older than PF_FRESH seconds. A walk takes seconds, so only the very first
    one is waited for: after that the last list is answered at once and the walk runs in the background (one at a time)."""
    data = _pf_cache["data"]
    if data is None:
        return fresh_files()
    if time.time() - _pf_cache["t"] >= PF_FRESH:
        with _pf_lock:
            start = not _pf_cache["busy"]
            _pf_cache["busy"] = True
        if start:
            threading.Thread(target=_pf_refresh, daemon=True).start()
    return data


def fresh_files():
    """The "All files" list, walked now unless the last walk is still fresh. One walk at a time: who asks meanwhile gets its list."""
    with _pf_walk:
        data = _pf_cache["data"]
        return data if data is not None and time.time() - _pf_cache["t"] < PF_FRESH else _walk_project_files()


# What was listed before the last stop (lastfiles.py). "files" is the "All files" list until the first walk is done.
LAST_FILE = paths.CACHE / "lastfiles.json" if paths.CACHE else None
LAST_EVERY = 60  # seconds between two saves while the server runs; it also saves when it stops
_last = {"files": None, "previews": [], "low": frozenset(), "pids": {}, "saved": 0.0}


def load_last():
    """At server start, before the first request: shows the last files at once. They carry their label (src) already."""
    got = lastfiles.load(LAST_FILE, paths.vault_setting(), paths.FOLDERS, PREVIEWS)
    _last.update(previews=got["previews"], low=frozenset(r["preview"].lower() for r in got["previews"]),
                 pids={r["pid"]: r["preview"] for r in got["previews"]})
    if got["files"] and _pf_cache["data"] is None:
        _last["files"] = got["files"]
        _pf_cache.update(t=0, data=got["files"])  # t=0: the first request starts a walk in the background


def save_last(every=0):
    """Keeps the current lists for the next start, at most once per `every` seconds. Never raises."""
    if LAST_FILE is None or time.time() - _last["saved"] < every:
        return
    _last["saved"] = time.time()
    try:
        newest = {}
        for e in all_events():
            if e.get("preview") and e.get("pid") and events_fmt.ts_of(e) >= newest.get(e["pid"], {"ts": 0})["ts"]:
                newest[e["pid"]] = {"cwd": "", **{k: e[k] for k in ("preview", "ts", "cwd", "pid") if e.get(k)}}
        shown = [r for r in newest.values() if file_exists(r["preview"])]
        lastfiles.save(LAST_FILE, project_rows(_pf_cache["data"] or []), with_source(shown))
    except Exception as e:
        _report(("last-files", e.__class__.__name__), f"the file list could not be kept for the next start ({e.__class__.__name__})")


def project_rows(data):
    """The "All files" rows with their labels (with_source). The rows from before the start have theirs."""
    return data if data is _last["files"] else with_source(data)


_pf_index = {"got": None}  # (the list it was built from, its lower-case paths, {pid: path}): rebuilt only for a new list


def _pf_lookup():
    """_pf_rows() of the current "All files" list; walks the folders when there is none yet or it is old."""
    return _pf_rows(project_files())


def _pf_rows(data=None):
    """(rows, lower-case paths, {pid: path}) of an "All files" list (left out: the last one, without a walk), worked out once
    per list, so a /file or /thumb request is a set or dictionary lookup instead of a pass over up to 3000 rows."""
    if data is None:
        data = _pf_cache["data"]
    if data is None:
        return [], frozenset(), {}
    got = _pf_index["got"]
    if got is None or got[0] is not data:
        got = (data, {f["preview"].lower() for f in data}, {f["pid"]: f["preview"] for f in data if f.get("pid")})
        _pf_index["got"] = got
    return got


def _pf_refresh():
    try:
        fresh_files()
        save_last(LAST_EVERY)
    except Exception as e:  # the last list stays; the next request tries again
        _report(("project-files", e.__class__.__name__), f"All files: the project folders could not be walked ({e.__class__.__name__})")
    finally:
        _pf_cache["busy"] = False


def _walk_project_files():
    hist = paths.vault_setting()  # the history vault: never listed, even when it lies inside a project
    folders = paths.FOLDERS
    roots = walk.project_roots(vault()["projects"], hist, folders)
    shown, databases = walk.list_kinds(roots, hist, folders, [(VIEW_EXT, walk.MAX_FILES, walk.MAX_BYTES),
                                                              (OPEN_ONLY_EXT, walk.MAX_FILES, None)])  # databases: any size
    found = shown + databases
    files = [{"preview": f["path"], "ts": f["ts"], "cwd": f["root"], "project": f["project"]} for f in found]
    # previews/<project>/: files made outside a session; the folder name is the project they belong to
    if PREVIEWS.is_dir():
        known = {}  # project name -> its shortest session cwd, so the dashboard files the preview under that project
        for c in sorted(_io_files()["cwds"]):  # each folder once, not each event (the same pass as the input-image check)
            if project_name(c) not in known or len(c) < len(known[project_name(c)]):
                known[project_name(c)] = c
        for sub in PREVIEWS.iterdir():
            if not sub.is_dir():
                continue
            cwd = known.get(sub.name, str(sub))
            for f in sub.rglob("*"):
                if f.is_file() and f.suffix.lower() in VIEW_EXT:
                    files.append({"preview": str(f), "ts": f.stat().st_mtime, "cwd": cwd, "project": sub.name, "inbox": True})
    # walk.list_files has already left out everything inside the vault (the same is_inside); the inbox rows still need it
    files = [f for f in files if not (f.pop("inbox", False) and hist and paths.is_inside(f["preview"], hist))
             and not is_input_image(f["preview"])]
    if len(_pf_pid) > 50000:  # files deleted long ago; the next walk fills it again
        _pf_pid.clear()
    real = places.RealPaths()
    for f in files:
        p = f["preview"]
        if p not in _pf_pid:
            _pf_pid[p] = preview_id(p, real)
        f["pid"] = _pf_pid[p]
    _pf_cache.update(t=time.time(), data=files)
    return files


SRC_CHIP = {"workspace": "ws", "repo": "repo", "folder": "folder"}  # the chip words iSaya-md uses


_src = {"got": None}  # (key, {path: label}, {root: chip}, root finder): kept while the project folders and the workspaces folder stay the same


def with_source(rows):
    """Copies of preview rows where each .md row also says its source: "src": {"project", "where"} (where: ws / repo / folder),
    or None when no known project folder holds the file. The deepest project folder wins. Other rows pass through unchanged.
    Each file's label is worked out once (isaya-core's finder looks every path up on disk once) and kept
    until the project folders or the workspaces folder change; a restart works them all out again."""
    if not any(str(r.get("preview", "")).lower().endswith(".md") for r in rows):
        return rows
    roots = walk.project_roots(vault()["projects"], paths.vault_setting(), paths.FOLDERS)
    try:
        wsr = core_settings.workspaces_root()
    except Exception:  # a bad device.json: label as repo / folder only
        wsr = None
    key = (tuple(sorted(roots.items())), str(wsr) if wsr else None)
    got = _src["got"]  # one tuple: a request never mixes two builds
    if got is None or got[0] != key:
        got = (key, {}, {}, labels.finder(roots))
        _src["got"] = got
    _, label, chip, find = got
    out = []
    for r in rows:
        p = str(r.get("preview", ""))
        if not p.lower().endswith(".md"):
            out.append(r)
            continue
        if p not in label:
            root = find(p)
            if root and root not in chip:
                chip[root] = SRC_CHIP[labels.where(root, wsr)]
            label[p] = {"project": roots[root], "where": chip[root]} if root else None
        src = label[p]
        out.append({**r, "src": dict(src) if src else None})
    return out


# Pictures you handed Claude as inspiration are not Claude's work: hide them from "All files".
# An input image = Claude only ever read it (never wrote or edited it), or it has a camera / phone / chat export name.
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
INPUT_NAME = re.compile(r"^(fb_img_|img[_-]\d|pxl_|dsc|screenshot|bildschirmfoto|whatsapp image|signal-|photo_|received_|inshot_)", re.I)


def is_input_image(path):
    p = Path(path)
    if p.suffix.lower() not in IMG_EXT:
        return False
    if INPUT_NAME.match(p.name):
        return True
    low = str(p).lower()
    seen = _io_files()
    return low in seen["read"] and low not in seen["made"]


_io_cache = {"t": 0, "data": None}


def _io_files():
    """From one pass over the event log's recent days, refreshed every 20 s: the lower-case paths Claude read ("read") and
    wrote/edited ("made"), and every session folder once ("cwds"). Feeds is_input_image and the previews inbox."""
    if _io_cache["data"] is None or time.time() - _io_cache["t"] > 20:
        read, made, cwds = set(), set(), set()
        for e in read_events(0)[0]:
            f = (e.get("file") or e.get("preview") or "").lower()
            if f:
                (read if e.get("kind") == "read" else made).add(f)
            if e.get("cwd"):
                cwds.add(e["cwd"])
        _io_cache.update(t=time.time(), data={"read": read, "made": made, "cwds": cwds})
    return _io_cache["data"]


def file_exists(path):
    return os.path.isfile(vaultlib.lp(path))  # lp: paths over 260 characters would otherwise look deleted


# ---------- other iSaya apps: the ring's app buttons and "open in iSaya-md / iSaya-db" on listed files ----------
# Each app is a repo with a run.py that finds or starts its own server and window. It is found by isaya-core's
# places.app_folder (the app's environment variable, else "apps" in device.json, else <repo>\Apps\<folder>). Nothing is installed or imported.
# "folder" is the app's id in places (its folder, env var and device.json key); "name" is what the dashboard shows.
APPS = {"isaya-md": {"folder": "iSaya-md", "name": "iSaya md", "opens": {".md"}},
        "isaya-db": {"folder": "iSaya-db", "name": "iSaya db", "opens": OPEN_ONLY_EXT}}
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)  # no console window
spawn = subprocess.Popen  # tests replace it, so the real app is never started


MD_COMMENTS = comments.Reader()  # read only: never locks, creates, renames or writes anything (isaya_core.comments)
MD_PIN_FIELDS = ("id", "text", "state", "el", "ts", "anchor")
MD_UNFINISHED = ("open", "sent", "review", "needs")


def _md_pin(pin):
    """Only what the page shows: no handoff fields (before, auto) and nothing unknown."""
    out = {k: pin[k] for k in MD_PIN_FIELDS if k in pin}
    for n in ("report", "reason"):
        if isinstance(pin.get(n), str) and pin[n]:
            out[n] = pin[n]
    return out


_mdc_resolved = {"sig": None, "keys": {}}  # path -> key of its resolved path, worked out again only when comments.json changed


def _comments_sig():
    try:
        st = (comments.data_home()[0] / comments.NAME).stat()
        return st.st_mtime_ns, st.st_size
    except (OSError, TypeError):
        return None


def md_comment_files():
    """({path key: [pin]}, why): every file with comments, under the key of its path and of its resolved path (the dashboard
    lists session previews resolved, "All files" as walked). Only the few commented paths are resolved, never the listed ones,
    and only again when comments.json changed (a path on an offline drive must not hold up every poll)."""
    got = MD_COMMENTS.read()
    sig = _comments_sig()
    if sig != _mdc_resolved["sig"]:
        _mdc_resolved.update(sig=sig, keys={})
    files = {}
    for k, entry in got["files"].items():
        pins = [_md_pin(p) for p in entry["pins"]]
        if not pins:
            continue
        files[k] = pins
        rk = _mdc_resolved["keys"].get(entry["path"])
        if rk is None:
            try:
                rk = ids.path_key(Path(entry["path"]).resolve())
            except (OSError, ValueError, RuntimeError):
                rk = ""
            _mdc_resolved["keys"][entry["path"]] = rk
        if rk:
            files.setdefault(rk, pins)
    return files, got["why"]


def listed_md():
    """{pid: path} of every .md file the dashboard lists (session previews and "All files"). Uses the last walk of the project
    folders and never starts one: /md/counts is asked every 15 s, and "All files" (/projectfiles) keeps that list fresh."""
    allowed_previews()  # every preview event has passed _fix, so _pids is complete
    out = {pid: p for pid, p in list(_pids.items()) if str(p).lower().endswith(".md")}
    for f in _pf_cache["data"] or []:
        if f["preview"].lower().endswith(".md") and f.get("pid"):
            out.setdefault(f["pid"], f["preview"])
    return out


def md_counts():
    """{pid: {n, needs}} for each listed .md file with unfinished comments: n counts open, sent, to review and needs you."""
    files, _ = md_comment_files()
    if not files:
        return {}
    out = {}
    for pid, p in listed_md().items():
        pins = files.get(ids.path_key(p), [])
        n = sum(x["state"] in MD_UNFINISHED for x in pins)
        if n:
            out[pid] = {"n": n, "needs": sum(x["state"] == "needs" for x in pins)}
    return out


def md_comments_of(pid):
    """{pins, why} of one listed, viewable .md file named by its preview id, else None."""
    p = preview_path(pid)
    if p is None or p.suffix.lower() != ".md" or not viewable(p):
        return None
    files, why = md_comment_files()
    return {"pins": files.get(ids.path_key(p)) or files.get(ids.path_key(Path(p).resolve()), []), "why": why}


def preview_path(pid):
    """The real path of a file the dashboard lists (a session preview or an "All files" row) with this id, else None."""
    if not isinstance(pid, str) or not re.fullmatch(r"[0-9a-f]{16}", pid):
        return None
    if pid not in _pids:
        path = _pf_rows()[2].get(pid) or _last["pids"].get(pid)
        if path:  # known already: right after a start nobody waits for the log
            return Path(path).resolve()
        allowed_previews()  # reads the log, so every preview event has passed _fix
    if pid in _pids:
        return Path(_pids[pid])
    path = _pf_lookup()[2].get(pid)
    return Path(path).resolve() if path else None


def app_repo(app):
    """The app's repo folder (isaya-core's places.app_folder), or None when it is not known or the folder does not exist."""
    spec = APPS.get(app)
    return places.app_folder(spec["folder"]) if spec is not None else None


def app_list():
    """The app buttons for the ring: which apps exist and whether their repo is there."""
    return [{"id": k, "name": v["name"], "found": (app_repo(k) is not None and (app_repo(k) / "run.py").is_file())} for k, v in APPS.items()]


def _report_exit(name, proc):
    """run.py says why it stopped (no browser, port taken...) on stderr: put that on the health list."""
    try:
        _, err = proc.communicate(timeout=90)
    except Exception:
        return
    if proc.returncode:
        why = (err or b"").decode("utf-8", "replace").strip()[:300] or f"exit code {proc.returncode}"
        health_add("server", f"{name}: {why}")


def open_app(app, pid=None):
    """(HTTP code, answer) for "open this app", or "open this listed file in it". Starts run.py detached, never via a shell."""
    spec = APPS.get(app) if isinstance(app, str) else None
    if spec is None:
        return 400, {"ok": False, "msg": "Unknown app."}
    args = []
    if pid is not None:
        p = preview_path(pid)
        if p is None or not p.is_absolute() or p.suffix.lower() not in spec["opens"] or not listed_openable(p):
            return 404, {"ok": False, "msg": f"{spec['name']} cannot open this file: it is not in the list any more."}
        args = ["--open", str(p)]  # absolute, so it never starts with "-"; a list, so it stays one argument
    repo = app_repo(app)
    if repo is None:
        return 409, {"ok": False, "msg": f"{spec['name']} was not found. Set ${places.APP_ENV[spec['folder']]} or \"{spec['folder']}\" under \"apps\" in isaya-core's device.json to its folder."}
    if not (repo / "run.py").is_file():
        return 409, {"ok": False, "msg": f"{spec['name']} was not found (no run.py in {repo})."}
    try:
        proc = spawn([sys.executable, str(repo / "run.py"), *args], cwd=str(repo), creationflags=DETACHED,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, close_fds=True)
    except OSError as e:
        return 500, {"ok": False, "msg": f"{spec['name']} could not be started ({e.__class__.__name__})."}
    threading.Thread(target=_report_exit, args=(spec["name"], proc), daemon=True).start()
    return 200, {"ok": True, "msg": f"Opening {spec['name']}" + (f": {Path(args[1]).name}" if args else "") + "…"}


# ---------- the cheat sheet: which commands the mods have (cheatsheet.py) ----------
CHEATS = cheatsheet.Keeper(PROVIDER, paths.CACHE) if "cheatsheet" in PROVIDER.capabilities else None


def cheat_loop():
    """Every few seconds: take out uninstalled mods, save the drafts that came back, offer what is missing."""
    while CHEATS and not LIFE.stopping:
        try:
            with LIFE.work():
                CHEATS.tick()
        except Exception as e:
            health_add("server", f"cheat sheet: {e.__class__.__name__}: {e}", "")
        time.sleep(5)


def settled_sessions():
    """The ids never offered as older sessions: what the log holds, and what was forgotten in the vault. Raises when that list is unreadable."""
    vp, _ = vault_home()
    return {*(all_sessions(wait=True) or {}), *(sid for _, sid in (vault_forget.read_tombstones(vp) if vp else ()))}


PAST = pastsessions.Past(PROVIDER, paths.DATA, settled_sessions, LIFE.work, lambda: LIFE.stopping) if "past" in PROVIDER.capabilities else None


def with_cheats(v):
    """The vault answer with the cheat sheet's commands on each mod. Read at every ask, so a new entry shows at once."""
    if not CHEATS:
        return v
    have = CHEATS.sheet.entries()
    mods = []
    for m in v["mods"]:
        e = have.get(m["id"])
        listed = {c["cmd"].split(" ")[0].lstrip("/").split(":")[-1] for c in e["cmds"]} if e else set()  # a skill that is in the sheet is not listed twice
        rows = [{"cmd": base, "opts": opts, "desc": c["desc"]} for c in (e["cmds"] if e else []) for base, opts in [cheatsheet.split(c["cmd"])]]
        mods.append({**m, "cmds": rows + [c for c in m["cmds"] if c["cmd"].lstrip("/") not in listed],
                     "sheet": e["by"] if e else "", "about": e["about"] if e else ""})
    return {**v, "mods": mods, "cheats": CHEATS.state()}


def scan_vault():
    """What the dashboard draws: the provider's catalog (skills, mods) + projects, memories and files. Projects come
    from the same decision as the session groups (grouping.compute, read-only here) rolled up by grouping.project_list;
    a harness without folder rows gets its sessions from the event log. Sessions without a project: one Scratch count."""
    cat = PROVIDER.catalog()
    events = all_events()
    reg = registry()
    vp, _ = vault_home()
    last = {}  # a harness without folders: the event log's sessions, {sid: (last ts, cwd)}
    if "projects" not in PROVIDER.capabilities:
        for e in events:
            sid = e.get("session")
            if sid:
                ts, cwd = last.get(sid, (0, None))
                last[sid] = (max(ts, e.get("ts", 0)), e.get("cwd") or cwd)
    hints = folder_hints(reg) or {"cwds": {sid: (cwd, PROVIDER.name) for sid, (_, cwd) in last.items() if cwd}}
    metas = vault_metas(vp) if vp else {}
    allg = grouping.compute(session_index(), {}, metas, reg, {}, tuple(last), hints, register=False)
    pl = grouping.project_list(harness_folders(), allg, reg, hints, last)
    # A file's project also needs the sessions only the archive knows. Kept apart from session_index(), which feeds
    # the Sessions tab and /groups: /groups registers new projects, and old folders must not be registered from here.
    every_session = fold_cwds(events, {})
    file_groups = grouping.compute(every_session, {}, metas, reg, {}, tuple(last), hints, register=False)
    files = {}
    for e in events:
        if e.get("file") and e.get("kind") == "edit":
            proj = (file_groups.get(e.get("session")) or {}).get("project")  # the session's project; None for scratch
            f = files.setdefault(e["file"], {"path": e["file"], "name": Path(e["file"]).name, "edits": 0, "project": proj})
            f["edits"] += 1
            f["last"] = max(f.get("last", 0), events_fmt.ts_of(e))
    return {
        **cat, "projects": pl["projects"], "scratch": pl["scratch"], "memories": pl["memories"],
        "skills": cat["skills"] + pl["skills"],
        "files": sorted((f for f in files.values() if file_exists(f["path"])), key=lambda f: -f["last"]),  # the page shows as many as the sphere has seats for (buildNodes)
        "harness": PROVIDER.name, "caps": sorted(PROVIDER.capabilities),
    }


# ---------- disk space (Health > Disk): what grows quietly, measured in a background thread ----------
_disk = {"t": 0, "busy": False, "items": []}


def _size(p):
    total, n = 0, 0
    if p.is_file():
        return p.stat().st_size, 1
    for d, _, names in os.walk(p):
        for x in names:
            try:
                total += os.path.getsize(os.path.join(d, x))
                n += 1
            except OSError:
                pass
    return total, n


def disk_rows():
    """iSaya's own rows + the harness's rows: {name, paths, note, open?}; `open` = folder the Open button shows."""
    cache = paths.CACHE
    return [
        {"name": "App windows (Chrome profiles)", "paths": [cache / "app-profile"], "note": "Cookies and cache of the iSaya windows. Rebuilt if removed."},
        {"name": "Thumbnail maker", "paths": [cache / "thumb-profile", cache / "thumbs"], "note": "Headless Chrome profile + still pictures of HTML previews (newest 200)."},
        {"name": "Event log", "paths": [LOG, ARCHIVE], "note": "Every session action. Last 30 days live, older months archived."},
    ] + vault_rows() + PROVIDER.disk_rows()


def vault_rows():
    """The session vault's row (only with the vault on); its note is computed now, when the Disk window measures."""
    vp, _ = vault_home()
    return [{"name": "Session vault", "paths": [Path(vp)], "note": vault_backup.note(vp)}] if vp else []


def _measure_disk():
    items = []
    try:
        for row in disk_rows():
            b = n = 0
            for p in row["paths"]:
                if p.exists():
                    s, c = _size(p)
                    b += s
                    n += c
            first = row.get("open") or (row["paths"][0] if row["paths"] else paths.DATA)
            items.append({"name": row["name"], "bytes": b, "files": n, "note": row["note"],
                          "path": str(first if first.is_dir() else first.parent)})
    finally:  # never leave the window stuck on "measuring" if one row fails
        _disk.update(t=time.time(), busy=False, items=items)


def disk_status():
    if not _disk["busy"] and time.time() - _disk["t"] > 300:
        _disk["busy"] = True
        threading.Thread(target=_measure_disk, daemon=True).start()
    return {"busy": _disk["busy"], "t": _disk["t"], "items": _disk["items"]}


def busy_sessions():
    """Names of sessions that are mid-turn right now (or [] when Claude is idle everywhere)."""
    events, _ = read_events(0, archive=False)
    last = {}
    for e in events:
        if e.get("sub") and last.get(e.get("session"), {}).get("kind") in IDLE_KINDS:
            continue  # a helper's event after the turn ended (the app's background helper) is not work
        last[e.get("session")] = e
    now = time.time()
    ts_of = events_fmt.ts_of  # a line with no time (another adapter's raw line) counts as long ago, never a crash
    if events and now - ts_of(events[-1]) < QUIET:
        return [Path(events[-1].get("cwd") or "").name or "a session"]
    return [Path(e.get("cwd") or "").name or "a session" for e in last.values()
            if e.get("kind") not in IDLE_KINDS and now - ts_of(e) < STALE]


def log(msg):
    mod_log.insert(0, {"ts": time.time(), "msg": msg})
    del mod_log[6:]


def save_pending():
    """Keeps the waiting switches on disk, so closing the Terminal does not lose them. Call under `lock`."""
    try:
        if pending:
            vaultlib.write_atomic(PENDING_FILE, json.dumps(pending, indent=1) + "\n", bak=False)
        else:
            PENDING_FILE.unlink(missing_ok=True)
    except OSError as e:
        log(f"Waiting switches could not be saved ({e.__class__.__name__}): keep the window open until they are applied.")


def load_pending():
    """At server start: the switches that still waited when the Terminal was closed. One whose mod is gone, or is in the
    wanted state already (it was changed meanwhile), is dropped with a line in the Mods panel."""
    try:
        saved = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except (OSError, ValueError):
        saved = None
    with lock:
        if not isinstance(saved, dict):
            log("The saved mod switches could not be read; nothing was changed.")
            saved = {}
        kept, dropped = [], []
        for pid, want in saved.items():
            current = PROVIDER.mod_state(pid) if isinstance(want, bool) and "mods" in PROVIDER.capabilities else None
            if current is None or current == want:
                dropped.append(pid.split("@")[0])
            else:
                pending[pid] = want
                kept.append(f"{pid.split('@')[0]} {'on' if want else 'off'}")
        if dropped:
            log("No longer needed (changed meanwhile): " + ", ".join(dropped))
        if kept:
            log("Still waiting from last time: " + ", ".join(kept))
        save_pending()


def apply_pending():
    """Hand queued mod toggles to the harness, but only while no session is working (it writes them; see the provider)."""
    global _vault_cache
    with lock:
        if not pending or busy_sessions():
            return False
        changes = dict(pending)
        done, msg = PROVIDER.apply_mods(changes)
        if msg:
            log(msg)
        if not done:
            return False  # try again next round
        pending.clear()
        save_pending()
        _vault_cache = (0.0, None)
        return True


def apply_loop():
    while not LIFE.stopping:
        time.sleep(2)
        try:
            with LIFE.work():
                apply_pending()
        except Exception as e:
            log(f"apply failed: {e.__class__.__name__}")


def warm_up():
    """At server start: read the archive and work out what a page load asks for first (its first /events, the archived
    previews, the .md labels, the "All files" walk), so the first page after a start does not wait for it. Errors only
    go to the health list: every request still works the same without this."""
    try:
        with_source(read_events(0)[0])
        with_source([e for e in archived_events() if e.get("preview")])
        with_source(fresh_files())
        save_last()
    except Exception as e:
        _report(("warm-up", e.__class__.__name__), f"start: could not prepare the first page load ({e.__class__.__name__})")


def vault():
    global _vault_cache
    with _vault_scan:
        if time.time() - _vault_cache[0] > 10 or _vault_cache[1] is None:
            _vault_cache = (time.time(), scan_vault())
        return _vault_cache[1]


# ---------- the live design state: the page publishes it, other iSaya apps read it (docs/design-state.md) ----------
WINDOW_GONE = 90  # seconds without a poll: no window is open (a hidden window's timers can slow to one a minute)
_design = {"record": None, "loaded": False}
_dl = threading.Lock()


def design_now():
    """The state at this moment, or None if nothing was ever published."""
    with _dl:
        if not _design["loaded"]:  # first read after a start: the last state saved
            _design.update(record=design.load(design_state.path()), loaded=True)
        record = _design["record"]
    if record is None:
        return None
    return {**design.current(record), "live": time.time() - max(last_poll.values(), default=0) < WINDOW_GONE}


def set_design(body):
    """Keep a published state and save it. Raises ValueError if it is not a valid state."""
    record = {**design.validate(body), "updated": int(time.time() * 1000)}
    with _dl:
        _design.update(record=record, loaded=True)
        try:
            vaultlib.write_atomic(design_state.path(), json.dumps(record, indent=1) + "\n", bak=False)
        except OSError:
            pass  # memory has it, the next publish saves it


FETCH_SITES_OK = {"", "same-origin", "none"}  # Sec-Fetch-Site values _trusted takes ("" = no header)

# Every /file answer: the browser runs a previewed page (iframe, new tab, thumbnail) in a unique origin of its own, with
# scripts but no access to the dashboard, its storage or its token; nosniff keeps a file the type it was served as.
FILE_HEADERS = {"Content-Security-Policy": "sandbox allow-scripts", "X-Content-Type-Options": "nosniff"}

# Added to the end of an HTML preview only for the preview dialog (/file?...&pins=1; thumbnails and the browser tab get the
# file as it is). The sandbox stops the dashboard reading the frame, so comment pins ask it by message: the frame reports its
# scroll position and size and names the element under a point. It runs inside the previewed page, so the page can send
# the same messages: they only place pins and fill a pin's element text (plain text), nothing more.
PIN_BRIDGE = b"""
<script>/* iSaya Terminal: comment pins (added by the preview dialog only) */
(() => { const P = parent; if (P === window) return;
  const view = () => P.postMessage({isayaPin: "view", sx: scrollX, sy: scrollY, w: innerWidth, h: innerHeight}, "*");
  const name = t => !t ? "" : t.tagName.toLowerCase() + (t.id ? "#" + t.id : "")
    + (typeof t.className === "string" && t.className.trim() ? "." + t.className.trim().split(/\\s+/).slice(0, 2).join(".") : "")
    + ((t.innerText || "").trim() ? ' "' + t.innerText.trim().replace(/\\s+/g, " ").slice(0, 50) + '"' : "");
  addEventListener("scroll", view, {passive: true}); addEventListener("resize", view); addEventListener("load", view);
  addEventListener("message", ev => { if (ev.source !== P || !ev.data || typeof ev.data !== "object") return; const d = ev.data;
    if (d.isayaPin === "scroll") scrollBy(+d.dx || 0, +d.dy || 0);
    else if (d.isayaPin === "ask") view();
    else if (d.isayaPin === "hit") { let el = ""; try { el = name(document.elementFromPoint(+d.x || 0, +d.y || 0)); } catch (e) {}
      P.postMessage({isayaPin: "hit", n: d.n, el}, "*"); } });
  view(); })();
</script>
"""


def int_arg(q, name, default):
    """A whole number from the query string (default when absent or empty), or None when it is not one (answer 400)."""
    raw = q.get(name, [""])[0]
    if raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, ctype, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, obj):
        self.send(200, json.dumps(obj).encode(), "application/json")

    # every request runs inside a guard: a crash is recorded for the health badge and answered with 500
    def do_GET(self):
        self._guard(self._get)

    def do_HEAD(self):  # only the /core/ files answer a HEAD
        self._guard(self._head)

    def do_POST(self):
        self._guard(self._post)

    def _trusted(self):
        """Only the dashboard itself may talk to this server, not other websites open in a browser.

        Host: a DNS-rebinding page (evil.example resolving to 127.0.0.1) still sends its own name here.
        Sec-Fetch-Site: only this page's own requests (same-origin) and ones the user started (none: the address bar,
        the app window, the thumbnail browser) are taken. same-site (a page on another local port) and cross-site (another
        website, or a previewed file in its sandbox) are refused, so they cannot open Explorer, start Chrome or capture sound.
        A request without the header (a script, a test, another iSaya app's server) is taken.
        Origin: a POST must come from this server's own page.
        """
        port = self.server.server_address[1]
        own = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host", "") not in own:
            return False
        if self.headers.get("Sec-Fetch-Site", "") not in FETCH_SITES_OK:
            return False
        origin = self.headers.get("Origin")
        return self.command != "POST" or origin is None or origin in {f"http://{h}" for h in own}

    def _forbidden(self):
        try:  # read (and drop) a refused POST's body first, or Windows may abort the connection before the 403 arrives
            self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 300_000)))
        except (ValueError, OSError):
            pass
        return self.send(403, b"forbidden", "text/plain")

    def _guard(self, fn):
        if not self._trusted():
            return self._forbidden()
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            health_add("server", f"{e.__class__.__name__}: {e}", urlparse(self.path).path)
            try:
                self.send(500, b"server error", "text/plain")
            except Exception:
                pass

    def _core(self, name):
        """isaya-core's tokens and fonts (its `web` folder); nothing else is reachable."""
        found = webfiles.read(name)
        if found is None:
            return self.send(404, b"not found", "text/plain")
        self.send(200, *found)

    def _head(self):
        url = urlparse(self.path)
        if url.path.startswith("/core/"):
            return self._core(url.path[len("/core/"):])
        self.send(405, b"method not allowed", "text/plain")

    def _get(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path == "/ping":  # for the launcher: whose server this is, which code it runs, how its pages are
            return self.send_json({"app": launch.PING, "code": CODE, **LIFE.ping()})
        if url.path in ("/", "/index.html"):
            if self.headers.get("Sec-Fetch-Dest") == "document":  # a window or tab opens it (not a script or the launcher)
                LIFE.loading()
            page = (HERE / "index.html").read_bytes().replace(b"__ISAYA_TOKEN__", TOKEN.encode())
            page = page.replace(b"__ISAYA_APP__", html_escape(str(HERE), quote=True).encode())  # for the offline screen's start command
            page = page.replace(b"__ISAYA_ASK_NAME__", b"" if displayname.asked() else b"1")  # "1": the page asks for the name once
            page = displayname.fill(page)  # last: what a person typed is never searched for the slots above
            return self.send(200, page, "text/html; charset=utf-8")
        if url.path == "/icon.svg":  # the app's icon (repo root, decision 0008): favicon, window and taskbar icon, header logo
            return self.send(200, (HERE / "icon.svg").read_bytes(), "image/svg+xml")
        if url.path.startswith("/core/"):  # isaya-core's tokens.css and fonts
            return self._core(url.path[len("/core/"):])
        if url.path.startswith("/static/"):  # the page's own scripts and styles; nothing outside static/ is reachable
            f = (HERE / "static" / url.path[len("/static/"):]).resolve()
            if f.parent != (HERE / "static").resolve() or f.suffix not in (".js", ".css") or not f.is_file():
                return self.send(404, b"not found", "text/plain")
            return self.send(200, f.read_bytes(), "text/javascript; charset=utf-8" if f.suffix == ".js" else "text/css; charset=utf-8")
        if url.path == "/events":
            since = int_arg(q, "since", 0)
            if since is None:
                return self.send(400, b"bad since", "text/plain")
            last_poll[q.get("app", ["main"])[0]] = time.time()
            LIFE.seen(q.get("page", [""])[0])
            events, total = read_events(since)
            return self.send_json({"events": with_source(events), "next": total, "run": RUN, "past": len(load_json(META, {}).get("past", []))})  # run: another one = a new token
        if url.path == "/audio":  # live frequency bands for the music visualizer (server-sent events)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            AUDIO["used"] = time.time()
            if not audio_start():
                self.wfile.write(b'data: {"err": "setup"}\n\n')
                self.wfile.flush()
                return
            seq, quiet = -1, 0
            try:
                while True:
                    AUDIO["used"] = time.time()
                    if AUDIO["seq"] != seq and AUDIO["line"]:
                        seq = AUDIO["seq"]
                        self.wfile.write(f"data: {AUDIO['line']}\n\n".encode())
                        self.wfile.flush()
                        quiet = 0
                    else:
                        quiet += 1
                        if quiet % 60 == 0:  # keep the connection alive while nothing plays
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                        if AUDIO["proc"] is None or AUDIO["proc"].poll() is not None:
                            audio_start()
                    time.sleep(1 / 40)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return
        if url.path == "/design":  # the live design state; 404 until the page has published once
            state = design_now()
            return self.send_json(state) if state else self.send(404, b"no design yet", "text/plain")
        if url.path == "/archived-previews":  # previews from archived months, so old files stay visible
            return self.send_json({"events": with_source([e for e in archived_events() if e.get("preview")])})
        if url.path == "/gone":  # previews whose file was deleted afterwards: they would render as empty cards
            return self.send_json({"gone": sorted(x for x in allowed_previews() if not os.path.exists(x))})
        if url.path == "/projectfiles":
            files = project_files()  # last: rows from before the start, the page asks again in a moment
            return self.send_json({"files": project_rows(files), "last": files is _last["files"]})
        if url.path == "/last-previews":  # the session previews from before the start, until the first /events is there
            return self.send_json({"files": _last["previews"]})
        if url.path == "/vault":
            return self.send_json({**with_cheats(vault()), "past": PAST.state() if PAST else None, "copies": vault_offer(), "pending": pending, "busy": busy_sessions(), "modlog": mod_log})
        if url.path == "/status":
            now = time.time()
            vp, why = vault_home()
            return self.send_json({"since_poll": {k: now - v for k, v in last_poll.items()}, "uptime": now - STARTED,
                                   "harness": PROVIDER.name,
                                   "vault": {"on": vp is not None, "path": str(vp) if vp else "", "reason": why, "last_sweep": last_sweep(),
                                             "backup_days": vault_backup.days_since(vp) if vp else None}})
        if url.path == "/disk":  # sizes of what grows quietly (measured in the background, at most every 5 min)
            return self.send_json(disk_status())
        if url.path == "/titles":  # session id -> its name (the title the harness gives each session)
            return self.send_json(PROVIDER.titles())
        if url.path == "/groups":  # session id -> its group and where it came from (you > sidebar > project > general)
            return self.send_json(session_groups())
        if url.path == "/sessions":  # one small row per session ever; ready=false while the first build runs (ask again)
            rows = all_sessions()
            return self.send_json({"ready": rows is not None, "sessions": list((rows or {}).values())})
        if url.path == "/session/events":  # every event of one session, for its timeline (also those the page never loaded)
            sid = q.get("id", [""])[0]
            if not SAFE_ID.fullmatch(sid):
                return self.send(400, b"bad id", "text/plain")
            return self.send_json({"events": session_events(sid)})
        if url.path == "/usage/cache":  # per session: context size + minutes until the prompt cache goes cold
            return self.send_json(PROVIDER.usage_cache())
        if url.path == "/usage/board":  # token leaderboard: projects, sessions, skills
            days = int_arg(q, "days", 7)
            if days is None:
                return self.send(400, b"bad days", "text/plain")
            days = 0 if days == 0 else max(1, min(90, days))  # 0 = all time
            here = sorted({s["name"] for s in vault()["skills"]})
            return self.send_json({**usage_board(days), "skills_all": here,
                                   "build_skills": sorted({*BUILD_SKILLS, *(s for s in PROVIDER.build_skills if s in here)})})
        if url.path == "/skill":  # one skill as a flow: stages + steps parsed from its SKILL.md (only skills the vault scan found)
            name = q.get("name", [""])[0]
            sk = next((s for s in vault()["skills"] if s["name"] == name), None)
            if not sk:
                return self.send(404, b"unknown skill", "text/plain")
            text = Path(sk["path"]).read_text(encoding="utf-8", errors="replace")
            return self.send_json({**{k: sk[k] for k in ("name", "desc", "source")}, "stages": skill_flow(text)})
        if url.path == "/health":
            return self.send_json({"errors": HEALTH})
        if url.path == "/apps":  # the other iSaya apps for the ring's app buttons, and whether each is installed
            return self.send_json({"apps": app_list()})
        if url.path == "/md/counts":  # iSaya-md's unfinished comments per listed .md file (read only)
            return self.send_json(md_counts())
        if url.path == "/md/comments":  # iSaya-md's comments on one listed .md file, named by its preview id (read only)
            got = md_comments_of(q.get("id", [""])[0])
            return self.send_json(got) if got is not None else self.send(404, b"not available", "text/plain")
        if url.path == "/later":
            try:
                return self.send_json({"items": later.later_list(), "undo": later.later_undo_info()})
            except StoreError as e:  # e.g. not migrated yet: the panel shows the text (no 500, no health entry)
                return self.send(503, json.dumps({"error": str(e)}).encode(), "application/json")
        # /pins, /thumb and /file name a file by its preview id, never by a path: only a viewable, listed file (viewable_id)
        if url.path == "/pins":
            p = viewable_id(q.get("id", [""])[0])
            if p is None:
                return self.send(404, b"not available", "text/plain")
            return self.send_json({"pins": notes.pins_get(p), "path": str(p)})  # the path only for the copied feedback text
        if url.path == "/pins/counts":
            return self.send_json(notes.pins_count())
        if url.path == "/thumb":  # still picture of an HTML preview (thumbs.py); 202 = being made, ask again shortly
            pid = q.get("id", [""])[0]
            p = viewable_id(pid)
            if p is None or p.suffix.lower() not in (".html", ".htm"):
                return self.send(404, b"not available", "text/plain")
            png = thumbs.get(p, pid, self.server.server_address[1], warn=lambda m: health_add("server", m))
            return self.send(200, png, "image/png") if png else self.send(202, b"", "text/plain")
        if url.path == "/file":
            p = viewable_id(q.get("id", [""])[0])
            if p is None:
                return self.send(404, b"not available", "text/plain")
            ctype = mimetypes.guess_type(str(p))[0] or "text/plain"
            if p.suffix.lower() == ".md":
                ctype = "text/plain; charset=utf-8"
            body = p.read_bytes()
            if q.get("pins") == ["1"] and p.suffix.lower() in (".html", ".htm"):  # the preview dialog: pins need the bridge
                body += PIN_BRIDGE
            return self.send(200, body, ctype, FILE_HEADERS)
        self.send(404, b"not found", "text/plain")

    def _post(self):
        url = urlparse(self.path)
        # bytes, not str: compare_digest raises TypeError on a non-ASCII str, and a bad token must be a refusal, not a 500
        if not secrets.compare_digest(self.headers.get("X-Isaya-Token", "").encode("utf-8", "replace"), TOKEN.encode()):
            return self._forbidden()  # a page from before a restart takes this answer as "fetch the new token"
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(min(length, 300_000)) or b"{}")
            assert isinstance(body, dict)
        except Exception:
            return self.send(400, b"bad request", "text/plain")
        if url.path == "/api/bye":  # a page is closing or reloading; with the last one the server stops a moment later
            try:
                windowplace.save(paths.DATA, windowplace.clean(body.get("place")))  # the next window opens there
            except ValueError:
                pass  # minimized, or no place sent: the last good one stays
            LIFE.bye(body.get("page"))
            return self.send_json({"ok": True})
        if url.path == "/api/hold":  # a launcher is about to open a window: do not stop now (409: too late, start a new server)
            held = LIFE.hold()
            return self.send(200 if held else 409, json.dumps({"ok": held}).encode(), "application/json")
        if url.path == "/api/quit":  # a launcher found this server running older code: finish the running work, then stop
            self.send_json({"ok": True})
            self.wfile.flush()
            return LIFE.quit(self.server.shutdown)
        with LIFE.work():
            self._act(url, body)

    def _act(self, url, body):
        """Every other POST: something is saved or started, so the server never stops in the middle of it."""
        if url.path == "/later":
            act = body.get("action")
            try:
                if act == "add":
                    later.later_add(body.get("text", ""), body.get("project", ""))
                elif act in ("done", "undo", "delete", "clear_done", "move", "restore"):
                    later.later_change(str(body.get("id", "")), act, body.get("project", ""))
                else:
                    return self.send(400, b"bad action", "text/plain")
                return self.send_json({"items": later.later_list(), "undo": later.later_undo_info()})
            except StoreError as e:  # nothing was saved; the page keeps its view and shows this text
                return self.send(503, json.dumps({"error": str(e)}).encode(), "application/json")
        if url.path == "/name":  # the person's name for the apps; "" keeps iSaya. iSaya md and db show it when they open again
            try:
                return self.send_json({"name": displayname.save(body.get("name"))})
            except ValueError as e:  # not a name: the sentence is meant for the person
                return self.send(400, json.dumps({"error": str(e)}).encode(), "application/json")
            except (StoreError, places.PlacesError) as e:  # nothing was saved
                return self.send(503, json.dumps({"error": str(e)}).encode(), "application/json")
        if url.path == "/cheatsheet":  # keep it up to date by itself (true / false), write what is missing now, answer about an uninstalled mod, or show the file
            if not CHEATS:
                return self.send(400, b"this harness has no mods", "text/plain")
            try:
                got = {}
                if isinstance(body.get("auto"), bool):
                    cheatsheet.choose(body["auto"])
                    CHEATS.tick()
                elif body.get("action") == "write":
                    got = CHEATS.start()
                elif body.get("action") in ("remove", "keep"):  # the person's own text about a mod they uninstalled
                    if not CHEATS.drop(str(body.get("id", "")), body["action"] == "remove"):
                        got = {"reason": "Nothing to do: that mod is installed again or already gone from the cheat sheet."}
                elif body.get("action") == "open":  # in the page's own viewer, which can hand it to iSaya md for changes
                    f = CHEATS.sheet.path()
                    got = {"pid": list_file(f), "name": f.name} if f.is_file() else {"reason": "There is no cheat sheet yet: it starts with the first mod."}
                else:
                    return self.send(400, b"bad action", "text/plain")
                return self.send_json({**got, "cheats": CHEATS.state()})
            except (StoreError, places.PlacesError, OSError) as e:
                return self.send(503, json.dumps({"error": str(e)}).encode(), "application/json")
        if url.path == "/vault/on":  # turn the session vault on in this folder
            code, out = turn_vault_on(body["folder"] if isinstance(body.get("folder"), str) else "")
            return self.send(code, json.dumps(out).encode(), "application/json")
        if url.path == "/vault/off":
            code, out = turn_vault_off()
            return self.send(code, json.dumps(out).encode(), "application/json")
        if url.path == "/past":  # sessions from before the install: the person's answer, or another folder to look in
            if not PAST:
                return self.send(400, b"this harness has no older sessions", "text/plain")
            folder = body.get("folder")
            try:
                if body.get("answer") in ("yes", "no"):
                    PAST.decide(body["answer"] == "yes", folder if isinstance(folder, str) else None, body.get("archived") is True)
                elif isinstance(folder, str):
                    PAST.look(folder)
                else:
                    return self.send(400, b"bad answer", "text/plain")
                return self.send_json(PAST.state())
            except ValueError as e:  # no sessions in that folder: the sentence is meant for the person
                return self.send(400, json.dumps({"error": str(e)}).encode(), "application/json")
            except (StoreError, OSError) as e:
                return self.send(503, json.dumps({"error": str(e)}).encode(), "application/json")
        if url.path == "/disk/open":  # open one of the Disk window's folders in Explorer (only paths from that list)
            p = str(body.get("path", ""))
            if any(p == i["path"] for i in _disk["items"]) and Path(p).is_dir():
                os.startfile(p)
            return self.send_json({"ok": True})
        if url.path == "/health":  # a JavaScript error on the page
            if body.get("clear"):
                with lock:
                    HEALTH.clear()
            else:
                health_add("page", body.get("msg", ""), body.get("at", ""))
            return self.send_json({"errors": HEALTH})
        if url.path == "/pins":  # the file named by its preview id, as in GET /pins
            p = viewable_id(body.get("id"))
            if p is None or not isinstance(body.get("pins"), list):
                return self.send(400, b"not a preview file", "text/plain")
            try:
                return self.send_json({"pins": notes.pins_set(p, body["pins"])})
            except (KeyError, TypeError, ValueError):
                return self.send(400, b"bad pins", "text/plain")
            except StoreError as e:
                return self.send(503, str(e).encode(), "text/plain; charset=utf-8")
        if url.path == "/design":  # the page's design changed, or a morph was scheduled
            try:
                set_design(body)
            except ValueError as e:
                return self.send(400, str(e).encode(), "text/plain")
            return self.send_json({"ok": True})
        if url.path == "/apps/open":  # start another iSaya app; with "id" (a listed preview's id, never a path) open that file in it
            code, out = open_app(body.get("app"), body.get("id"))
            return self.send(code, json.dumps(out).encode(), "application/json")
        if url.path == "/session/group":  # the user's own group for a session, saved in the shared data folder (groups.json)
            code, out = set_group(body.get("id"), body["group"]) if "group" in body else (400, {"error": "group missing (null clears it)"})
            return self.send(code, json.dumps(out).encode(), "application/json")
        if url.path != "/mods/toggle":
            return self.send(404, b"not found", "text/plain")
        try:
            pid, want = body["id"], body["enabled"]
            assert isinstance(pid, str) and isinstance(want, bool)
        except Exception:
            return self.send(400, b"bad request", "text/plain")
        current = PROVIDER.mod_state(pid) if "mods" in PROVIDER.capabilities else None
        if current is None:
            return self.send(400, b"unknown mod", "text/plain")
        with lock:
            if want == current:
                pending.pop(pid, None)  # toggled back before it was applied: nothing to do
            else:
                pending[pid] = want
            save_pending()
        applied = apply_pending()
        self.send_json({"applied": applied, "pending": pending, "busy": busy_sessions()})


def window_open(port):
    """True when Windows shows a window of this server (asked only after a long silence, before stopping)."""
    return bool(launch.kit().windows(None if port == launch.PORT else port))


class Server(ThreadingHTTPServer):
    # On Windows "reuse address" lets a second server silently share the port (old code keeps answering
    # some requests). Without it a second start just fails, and the first server keeps running alone.
    allow_reuse_address = sys.platform != "win32"
    request_queue_size = 128  # a page asks for many files at once; with Python's 5, a busy moment turns some away and the page stays dead


USAGE_FIRST = 8  # seconds after the start: the first page load goes first. Opening Token usage earlier counts at once


def serve(port, with_window=False):
    """Runs the server until it is stopped. The port comes first: a second server fails here, before it touches any data."""
    global CODE
    CODE = launch.code()
    httpd = Server(("127.0.0.1", port), Handler)
    print(f"iSaya Terminal on http://127.0.0.1:{port}")
    vp, why = vault_home()  # makes store\ if the vault is set and allowed
    print(f"Vault {vp}" if vp else why)
    try:
        n = pastsessions.merge(paths.DATA, LOG)  # before anything reads the log: it moves every event id
        if n:
            print(f"Sessions from before the install added: {n}")
    except Exception as e:
        health_add("server", f"older sessions: not added yet ({e.__class__.__name__}: {e}); tried again at the next start")
    try:
        events_fmt.archive_old(LOG)  # under the event log's lock, the same path as a rotation (events.py)
    except Exception as e:
        print("archiving skipped:", e)
    try:
        load_last()
    except Exception as e:  # only a head start: without it the page waits for the fresh lists
        health_add("server", f"the last file list could not be used ({e.__class__.__name__}: {e})")
    load_pending()
    for work in (apply_loop, cheat_loop, vault_loop, *PROVIDER.background(LIFE.work),  # vault_loop does nothing when the vault is off
                 *((PAST.start,) if PAST else ()),
                 build_index,  # the all-time session list, ready before the page asks
                 warm_up):  # what a page load asks for first, ready before it asks
        threading.Thread(target=work, daemon=True).start()
    tokens = threading.Timer(USAGE_FIRST, usage_board, (0,))  # the first token count reads every transcript
    tokens.daemon = True
    tokens.start()
    if with_window:
        LIFE.window_open = lambda: window_open(port)
        LIFE.start(httpd.shutdown)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        LIFE.stopping = True  # no new round starts
        save_last()
        LIFE.wait_idle()  # a copy, a backup or a save that began before is finished; only then the port is free
        audio_stop()
        httpd.server_close()


if __name__ == "__main__":
    try:
        serve(PORT, launchkit.WITH_WINDOW in sys.argv)
    except OSError as e:
        print(f"Port {PORT} cannot be used (already taken?): {e.strerror or e}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
