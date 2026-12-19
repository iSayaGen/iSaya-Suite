"""The file list: which Markdown files exist, where they come from, and what is in them.

Built from the files every time, so it can always be thrown away (decision 0001). Parsed data is cached in memory only,
per file by (mtime_ns, size). The disk is walked at most every REWALK_SECONDS, or sooner when a client asks for a path that
is not listed (at most every MISS_SECONDS). `rev` goes up when anything changed.
A Snapshot is never changed after it is published, so threads can use one without a lock.
"""
import json
import os
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import access, classify, elsewhere, links, markdown
from .ignored import Ignored, repo_top
from isaya_core.ids import file_id, path_key as key
from isaya_core.places import PlacesError, RealPaths, data_folder, is_inside
from .terminal import Projects

REWALK_SECONDS = 3.0
MISS_SECONDS = 1.0  # a path that is not listed may force a walk this often, so polling a deleted file stays cheap
EXTS = {".md"}
SHEETS = "Cheat sheets"  # the place name of the files iSaya Terminal keeps in the shared data folder
CODE_DEPTH = 3  # folder levels below the Code folder looked at for a repo (Code\<suite>\<repo> is level 2)


def code_roots(code_root, skip_dirs):
    """The folders walked for the Code section: every git repo up to CODE_DEPTH levels below the Code folder (not looked
    into below its .git), and each folder right inside the Code folder that holds no repo at all. Hidden folders and the
    walk's skipped folders are passed over. The Code folder itself is never a root (it may sit right inside home)."""
    def usable(d):
        return not d.name.startswith(".") and d.name not in skip_dirs and d.is_dir()

    def kids(d):
        try:
            return sorted((k for k in d.iterdir() if usable(k)), key=lambda k: k.name.lower())
        except OSError:
            return []

    def repos(d, depth):
        if (d / ".git").exists():
            return [d]
        return [] if depth >= CODE_DEPTH else [r for k in kids(d) for r in repos(k, depth + 1)]
    return [r for child in kids(Path(code_root)) for r in (repos(child, 1) or [child])]


def cheat_sheets():
    """The folder with iSaya Terminal's cheat sheets (one per agent), in the shared data folder, or None while there is none."""
    try:
        folder = data_folder() / "harness"
        return folder if folder.is_dir() else None
    except (PlacesError, OSError):
        return None


@dataclass(frozen=True)
class Snapshot:
    """One immutable view of all files (rows, lookup by key, sources); rebuilt, never edited."""
    rev: int = 0
    files: tuple = ()
    by_key: dict = field(default_factory=dict)  # key(path) -> row
    sources: tuple = ()
    root_keys: tuple = ()  # every walked root, as written and as resolved
    single_keys: frozenset = frozenset()  # files listed by themselves, without their folder (elsewhere.py)
    vault_keys: tuple = ()
    skip_dirs: frozenset = frozenset()
    projects: Projects = Projects("unknown")
    truncated: bool = False  # the walk stopped at its file limit
    reasons: tuple = ()


def _unparsed(stem):
    return {"props": {}, "title": stem, "headings": [], "links": [], "mentions": [], "hidden": False}


def _keys(path):
    """A folder as written and as it really is. Comparing against both also works before a path is resolved."""
    return {key(os.path.normpath(path)), key(Path(path).resolve())}


class Index:
    """Builds and refreshes the Snapshot of every file from the configured sources."""
    def __init__(self, settings, terminal, clock=time.monotonic, touched=lambda: ()):
        self.settings = settings
        self.touched = touched  # the Markdown files agents wrote, wherever they are
        self.terminal = terminal
        self._clock = clock
        self._lock = threading.Lock()
        self._cache = {}  # key -> ((mtime_ns, size), parsed)
        self._snapshot = None
        self._signature = None
        self._walked = 0.0
        self._missed = float("-inf")
        self._rev = 0
        self._ignored = Ignored()

    def current(self):
        """The newest list, walking the disk first if the last walk is old enough."""
        with self._lock:
            if self._snapshot is None or self._clock() - self._walked >= REWALK_SECONDS:
                self._refresh()
                self._walked = self._clock()
            return self._snapshot

    def after_miss(self):
        """The list after a path was not found in it: walks now even if the list is young, because the file may be new."""
        with self._lock:
            if self._clock() - self._missed >= MISS_SECONDS:
                self._refresh()
                self._walked = self._missed = self._clock()
            return self._snapshot

    def refresh_now(self):
        """The list after walking the disk right now, whatever its age: for a file this app has just made."""
        with self._lock:
            self._refresh()
            self._walked = self._missed = self._clock()
            return self._snapshot

    def _refresh(self):
        try:
            self._snapshot = self._build()
        except Exception as e:  # keep the last good list: an unexpected walk error must not empty the app
            why = f"The file list could not be rebuilt ({e.__class__.__name__}: {e})."[:300]
            self._snapshot = replace(self._snapshot or Snapshot(), reasons=(why,))

    def _publish(self, snapshot, stamps=()):
        """The snapshot with its rev, which only moves when something a client can see changed."""
        signature = json.dumps([list(stamps), snapshot.sources, snapshot.projects.state, snapshot.projects.reason, snapshot.truncated], default=str)
        if signature != self._signature:
            self._signature = signature
            self._rev += 1
        return replace(snapshot, rev=self._rev)

    def _walk_all(self, projects):
        """(listed rows, sources, walked roots, files listed by themselves, truncated). Each row: the walk's fields plus source."""
        walk, folders, hist = self.terminal.core.walk, self.terminal.folders(), projects.hist
        limit = walk.MAX_FILES
        roots = walk.project_roots(projects.rows, hist, folders)
        rows = [{**r, "source": "project"} for r in walk.list_files(roots, hist, folders, exts=EXTS)]
        truncated = len(rows) > limit
        names = {}
        for root, name in roots.items():
            names.setdefault(name, []).append(root)
        sources = [{"source": "project", "name": n, "roots": r} for n, r in names.items()]
        walked = list(roots)
        sheets = cheat_sheets()
        if sheets is not None and walk.walkable(sheets, hist, folders):
            rows += [{**r, "source": "project", "other": True} for r in walk.list_files({str(sheets): SHEETS}, hist, folders, exts=EXTS)]
            sources.append({"source": "project", "name": SHEETS, "roots": [str(sheets)], "other": True})
            walked.append(str(sheets))
        for kind, folder in (("workbench", self.settings.workbench), ("library", self.settings.library)):
            if folder is None:
                continue
            entry = {"source": kind, "name": kind.title(), "roots": [str(folder)]}
            sources.append(entry)
            if not folder.is_dir():
                entry["missing"] = True
            elif not walk.walkable(folder, hist, folders):
                entry["refused"] = True  # it exists, but the walk rules do not allow it
            else:
                found = walk.list_files({str(folder): kind.title()}, hist, folders, exts=EXTS)
                truncated = truncated or len(found) > limit
                rows += [{**r, "source": kind, "project": None} for r in found]
                walked.append(str(folder))
        code = self.settings.code_root
        if code is not None:  # the Code folder: every repo in it, registered or not, with its own file limit
            entry = {"source": "code", "name": "Code", "folder": str(code), "roots": []}  # roots: the repos and folders walked
            sources.append(entry)
            if not code.is_dir():
                entry["missing"] = True
            else:
                tops = [str(r) for r in code_roots(code, walk.SKIP_DIRS) if walk.walkable(r, hist, folders)]
                found = walk.list_files({r: "Code" for r in tops}, hist, folders, exts=EXTS)
                truncated = truncated or len(found) > limit
                rows += [{**r, "source": "code", "project": None} for r in found]
                walked += tops
                entry["roots"] = tops
        singles = self._elsewhere(walk, folders, hist, rows, sources, walked)
        return rows, sources, walked, singles, truncated

    def _elsewhere(self, walk, folders, hist, rows, sources, walked):
        """Adds the section "Other folders" (elsewhere.py) to rows, sources and walked. Returns the files listed by themselves."""
        roots = {k for r in walked for k in _keys(r)}
        singles = []
        for p in elsewhere.places(self.touched(), folders, hist, lambda k: any(access.inside(k, r) for r in roots), walk.SKIP_DIRS):
            if p.files:
                found = [{"path": f, "root": p.root, "project": p.name} for f in p.files]
                singles += p.files
            else:
                found = walk.list_files({p.root: p.name}, hist, folders, exts=EXTS)
                walked.append(p.root)
            rows += [{**r, "source": "project", "other": True} for r in found]
            sources.append({"source": "project", "name": p.name, "roots": [p.root], "other": True})
        return singles

    @staticmethod
    def _unique(rows):
        """One row per file. A project keeps its files; between equals the deepest root wins."""
        chosen = {}
        for row in rows:
            k = key(row["path"])
            old = chosen.get(k)
            same_rank = old and (old["source"] == "project") == (row["source"] == "project")
            if old is None or same_rank and len(row["root"]) > len(old["root"]):  # projects come first, so they keep theirs
                chosen[k] = row
        return chosen

    def _parsed(self, k, row, st, stem):
        """The cached facts of this file, read again only when its mtime or size changed. A file that cannot be read is
        listed with `unreadable` and tried again next time."""
        sig = (st.st_mtime_ns, st.st_size)
        hit = self._cache.get(k)
        if hit and hit[0] == sig:
            return hit[1]
        try:
            with open(row["path"], "rb") as f:
                raw = f.read()
        except OSError:
            return {**_unparsed(stem), "unreadable": True}
        parsed = markdown.parse(raw.removeprefix(b"\xef\xbb\xbf").decode("utf-8", "replace"), stem)
        self._cache[k] = (sig, parsed)
        return parsed

    def _row(self, k, row, st, wheres):
        path, root = row["path"], row["root"]
        name = os.path.basename(path)
        rel = os.path.relpath(path, root).replace("\\", "/")
        stem = os.path.splitext(name)[0]
        if root not in wheres:
            place = self.terminal.where(root, self.settings.workspaces_root)
            wheres[root] = (place, classify.repo_name(root) if place == "repo" else None)
        place, repo = wheres[root]
        spot = (row["source"], root)
        if spot not in wheres:
            wheres[spot] = self._section(*spot)
        section, parts = ("other", None) if row.get("other") else wheres[spot]
        return {"id": file_id(path), "path": path, "name": name, "rel": rel, "source": row["source"], "project": row["project"],
                "root": root, "where": place, "repo": repo, "section": section, "dir": parts, "group": classify.group(rel),
                "mtime": st.st_mtime, "size": st.st_size, **self._parsed(k, row, st, stem), "backlinks": [], "mentioned_by": [],
                "_key": k}

    def _section(self, source, root):
        """("code", folder names from the Code folder down to the root) for a root inside the Code folder; ("workspaces",
        None) for any other project root; (None, None) for Workbench and Library, which are sections of their own."""
        code = self.settings.code_root
        if source not in ("project", "code"):
            return None, None
        if code is not None and is_inside(root, code):
            rel = os.path.relpath(root, code)
            return "code", [] if rel == "." else list(Path(rel).parts)
        return "workspaces", None

    @staticmethod
    def _split_repos(files):
        """A repo no project owns that holds several parts (classify.repo_parts): each part gets its own place (`dir`) and
        its own groups, as a registered project's folder has. `root` and `rel` stay the repo's."""
        by_root = {}
        for f in files:
            if f["source"] == "code" and f["where"] == "repo":
                by_root.setdefault(f["root"], []).append(f)
        for own in by_root.values():
            parts = classify.repo_parts([f["rel"] for f in own])
            for f in own if parts else ():
                part = next((p for p in parts if f["rel"].startswith(p + "/")), None)
                if part:
                    f["dir"] = [*f["dir"], *part.split("/")]
                    f["group"] = classify.group(f["rel"][len(part) + 1:])

    def _mark_ignored(self, files):
        """`ignored: true` on the Code files git ignores (one git call per repo, kept until its files change)."""
        by_top, tops = {}, {}
        for f in files:
            if f["section"] == "code":
                top = tops[f["root"]] if f["root"] in tops else tops.setdefault(f["root"], repo_top(f["root"]))
                if top:
                    by_top.setdefault(top, []).append(f["path"])
        hits = self._ignored.keys(by_top)
        for f in files:
            if f["_key"] in hits:
                f["ignored"] = True

    def _build(self):
        projects = self.terminal.projects()
        rows, sources, walked, singles, truncated = self._walk_all(projects)
        hist = projects.hist
        base = Snapshot(root_keys=tuple(sorted({k for r in walked for k in _keys(r)}, key=len, reverse=True)),
                        single_keys=frozenset(k for f in singles for k in _keys(f)), vault_keys=tuple(_keys(hist)) if hist else (),
                        skip_dirs=frozenset(x.lower() for x in self.terminal.core.walk.SKIP_DIRS))
        files, stamps, wheres, real = [], [], {}, RealPaths()
        for k, row in sorted(self._unique(rows).items()):
            try:
                if not access.safe_place(real(row["path"]), base, access.MD):
                    continue  # a link or junction that leaves the walked folders: not listed, not even parsed
                st = os.stat(row["path"])
            except (OSError, RuntimeError):
                continue  # gone since the walk, or a link that loops
            files.append(self._row(k, row, st, wheres))
            stamps.append((k, st.st_mtime_ns, st.st_size))
        self._cache = {k: self._cache[k] for k, _, _ in stamps if k in self._cache}
        self._split_repos(files)
        self._mark_ignored(files)
        links.resolve_all(files)
        by_key = {f.pop("_key"): f for f in files}
        for source in sources:
            source["count"] = sum(1 for f in files if f["source"] == source["source"] and (f["root"] in source["roots"]))
        return self._publish(Snapshot(files=tuple(files), by_key=by_key, sources=tuple(sources), root_keys=base.root_keys, single_keys=base.single_keys,
                                      vault_keys=base.vault_keys, skip_dirs=base.skip_dirs, projects=projects, truncated=truncated), stamps)
