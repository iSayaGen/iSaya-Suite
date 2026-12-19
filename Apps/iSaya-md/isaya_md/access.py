"""Who may touch what. Every read, save and stat goes through check(); images go through check_asset().

A file is allowed only if the path it is asked by is exactly a listed path, and the place it really lives (links and
junctions followed) is still inside a walked root, outside the vault, and not in a folder the walk would skip. The one exception is a
file that is listed by itself (elsewhere.py): exactly that file is allowed, never its folder.

Refused always gives the same answer, whether or not the file exists. Callers use the listed row and the returned real
path, never the string they were sent.
"""
import ntpath
import os
import re
import stat
from pathlib import Path

from isaya_core.ids import path_key as key

MD = {".md"}
ASSET_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
               ".svg": "image/svg+xml"}  # svg only as an <img>: server.py checks Sec-Fetch-Dest and sends a sandbox CSP (0023)
SEPARATOR = re.compile(r"[\\/]")


class Refused(Exception):
    """A path that is not allowed: always the same answer, whether or not the file exists."""
    pass


def inside(k, root):
    """True if path key `k` is `root` or lies under it (both isaya_core.ids.path_key). Strings only: nothing is resolved."""
    return k == root or k.startswith(root + os.sep) or k.startswith(root + "/")


def safe_place(path, snapshot, suffixes):
    """True if this place fits the walk rules: right kind of file, inside a walked root, not in the vault, no hidden or
    skipped folder on the way. Works on strings only, so it can run before a path is touched on disk."""
    k = key(path)
    if os.path.splitext(k)[1].lower() not in suffixes or any(inside(k, v) for v in snapshot.vault_keys):
        return False
    if k in snapshot.single_keys:  # listed by itself (elsewhere.py): that file, and nothing beside it
        return True
    for root in snapshot.root_keys:
        if inside(k, root):
            folders = SEPARATOR.split(k[len(root):].strip("\\/"))[:-1]
            if not any(x.startswith(".") or x in snapshot.skip_dirs for x in folders):
                return True
    return False


def _real(path):
    try:
        return Path(path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise Refused from None


def check(index, raw):
    """(listed row, real path) for a path given by a client; raises Refused. A path that is not listed gets one refresh
    of the list first, because the file may be new."""
    if not isinstance(raw, str) or not raw or "\0" in raw:
        raise Refused
    snapshot = index.current()
    row = snapshot.by_key.get(key(raw))
    if row is None:
        snapshot = index.after_miss()
        row = snapshot.by_key.get(key(raw))
    if row is None:
        raise Refused
    real = _real(row["path"])
    if not safe_place(real, snapshot, MD):
        raise Refused
    return row, real


def check_asset(index, raw, max_bytes):
    """The real path of an image for the read view; raises Refused. Images are not in the file list, so the spelling is
    checked first: no stream, no trailing dot or space, and inside a root as written, before anything touches the disk
    (a network path would otherwise make Windows contact that machine)."""
    if not isinstance(raw, str) or not raw or "\0" in raw or ":" in ntpath.splitdrive(raw)[1] or raw[-1] in ". ":
        raise Refused
    if not os.path.isabs(raw):
        raise Refused
    snapshot = index.current()
    if not safe_place(os.path.normpath(raw), snapshot, ASSET_TYPES):
        raise Refused
    real = _real(raw)
    if not safe_place(real, snapshot, ASSET_TYPES):
        raise Refused
    try:
        st = os.stat(real)
    except OSError:
        raise Refused from None
    if not stat.S_ISREG(st.st_mode) or st.st_size >= max_bytes:
        raise Refused
    return real
