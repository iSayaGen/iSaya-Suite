r"""The project registry (harness-independent): <data folder>\projects.json, shared by the iSaya apps (isaya_core.projects).

  {"version": 1, "projects": {"<id>": {"name": str, "paths": [str], "git_root_commit": str | null}}}

  Registry(data).resolve(cwd)   project id for a working folder, or None (scratch, temp, or an unreadable file)
    1. a Claude worktree (...\.claude\worktrees\<name>...) counts as its parent repo
    2. scratch folders (last part "scratch-..." or "scratch", or inside the system temp folder) have no project;
       neither have a "Workspaces" folder (it only holds workspaces), the home folder, its parents and drive roots
    3. a registered path, or a folder inside one, gives that id (case-insensitive; the longest path wins)
    4. otherwise the folder registers itself: id = slug of its name, git root commit recorded once
  suggestions()   ids that share a git root commit: only a hint, never merged by itself
  merge(keep, other), rename(id, name), add_path(id, path), remove_path(id, path)   the user's own edits
    (isaya.py vault projects); remove_path never takes a project's last folder
  no_project(path)   rule 2 on its own (also used without a data folder)
  open_home(vault)   the data folder that holds the registry and the groups a person picked (groups_store). An older version kept both
                     in the vault: they are copied over once, as long as the data folder has no projects.json; the vault's files stay
An unreadable projects.json is never written: resolve() gives None and `error` says why.
The read half (EMPTY, check, temp and home folders) comes from isaya-core, so other apps read the file the same way.
"""
import json
import os
import re
import subprocess
import threading

from . import paths  # loads isaya-core first
from . import vaultlib
from . import groups_store
from isaya_core import places, projects, store
from isaya_core.vault import EMPTY, check, projects_file  # the shape check the writer uses too

WORKTREE = re.compile(r"[\\/]\.claude[\\/]worktrees(?:[\\/]|$)", re.I)
NO_PROJECT = {"scratch", "workspaces"}  # folder names that are never a project: a shared throwaway folder, a folder of workspaces


def _norm(p):
    """A path for comparing: normalized, lower case, no trailing separator."""
    return os.path.normcase(os.path.normpath(p)).lower().rstrip("\\/")


def _clean(p):
    p = os.path.normpath(str(p))
    return p if p.endswith(":\\") or p in ("\\", "/") else p.rstrip("\\/")


def no_project(p):
    """True for a folder that is never a project: scratch-... or scratch, a Workspaces folder, a drive root,
    anything inside the system temp folder, and the home folder and its parents."""
    name = os.path.basename(_clean(p)).lower()
    return (not name or name.startswith("scratch-") or name in NO_PROJECT
            or any(paths.is_inside(p, t) for t in places.temp_roots()) or paths.is_inside(places.home_dir(), p))


def slug(name):
    """A project id from a folder name: lower case, runs of other characters become one "-"."""
    s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")
    return s or "project"


def git_root_commit(path):
    """First line of `git rev-list --max-parents=0 HEAD` in path, or None on any failure (5 s at most)."""
    if not os.path.isdir(path):
        return None
    try:
        r = subprocess.run(["git", "-C", path, "rev-list", "--max-parents=0", "HEAD"], capture_output=True, text=True,
                           timeout=5, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        line = r.stdout.strip().splitlines()[0].strip() if r.returncode == 0 and r.stdout.strip() else ""
        return line if re.fullmatch(r"[0-9a-f]{7,64}", line) else None
    except Exception:
        return None


def open_home(vault=None, configured=None):
    """The data folder with projects.json and the picked groups, after the one-time copy from the vault. Raises PlacesError (no data
    folder), StoreError, OSError or ValueError (an old file cannot be read: nothing is started that would hide it).
    vault: the open vault or None; configured: the folder in the settings. When that folder is not there right now (an unplugged drive) and
    nothing was copied yet, it waits, so that no new list hides the old one."""
    data = places.data_folder()
    if projects.path(data).exists():
        return data
    if vault is None:
        if configured is not None and not os.path.isdir(configured):
            raise ValueError("the project list is still in the vault, which cannot be reached right now")
        return data
    from . import grouping  # it imports this module
    for (harness, sid), old in sorted(grouping.old_choices(vault).items()):  # first: projects.json is what says "done"
        groups_store.change(data, harness, lambda g, sid=sid, old=old: g.setdefault(sid, old))
    old = projects_file(vault)
    if os.path.exists(vaultlib.lp(old)):
        found = check(vaultlib.read_json_strict(old, None))
        reg = Registry(data)
        with reg._locked():
            if not os.path.exists(reg.file):
                reg._write(found)
    return data


class Registry:
    """The project registry of one data folder (projects.json): read it, resolve folders to projects, edit it under a lock."""
    def __init__(self, data, namer=None):
        self.file = os.fspath(projects.path(data))
        self.namer = namer or (lambda p: os.path.basename(p) or p)  # folder -> project name for new entries
        self.error = ""  # why the file could not be read ("" = fine)
        self._sig, self._data, self._memo, self._bmemo = None, None, {}, {}
        self._lock = threading.Lock()

    # ---------- reading (cached by mtime) ----------
    def _stat(self):
        try:
            st = os.stat(vaultlib.lp(self.file))
            return st.st_mtime_ns, st.st_size
        except FileNotFoundError:
            return None

    def data(self):
        """The parsed registry, or None when it is unreadable (self.error says why)."""
        sig = self._stat()
        if sig != self._sig or self._data is None and not self.error:
            self._sig, self._memo = sig, {}
            try:
                self._data, self.error = check(vaultlib.read_json_strict(self.file, json.loads(json.dumps(EMPTY)))), ""
            except Exception as e:
                self._data, self.error = None, f"projects.json unreadable ({e.__class__.__name__}: {e})"[:300]
        return self._data

    # ---------- resolve ----------
    def base_path(self, cwd):
        """The folder a cwd counts as: a worktree's parent repo, else the cwd itself.
        None for scratch, Workspaces and temp folders, the home folder and its parents (remembered per cwd)."""
        if not cwd or not isinstance(cwd, str):
            return None
        if cwd not in self._bmemo:
            m = WORKTREE.search(cwd)
            p = _clean(cwd[:m.start()] if m else cwd)
            self._bmemo[cwd] = None if no_project(p) else p
        return self._bmemo[cwd]

    def find(self, p, data=None):
        """Id of the registered path equal to or containing p (longest wins), or None."""
        data = data if data is not None else self.data()
        key, best, blen = _norm(p), None, -1
        for pid, proj in (data or {}).get("projects", {}).items():
            for rp in proj["paths"]:
                r = _norm(rp)
                if (key == r or key.startswith(r + "\\") or key.startswith(r + "/")) and len(r) > blen:
                    best, blen = pid, len(r)
        return best

    def resolve(self, cwd):
        """Project id for this working folder, or None. Registers a new folder the first time it is seen."""
        with self._lock:
            if cwd in self._memo:  # the memo is cleared whenever data() sees a changed file
                return self._memo[cwd]
            if self.data() is None:
                return None
            p = self.base_path(cwd)
            pid = self.find(p) if p else None
            if p and pid is None:
                pid = self._register(p)
                if pid is None:
                    return None  # lock busy or write failed: try again on the next call, do not remember
                self.data()  # our own write changed the file: re-read it (clears the memo)
            self._memo[cwd] = pid
            return pid

    def _register(self, p):
        commit = git_root_commit(p)  # outside the file lock: git may take a moment
        try:
            with self._locked():
                data = check(vaultlib.read_json_strict(self.file, json.loads(json.dumps(EMPTY))))  # fresh: the CLI may have changed it
                pid = self.find(p, data)
                if pid is None:
                    pid, n = slug(os.path.basename(p)), 2
                    base = pid
                    while pid in data["projects"]:
                        pid, n = f"{base}-{n}", n + 1
                    data["projects"][pid] = {"name": self.namer(p), "paths": [p], "git_root_commit": commit}
                    self._write(data)
                return pid
        except store.StoreError:
            return None  # another process holds the lock: the next call tries again
        except Exception as e:
            self.error = self.error or f"projects.json not written ({e.__class__.__name__}: {e})"[:300]
            return None

    def _locked(self):
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        return store.locked(os.path.join(os.path.dirname(self.file), "projects.lock"), "project list")

    def _write(self, data):
        data["version"] = 1
        vaultlib.write_atomic(self.file, json.dumps(data, indent=1, sort_keys=True) + "\n")

    # ---------- the user's edits ----------
    def _edit(self, change):
        with self._locked():
            data = check(vaultlib.read_json_strict(self.file, json.loads(json.dumps(EMPTY))))  # raises: never reset an unreadable file
            change(data["projects"])
            self._write(data)
        with self._lock:
            self._sig = None  # re-read next time
        return data

    def merge(self, keep_id, other_id):
        """Fold project `other_id` into `keep_id` (paths united); both must exist. Only ever called by the user."""
        def change(projects):
            if keep_id == other_id or keep_id not in projects or other_id not in projects:
                raise ValueError(f"cannot merge {other_id!r} into {keep_id!r}: both must exist and differ")
            keep, other = projects[keep_id], projects.pop(other_id)
            seen = {_norm(x) for x in keep["paths"]}
            for x in other["paths"]:  # union, first spelling kept
                if _norm(x) not in seen:
                    keep["paths"].append(x)
                    seen.add(_norm(x))
            keep["git_root_commit"] = keep.get("git_root_commit") or other.get("git_root_commit")
        return self._edit(change)

    def rename(self, pid, name):
        """Give a project a new display name (1-100 characters, no control characters). The id never changes."""
        name = str(name).strip()
        if not name or len(name) > 100 or any(ord(c) < 32 or ord(c) == 127 for c in name):
            raise ValueError("a project name has 1-100 characters and no control characters")

        def change(projects):
            if pid not in projects:
                raise ValueError(f"unknown project id {pid!r}")
            projects[pid]["name"] = name
        return self._edit(change)

    def add_path(self, pid, path):
        """One more folder for a project (a moved or new location), even one with no session yet."""
        path = str(path).strip()
        if not os.path.isabs(path) or no_project(path) or WORKTREE.search(path):
            raise ValueError(f"{path!r} cannot be a project folder (it must be a full path, not a scratch, temp, "
                             "Workspaces, worktree or home folder)")
        path = _clean(path)

        def change(projects):
            if pid not in projects:
                raise ValueError(f"unknown project id {pid!r}")
            for other, p in projects.items():
                if any(_norm(x) == _norm(path) for x in p["paths"]):
                    raise ValueError(f"{path} already belongs to {other!r}" + ("" if other == pid else "; merge instead"))
            projects[pid]["paths"].append(path)
        return self._edit(change)

    def stored_path(self, pid, path):
        """The spelling of path as it is stored under project pid (compared case-insensitively). Raises ValueError for an
        unknown id, a path the project does not have (naming the project that has it), or the project's last folder."""
        data = self.data()
        if data is None:
            raise RuntimeError(self.error)
        return self._removable(data["projects"], pid, path)

    @staticmethod
    def _removable(projects, pid, path):
        if pid not in projects:
            raise ValueError(f"unknown project id {pid!r}")
        key = _norm(str(path).strip())
        found = [x for x in projects[pid]["paths"] if _norm(x) == key]
        if not found:
            other = next((o for o, p in projects.items() if any(_norm(x) == key for x in p["paths"])), None)
            raise ValueError(f"{str(path).strip()} is not a folder of {pid!r}"
                             + (f"; it belongs to {other!r}" if other else ""))
        if len(projects[pid]["paths"]) == 1:
            raise ValueError(f"{found[0]} is the last folder of {pid!r}; a project keeps at least one")
        return found[0]

    def remove_path(self, pid, path):
        """Take one folder away from a project (a dead or moved location). Never its last folder."""
        def change(projects):
            stored = self._removable(projects, pid, path)
            projects[pid]["paths"] = [x for x in projects[pid]["paths"] if x != stored]
        return self._edit(change)

    def suggestions(self):
        """[[id, id, ...], ...]: projects that share a git root commit (maybe one repo in two folders)."""
        by = {}
        for pid, p in sorted((self.data() or {}).get("projects", {}).items()):
            if p.get("git_root_commit"):
                by.setdefault(p["git_root_commit"], []).append(pid)
        return [ids for ids in by.values() if len(ids) > 1]
