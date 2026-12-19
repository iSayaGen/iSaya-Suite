"""The files the dashboard listed last, kept for the next start: `CACHE\\lastfiles.json` (disposable, this device only).

After a start the fresh lists take seconds (the whole event log, a walk of every project folder). Until they are there the page
shows these rows. The file is only a hint: load() drops every row that would not be listed today, and /file checks a file again
before it is served (server.viewable).

    save(path, files, previews)      files: the "All files" rows; previews: the newest row of each session preview
    load(path, hist, folders, inbox) -> {"files": [...], "previews": [...]}, empty lists when there is nothing to use
"""
import json
import os
import re

from isaya_core import walk
from isaya_core.places import RealPaths, inside

from . import vaultlib

VERSION = 1
KEYS = ("preview", "ts", "cwd", "project", "pid", "src")
PID = re.compile(r"[0-9a-f]{16}")
TYPES = walk.VIEW_EXT | walk.OPEN_ONLY_EXT
_saved = {}  # path -> the text written last: an unchanged list is not written again


def save(path, files, previews):
    """Writes the rows (only the fields the page needs). True when the file was written."""
    def slim(rows):
        return [{k: r[k] for k in KEYS if k in r} for r in rows]
    text = json.dumps({"version": VERSION, "files": slim(files), "previews": slim(previews)}, ensure_ascii=False)
    if _saved.get(str(path)) == text:
        return False
    vaultlib.write_atomic(path, text, bak=False)
    _saved[str(path)] = text
    return True


def _row(r):
    """True for a row of the right shape. Nothing is looked up on disk."""
    if not isinstance(r, dict) or not all(isinstance(r.get(k), str) for k in ("preview", "cwd", "pid")):
        return False
    src = r.get("src")
    return (os.path.isabs(r["preview"]) and bool(PID.fullmatch(r["pid"])) and type(r.get("ts")) in (int, float)
            and os.path.splitext(r["preview"])[1].lower() in TYPES and isinstance(r.get("project", ""), str)
            and (src is None or isinstance(src, dict) and all(isinstance(src.get(k), str) for k in ("project", "where"))))


def load(path, hist, folders, inbox):
    """The saved rows that still count: the file exists, lies outside the vault, and an "All files" row still lies in a folder
    that may be walked (or in the previews inbox)."""
    got = vaultlib.load_json(path, {})
    if not isinstance(got, dict) or got.get("version") != VERSION:
        return {"files": [], "previews": []}
    hidden = inside(hist, RealPaths()) if hist else (lambda p: False)
    in_inbox = inside(inbox, RealPaths())
    refused = walk.refused_folders(hist, folders)
    roots = {}  # project folder -> (may be walked, "is this path in it")

    def allowed(r):
        root = r["cwd"]
        if root not in roots:
            roots[root] = walk.walkable(root, hist, folders, refused) and inside(root, RealPaths())
        return bool(roots[root] and roots[root](r["preview"])) or in_inbox(r["preview"])

    def rows(name, ok=lambda r: True):
        found = got.get(name)
        return [{k: r[k] for k in KEYS if k in r} for r in (found if isinstance(found, list) else [])
                if _row(r) and os.path.isfile(vaultlib.lp(r["preview"])) and not hidden(r["preview"]) and ok(r)]
    return {"files": rows("files", allowed), "previews": rows("previews")}
