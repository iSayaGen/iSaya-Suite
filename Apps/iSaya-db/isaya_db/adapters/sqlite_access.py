"""How the SQLite adapter touches a database file (decision 0002).

Everything here is the read-only recipe and nothing else: the path check, the header check,
the connect recipe with its deadline, the error mapping and the change signature. No SQL
about tables lives here. Messages never contain the path.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import sqlite3
import time
from pathlib import Path

from isaya_db.source import SourceError

HEADER = b"SQLite format 3\x00"
BUSY_TIMEOUT_S = 1.0     # sqlite3.connect(timeout=...): wait for a writer's lock
READ_DEADLINE_S = 2.0    # progress-handler deadline per method call
PROGRESS_STEPS = 1000    # VM instructions between deadline checks
HEAP_LIMIT_BYTES = 256_000_000  # PRAGMA hard_heap_limit: all SQLite memory of this process (decision 0003)

MESSAGES = {
    "not_sqlite": "This file is not an SQLite database.",
    "gone": "The database file is no longer there.",
    "closed": "This source is closed.",
    "locked": "Another app is writing to this database right now. Try again in a moment.",
    "needs_recovery": ("The app that writes this database stopped in the middle of a change. "
                       "Open the database in that app once, then reload."),
    "cantopen": ("This database could not be opened. A WAL database whose app is closed needs "
                 "two helper files (-wal, -shm) next to it, and this folder may not allow "
                 "creating them."),
    "unreadable": "This database file could not be read from the disk.",
    "corrupt": "This database file is damaged, so it cannot be read.",
    "network": "Network paths are not opened.",
    "not_full": "The path must be a full path.",
    "write": "This viewer only reads, and the database refused a change.",
    "failed": "SQLite could not read this table or view.",
    "memory": "This read needs more memory than the viewer allows, so it was stopped.",
}


def _fail(code: str, key: str | None = None) -> SourceError:
    return SourceError(code, MESSAGES[key or code])


def timeout_error(seconds: float) -> SourceError:
    unit = "second" if seconds == 1 else "seconds"
    return SourceError("timeout", f"This read took longer than {seconds:g} {unit} and was stopped.")


def _is_network(text: str) -> bool:
    return text[:1] in ("\\", "/") and text[1:2] in ("\\", "/")


def prepare(locator) -> tuple[Path, str]:
    """Check the locator's spelling, then resolve it; return (path, read-only URI).

    A `\\\\` or `//` start (UNC, `\\\\?\\`, `\\\\.\\`) is refused before anything touches the
    disk: resolving it would already contact that machine. The path gate refuses these
    first; this is the second guard. The resolved path is checked again, because a link
    can resolve to a network share.
    """
    if not isinstance(locator, str) or not locator or "\x00" in locator:
        raise _fail("bad_request", "not_full")
    if _is_network(locator):
        raise _fail("refused", "network")
    p = Path(locator)
    if not p.is_absolute():
        raise _fail("bad_request", "not_full")
    p = p.resolve()
    if _is_network(str(p)):
        raise _fail("refused", "network")
    return p, p.as_uri() + "?mode=ro"


def check_header(path: Path) -> None:
    """Plain read of the first 16 bytes, before every connect: not SQLite -> not_sqlite."""
    try:
        with open(path, "rb") as f:
            head = f.read(len(HEADER))
    except FileNotFoundError:
        raise _fail("gone") from None
    except (IsADirectoryError, PermissionError):
        if path.is_dir():  # Windows reports a folder as PermissionError
            raise _fail("not_sqlite") from None
        raise _fail("cantopen", "unreadable") from None
    except OSError:
        raise _fail("cantopen", "unreadable") from None
    if head != HEADER:
        raise _fail("not_sqlite")


def set_deadline(con: sqlite3.Connection, seconds: float) -> None:
    """Stop any statement on `con` with SQLITE_INTERRUPT once `seconds` have passed.

    perf_counter instead of the recipe's monotonic: both are monotonic, but on Windows
    monotonic ticks in 15.6 ms steps, which makes short limits unreliable.
    """
    end = time.perf_counter() + max(0.0, float(seconds))
    con.set_progress_handler(lambda: time.perf_counter() > end, PROGRESS_STEPS)


def connect(uri: str, seconds: float) -> sqlite3.Connection:
    """Rule 7's recipe: mode=ro, no auto BEGIN, query_only, no ATTACH, no extensions; and the
    process-wide cap on SQLite's memory. The pragma only ever lowers that cap, so setting it on
    every connection is a no-op after the first; past it SQLite fails with SQLITE_NOMEM, which
    Python raises as MemoryError (Python's own copies of fetched values are outside this heap)."""
    con = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_S, isolation_level=None,
                          check_same_thread=True)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute(f"PRAGMA hard_heap_limit={HEAP_LIMIT_BYTES}")
        con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        if hasattr(con, "enable_load_extension"):
            con.enable_load_extension(False)
        set_deadline(con, seconds)
    except BaseException:
        con.close()
        raise
    return con


def errname(e: BaseException) -> str:
    return getattr(e, "sqlite_errorname", None) or ""


def map_error(e: sqlite3.Error, path: Path, seconds: float) -> SourceError:
    """Map by `sqlite_errorname`, never by message text."""
    name = errname(e)
    if name.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
        return _fail("locked")
    if name == "SQLITE_INTERRUPT":
        return timeout_error(seconds)
    if name in ("SQLITE_READONLY_ROLLBACK", "SQLITE_READONLY_RECOVERY"):
        return _fail("needs_recovery")
    if name.startswith("SQLITE_CANTOPEN") or name in ("SQLITE_READONLY_CANTINIT",
                                                       "SQLITE_READONLY_DIRECTORY"):
        return _fail("cantopen") if path.exists() else _fail("gone")
    if name.startswith("SQLITE_IOERR"):
        return _fail("cantopen", "unreadable") if path.exists() else _fail("gone")
    if name == "SQLITE_NOTADB" or name.startswith("SQLITE_CORRUPT"):
        return _fail("corrupt")
    if name.startswith("SQLITE_READONLY") or name in ("SQLITE_AUTH", "SQLITE_PERM"):
        return _fail("refused", "write")
    return _fail("bad_request", "failed")


@contextlib.contextmanager
def reading(path: Path, uri: str, seconds: float, snapshot: bool = True):
    """One connection for one method call: header check, connect, (BEGIN), yield, close.

    With `snapshot`, every query inside sees one snapshot (BEGIN ... COMMIT). The connection
    is always closed before this returns; sqlite3 errors become SourceError, and so does a
    MemoryError (the heap cap of `connect`, or Python itself running out).
    """
    check_header(path)
    con = None
    try:
        try:
            con = connect(uri, seconds)
            if snapshot:
                con.execute("BEGIN")
            yield con
            if con.in_transaction:
                con.set_progress_handler(None, 0)  # a spent deadline must not stop COMMIT
                con.execute("COMMIT")
        except sqlite3.Error as e:
            raise map_error(e, path, seconds) from None
        except MemoryError:
            raise _fail("bad_request", "memory") from None
    finally:
        if con is not None:
            con.close()


# --- change detection (rule 6): plain reads, no SQL ----------------------------------------

def _unreadable(e: OSError) -> SourceError:
    """A file that cannot be looked at right now (rights changed, exclusive lock): the same words as a read of it would give."""
    return _fail("locked") if isinstance(e, PermissionError) else _fail("cantopen", "unreadable")


def _stat(p: str):
    try:
        st = os.stat(p)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise _unreadable(e) from None
    return (st.st_mtime_ns, st.st_size)


def _head(p: str, start: int, end: int):
    try:
        with open(p, "rb") as f:
            f.seek(start)
            return f.read(end - start).hex()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise _unreadable(e) from None


def signature(path: Path) -> tuple:
    """main: (mtime_ns, size, change counter = bytes 24-27); -wal: (mtime_ns, size,
    salts = bytes 16-23). A missing or 0-byte -wal is "none"; -shm is left out."""
    p = str(path)
    main = _stat(p)
    if main is None:
        raise _fail("gone")
    main = main + (_head(p, 24, 28),)
    wal = _stat(p + "-wal")
    if wal is not None and wal[1] == 0:
        wal = None
    elif wal is not None:
        wal = wal + (_head(p + "-wal", 16, 24),)
    return (main, wal)


def change_token(path: Path) -> str:
    return hashlib.sha256(repr(signature(path)).encode("ascii")).hexdigest()[:16]
