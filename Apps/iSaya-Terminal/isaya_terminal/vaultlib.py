r"""Vault core (harness-independent): safe file operations for the vault's store\.

  lp(path)              long-path form (\\?\...) on Windows; every vault and source path goes through it
  write_atomic()        temp file + os.replace, the previous version kept as <name>.bak
  read_json_strict()    missing -> default; present but unreadable -> raises (never reset a file we cannot read)
  load_json()           missing or unreadable -> default (for what is only shown, never written back)
  lock()                one sweep at a time: exclusive lock file in store\meta\, stale ones taken over
  copy_guarded()        copy a growing transcript; a shrunk or rewritten source never replaces the old copy silently
Sources are only ever opened for reading ("rb") and closed right away; nothing here renames or deletes them.
lp and read_json_strict come from isaya-core (isaya_core.vault), so other apps read the vault the same way.
"""
import contextlib
import json
import os
import shutil
import time
import uuid

from . import paths  # noqa: F401  loads isaya-core first
from isaya_core.vault import PREFIX, lp, read_json_strict  # noqa: F401  read helpers, shared with other apps

CHUNK = 1 << 20


def load_json(path, default):
    """A JSON file's content, or default when it is missing or cannot be read (shown only, never written back)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def plain(path):
    r"""The path without the \\?\ prefix (for logs and recorded paths)."""
    p = os.fspath(path)
    if p.startswith(PREFIX + "UNC\\"):
        return "\\\\" + p[len(PREFIX) + 4:]
    return p[len(PREFIX):] if p.startswith(PREFIX) else p


def _replace(src, dst, tries=5):
    """os.replace, retried a few times: on Windows a reader can hold the target open for a moment."""
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.2)


def _tmp_name(path):
    d, name = os.path.split(lp(path))
    return os.path.join(d, f".{name}.{uuid.uuid4().hex[:8]}.tmp")


def write_atomic(path, data, bak=True):
    """Write bytes or text (utf-8) atomically; an existing file is kept as <name>.bak first (unless bak=False)."""
    path = lp(path)
    body = data.encode("utf-8") if isinstance(data, str) else data
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = _tmp_name(path)
    try:
        with open(tmp, "wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        if bak and os.path.exists(path):
            shutil.copyfile(path, path + ".bak")
        _replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


@contextlib.contextmanager
def lock(vault, name, stale=600):
    r"""Yields True while this process holds store\meta\<name>.lock, False if someone else holds a fresh one.
    A lock older than `stale` seconds is taken over. Only our own lock is removed on exit (checked by token).
    Long runs call touch(lock_path(vault, name)) now and then so their lock never looks stale."""
    path = lock_path(vault, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    token = f"{os.getpid()} {uuid.uuid4().hex}".encode()
    held = _try_lock(path, token)
    if not held:
        try:
            age = time.time() - os.stat(path).st_mtime
        except FileNotFoundError:
            age = stale + 1  # released meanwhile
        if age > stale:
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)
            held = _try_lock(path, token)
    try:
        yield held
    finally:
        if held:
            with contextlib.suppress(OSError):
                with open(path, "rb") as f:
                    mine = f.read() == token
                if mine:
                    os.remove(path)


def lock_path(vault, name):
    r"""The lock file for one kind of sweep, in store\meta\ (in long-path form)."""
    return lp(os.path.join(os.fspath(vault), "store", "meta", name + ".lock"))


def touch(path):
    """Refresh a lock file's mtime (a long sweep is still alive)."""
    with contextlib.suppress(OSError):
        os.utime(lp(path))


def _try_lock(path, token):
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as f:
        f.write(token)
    return True


def _is_prefix(old, new):
    """True when file `old` is an exact byte prefix of file `new` (compared in chunks)."""
    if os.path.getsize(old) > os.path.getsize(new):
        return False
    with open(old, "rb") as a, open(new, "rb") as b:
        while True:
            x = a.read(CHUNK)
            if not x:
                return True
            if b.read(len(x)) != x:
                return False


def _free_version_name(dst, now):
    """<stem>.<utc-ts>.jsonl next to dst that does not exist yet (-2, -3 ... when two land in the same second)."""
    stem, ext = os.path.splitext(dst)
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    cand, n = f"{stem}.{ts}{ext}", 2
    while os.path.exists(cand):
        cand, n = f"{stem}.{ts}-{n}{ext}", n + 1
    return cand


def copy_guarded(src, dst, now):
    """Copy src -> dst. Returns "skipped" (same size + mtime), "copied" (new, or dst is a byte prefix of src:
    append-only growth) or "versioned" (src shrank or was rewritten: the old copy is kept as <stem>.<utc-ts>.jsonl).
    Raises OSError (dst untouched) when the source cannot be read, e.g. it vanished mid-copy."""
    src, dst = lp(src), lp(dst)
    st = os.stat(src)
    try:
        dt = os.stat(dst)
        if dt.st_size == st.st_size and dt.st_mtime_ns == st.st_mtime_ns:
            return "skipped"
        exists = True
    except FileNotFoundError:
        exists = False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = _tmp_name(dst)
    try:
        with open(src, "rb") as f, open(tmp, "wb") as out:  # snapshot first: the source may still be growing
            shutil.copyfileobj(f, out, CHUNK)
            out.flush()
            os.fsync(out.fileno())
        status = "copied"
        if exists and not _is_prefix(dst, tmp):
            ver = _free_version_name(dst, now)
            vtmp = _tmp_name(ver)
            shutil.copy2(dst, vtmp)  # copy, not move: dst never disappears
            os.rename(vtmp, ver)
            status = "versioned"
        _replace(tmp, dst)
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
        return status
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
