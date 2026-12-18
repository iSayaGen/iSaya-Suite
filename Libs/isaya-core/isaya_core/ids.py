r"""Path comparison and the short id made from a path. Device-local: never store these across devices.

Which comparison is for what (the core has two rules; use the one that fits, never a third):
- `ids.path_key(p)`: case and slashes folded, nothing else (no resolve, no normpath). For paths as the apps list them:
  the keys of the comment store, file ids, a Later note's project in convert (`notes._same_folder` is path_key with a
  trailing separator ignored). A spelling with `..` or a trailing dot never equals a listed path, on purpose.
- `places._key(p)` / `places.is_inside(p, root)`: resolved (junctions and links followed), case folded, a trailing
  separator dropped. For "is this the same real folder, or inside it": lock paths, the data and backup folders, the old
  and the new place of a migrate, and setup's checks of where folders lie (`tools/setup.py` `key`/`inside` use these).

Outside the core: the Terminal's `server.preview_id` resolves the path first and then hashes it (a caller who wants
preview_id resolves first: `file_id(Path(p).resolve())`); its `notes.pins_get` lowercases the key instead.
"""
import hashlib
import os


def path_key(path):
    """How a path is compared on this device: only case and slashes are folded (os.path.normcase).

    `..`, trailing dots and `:stream` are left as they are on purpose, so such a spelling can never equal a
    listed path. abspath would strip trailing dots, and normpath would collapse `..`."""
    return os.path.normcase(str(path))


def file_id(path):
    """A stable short id (sha256 of path_key, 16 hex): the same spelling gets the same id on every run.

    It hashes what it is given and does not resolve (md's recipe)."""
    return hashlib.sha256(path_key(path).encode("utf-8", "surrogatepass")).hexdigest()[:16]
