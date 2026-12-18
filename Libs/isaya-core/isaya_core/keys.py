r"""Device-neutral keys: how the core names a file or folder in the shared data folder, so the data works on every device.

    neutral(path)   "<label>:<relative path>" for a path inside a root (the deepest root wins), else "local:<device>:<path>"
    local(key)      the path on this device, or None (a "local:" key of another device, an unknown label, a bad key)
    fold(key)       the form keys are compared in (case folded on Windows): stores key their entries with it
    roots()         {label: folder}: "home" (the iSaya folder) plus the "roots" table of device.json
    home()          the iSaya folder: $ISAYA_ROOT, else "home" in device.json (written by setup), else None

Format of a key (formats/keys.md):
- `<label>:<relative path>`: label = a name from roots() (at least two characters, so a drive letter never looks like one);
  the relative path uses "/" and is "" for the root itself. It never holds "." or ".." parts, nor a part with ":".
- `local:<device>:<path>`: a path in no root, valid on one device only; device = this computer's name.

Rules:
- Paths are never resolved (no links followed, no 8.3 names expanded): a path is compared as written, case and slashes folded
  (`ids.path_key`), the same rule the apps compare listed files with. So neutral() of a listed path and local() of its key
  give back the same path_key.
- Only the core converts. Apps hand the core local paths and get local paths back.
- `home` is never stored in the data. Under pytest it is only $ISAYA_ROOT (else there is no home root).
- Nothing is read or written at import; roots() reads device.json at call time (settings.roots()).
"""
import os
import platform
import re
from pathlib import Path

from . import ids, places, settings

HOME = "home"
LOCAL = "local"
LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_-]+", re.ASCII)  # two or more: "C:" is a drive, never a label
KEY = re.compile(r"([A-Za-z][A-Za-z0-9_-]+):(.*)", re.ASCII | re.DOTALL)


def home():
    """The iSaya folder (a Path), or None. $ISAYA_ROOT wins, else "home" in device.json; under pytest only $ISAYA_ROOT.
    Never taken from the core's own place: the core lives in a code repo, the keyed files in the private folder."""
    override = places._env("ISAYA_ROOT")
    if override is not None:
        return places._absolute(override, "ISAYA_ROOT")
    if places._under_pytest():
        return None
    return settings.home_root()


def device():
    """This computer's name, as used in a "local:" key. Never holds ":"."""
    name = platform.node() or os.environ.get("COMPUTERNAME", "") or "device"
    return name.replace(":", "-")


def roots():
    """{label: Path} of every root on this device: home (when known) and device.json's "roots"."""
    found = dict(settings.roots())
    h = home()
    if h is not None:
        found[HOME] = h
    return found


def fold(key):
    """The form two keys are compared in: case folded on Windows, as path_key folds paths."""
    return key.lower() if os.name == "nt" else key


def is_key(text):
    """True when text is already a key (a label of two or more characters before the first colon)."""
    return isinstance(text, str) and KEY.fullmatch(text) is not None


def _inside(path, root):
    """The part of `path` below `root` ("" for root itself) as written, or None. Compared by path_key, never resolved."""
    p, r = ids.path_key(path), ids.path_key(root).rstrip("\\/")
    if len(p) != len(str(path)) or len(r) != len(str(root).rstrip("\\/")):
        return None  # case folding changed the length (a rare letter): no safe cut, so no root holds it
    if p == r:
        return ""
    sep = p[len(r):len(r) + 1]
    if p.startswith(r) and sep in ("\\", "/") and len(p) > len(r) + 1:
        return str(path)[len(r) + 1:]
    return None


def _clean_rel(rel):
    """rel with "/" between its parts, or None when a part is empty, "." or "..", or holds ":" (a drive such as "C:", or a
    stream such as "a.md:x", would take the joined path out of its root)."""
    parts = re.split(r"[\\/]", rel)
    if any(x in (".", "..") or ":" in x for x in parts) or "" in parts:
        return None
    return "/".join(parts)


def neutral(path, table=None):
    """The neutral key of a local path. An existing key is returned as it is. `table`: roots() (a seam for callers that
    convert many paths at once). A relative path raises ValueError (it would depend on the current folder)."""
    text = os.fspath(path)
    if is_key(text):
        return text
    if not os.path.isabs(text):
        raise ValueError(f"a key needs an absolute path, got {text!r}")
    best, best_len = None, -1
    for label, root in (roots() if table is None else table).items():
        rel = _inside(text, root)
        if rel is None:
            continue
        rel = _clean_rel(rel) if rel else ""
        if rel is None:
            continue
        n = len(ids.path_key(root).rstrip("\\/"))
        if n > best_len:
            best, best_len = f"{label}:{rel}", n
    return best if best is not None else f"{LOCAL}:{device()}:{text}"


def local(key, table=None):
    """The local path (a Path) of a key on this device, or None when it has none here."""
    if not isinstance(key, str):
        return None
    m = KEY.fullmatch(key)
    if m is None:
        return None
    label, rest = m.group(1), m.group(2)
    if label == LOCAL:
        dev, sep, path = rest.partition(":")
        if not sep or dev.lower() != device().lower() or not os.path.isabs(path):
            return None
        return Path(path)
    table = roots() if table is None else table
    root = table.get(label)
    if root is None:  # a label is the same in any case (settings.roots refuses two that differ only in case)
        root = next((v for k, v in table.items() if k.lower() == label.lower()), None)
    if root is None:
        return None
    if rest == "":
        return Path(root)
    rel = _clean_rel(rest) if "\\" not in rest else None
    if rel is None:
        return None
    base = Path(root)
    path = Path(base, *rel.split("/"))
    return path if path.parts[:len(base.parts)] == base.parts else None  # still below its root (as written, never resolved)
