r"""The path gate: the one check every path from outside passes before the app opens it.

`check(raw)` gives the real path of a regular local file, or raises GateError. `run.py --open` and `POST /api/open` use it.

1. Spelling first, before anything touches the disk: a full drive-letter path (`X:\...` or `X:/...`) and nothing Windows
   would read differently: no `\\` or `//` start (network, `\\?\`, `\\.\`), no `file:` URL, no `:` after the drive (alternate
   data streams), no part that ends in a dot or a space, no device name (CON, NUL, COM1 ... also with an extension), no NUL
   character, at most MAX_CHARS characters.
2. The drive is not a mapped network drive.
3. Links read on paper: from the drive root, each part that is a symbolic link or a junction has its target read with
   `os.readlink` (the target is never opened) and checked like steps 1 and 2, and the walk goes on in the target, so a chain
   of links is checked too (at most MAX_LINKS). A link to a network share or to a volume without a drive letter is refused
   before Windows would follow it.
4. Only then the disk: the real path (links followed) must exist, sit on a local drive letter, and be a regular file.

Why: a network path makes Windows contact that machine and send the user's login hash. The extension is not checked: any file
may be a database, and the adapter checks the file's header. Reasons are short words, and their text never names the path.
"""
import ntpath
import os
import re
import stat
import sys
from pathlib import Path

MAX_CHARS = 1024
MAX_LINKS = 16  # links followed on paper, in a chain or in one path; more counts as a loop
LINK_TAGS = (getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C), getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003))
DEVICE_PREFIX = re.compile(r"\\\\\?\\|\\\?\?\\")  # \\?\ or \??\ in front of a link's target
DRIVE_REMOTE = 4  # GetDriveTypeW: a mapped network drive
FULL = re.compile(r"[A-Za-z]:[\\/]")
SEPARATORS = re.compile(r"[\\/]")
DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
           *(f"{port}{n}" for port in ("COM", "LPT") for n in (*"0123456789", "\u00b9", "\u00b2", "\u00b3"))}

REASONS = {
    "empty": "No path was given.",
    "too_long": f"This path is longer than {MAX_CHARS} characters.",
    "bad_char": "This path has a NUL character in it.",
    "url": "This is a URL, not a file path.",
    "network": "This file is on a network path or drive. Only files on this computer's own drives can be opened.",
    "not_full": "This is not a full path. Give it with its drive letter, such as C:\\folder\\file.db.",
    "stream": "This path names a hidden data stream of a file (a ':' after the drive).",
    "trailing": "A part of this path ends in a dot or a space, which Windows would silently drop.",
    "device": "This path names a Windows device (such as CON or NUL), not a file.",
    "gone": "There is no file at this path.",
    "no_access": "Windows does not allow this app to read this file.",
    "unreadable": "This path cannot be read as a file name.",
    "not_file": "This path is a folder or something else, not a regular file.",
}


class GateError(Exception):
    """A refused path. `reason` is a short word from REASONS; str() is its sentence, which never contains the path."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(REASONS.get(reason, reason))


def drive_type(root):
    """GetDriveTypeW for a root such as 'C:\\'; None where there is no such call (not Windows)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        return ctypes.windll.kernel32.GetDriveTypeW(root)
    except (AttributeError, OSError):
        return None


def spelling(raw):
    """Step 1: the spelling alone, without touching the disk. Raises GateError."""
    if not isinstance(raw, str) or not raw.strip():
        raise GateError("empty")
    if len(raw) > MAX_CHARS:
        raise GateError("too_long")
    if "\0" in raw:
        raise GateError("bad_char")
    if raw[:5].lower() == "file:":
        raise GateError("url")
    if raw[:1] in "\\/" and raw[1:2] in ("\\", "/"):
        raise GateError("network")
    if not FULL.match(raw):
        raise GateError("not_full")
    if ":" in raw[2:]:
        raise GateError("stream")
    for part in SEPARATORS.split(raw[3:]):
        if not part:
            continue  # a doubled or trailing separator: Windows folds it, and a folder is refused later
        if part[-1] in ". ":
            raise GateError("trailing")
        if part.split(".")[0].rstrip(" ").upper() in DEVICES:
            raise GateError("device")


def _local_drive(path):
    """A path that starts with a drive letter that is not a network drive. Raises GateError("network")."""
    text = str(path)
    if not FULL.match(text) or drive_type(text[0].upper() + ":\\") == DRIVE_REMOTE:
        raise GateError("network")


def _link_target(path):
    """The target text of `path` when it is a symbolic link or a junction, read without opening the target. None when it is
    not a link; False when it cannot be looked at (missing, no access), which the real-path step then reports."""
    try:
        st = os.lstat(path)  # the entry itself: a link is not followed
    except (OSError, ValueError):
        return False
    if getattr(st, "st_reparse_tag", 0) not in LINK_TAGS and not stat.S_ISLNK(st.st_mode):
        return None  # a file, a folder, or another kind of reparse point (cloud files ...): resolve() handles those
    try:
        return os.readlink(path)
    except (OSError, ValueError):
        raise GateError("unreadable") from None


def _target(folder, text):
    """A link's target as a full drive-letter path, checked like steps 1 and 2. `folder` holds the link. Raises
    GateError("network") for a share, a device path or a volume without a drive letter."""
    prefix = DEVICE_PREFIX.match(text)
    if prefix:
        text = text[prefix.end():]  # \\?\C:\x is C:\x; \\?\UNC\..., \\?\Volume{...} have no drive letter left
        if not FULL.match(text):
            raise GateError("network")
    elif text[:1] in "\\/" and text[1:2] in ("\\", "/"):
        raise GateError("network")
    elif text[:1] in "\\/":
        text = folder[:2] + text  # rooted on the link's own drive
    elif re.match(r"[A-Za-z]:", text) and not FULL.match(text):
        raise GateError("unreadable")  # C:x (relative to a drive's current folder): not a target Windows makes
    elif not FULL.match(text):
        text = ntpath.join(folder, text)  # relative to the link's folder
    text = ntpath.normpath(text)
    spelling(text)  # the rules for a typed path hold for a target too: no data stream, device name or trailing dot
    _local_drive(text)
    return text


def _parts(text):
    return text[:3], [p for p in SEPARATORS.split(text[3:]) if p]


def links(raw):
    """Step 3: walks `raw` from its drive root and checks every link's target before anything follows it. A target takes
    the place of the path up to its link, so a chain is walked the same way. Raises GateError."""
    folder, parts = _parts(raw)
    hops = i = 0
    while i < len(parts):
        here = ntpath.join(folder, parts[i])
        target = _link_target(here)
        if target is False:
            return  # nothing below a part that cannot be looked at is followed by anyone
        if target is None:
            folder, i = here, i + 1
            continue
        hops += 1
        if hops > MAX_LINKS:
            raise GateError("unreadable")
        folder, rest = _parts(_target(folder, target))
        parts, i = rest + parts[i + 1:], 0


def check(raw):
    """The real path of the regular local file `raw` names. Raises GateError."""
    spelling(raw)
    _local_drive(raw)
    links(raw)
    real =_disk(lambda: Path(raw).resolve(strict=True))
    _local_drive(real)  # a link may lead to a network share or a volume without a drive letter
    if not stat.S_ISREG(_disk(lambda: os.stat(real)).st_mode):
        raise GateError("not_file")
    return real


def _disk(call):
    """One step on the disk, its errors as reasons."""
    try:
        return call()
    except (FileNotFoundError, NotADirectoryError):
        raise GateError("gone") from None
    except PermissionError:
        raise GateError("no_access") from None
    except (OSError, ValueError, RuntimeError):  # a name Windows does not allow (such as one with ? or *), a link loop
        raise GateError("unreadable") from None
