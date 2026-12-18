"""Small JSON stores that several processes change: one OS lock, a strict read, a whole write.

Generic: the caller passes every path; this module knows nothing about what the files hold.

    with locked(lock_path):              # one sidecar lock file for a group of files (e.g. later.lock covers
        data = read_strict(path, [])     #   later.json and later-undo.json): take it around the whole change
        ...
        write_whole(path, data)
    read_lenient(path, default)          # for display only; never for a read that is written back

Rules (the same as the Terminal's notes.py, where this came from):
- `locked()` first takes a thread lock of this process for that lock path, then an OS lock on byte 0 of the lock
  file (msvcrt on Windows, flock elsewhere). Held longer than LOCK_WAIT seconds by someone else: StoreError, never a
  silent write and never a wait for ever. When a process dies, the OS drops its lock. The lock file is created if
  missing (with its parent folder) and never deleted.
- Nesting: locks on two different lock paths may be held at once (take them in a fixed order, e.g. sorted by
  path, so two holders never wait on each other). Taking the same lock path again in the same thread is a
  programming error: StoreError at once, never a wait.
- `read_strict()`: missing file -> default. Held or unreadable -> StoreError (what could not be read is never
  overwritten). Not JSON, or JSON of another type than `default` (an empty file too) -> the file is renamed to
  `<stem>.broken-<YYYYmmdd-HHMMSS>[-n]<suffix>` next to it, and the default is returned.
- `write_whole()`: the whole file goes to `<name>.<pid>.<thread id>.tmp` in the same folder, is flushed and
  fsynced, then `os.replace`d over the target. A reader never sees half a file. If the replace fails, the temp
  file is removed and the old file is left as it was. A process killed mid-write leaves the old file intact and
  at most its own `.tmp` file behind.
- StoreError text is meant for the person: callers show it as it is.
"""
import contextlib
import json
import os
import threading
import time
from pathlib import Path

from . import places

LOCK_WAIT = 5.0  # seconds; a lock held longer is an error, never a wait for ever
RETRIES = 20  # Windows: a virus scanner or a reader can hold the file for a moment
RETRY_SLEEP = 0.025
_guard = threading.Lock()  # guards the two dicts below
_locks = {}  # lock path key -> threading.Lock: threads of this process take turns here first, then the file lock settles it
_holders = {}  # lock path key -> id of the thread holding it, so a nested take of the same path fails at once


class StoreError(Exception):
    """A store could not be read or written. Nothing was changed. The text is meant for the person."""


if os.name == "nt":
    import msvcrt

    def _try_lock(fd):
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd):
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(fd):
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd):
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def locked(lock_path, what="notes"):
    """Held around a whole read-change-write, across threads and processes. `what` names the files in the
    messages ("The notes are busy right now. Try again.")."""
    lock_path = Path(lock_path)
    key = places._key(lock_path)
    me = threading.get_ident()
    with _guard:
        if _holders.get(key) == me:
            raise StoreError(f"The {what} lock is already held here (the same lock taken twice). Nothing was changed.")
        thread_lock = _locks.setdefault(key, threading.Lock())
    if not thread_lock.acquire(timeout=LOCK_WAIT):
        raise StoreError(f"The {what} are busy right now. Try again.")
    with _guard:
        _holders[key] = me
    fd = None
    try:
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(lock_path, os.O_RDWR | os.O_CREAT)
        except OSError as e:
            raise StoreError(f"The {what} could not be locked ({e.__class__.__name__}).") from None
        end = time.monotonic() + LOCK_WAIT
        while True:
            try:
                _try_lock(fd)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise StoreError(f"Another program holds the {what}. Try again.") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        if fd is not None:
            os.close(fd)
        with _guard:
            _holders.pop(key, None)
        thread_lock.release()


def read_lenient(p, default):
    """Lenient read for display: anything wrong gives the default. Never use it for a read that is written back."""
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _read_bytes(p):
    """The file's bytes; None when it is missing. Held (PermissionError) is tried again RETRIES times; still held, or any
    other OSError: StoreError. The core's one "read with retries" loop (notes and comments use it too)."""
    p = Path(p)
    for attempt in range(RETRIES):
        try:
            return p.read_bytes()
        except FileNotFoundError:
            return None
        except PermissionError:
            if attempt == RETRIES - 1:
                raise StoreError(f"{p.name} could not be read just now. Nothing was changed.") from None
            time.sleep(RETRY_SLEEP)
        except OSError as e:
            raise StoreError(f"{p.name} could not be read ({e.__class__.__name__}). Nothing was changed.") from None


def read_strict(p, default):
    """Strict read under the lock, for a change. Missing: default. Held or unreadable: StoreError (never overwrite what
    could not be read). Not JSON of the right kind: kept aside under a new name, and the default."""
    raw = _read_bytes(p)
    if raw is None:
        return default
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if isinstance(data, type(default)):
            return data
    except (ValueError, RecursionError):
        pass
    keep_aside(p)
    return default


def keep_aside(p):
    """Renames a file that makes no sense to `<stem>.broken-<YYYYmmdd-HHMMSS>[-n]<suffix>` next to it. StoreError if it cannot."""
    return _keep_aside(p, time.time)


def _keep_aside(p, clock):
    """keep_aside() with the time stamp from `clock()` (comments.Comments passes its own clock, for tests)."""
    p = Path(p)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(clock()))
    for n in range(1000):
        aside = p.with_name(f"{p.stem}.broken-{stamp}{f'-{n}' if n else ''}{p.suffix}")
        if not aside.exists():
            try:
                os.rename(p, aside)
            except OSError as e:
                raise StoreError(f"{p.name} makes no sense and could not be kept aside ({e.__class__.__name__}).") from None
            return aside
    raise StoreError(f"{p.name} makes no sense and there is no free name to keep it aside.")


def _put_back(p, raw):
    """A migrate's undo: the file's old bytes, whole (or the file removed when it had none). Never raises: returns ""
    or a sentence saying what it could not do."""
    p = Path(p)
    try:
        if raw is None:
            if p.exists():
                p.unlink()
            return ""
        tmp = p.with_name(f"{p.name}.{os.getpid()}.restore.tmp")
        tmp.write_bytes(raw)
        os.replace(tmp, p)
        return ""
    except OSError as e:
        return f" {p.name} could not be put back ({e.__class__.__name__}): copy it from the backup by hand."


def write_whole(p, data):
    """Whole file under a temp name of this writer's own, then os.replace. Raises StoreError if it cannot be saved."""
    p = Path(p)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(RETRIES):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:  # Windows: a reader has it open for a moment
                if attempt == RETRIES - 1:
                    raise
                time.sleep(RETRY_SLEEP)
    except (OSError, ValueError, TypeError) as e:  # TypeError: data that cannot become JSON; no .tmp is left
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise StoreError(f"{p.name} could not be saved ({e.__class__.__name__}). Nothing was changed.") from None
