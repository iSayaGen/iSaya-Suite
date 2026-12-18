"""Probe: what Python's sqlite3 really does when it reads a database read-only.

Rebuilds the experiments behind docs/decisions/0002-read-only-sqlite-access.md.
Standard library only. It works only on temp databases it creates itself, in a
fresh temp folder that it deletes at the end. It never opens any other file.

Run from the repo root:
    uv run --no-project --python 3.11 python tools/probe_readonly.py

Prints one PASS / FAIL / SKIP line per claim, with the numbers it measured.
A claim describes observed SQLite behaviour, so an awkward finding (for example
"a read-only reader creates -shm") is a PASS when SQLite behaves as described.
Exit code: 0 when no claim fails, 1 otherwise.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing, nullcontext
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

IS_WINDOWS = os.name == "nt"

# --- The recipe under test (rule 7 of the decision record) -------------------

BUSY_TIMEOUT_S = 1.0     # sqlite3.connect(timeout=...): busy handler wait
READ_DEADLINE_S = 2.0    # progress-handler deadline per read
PROGRESS_STEPS = 1000    # VM instructions between deadline checks


def ro_uri(path: str | os.PathLike) -> str:
    """URI for a read-only open. as_uri() percent-encodes space, #, ?, % and
    non-ASCII, so SQLite never mistakes part of the path for a query string.
    UNC paths (\\\\server\\share\\..., also what resolve() can turn a mapped
    network drive into) need an empty authority: file:////server/share/...,
    because SQLite rejects any authority other than localhost."""
    p = Path(path).resolve()
    if p.drive.startswith("\\\\"):
        return "file://" + quote("//" + p.as_posix().lstrip("/"), safe="/") + "?mode=ro"
    return p.as_uri() + "?mode=ro"


def open_ro(path, busy_timeout_s: float = BUSY_TIMEOUT_S) -> sqlite3.Connection:
    con = sqlite3.connect(
        ro_uri(path),
        uri=True,
        timeout=busy_timeout_s,
        isolation_level=None,      # autocommit: Python never sends BEGIN by itself
        check_same_thread=True,    # opened, used and closed in one call
    )
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        # mode=ro covers the main file only: an ATTACH (or VACUUM INTO) would
        # open its target with Python's default flags, which include CREATE.
        con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        if hasattr(con, "enable_load_extension"):
            con.enable_load_extension(False)
    except BaseException:
        con.close()
        raise
    return con


class Refused(Exception):
    """The read was refused before SQLite touched the file."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def journal_kind(path) -> str:
    """'wal' or 'rollback', from header bytes 18-19 (2 = WAL, 1 = legacy).
    Read with a plain file read: any SQL (even PRAGMA journal_mode) on a WAL
    file would already make SQLite create -wal/-shm."""
    with open(path, "rb") as f:
        hdr = f.read(100)
    if len(hdr) == 0:
        return "rollback"                       # empty file = empty database
    if len(hdr) < 100 or not hdr.startswith(b"SQLite format 3\x00"):
        return "not_sqlite"
    return "wal" if hdr[18] == 2 and hdr[19] == 2 else "rollback"


def wal_files_missing(path) -> bool:
    """True when a read-only SQLite open would have to create -wal or -shm."""
    p = str(path)
    return journal_kind(p) == "wal" and not (os.path.exists(p + "-wal")
                                             and os.path.exists(p + "-shm"))


def read(path, sql: str, params=(), deadline_s: float = READ_DEADLINE_S,
         busy_timeout_s: float = BUSY_TIMEOUT_S, guard: bool = True) -> list:
    """Open, read every row, close. Nothing survives the call.
    guard=False only for a private copy, where SQLite may create files."""
    if guard and wal_files_missing(path):
        raise Refused("wal_needs_files", "WAL database without both -wal and -shm")
    with closing(open_ro(path, busy_timeout_s)) as con:
        end = time.monotonic() + deadline_s
        con.set_progress_handler(lambda: time.monotonic() > end, PROGRESS_STEPS)
        return con.execute(sql, params).fetchall()


def snapshot_copy(db, dest_dir, tries: int = 3, _during=None) -> tuple[Path, int]:
    """Option, not the default: a private copy of a WAL database that lacks
    -wal/-shm. Byte copy of the main file (+ -wal if present), accepted only
    when (mtime_ns, size) of both are the same before and after the copy.
    The backup API cannot do this job: it needs a ro connection to the live
    file, which is exactly what would create -wal/-shm."""
    db, dest_dir = Path(db), Path(dest_dir)
    wal = Path(f"{db}-wal")
    target = dest_dir / "snapshot.db"
    for attempt in range(1, tries + 1):
        before = (_sig1(db), _sig1(wal))
        shutil.copyfile(db, target)
        if before[1] is not None:
            shutil.copyfile(wal, f"{target}-wal")
        if _during is not None:                 # test hook: change the source mid-copy
            _during()
            _during = None
        if (_sig1(db), _sig1(wal)) == before:
            return target, attempt
        for p in (target, Path(f"{target}-wal")):
            p.unlink(missing_ok=True)
    raise Refused("busy", "the file kept changing while it was copied")


def _sig1(p):
    try:
        st = os.stat(p)
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _head(p, start: int, end: int):
    try:
        with open(p, "rb") as f:
            f.seek(start)
            return f.read(end - start)
    except FileNotFoundError:
        return None


def signature(db) -> tuple:
    """Change signature, from os.stat plus two header fields:
    main file: (mtime_ns, size, file change counter = header bytes 24-27,
    bumped by every rollback-mode commit);
    -wal: (mtime_ns, size, salts = WAL header bytes 16-23, renewed whenever the
    WAL restarts from the top). The header fields cover commits that land in
    the same clock tick with the same size. A missing -wal and an empty one mean
    the same thing (no frames), so an owner that opens without writing does not
    count. -shm is left out: readers write to it."""
    p = str(db)
    main = _sig1(p)
    if main is not None:
        main = main + (_head(p, 24, 28),)
    wal = _sig1(p + "-wal")
    if wal is not None and wal[1] == 0:
        wal = None
    elif wal is not None:
        wal = wal + (_head(p + "-wal", 16, 24),)
    return (main, wal)


# --- Helpers -------------------------------------------------------------------

def listing(folder) -> list[str]:
    return sorted(os.listdir(folder))


def errname(e: BaseException) -> str:
    return getattr(e, "sqlite_errorname", None) or type(e).__name__


def make_db(path, rows: int = 1000, wal: bool = False) -> Path:
    path = Path(path)
    con = sqlite3.connect(path, isolation_level=None)
    try:
        if wal:
            con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, name TEXT, value REAL, note TEXT)")
        con.execute(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < ?) "
            "INSERT INTO t(name, value, note) "
            "SELECT 'name ' || x, x * 0.5, printf('%050d', x) FROM c",
            (rows,),
        )
    finally:
        con.close()   # clean close: a WAL database is checkpointed, -wal/-shm removed
    return path


def ms(seconds: float) -> str:
    return f"{seconds * 1000:.1f} ms"


WRITER_SRC = r'''
import json, os, sqlite3, sys, time
con = None
for line in sys.stdin:
    cmd = json.loads(line)
    op = cmd[0]
    t0 = time.perf_counter()
    try:
        res = None
        if op == "connect":
            con = sqlite3.connect(cmd[1], timeout=cmd[2], isolation_level=None)
        elif op == "exec":
            res = con.execute(cmd[1]).fetchall()
        elif op == "close":
            con.close()
            con = None
        elif op == "crash":
            sys.stdout.flush()
            os._exit(3)
        elif op == "quit":
            break
        out = {"ok": True, "res": res, "s": time.perf_counter() - t0}
    except sqlite3.Error as e:
        out = {"ok": False, "err": getattr(e, "sqlite_errorname", type(e).__name__),
               "msg": str(e), "s": time.perf_counter() - t0}
    print(json.dumps(out), flush=True)
'''


class Writer:
    """A second process that owns the database, driven line by line."""

    def __init__(self):
        self.p = subprocess.Popen(
            [sys.executable, "-I", "-c", WRITER_SRC],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            encoding="utf-8", bufsize=1,
        )
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self.p.stdout:
            self.q.put(json.loads(line))
        self.q.put(None)

    def send(self, *cmd):
        self.p.stdin.write(json.dumps(cmd) + "\n")
        self.p.stdin.flush()

    def reply(self, timeout: float = 15.0) -> dict:
        r = self.q.get(timeout=timeout)
        if r is None:
            raise RuntimeError("writer process exited")
        return r

    def call(self, *cmd, timeout: float = 15.0) -> dict:
        self.send(*cmd)
        return self.reply(timeout)

    def ok(self, *cmd) -> list:
        r = self.call(*cmd)
        if not r["ok"]:
            raise RuntimeError(f"writer {cmd[0]} failed: {r['err']} {r['msg']}")
        return r["res"]

    def crash(self):
        self.send("crash")
        self.p.wait(15)

    def stop(self):
        try:
            if self.p.poll() is None:
                self.send("quit")
                self.p.wait(5)
        except Exception:
            pass
        finally:
            if self.p.poll() is None:
                self.p.kill()
                self.p.wait(5)


_SID = None


def _user_sid() -> str:
    global _SID
    if _SID is None:
        out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"],
                             capture_output=True, text=True, check=True).stdout
        _SID = out.strip().split(",")[-1].strip().strip('"')
    return _SID


class NoCreateFolder:
    """Windows: deny 'create files / create folders' on one folder for the
    current user (not inherited, so files already inside stay writable).
    A folder's read-only attribute would not stop file creation on Windows."""

    def __init__(self, folder):
        self.folder = str(folder)

    def __enter__(self):
        subprocess.run(["icacls", self.folder, "/deny", f"*{_user_sid()}:(WD,AD)"],
                       capture_output=True, check=True)
        return self

    def __exit__(self, *exc):
        subprocess.run(["icacls", self.folder, "/remove:d", f"*{_user_sid()}"],
                       capture_output=True, check=True)


# --- Claim registry ------------------------------------------------------------

CLAIMS = []


def claim(cid: str, text: str, windows_only: bool = False):
    def deco(fn):
        CLAIMS.append((cid, text, fn, windows_only))
        return fn
    return deco


# --- Rule 7: connect recipe ----------------------------------------------------

@claim("R7.uri.special_chars",
       "recipe opens paths with space, #, %, %20, & = ; and non-ASCII; no file appears")
def _(d):
    folder = d / "dir #1 %20 & ü 日本"
    folder.mkdir()
    db = make_db(folder / "data #2 %41 é=;.db", rows=10)
    before, sig = listing(folder), _sig1(db)
    rows = read(db, "SELECT count(*) FROM t")
    uri = ro_uri(db)
    ok = rows == [(10,)] and listing(folder) == before and _sig1(db) == sig
    ok = ok and "%23" in uri and "%25" in uri and "%20" in uri and "#" not in uri
    return ok, f"count={rows[0][0]}; uri tail={uri.rsplit('/', 2)[-2:]}"


@claim("R7.uri.question_mark",
       "'?' is illegal in Windows file names; the encoder still turns it into %3F")
def _(d):
    uri = PureWindowsPath("C:/a?b/c?.db").as_uri()
    illegal = None
    if IS_WINDOWS:
        try:
            (d / "x?.db").write_bytes(b"")
            illegal = False
        except OSError:
            illegal = True
    ok = "%3F" in uri and "?" not in uri and illegal in (True, None)
    return ok, f"{uri}; create 'x?.db' rejected by OS={illegal}"


@claim("R7.uri.unc_recipe",
       "UNC path (temp DB via the \\\\localhost\\X$ admin share): as_uri() fails, the file://// form reads",
       windows_only=True)
def _(d):
    db = make_db(d / "u n#c é.db", rows=3)
    drive, rest = str(db.resolve()).split(":", 1)
    unc = Path(rf"\\localhost\{drive}$" + rest)
    try:
        reachable = unc.exists()
    except OSError:
        reachable = False
    if not reachable:
        return None, "admin share not reachable on this machine"
    before = listing(d)
    try:
        with closing(sqlite3.connect(unc.as_uri() + "?mode=ro", uri=True)) as con:
            con.execute("SELECT 1 FROM t").fetchall()
        plain = "as_uri() read"
    except sqlite3.Error as e:
        plain = f"as_uri() -> {errname(e)}"
    n = read(unc, "SELECT count(*) FROM t")[0][0]
    form = ro_uri(unc).startswith("file:////localhost/")
    ok = n == 3 and form and listing(d) == before and plain != "as_uri() read"
    return ok, f"{plain}; recipe uses file:////localhost/...={form}, count={n}; no new file"


@claim("R7.uri.unc_authority",
       "a UNC path gives file://host/... from as_uri() and SQLite rejects that authority")
def _(d):
    uri = PureWindowsPath(r"\\server\share\data.db").as_uri()
    try:
        sqlite3.connect(uri + "?mode=ro", uri=True).close()
        return False, f"{uri} was accepted"
    except sqlite3.Error as e:
        return uri.startswith("file://server/") and "authority" in str(e), \
            f"{uri} -> {errname(e)}: {e}"


@claim("R7.writes.rejected",
       "under the recipe every write fails with SQLITE_READONLY; files untouched")
def _(d):
    db = make_db(d / "w.db", rows=10)
    before, sig = listing(d), _sig1(db)
    out = []
    with closing(open_ro(db)) as con:
        for sql in ("INSERT INTO t(name) VALUES ('x')", "DELETE FROM t",
                    "CREATE TABLE u(a)", "PRAGMA user_version=7"):
            try:
                con.execute(sql)
                out.append((sql.split()[0], "accepted"))
            except sqlite3.Error as e:
                out.append((sql.split()[0], errname(e)))
    ok = all(r.startswith("SQLITE_READONLY") for _, r in out)
    ok = ok and listing(d) == before and _sig1(db) == sig
    return ok, "; ".join(f"{a}={b}" for a, b in out)


@claim("R7.writes.query_only_alone",
       "PRAGMA query_only=ON alone (rw connection) also blocks writes, as a 2nd layer")
def _(d):
    db = make_db(d / "q.db", rows=10)
    with closing(sqlite3.connect(db, isolation_level=None)) as con:
        con.execute("PRAGMA query_only=ON")
        try:
            con.execute("INSERT INTO t(name) VALUES ('x')")
            return False, "insert accepted"
        except sqlite3.Error as e:
            return errname(e).startswith("SQLITE_READONLY"), f"{errname(e)}: {e}"


@claim("R7.pragmas.no_write",
       "recipe pragmas + reads change nothing (rollback; WAL with owner open): listing, mtime_ns, size")
def _(d):
    results = []
    for wal in (False, True):
        sub = d / ("wal" if wal else "rollback")
        sub.mkdir()
        db = make_db(sub / "p.db", rows=100, wal=wal)
        w = Writer()
        try:
            if wal:
                w.ok("connect", str(db), 5.0)
                w.ok("exec", "SELECT count(*) FROM t")   # owner open: -wal/-shm exist
            before, sig = listing(sub), _sig1(db)
            with closing(open_ro(db)) as con:
                vals = [con.execute(f"PRAGMA {p}").fetchone()[0]
                        for p in ("query_only", "trusted_schema", "journal_mode")]
                con.execute("SELECT count(*) FROM t").fetchall()
            results.append((wal, vals, listing(sub) == before and _sig1(db) == sig))
        finally:
            w.stop()
    ok = all(r[2] for r in results) and all(r[1][:2] == [1, 0] for r in results)
    return ok, "; ".join(f"{'wal' if w else 'rollback'}: query_only,trusted_schema,"
                         f"journal_mode={v} unchanged={u}" for w, v, u in results)


@claim("R7.journal_mode_change.noop",
       "PRAGMA journal_mode=DELETE on a ro WAL connection fails and does not convert the file")
def _(d):
    db = make_db(d / "j.db", rows=10, wal=True)
    sig = _sig1(db)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "SELECT count(*) FROM t")
        with closing(open_ro(db)) as con:
            try:
                r = con.execute("PRAGMA journal_mode=DELETE").fetchall()
                res = f"returned {r}"
            except sqlite3.Error as e:
                res = f"{errname(e)}"
            mode = con.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        w.stop()
    with open(db, "rb") as f:
        hdr = f.read(20)
    still_wal = hdr[18:20] == b"\x02\x02"
    ok = still_wal and _sig1(db) == sig
    return ok, f"{res}; mode now {mode}; header still WAL={still_wal}"


@claim("R7.attach.creates_file_without_limit",
       "risk: mode=ro covers only main; ATTACH of a new name creates that file")
def _(d):
    db = make_db(d / "a.db", rows=10)
    target = d / "attached-new.db"
    with closing(sqlite3.connect(ro_uri(db), uri=True, isolation_level=None)) as con:
        con.execute("PRAGMA query_only=ON")
        try:
            con.execute("ATTACH ? AS x", (str(target),))
            res = "attached"
        except sqlite3.Error as e:
            res = errname(e)
    return target.exists(), f"ATTACH -> {res}; new file exists={target.exists()}"


@claim("R7.attach.blocked_by_limit",
       "recipe (SQLITE_LIMIT_ATTACHED=0) refuses ATTACH and VACUUM INTO; no file appears")
def _(d):
    db = make_db(d / "a.db", rows=10)
    before = listing(d)
    out = []
    with closing(open_ro(db)) as con:
        for sql, p in (("ATTACH ? AS x", str(d / "n1.db")),
                       ("VACUUM INTO ?", str(d / "n2.db"))):
            try:
                con.execute(sql, (p,))
                out.append((sql.split()[0], "accepted"))
            except sqlite3.Error as e:
                out.append((sql.split()[0], f"{errname(e)} ({e})"))
    ok = all(r != "accepted" for _, r in out) and listing(d) == before
    return ok, "; ".join(f"{a}={b}" for a, b in out)


@claim("R7.vacuum_into.query_only",
       "without the limit, does query_only stop VACUUM INTO from writing a new file?")
def _(d):
    db = make_db(d / "v.db", rows=10)
    target = d / "vac-out.db"
    with closing(sqlite3.connect(ro_uri(db), uri=True, isolation_level=None)) as con:
        con.execute("PRAGMA query_only=ON")
        try:
            con.execute("VACUUM INTO ?", (str(target),))
            res = "accepted"
        except sqlite3.Error as e:
            res = f"{errname(e)} ({e})"
    # Observation, not a requirement: the limit in the recipe covers both cases.
    return True, f"VACUUM INTO -> {res}; file exists={target.exists()}"


@claim("R7.load_extension.off",
       "load_extension() SQL function is refused under the recipe")
def _(d):
    db = make_db(d / "e.db", rows=1)
    with closing(open_ro(db)) as con:
        try:
            con.execute("SELECT load_extension('does-not-exist')")
            return False, "accepted"
        except sqlite3.Error as e:
            return "not authorized" in str(e), f"{errname(e)}: {e}"


@claim("R7.begin.snapshot",
       "BEGIN ... COMMIT works under the recipe (one snapshot for several SELECTs)")
def _(d):
    db = make_db(d / "b.db", rows=5)
    with closing(open_ro(db)) as con:
        con.execute("BEGIN")
        a = con.execute("SELECT count(*) FROM t").fetchone()[0]
        b = con.execute("SELECT max(id) FROM t").fetchone()[0]
        con.execute("COMMIT")
    return (a, b) == (5, 5), f"count={a} max={b}"


# --- Rule 1: open, read, close per request -------------------------------------

@claim("R1.with_does_not_close",
       "'with sqlite3.connect(...)' does not close the connection; use closing()")
def _(d):
    db = make_db(d / "c.db", rows=1)
    with sqlite3.connect(ro_uri(db), uri=True) as con:
        pass
    try:
        con.execute("SELECT 1").fetchall()
        still_open = True
    except sqlite3.ProgrammingError:
        still_open = False
    con.close()
    return still_open, f"connection usable after the with-block={still_open}"


@claim("R1.open_handle_blocks_replace",
       "Windows: while a connection is open, the owner cannot delete/replace the file",
       windows_only=True)
def _(d):
    db = make_db(d / "h.db", rows=10)
    spare = d / "spare.db"
    shutil.copyfile(db, spare)
    con = open_ro(db)
    con.execute("SELECT count(*) FROM t").fetchall()   # idle connection, read done
    errs = []
    for action in (lambda: os.remove(db), lambda: os.replace(spare, db)):
        try:
            action()
            errs.append("allowed")
        except OSError as e:
            errs.append(f"WinError {getattr(e, 'winerror', '?')}")
    con.close()
    os.replace(spare, db)   # after close the same replace works
    ok = errs == ["WinError 32", "WinError 32"] or all(e != "allowed" for e in errs)
    return ok, f"remove={errs[0]}, replace={errs[1]}; after close replace=allowed"


def _timing(db, n=200, rows=100_000):
    rng = [(i * 7919) % (rows - 100) for i in range(n)]
    sql = "SELECT * FROM t WHERE id > ? ORDER BY id LIMIT 100"
    per = []
    for off in rng:
        t0 = time.perf_counter()
        read(db, sql, (off,))
        per.append(time.perf_counter() - t0)
    kept = []
    with closing(open_ro(db)) as con:
        for off in rng:
            t0 = time.perf_counter()
            con.execute(sql, (off,)).fetchall()
            kept.append(time.perf_counter() - t0)
    return per, kept


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


@claim("R1.reopen_cost",
       "open+pragmas+read 100 rows+close on a 100k-row DB stays in the low milliseconds")
def _(d):
    lines, worst = [], 0.0
    db = make_db(d / "big.db", rows=100_000)
    size_mb = db.stat().st_size / 1e6
    per, kept = _timing(db)
    worst = max(worst, statistics.median(per))
    lines.append(f"rollback {size_mb:.1f} MB: per-request median {ms(statistics.median(per))}"
                 f" p95 {ms(_pct(per, .95))} vs kept {ms(statistics.median(kept))}")
    dbw = make_db(d / "bigwal.db", rows=100_000, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(dbw), 5.0)
        w.ok("exec", "SELECT count(*) FROM t")
        per, kept = _timing(dbw)
        worst = max(worst, statistics.median(per))
        lines.append(f"WAL, owner open: per-request median {ms(statistics.median(per))}"
                     f" p95 {ms(_pct(per, .95))} vs kept {ms(statistics.median(kept))}")
    finally:
        w.stop()
    return worst < 0.020, "; ".join(lines)


# --- Rule 2: deadline and busy timeout -----------------------------------------

@claim("R2.deadline",
       "a progress-handler deadline stops a runaway read with SQLITE_INTERRUPT")
def _(d):
    db = make_db(d / "r.db", rows=10)
    t0 = time.perf_counter()
    try:
        read(db, "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) "
                 "SELECT count(*) FROM c", deadline_s=0.3)
        return False, "query finished?"
    except sqlite3.OperationalError as e:
        took = time.perf_counter() - t0
        return errname(e) == "SQLITE_INTERRUPT" and took < 0.6, \
            f"{errname(e)} after {ms(took)} (deadline 300 ms)"


@claim("R2.busy_wait_outside_deadline",
       "rollback: the deadline does not run while waiting on a lock; worst case = busy + deadline")
def _(d):
    db = make_db(d / "b.db", rows=10)
    w = Writer()
    try:
        w.ok("connect", str(db), 0.0)
        w.ok("exec", "BEGIN EXCLUSIVE")
        t0 = time.perf_counter()
        try:
            read(db, "SELECT count(*) FROM t", deadline_s=0.2, busy_timeout_s=1.0)
            return False, "read succeeded under an EXCLUSIVE lock?"
        except sqlite3.OperationalError as e:
            took = time.perf_counter() - t0
            ok = errname(e).startswith("SQLITE_BUSY") and took >= 0.9
            return ok, f"{errname(e)} '{e}' after {ms(took)} (busy 1000 ms, deadline 200 ms)"
        finally:
            w.ok("exec", "COMMIT")
    finally:
        w.stop()


@claim("R2.busy_actual",
       "Windows: the real busy wait is longer than the nominal timeout (sleep granularity)")
def _(d):
    db = make_db(d / "b.db", rows=10)
    w = Writer()
    out = []
    try:
        w.ok("connect", str(db), 0.0)
        w.ok("exec", "BEGIN EXCLUSIVE")
        for nominal in (0.25, 1.0, 1.0):
            t0 = time.perf_counter()
            try:
                read(db, "SELECT 1 FROM t LIMIT 1", busy_timeout_s=nominal)
                out.append((nominal, None))
            except sqlite3.OperationalError:
                out.append((nominal, time.perf_counter() - t0))
        w.ok("exec", "COMMIT")
    finally:
        w.stop()
    ok = all(t is not None and t >= n for n, t in out)
    return ok, "; ".join(f"nominal {ms(n)} -> waited {ms(t) if t else 'n/a'}" for n, t in out)


@claim("R2.progress_overhead",
       "the deadline check (Python callback every 1000 VM steps) costs little on a 100k-row scan")
def _(d):
    db = make_db(d / "o.db", rows=100_000)
    sql = "SELECT sum(length(note)), count(*) FROM t"
    def run(handler: bool) -> float:
        best = []
        for _ in range(5):
            with closing(open_ro(db)) as con:
                if handler:
                    end = time.monotonic() + 10
                    con.set_progress_handler(lambda: time.monotonic() > end, PROGRESS_STEPS)
                t0 = time.perf_counter()
                con.execute(sql).fetchall()
                best.append(time.perf_counter() - t0)
        return statistics.median(best)
    plain, checked = run(False), run(True)
    return checked < plain * 1.5 + 0.005, f"scan without {ms(plain)}, with deadline check {ms(checked)}"


# --- Rule 3: rollback journal ---------------------------------------------------

@claim("R3.rb.open_cursor_blocks_writer",
       "rollback: a half-fetched cursor holds SHARED; a writer with timeout 0 fails at once")
def _(d):
    db = make_db(d / "rb.db", rows=5000)
    w = Writer()
    try:
        w.ok("connect", str(db), 0.0)
        with closing(open_ro(db)) as con:
            cur = con.execute("SELECT * FROM t")
            cur.fetchmany(10)
            r1 = w.call("exec", "INSERT INTO t(name) VALUES ('w1')")
            cur.fetchall()                       # statement done: lock released
            r2 = w.call("exec", "INSERT INTO t(name) VALUES ('w2')")
        ok = (not r1["ok"]) and r1["err"].startswith("SQLITE_BUSY") and r2["ok"]
        return ok, (f"during read: {r1.get('err')} '{r1.get('msg')}' in {ms(r1['s'])}; "
                    f"after fetchall: ok={r2['ok']}")
    finally:
        w.stop()


@claim("R3.rb.writer_waits_for_reader",
       "rollback: a writer with a busy timeout waits exactly as long as the read is open")
def _(d):
    db = make_db(d / "rb.db", rows=5000)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        with closing(open_ro(db)) as con:
            cur = con.execute("SELECT * FROM t")
            cur.fetchmany(10)
            w.send("exec", "INSERT INTO t(name) VALUES ('w1')")
            time.sleep(0.5)
            cur.fetchall()
        r = w.reply()
        return r["ok"] and 0.4 <= r["s"] <= 1.5, \
            f"writer committed after waiting {ms(r['s'])} (read held 500 ms)"
    finally:
        w.stop()


@claim("R3.rb.reads_leave_nothing",
       "rollback: reads during owner writes leave folder, mtime_ns and size as they were")
def _(d):
    db = make_db(d / "rb.db", rows=1000)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        counts = []
        for i in range(20):
            w.ok("exec", f"INSERT INTO t(name) VALUES ('w{i}')")
            counts.append(read(db, "SELECT count(*) FROM t")[0][0])
        before, sig = listing(d), _sig1(db)      # owner idle from here
        for _ in range(50):
            read(db, "SELECT * FROM t ORDER BY id DESC LIMIT 50")
        ok = listing(d) == before and _sig1(db) == sig and counts == list(range(1001, 1021))
        return ok, f"saw every commit={counts == list(range(1001, 1021))}; listing {before}"
    finally:
        w.stop()


@claim("R3.rb.readonly_folder",
       "rollback: a DB in a folder without create permission reads fine",
       windows_only=True)
def _(d):
    db = make_db(d / "rb.db", rows=10)
    with NoCreateFolder(d):
        probe_ok = True
        try:
            (d / "x.tmp").write_bytes(b"")
            probe_ok = False                      # the deny did not work
        except OSError:
            pass
        rows = read(db, "SELECT count(*) FROM t")
    return probe_ok and rows == [(10,)], f"deny effective={probe_ok}; count={rows[0][0]}"


@claim("R3.rb.hot_journal",
       "rollback: after an owner crash mid-transaction, a ro reader refuses (cannot roll back)")
def _(d):
    db = make_db(d / "hj.db", rows=20000)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "PRAGMA cache_size=10")      # tiny cache: dirty pages spill to the file
        w.ok("exec", "BEGIN")
        w.ok("exec", "UPDATE t SET note = note || 'xxxxxxxxxx'")
        w.crash()
    finally:
        w.stop()
    journal = Path(str(db) + "-journal")
    if not journal.exists():
        return None, "could not leave a hot journal behind"
    before, sig = listing(d), _sig1(db)
    try:
        read(db, "SELECT count(*) FROM t")
        res, code = "read succeeded", None
    except sqlite3.Error as e:
        res, code = f"{errname(e)}: {e}", errname(e)
    unchanged = listing(d) == before and _sig1(db) == sig
    # a rw open afterwards rolls the journal back (what the owner does next time)
    with closing(sqlite3.connect(db)) as con:
        n = con.execute("SELECT count(*) FROM t").fetchone()[0]
    ok = code == "SQLITE_READONLY_ROLLBACK" and unchanged
    return ok, f"{res}; files untouched={unchanged}; rw open then recovers, count={n}"


# --- Rule 3: WAL ------------------------------------------------------------------

@claim("R3.wal.owner_open_no_new_files",
       "WAL, owner holds the DB open: reads see its commits, add no file, keep main as it was")
def _(d):
    db = make_db(d / "wal.db", rows=1000, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        counts = []
        for i in range(20):
            w.ok("exec", f"INSERT INTO t(name) VALUES ('w{i}')")
            counts.append(read(db, "SELECT count(*) FROM t")[0][0])
        before, sig = listing(d), _sig1(db)
        for _ in range(50):
            read(db, "SELECT * FROM t ORDER BY id DESC LIMIT 50")
        ok = listing(d) == before and _sig1(db) == sig and counts == list(range(1001, 1021))
        return ok, f"saw every commit={counts == list(range(1001, 1021))}; listing {before}"
    finally:
        w.stop()


@claim("R3.wal.clean_db_leaves_files",
       "WAL, nobody else open: plain mode=ro CREATES -wal (0 B) and -shm and LEAVES both after close")
def _(d):
    db = make_db(d / "wal.db", rows=100, wal=True)
    before, sig = listing(d), _sig1(db)
    con = open_ro(db)
    after_connect = listing(d)                   # connect + recipe pragmas: nothing yet
    con.execute("PRAGMA journal_mode").fetchall()
    after_first_sql = listing(d)                 # first access to the file creates them
    con.execute("SELECT count(*) FROM t").fetchall()
    wal_size = _sig1(str(db) + "-wal")
    shm_size = _sig1(str(db) + "-shm")
    con.close()
    after = listing(d)
    ok = (after_connect == before and len(after_first_sql) == 3 and after == after_first_sql
          and _sig1(db) == sig and wal_size is not None and wal_size[1] == 0)
    return ok, (f"before {before}; after connect {after_connect}; after PRAGMA journal_mode "
                f"{after_first_sql} (-wal {wal_size and wal_size[1]} B, -shm "
                f"{shm_size and shm_size[1]} B); after close {after}; main unchanged={_sig1(db) == sig}")


@claim("R3.wal.reader_does_not_block_writer",
       "WAL: a writer with timeout 0 commits while our read is open")
def _(d):
    db = make_db(d / "wal.db", rows=5000, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 0.0)
        with closing(open_ro(db)) as con:
            cur = con.execute("SELECT * FROM t")
            cur.fetchmany(10)
            r = w.call("exec", "INSERT INTO t(name) VALUES ('w1')")
            cur.fetchall()
        return r["ok"], f"writer insert ok={r['ok']} in {ms(r['s'])}"
    finally:
        w.stop()


@claim("R3.wal.reader_holds_back_checkpoint",
       "WAL: an open read stops a checkpoint at its snapshot; after close it completes")
def _(d):
    db = make_db(d / "wal.db", rows=1000, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 0.0)
        w.ok("exec", "INSERT INTO t(name) VALUES ('a')")
        with closing(open_ro(db)) as con:
            cur = con.execute("SELECT * FROM t")
            cur.fetchmany(10)                       # read transaction open
            for i in range(50):
                w.ok("exec", f"INSERT INTO t(name) VALUES ('b{i}')")
            passive = w.ok("exec", "PRAGMA wal_checkpoint(PASSIVE)")[0]
            trunc = w.call("exec", "PRAGMA wal_checkpoint(TRUNCATE)")
            cur.fetchall()
        after = w.ok("exec", "PRAGMA wal_checkpoint(TRUNCATE)")[0]
        ok = passive[2] < passive[1] and after[0] == 0
        return ok, (f"during read PASSIVE (busy,log,done)={tuple(passive)}, "
                    f"TRUNCATE={trunc.get('res') or trunc.get('err')}; after close TRUNCATE={tuple(after)}")
    finally:
        w.stop()


@claim("R3.wal.owner_closes_during_read",
       "WAL: if the owner closes while our read is open, its cleanup is skipped; -wal/-shm stay, main untouched")
def _(d):
    # control: the owner alone checkpoints and removes -wal/-shm on close
    ctl = d / "control"
    ctl.mkdir()
    cdb = make_db(ctl / "wal.db", rows=100, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(cdb), 5.0)
        w.ok("exec", "INSERT INTO t(name) VALUES ('x')")
        w.ok("close")
    finally:
        w.stop()
    control = listing(ctl)
    # test: owner open (guard passes), our read open, owner closes, we close
    db = make_db(d / "wal.db", rows=100, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "INSERT INTO t(name) VALUES ('late')")
        sig = _sig1(db)
        guard_ok = not wal_files_missing(db)
        con = open_ro(db)
        con.execute("SELECT count(*) FROM t").fetchall()
        w.ok("close")
        con.close()
    finally:
        w.stop()
    left = listing(d)
    main_same = _sig1(db) == sig
    n = read(db, "SELECT count(*) FROM t")[0][0]   # leftovers still read correctly
    w = Writer()
    try:                                            # the owner's next open+close cleans up
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "SELECT 1")
        w.ok("close")
    finally:
        w.stop()
    ok = guard_ok and main_same and n == 101 and control == ["wal.db"]
    return ok, (f"control (owner alone) leaves {control}; with our read open: {[x for x in left if x != 'control']}"
                f"; main unchanged={main_same}; next read count={n}; after owner's next session "
                f"{[x for x in listing(d) if x != 'control']}")


def _crashed_wal_db(path, rows: int) -> Path:
    """WAL DB whose owner crashed after one commit: -wal holds the frame, -shm deleted."""
    db = make_db(path, rows=rows, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "INSERT INTO t(name) VALUES ('in-wal')")
        w.crash()                                   # leaves -wal and -shm behind
    finally:
        w.stop()
    Path(str(db) + "-shm").unlink(missing_ok=True)
    return db


@claim("R3.wal.shm_missing",
       "WAL: -wal with frames but -shm deleted: plain mode=ro rebuilds (creates) -shm and reads the frames")
def _(d):
    db = _crashed_wal_db(d / "wal.db", rows=100)
    sig = _sig1(db)
    before = listing(d)
    try:
        n = read(db, "SELECT count(*) FROM t", guard=False)[0][0]
        res = f"count={n}"
    except sqlite3.Error as e:
        n, res = None, f"{errname(e)}: {e}"
    after = listing(d)
    ok = n == 101 and _sig1(db) == sig
    return ok, f"before {before}; {res}; after {after}; main unchanged={_sig1(db) == sig}"


@claim("R3.wal.readonly_folder_clean",
       "WAL in a no-create folder, no -wal/-shm: plain mode=ro fails with SQLITE_CANTOPEN",
       windows_only=True)
def _(d):
    db = make_db(d / "wal.db", rows=10, wal=True)
    with NoCreateFolder(d):
        try:
            read(db, "SELECT count(*) FROM t", guard=False)
            res, code = "read succeeded", None
        except sqlite3.Error as e:
            res, code = f"{errname(e)}: {e}", errname(e)
        try:
            n = read_immutable(db)
            imm = f"immutable=1 count={n}"
        except sqlite3.Error as e:
            imm = f"immutable=1 {errname(e)}"
    return code == "SQLITE_CANTOPEN", f"{res}; {imm}; listing {listing(d)}"


@claim("R3.wal.readonly_folder_owner_open",
       "WAL in a no-create folder while the owner holds it open: reads work, see latest commit",
       windows_only=True)
def _(d):
    db = make_db(d / "wal.db", rows=10, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "INSERT INTO t(name) VALUES ('x')")
        with NoCreateFolder(d):
            before = listing(d)
            n = read(db, "SELECT count(*) FROM t")[0][0]
            w.ok("exec", "INSERT INTO t(name) VALUES ('y')")
            n2 = read(db, "SELECT count(*) FROM t")[0][0]
            same = listing(d) == before
        return (n, n2, same) == (11, 12, True), f"counts {n} -> {n2}; listing unchanged={same}"
    finally:
        w.stop()


@claim("R3.wal.readonly_folder_wal_without_shm",
       "WAL in a no-create folder, -wal present but -shm gone: plain mode=ro fails with SQLITE_CANTOPEN",
       windows_only=True)
def _(d):
    db = _crashed_wal_db(d / "wal.db", rows=10)
    with NoCreateFolder(d):
        try:
            n = read(db, "SELECT count(*) FROM t", guard=False)[0][0]
            res, code = f"count={n}", None
        except sqlite3.Error as e:
            res, code = f"{errname(e)}: {e}", errname(e)
        lst = listing(d)
    return code == "SQLITE_CANTOPEN", f"{res}; listing {lst}"


# --- Rule 4: immutable and temp copies --------------------------------------------

def read_immutable(path) -> int:
    uri = Path(path).resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as con:
        return con.execute("SELECT count(*) FROM t").fetchone()[0]


@claim("R4.immutable.misses_wal",
       "immutable=1 on a live WAL file ignores -wal: it silently returns stale data")
def _(d):
    db = make_db(d / "wal.db", rows=100, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        for i in range(5):
            w.ok("exec", f"INSERT INTO t(name) VALUES ('w{i}')")
        live = read(db, "SELECT count(*) FROM t")[0][0]
        imm = read_immutable(db)
    finally:
        w.stop()
    return live == 105 and imm == 100, f"mode=ro count={live}; immutable=1 count={imm}"


@claim("R4.copy.owner_open",
       "owner open: a byte copy of the main file misses -wal frames; the backup API from ro is complete")
def _(d):
    db = make_db(d / "big.db", rows=100_000, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        for i in range(10):
            w.ok("exec", f"INSERT INTO t(name) VALUES ('w{i}')")   # frames live in -wal
        t0 = time.perf_counter()
        shutil.copyfile(db, d / "copy-file.db")
        t_file = time.perf_counter() - t0
        stale = read_immutable(d / "copy-file.db")
        t0 = time.perf_counter()
        with closing(open_ro(db)) as src, closing(sqlite3.connect(d / "copy-bak.db")) as dst:
            src.backup(dst)
        t_bak = time.perf_counter() - t0
        good = read_immutable(d / "copy-bak.db")
    finally:
        w.stop()
    mb = db.stat().st_size / 1e6
    ok = good == 100_010 and stale == 100_000
    return ok, (f"{mb:.1f} MB: copyfile {ms(t_file)} (main file only: count={stale}, "
                f"misses -wal); backup API {ms(t_bak)} (count={good}, consistent)")


@claim("R4.snapshot.clean_wal",
       "option: snapshot of a clean WAL DB (100k rows) reads correctly; live folder and file untouched")
def _(d):
    live = d / "live"
    live.mkdir()
    priv = d / "private"
    priv.mkdir()
    db = make_db(live / "big.db", rows=100_000, wal=True)
    before, sig = listing(live), _sig1(db)
    t0 = time.perf_counter()
    copy, attempts = snapshot_copy(db, priv)
    t_copy = time.perf_counter() - t0
    t0 = time.perf_counter()
    n = read(copy, "SELECT count(*) FROM t", guard=False)[0][0]
    t_read = time.perf_counter() - t0
    ok = n == 100_000 and listing(live) == before and _sig1(db) == sig
    return ok, (f"{db.stat().st_size / 1e6:.1f} MB copied in {ms(t_copy)} ({attempts} attempt), "
                f"first read {ms(t_read)}, count={n}; live listing {listing(live)}; "
                f"private folder {listing(priv)}")


@claim("R4.snapshot.wal_frames",
       "option: snapshot of a crashed WAL DB (-wal with frames, no -shm) includes the frames")
def _(d):
    live = d / "live"
    live.mkdir()
    priv = d / "private"
    priv.mkdir()
    db = _crashed_wal_db(live / "wal.db", rows=100)
    before, sig = listing(live), _sig1(db)
    copy, _attempts = snapshot_copy(db, priv)
    n = read(copy, "SELECT count(*) FROM t", guard=False)[0][0]
    ok = n == 101 and listing(live) == before and _sig1(db) == sig
    return ok, f"count={n}; live listing {listing(live)} unchanged={listing(live) == before}"


@claim("R4.snapshot.detects_change",
       "option: a change to the source during the copy is detected (stat before/after) and retried")
def _(d):
    live = d / "live"
    live.mkdir()
    priv = d / "private"
    priv.mkdir()
    db = make_db(live / "wal.db", rows=100, wal=True)

    def owner_session():                          # opens, commits, closes: main file changes
        w = Writer()
        try:
            w.ok("connect", str(db), 5.0)
            w.ok("exec", "INSERT INTO t(name) VALUES ('during-copy')")
            w.ok("close")
        finally:
            w.stop()

    copy, attempts = snapshot_copy(db, priv, _during=owner_session)
    n = read(copy, "SELECT count(*) FROM t", guard=False)[0][0]
    return attempts == 2 and n == 101, f"attempts={attempts}; count in accepted copy={n}"


# --- Rule 5: a whole viewing session ---------------------------------------------

@claim("R5.session",
       "viewing session (rollback + WAL) while a 2nd process writes: no new file, main untouched by us")
def _(d):
    out = []
    ok = True
    for wal in (False, True):
        sub = d / ("wal" if wal else "rollback")
        sub.mkdir()
        db = make_db(sub / "s.db", rows=2000, wal=wal)
        w = Writer()
        try:
            w.ok("connect", str(db), 5.0)
            w.ok("exec", "SELECT 1 FROM t LIMIT 1")    # owner open (WAL: -wal/-shm exist)
            errors = 0
            stop = time.monotonic() + 1.5
            i = 0
            w.send("exec", "INSERT INTO t(name) VALUES ('first')")
            while time.monotonic() < stop:        # reads interleave with writes
                try:
                    read(db, "SELECT * FROM t ORDER BY id DESC LIMIT 100")
                except sqlite3.Error:
                    errors += 1
                try:
                    r = w.q.get_nowait()
                    if not r["ok"]:
                        errors += 1
                    i += 1
                    w.send("exec", f"INSERT INTO t(name) VALUES ('w{i}')")
                except queue.Empty:
                    pass
            w.reply()
            before, sig = listing(sub), _sig1(db)    # owner connected but idle
            for _ in range(100):
                read(db, "SELECT * FROM t ORDER BY id DESC LIMIT 100")
            same = listing(sub) == before and _sig1(db) == sig
        finally:
            w.stop()
        ok = ok and same and errors == 0
        out.append(f"{'WAL' if wal else 'rollback'}: {i} owner commits, read/commit errors={errors}, "
                   f"idle-owner check unchanged={same}")
    return ok, "; ".join(out)


@claim("R5.guard.refuses",
       "guard refuses, before SQLite touches anything: clean WAL, WAL -wal without -shm, WAL in no-create folder")
def _(d):
    cases = []
    a = d / "clean"
    a.mkdir()
    cases.append(("clean WAL", make_db(a / "x.db", rows=10, wal=True), None))
    b = d / "noshm"
    b.mkdir()
    cases.append(("-wal without -shm", _crashed_wal_db(b / "x.db", rows=10), None))
    if IS_WINDOWS:
        c = d / "nocreate"
        c.mkdir()
        cases.append(("no-create folder", make_db(c / "x.db", rows=10, wal=True), c))
    out, ok = [], True
    for name, db, deny in cases:
        before, sig = listing(db.parent), _sig1(db)
        ctx = NoCreateFolder(deny) if deny else nullcontext()
        with ctx:
            try:
                read(db, "SELECT count(*) FROM t")
                code = "read"
            except Refused as e:
                code = e.code
        same = listing(db.parent) == before and _sig1(db) == sig
        ok = ok and code == "wal_needs_files" and same
        out.append(f"{name}: {code}, unchanged={same}")
    return ok, "; ".join(out)


@claim("R5.guard.allows",
       "guard lets through: rollback DB, WAL DB whose owner is open (both read with no new file)")
def _(d):
    out, ok = [], True
    a = d / "rollback"
    a.mkdir()
    db = make_db(a / "x.db", rows=10)
    before = listing(a)
    n = read(db, "SELECT count(*) FROM t")[0][0]
    ok = ok and n == 10 and listing(a) == before
    out.append(f"rollback: count={n}, listing {listing(a)}")
    b = d / "wal"
    b.mkdir()
    db = make_db(b / "x.db", rows=10, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "SELECT 1 FROM t LIMIT 1")
        before = listing(b)
        n = read(db, "SELECT count(*) FROM t")[0][0]
        ok = ok and n == 10 and listing(b) == before
        out.append(f"WAL owner open: count={n}, listing {listing(b)}")
    finally:
        w.stop()
    return ok, "; ".join(out)


@claim("R5.guard.window",
       "residual race: time from the guard's stat to the read lock (owner closing in between)")
def _(d):
    db = make_db(d / "x.db", rows=10, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "SELECT 1 FROM t LIMIT 1")
        gaps = []
        for _ in range(50):
            t0 = time.perf_counter()
            wal_files_missing(db)
            with closing(open_ro(db)) as con:
                con.execute("SELECT 1 FROM t LIMIT 1").fetchall()
                gaps.append(time.perf_counter() - t0)
    finally:
        w.stop()
    return True, f"guard + open + first read: median {ms(statistics.median(gaps))}, max {ms(max(gaps))}"


# --- Rule 6: change detection -----------------------------------------------------

@claim("R6.wal_commit_changes_wal_only",
       "WAL commit: main (mtime_ns,size) unchanged, -wal changes, so main+-wal signature catches it")
def _(d):
    db = make_db(d / "wal.db", rows=100, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "INSERT INTO t(name) VALUES ('a')")
        s1 = signature(db)
        main1 = _sig1(db)
        w.ok("exec", "INSERT INTO t(name) VALUES ('b')")
        s2 = signature(db)
        ok = _sig1(db) == main1 and s1 != s2
        # Cross-check os.stat against the directory entry (os.scandir)
        de = next(e for e in os.scandir(d) if e.name.endswith("-wal")).stat()
        de_sig = (de.st_mtime_ns, de.st_size)
        return ok, (f"main unchanged={_sig1(db) == main1}; -wal size {s1[1][1]} -> {s2[1][1]}; "
                    f"DirEntry.stat matches os.stat={de_sig == _sig1(str(db) + '-wal')}")
    finally:
        w.stop()


@claim("R6.rollback_commit_changes_main",
       "rollback commit changes the main file's mtime_ns")
def _(d):
    db = make_db(d / "rb.db", rows=100)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        s1 = signature(db)
        w.ok("exec", "UPDATE t SET name='z' WHERE id=1")
        s2 = signature(db)
        return s1 != s2 and s2[1] is None, f"{s1[0]} -> {s2[0]}"
    finally:
        w.stop()


@claim("R6.same_tick_commits",
       "quick same-size commits can share an mtime; the header fields still tell every commit apart")
def _(d):
    out, ok = [], True
    # rollback: 10 back-to-back in-place updates (same file size)
    db = make_db(d / "rb.db", rows=100)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        plain, full = [], []
        for _ in range(10):
            w.ok("exec", "UPDATE t SET value = value + 1 WHERE id = 1")
            plain.append(_sig1(db))
            full.append(signature(db))
    finally:
        w.stop()
    ok = ok and len(set(full)) == 10
    out.append(f"rollback: (mtime_ns,size) told {len(set(plain))}/10 apart, signature {len(set(full))}/10")
    # WAL restart: after a complete checkpoint the next commit overwrites the WAL from the top
    dbw = make_db(d / "wal.db", rows=100, wal=True)
    w = Writer()
    try:
        w.ok("connect", str(dbw), 5.0)
        w.ok("exec", "UPDATE t SET value = value + 1 WHERE id = 1")
        w.ok("exec", "PRAGMA wal_checkpoint(PASSIVE)")
        a_plain, a_full = _sig1(str(dbw) + "-wal"), signature(dbw)
        w.ok("exec", "UPDATE t SET value = value + 1 WHERE id = 1")
        b_plain, b_full = _sig1(str(dbw) + "-wal"), signature(dbw)
    finally:
        w.stop()
    ok = ok and a_full != b_full and a_plain[1] == b_plain[1]
    out.append(f"WAL restart: -wal size {a_plain[1]} -> {b_plain[1]}, "
               f"(mtime_ns,size) differs={a_plain != b_plain}, signature differs={a_full != b_full}")
    return ok, "; ".join(out)


@claim("R6.empty_wal_ignored",
       "a 0-byte -wal counts as missing: owner opening without writing, and our reads, change no signature")
def _(d):
    db = make_db(d / "wal.db", rows=100, wal=True)
    s0 = signature(db)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        w.ok("exec", "SELECT count(*) FROM t")      # owner open: empty -wal, -shm appear
        wal_size = _sig1(str(db) + "-wal")
        s1 = signature(db)
        seen = set()
        for _ in range(20):
            read(db, "SELECT count(*) FROM t")
            seen.add(signature(db))
    finally:
        w.stop()
    ok = s1 == s0 and seen == {s0} and wal_size is not None and wal_size[1] == 0
    return ok, (f"-wal size with owner open={wal_size and wal_size[1]} B; signature same after "
                f"owner open={s1 == s0}; distinct signatures over 20 reads={len(seen)}")


@claim("R6.data_version_per_connection",
       "PRAGMA data_version detects commits on one open connection, not across fresh ones")
def _(d):
    db = make_db(d / "dv.db", rows=10)
    w = Writer()
    try:
        w.ok("connect", str(db), 5.0)
        with closing(open_ro(db)) as keep:
            k1 = keep.execute("PRAGMA data_version").fetchone()[0]
            f1 = read(db, "PRAGMA data_version")[0][0]
            w.ok("exec", "INSERT INTO t(name) VALUES ('x')")
            k2 = keep.execute("PRAGMA data_version").fetchone()[0]
            f2 = read(db, "PRAGMA data_version")[0][0]
        return k1 != k2 and f1 == f2, f"same connection {k1}->{k2}; fresh connections {f1}->{f2}"
    finally:
        w.stop()


# --- Runner ---------------------------------------------------------------------------

def main() -> int:
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, "
          f"{'Windows' if IS_WINDOWS else sys.platform}")
    root = Path(tempfile.mkdtemp(prefix="isaya-db-probe-"))
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    only = set(sys.argv[1:])
    try:
        for i, (cid, text, fn, win_only) in enumerate(CLAIMS):
            if only and not any(cid.startswith(o) for o in only):
                continue
            if win_only and not IS_WINDOWS:
                status, detail = "SKIP", "Windows only"
            else:
                d = root / f"c{i:02d}"
                d.mkdir()
                try:
                    ok, detail = fn(d)
                    status = "SKIP" if ok is None else ("PASS" if ok else "FAIL")
                except Exception as e:  # a crashed claim is a failed claim
                    status, detail = "FAIL", f"{type(e).__name__}: {e}"
            counts[status] += 1
            print(f"{status} {cid}: {text}\n     {detail}", flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
