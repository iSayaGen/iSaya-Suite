"""The "All files" walk rules: which project folders may be walked and which files in them are listed.

Shared by iSaya apps, so every app shows the same files and keeps the same safety rules. The folders the rules
refuse (the Terminal's data and cache, Claude's folders, temp) come in as a `places.Folders` value.
Nothing is read or written at import.

    folders = places.terminal_folders()
    roots = walk.project_roots(projects, hist, folders)   # projects: rows with "name" and "paths" (or a single "path")
    files = walk.list_files(roots, hist, folders, exts={".md"})
"""
import os
from pathlib import Path

from .places import RealPaths, _key, _under, inside

VIEW_EXT = {".html", ".htm", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".md"}
OPEN_ONLY_EXT = {".db", ".sqlite", ".sqlite3", ".db3"}  # listed so an app can open them; never previewed or served
SIDECARS = ("-wal", "-shm", "-journal")  # SQLite's files next to a database: never listed
NOT_DATABASES = {"thumbs.db", "ehthumbs.db", "ehthumbs_vista.db"}  # Windows picture caches named .db: not SQLite, never listed
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "site-packages", "dist", "build", "app-profile", "app-profile-zen",
             "thumb-profile", "thumbs"}  # thumbnail maker's Chrome profile (app icons) and its picture cache
MAX_FILES = 1500  # files listed at most, over all project folders
MAX_BYTES = 15_000_000  # a file this big or bigger is left out
MAX_DEPTH = 6  # folders below a project folder


def _keys(paths):
    """The comparing keys of these folders; one that is not set or cannot be looked up is left out (nothing lies in it)."""
    out = []
    for p in paths:
        try:
            if p:
                out.append(_key(p))
        except Exception:
            pass
    return out


def refused_folders(hist, folders):
    """What walkable compares with, looked up on disk once: home, folders nothing may lie in, folders nothing may contain either."""
    own = _keys((folders.claude, folders.claude_app, folders.data, folders.cache))
    return Path.home().resolve(), _keys([hist, *folders.temp_roots]) + own, own


def walkable(r, hist, folders, refused=None):
    """A project folder "All files" may walk: it exists, is at least three folders deep, is not hidden, not a folder
    right inside home (Documents, Downloads, AppData...), not inside or around Claude's folders or iSaya's own data,
    and not inside the vault or the system temp folder (a vault inside a project is skipped by the walk itself).
    Every path of a project counts (a project can have several). `refused`: refused_folders' answer, to ask for many folders."""
    try:
        r = Path(r).resolve()
        if not r.is_dir():
            return False
    except OSError:
        return False
    home, outer, own = refused or refused_folders(hist, folders)
    if len(r.parts) <= 3 or r.name.startswith(".") or r.parent == home:
        return False
    k = os.path.normcase(str(r)).lower().rstrip("\\/")  # places._key, r is resolved already
    return not any(_under(k, x) for x in outer) and not any(_under(x, k) for x in own)


def project_roots(projects, hist, folders):
    """{folder: project name} for every walkable path of these projects. A folder shared by two projects stays with the first."""
    roots, refused = {}, refused_folders(hist, folders)
    for p in projects:
        for r in p.get("paths") or ([p["path"]] if p.get("path") else []):
            if walkable(r, hist, folders, refused):
                roots.setdefault(str(Path(r)), p["name"])
    return roots


def list_files(roots, hist, folders, exts=VIEW_EXT, limit=MAX_FILES, max_bytes=MAX_BYTES):
    """Every listed file in these folders, as rows {"path", "ts", "root", "project"} (hidden folders, dependencies and
    browser profiles skipped, nothing from the vault, no database sidecar). The limit is checked after each folder, so a
    big folder may pass it. A file of max_bytes or more is left out; max_bytes=None lists every size (open-only files)."""
    return list_kinds(roots, hist, folders, [(exts, limit, max_bytes)])[0]


def list_kinds(roots, hist, folders, kinds):
    """list_files for several kinds of files in one pass over the folders: kinds = [(exts, limit, max_bytes), ...] -> one list
    per kind, each the same as list_files would give for it alone."""
    # the previews inbox in the data folder; its subfolders are per project
    previews = (Path(folders.data) / "previews",) if folders.data else ()
    found = [[] for _ in kinds]

    def full(i):
        return len(found[i]) > kinds[i][1]
    in_vault = inside(hist, RealPaths()) if hist else (lambda p: False)
    for root, name in roots.items():
        wanted = [i for i in range(len(kinds)) if not full(i)]
        if not wanted:
            break
        base_depth = len(Path(root).parts)
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in SKIP_DIRS and len(Path(d).parts) - base_depth < MAX_DEPTH
                       and not in_vault(Path(d) / x)]
            if Path(d) in previews:
                dirs[:] = []
            for n in names:
                f = Path(d) / n
                ext = f.suffix.lower()
                mine = [i for i in wanted if ext in kinds[i][0]]
                if mine and not n.lower().endswith(SIDECARS) and n.lower() not in NOT_DATABASES:
                    try:
                        st = f.stat()
                    except OSError:
                        continue
                    for i in mine:
                        if kinds[i][2] is None or st.st_size < kinds[i][2]:
                            found[i].append({"path": str(f), "ts": st.st_mtime, "root": root, "project": name})
            wanted = [i for i in wanted if not full(i)]
            if not wanted:
                break
    return [[f for f in files if not in_vault(f["path"])] for files in found]  # a link inside a project can point into the vault
