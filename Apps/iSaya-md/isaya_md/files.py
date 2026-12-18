"""Reading and saving one file, byte for byte.

Line endings stay in the text exactly as on disk. A BOM leaves the text on read and comes back on save, decided by the
bytes on disk at that moment, never by the client. A save is conditional on the hash the client read (decision 0008), and
every fact it depends on is read from disk under a per-file lock. The file is replaced in one step, so a failed save
leaves it untouched.

Other programs do not take our lock, so the hash is checked again right before each replace, which leaves only a tiny gap.
"""
import hashlib
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path

from isaya_core.ids import path_key as key

BOM = b"\xef\xbb\xbf"
REPLACE_TRIES = 6
RETRY_WAIT = 0.1  # seconds, a little longer after each try: virus scanners and indexers hold files for a moment
COPY_TRIES = 1000  # copies of one file in one second, before a copy gives up

_locks = {}
_locks_guard = threading.Lock()


class Answer(Exception):
    """A refusal the client should see: an HTTP status and a JSON body."""

    def __init__(self, code, error, reason="", **extra):
        super().__init__(error)
        self.code = code
        self.body = {"error": error, **({"reason": reason} if reason else {}), **extra}


def digest(raw):
    """SHA-256 of the file's bytes, to tell whether it changed since it was read."""
    return hashlib.sha256(raw).hexdigest()


def line_endings(raw):
    """lf, crlf, mixed or none. A lone CR counts as mixed: there is no name for it, and it should not look clean."""
    crlf = raw.count(b"\r\n")
    lf, cr = raw.count(b"\n") - crlf, raw.count(b"\r") - crlf
    if cr or (crlf and lf):
        return "mixed"
    return "crlf" if crlf else "lf" if lf else "none"


def decode(raw):
    """(text, encoding). Text that is not valid UTF-8 is decoded with replacement characters, for reading only."""
    has_bom = raw.startswith(BOM)
    try:
        return raw[3:].decode("utf-8") if has_bom else raw.decode("utf-8"), "utf-8-bom" if has_bom else "utf-8"
    except UnicodeDecodeError:
        return raw.decode("utf-8", "replace"), "other"


def is_readonly(real, encoding):
    """True when the page must not offer editing: an unknown encoding, or no write access."""
    return encoding == "other" or not os.access(real, os.W_OK)


def _load(real):
    """(bytes, stat) of a file that was allowed."""
    try:
        with open(real, "rb") as f:
            return f.read(), os.fstat(f.fileno())
    except FileNotFoundError:
        raise Answer(404, "gone", "This file no longer exists.") from None
    except PermissionError:
        raise Answer(423, "locked", "Another program is holding this file.") from None
    except OSError as e:
        raise Answer(500, "unreadable", f"This file cannot be read ({e.__class__.__name__}).") from None


def read(real, max_bytes):
    """Read a file in whole; raises Answer 413 when it is `max_bytes` or larger."""
    try:
        if os.stat(real).st_size >= max_bytes:
            raise Answer(413, "too_large", "This file is too large to open.")
    except OSError:
        pass  # _load gives the right answer
    raw, st = _load(real)
    text, encoding = decode(raw)
    return {"text": text, "hash": digest(raw), "mtime_ns": st.st_mtime_ns, "size": st.st_size, "encoding": encoding,
            "eol": line_endings(raw), "readonly": is_readonly(real, encoding)}


def stat(real):
    """Size and modified time of a file; raises Answer 404 when it is gone."""
    try:
        st = os.stat(real)
    except FileNotFoundError:
        raise Answer(404, "gone", "This file no longer exists.") from None
    except OSError as e:
        raise Answer(500, "unreadable", f"This file cannot be read ({e.__class__.__name__}).") from None
    return {"mtime_ns": st.st_mtime_ns, "size": st.st_size}


def _lock_for(real):
    with _locks_guard:
        return _locks.setdefault(key(real), threading.Lock())


def _conflict(found):
    return Answer(409, "conflict", "The file changed on disk.", hash=found)


def _on_disk(real):
    """(bytes, hash) on disk now; (None, None) when the file is gone."""
    try:
        raw = _load(real)[0]
    except Answer as e:
        if e.code == 404:
            return None, None
        raise
    return raw, digest(raw)


def _temp_file(real, data):
    """A new temp file with this content, next to the target so the replace stays on one drive. Not named .md, so a walk
    never lists it."""
    try:
        fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=".isaya-md-", suffix=".tmp")
    except PermissionError:
        raise Answer(423, "locked", "This folder does not allow a new file right now.") from None
    except OSError as e:
        raise Answer(500, "write_failed", f"The file could not be saved ({e.__class__.__name__}).") from None
    tmp = Path(tmp)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        shutil.copymode(real, tmp)
    except OSError as e:
        _remove(tmp)
        raise Answer(500, "write_failed", f"The file could not be saved ({e.__class__.__name__}).") from None
    return tmp


def _remove(tmp):
    try:
        os.unlink(tmp)
    except OSError:
        pass


def _replace(real, tmp, base_hash):
    """Puts the temp file in place of the file, if the file is still the version the client read."""
    for attempt in range(REPLACE_TRIES):
        if attempt:
            time.sleep(RETRY_WAIT * attempt)
        try:
            found = _on_disk(real)[1]
            if found != base_hash:
                raise _conflict(found)
            os.replace(tmp, real)
            return
        except PermissionError:
            continue
        except Answer as e:
            if e.code != 423:
                raise
        except OSError as e:
            raise Answer(500, "write_failed", f"The file could not be saved ({e.__class__.__name__}).") from None
    raise Answer(423, "locked", "Another program is holding this file. Close it and save again.")


def save(real, text, base_hash, max_bytes):
    """Writes text over an existing file if it is still the version with base_hash. `real` is the resolved path, so a
    link stays a link and its target is what changes. Raises Answer; the file is unchanged unless this returns."""
    with _lock_for(real):
        raw, found = _on_disk(real)
        if found != base_hash:
            raise _conflict(found)
        _, encoding = decode(raw)
        if is_readonly(real, encoding):
            raise Answer(422, "readonly", "This file is read-only or not valid UTF-8, so it cannot be saved here.")
        try:
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            raise Answer(400, "bad_text", "The text has characters that cannot be written as UTF-8.") from None
        if encoding == "utf-8-bom":
            data = BOM + data
        if len(data) >= max_bytes:  # the walk leaves out a file this big, so it would vanish from the list
            raise Answer(413, "too_large", "This text is too large to save.")
        tmp = _temp_file(real, data)
        try:
            try:
                made = os.stat(tmp).st_mtime_ns  # a rename keeps it, so it is the saved file's time if the stat below fails
            except OSError:
                made = time.time_ns()
            _replace(real, tmp, base_hash)
        finally:
            _remove(tmp)
        try:
            st = os.stat(real)
            return {"hash": digest(data), "mtime_ns": st.st_mtime_ns, "size": st.st_size}
        except OSError:  # a scanner holds the file for a moment: the save worked, so it is not reported as failed
            return {"hash": digest(data), "mtime_ns": made, "size": len(data)}


def _new_copy(folder, name, raw):
    """A new file in `folder` with these bytes, named after this moment and `name`. Never replaces a file that is there."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for n in range(1, COPY_TRIES + 1):
        copy = folder / (f"{stamp}-{name}" if n == 1 else f"{stamp}-{n}-{name}")
        try:
            f = open(copy, "xb")
        except FileExistsError:
            continue
        try:
            with f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            _remove(copy)
            raise
        return copy
    raise OSError("no free name")


def keep_copy(real, folder):
    """Writes the bytes on disk to a new file in `folder`, and answers their hash and where they went. A person keeps their own
    version over one that changed on disk, so that version must survive the save that follows. The file itself is not touched."""
    with _lock_for(real):
        raw, found = _on_disk(real)
    if raw is None:
        raise Answer(404, "gone", "This file no longer exists.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        copy = _new_copy(folder, real.name, raw)
    except OSError as e:
        raise Answer(500, "write_failed", f"The copy could not be written ({e.__class__.__name__}).") from None
    return {"hash": found, "copy": str(copy)}
