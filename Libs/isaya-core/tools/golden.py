r"""Golden outputs: what today's app code returns, kept as JSON so the moved core code can be checked against it.

    python tools\golden.py capture [--apps-root FOLDER]   run every item, write tests\golden\<item>.json
    python tools\golden.py check   [--apps-root FOLDER]   run every item again, report each difference (exit 1)

--apps-root is the folder holding the three app repos (iSaya-Terminal, iSaya-md, iSaya-db). Default: the
Apps folder two levels above this core. Before any app module is imported, every folder an app reads at import
(and the core's own) is pointed into one temp root, which is removed afterwards. Fixture trees are built in temp.

Each item is one small function returning plain JSON values. A later step points an item at the core's own
function instead of the app's; `check` then proves the core gives the same answer.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent
GOLDEN = CORE / "tests" / "golden"
FIXED_NS = 1_700_000_000 * 10**9  # every fixture file's mtime, so "ts" is stable
CLOSED_PORT_URL = "http://127.0.0.1:9"  # design_state.read() must never reach a running Terminal

# The sample paths for the id recipes: none exists, every one is fictional.
SAMPLE_PATHS = [
    r"C:\Example\Notes\Readme.md",
    r"c:\example\notes\readme.md",
    r"C:\EXAMPLE\NOTES\README.MD",
    "C:/Example/Notes/Readme.md",
    "C:/Example\\Notes/Readme.md",
    "C:\\Example\\Notes\\",
    "C:\\Example\\Notes",
    r"C:\Example\Notes\Sub\..\Readme.md",
    r"C:\Example\Notes\Readme.md.",
    r"D:\Projekte\Übersicht ä ß.md",
    r"\\server\share\Folder\File.html",
]


class Ctx:
    """Where the apps and the temp root are, and the app modules once imported."""

    def __init__(self, apps_root, tmp):
        self.apps_root = Path(apps_root).resolve()
        self.tmp = tmp
        self.terminal = self.apps_root / "iSaya-Terminal"
        self.md = self.apps_root / "iSaya-md"
        self.db = self.apps_root / "iSaya-db"


def isolate(tmp):
    """Point every folder the apps and the core read at import into tmp. Must run before any app import."""
    folders = {"CLAUDE_CONFIG_DIR": "claude", "ISAYA_HOME": "terminal-data", "ISAYA_CACHE": "terminal-cache",
               "APPDATA": "roaming", "LOCALAPPDATA": "local", "ISAYA_MD_HOME": "md-home", "ISAYA_DB_HOME": "db-home",
               "ISAYA_DATA": "isaya-data", "ISAYA_CORE_HOME": "isaya-core-home"}
    for name, sub in folders.items():
        (tmp / sub).mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(tmp / sub)
    os.environ["ISAYA_HARNESS"] = "claude-code"
    os.environ["ISAYA_CORE"] = str(CORE)  # apps that load the core load this one, the one being checked
    for name in ("ISAYA_VAULT", "ISAYA_TERMINAL", "ISAYA_MD_REPO", "ISAYA_DB_REPO"):
        os.environ.pop(name, None)


def load(ctx, name, folder):
    """Import module `name` with `folder` first on sys.path, and make sure it really came from there."""
    folder = folder.resolve()
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    module = __import__(name, fromlist=["_"])
    origin = Path(module.__file__).resolve()
    if folder not in origin.parents:
        raise SystemExit(f"golden: {name} was imported from {origin}, not from {folder}")
    return module


def write(path, text=""):
    """Write `text` to `path` (making its folders) and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------- walk: the Terminal's "All files" ----------

def _walk_fixture(base):
    """Projects with every case the walk rules decide on. Returns (projects, vault)."""
    a, b = base / "projects" / "alpha", base / "projects" / "beta"
    files = [
        a / "README.md", a / "page.html", a / "Page2.HTM", a / "pic.PNG", a / "photo.jpeg", a / "anim.gif",
        a / "img.webp", a / "vector.svg", a / "notes.txt", a / "code.py", a / "data.db", a / "data.db-wal",
        a / "data.db-shm", a / "data.db-journal", a / "Thumbs.db", a / "other.sqlite", a / "big.sqlite3",
        a / "archive.db3",
        a / "docs" / "guide.md", a / "docs" / "deep" / "one" / "two" / "three" / "four" / "five" / "six.md",
        a / "docs" / "deep" / "one" / "two" / "three" / "four" / "five" / "six" / "seven.md",
        a / "node_modules" / "pkg" / "readme.md", a / "__pycache__" / "x.md", a / "build" / "out.html",
        a / "thumbs" / "t.png", a / ".hidden" / "secret.md", a / ".git" / "HEAD.md",
        a / "nested-repo" / "inside.md", a / "nested-repo" / ".git" / "config.md",
        a / "previews" / "kept.html",
        a / "vault" / "store" / "session.md",  # the vault sits inside this project: never listed
        b / "beta.md",
        base / "fake-temp" / "gamma" / "gamma.md",  # a project inside a temp root: not walkable
        base / "projects" / ".dotproject" / "x.md",  # a hidden project folder: not walkable
    ]
    for f in files:
        write(f, f"fixture {f.name}\n")
    for f in files:
        os.utime(f, ns=(FIXED_NS, FIXED_NS))
    projects = [
        {"name": "alpha", "paths": [str(a)]},
        {"name": "beta", "path": str(b)},
        {"name": "alpha-again", "paths": [str(a), str(base / "missing")]},  # shared folder stays with alpha
        {"name": "gamma", "paths": [str(base / "fake-temp" / "gamma")]},
        {"name": "hidden", "paths": [str(base / "projects" / ".dotproject")]},
        {"name": "shallow", "paths": ["C:\\"]},
        {"name": "none", "paths": []},
    ]
    return projects, a / "vault"


def _terminal_server(ctx):
    """The Terminal's server module, which reads through the core: its walk and design must be this core's."""
    server = load(ctx, "server", ctx.terminal)
    for module in (server.walk, server.design):
        if CORE not in Path(module.__file__).resolve().parents:
            raise SystemExit(f"golden: the Terminal's {module.__name__} is not from this core ({module.__file__})")
    return server


def item_walk(ctx):
    """Golden item: the walk the Terminal does through the core."""
    # the Terminal's code path: server.project_files() calls the core's walk with paths.FOLDERS
    server = _terminal_server(ctx)
    walk = server.walk
    base = Path(tempfile.mkdtemp(prefix="walk-", dir=ctx.tmp)).resolve()
    projects, vault = _walk_fixture(base)
    folders = server.paths.FOLDERS._replace(temp_roots=(str(base / "fake-temp"),))  # the fixture lies in the real temp folder
    rel = lambda p: Path(p).resolve().relative_to(base).as_posix()  # noqa: E731

    def rows(found):
        return sorted(({"path": rel(f["path"]), "ts": f["ts"], "root": rel(f["root"]), "project": f["project"]}
                       for f in found), key=lambda r: r["path"])

    roots = walk.project_roots(projects, str(vault), folders)
    return {
        "walkable": {p["name"]: [walk.walkable(r, str(vault), folders) for r in (p.get("paths") or ([p["path"]] if p.get("path") else []))]
                     for p in projects},
        "roots": {rel(k): v for k, v in sorted(roots.items())},
        "view_files": rows(walk.list_files(roots, str(vault), folders)),
        "open_only_files": rows(walk.list_files(roots, str(vault), folders, exts=walk.OPEN_ONLY_EXT, max_bytes=None)),
        "limit_2": len(walk.list_files(roots, str(vault), folders, limit=2)),
    }


# ---------- ids: md's keys (isaya_core.ids since 1.1; md's pathkey forwarded to it) and the Terminal's preview_id ----------

def _each(fn):
    out = {}
    for p in SAMPLE_PATHS:
        try:
            out[p] = fn(p)
        except Exception as e:  # recorded, so a changed error is a difference too
            out[p] = f"error: {type(e).__name__}"
    return out


def item_ids(ctx):
    """Golden item: the path keys and file ids the apps get from the core."""
    server = load(ctx, "server", ctx.terminal)
    from isaya_core import ids  # what iSaya-md calls for its keys and file ids
    return {"md_key": _each(ids.path_key), "md_file_id": _each(ids.file_id),
            "terminal_preview_id": _each(server.preview_id)}


# ---------- design: the Terminal's design_state and iSaya-db's DEFAULT ----------

def _side(name, accent):
    return {"design": {"id": name.lower(), "name": name, "group": "orb"},
            "scheme": {"id": "ember", "stops": ["#ff5a2c", "#ff8a4c"]},
            "tokens": {"bg": "#0a0a0b", "panel": "#101012", "panel2": "#151518", "line": "#232327",
                       "line2": "#2e2e33", "accent": accent, "accent2": "#ff8a4c"},
            "background": "#0a0a0b"}


def item_design(ctx):
    """Golden item: the design state the Terminal saves and the core reads."""
    # the Terminal's code path: design_state.path() is where it saves; reading and checking go through the core
    ds = load(ctx, "isaya_terminal.design_state", ctx.terminal)
    design = _terminal_server(ctx).design
    db_design = load(ctx, "isaya_db.design", ctx.db)
    data = Path(os.environ["ISAYA_HOME"])
    file = data / "design.json"
    if ds.path().resolve() != file.resolve():
        raise SystemExit("golden: the Terminal's design.json is not in the temp data folder; refusing")
    read = lambda: design.read(url=CLOSED_PORT_URL, path=ds.path())  # noqa: E731
    out = {}
    if file.exists():
        file.unlink()
    out["terminal_read_without_file"] = read()
    still = {**_side("Sphere", "#ff5a2c"), "morph": None, "updated": 1700000000000, "extra": "dropped"}
    write(file, json.dumps(still))
    out["terminal_read_still"] = read()
    done = {**_side("Sphere", "#ff5a2c"), "morph": {"to": _side("Wave", "#2c8aff"), "start": 1000, "duration": 1000}}
    write(file, json.dumps(done))
    out["terminal_read_finished_morph"] = read()
    out["terminal_current_mid_morph"] = design.current(design.validate(done), now=1500)
    write(file, "{not json")
    out["terminal_read_broken_file"] = read()
    file.unlink()
    out["db_default"] = db_design.DEFAULT
    return out


# ---------- Later: format 0, read by the core's notes (it was the Terminal's notes.py when captured) ----------

LATER_FIXTURE = [
    {"id": "1700000000.000", "ts": 1700000000.0, "text": "First idea", "project": "C:\\Example\\alpha", "done": False},
    {"id": "1700000001.000", "ts": 1700000001.0, "text": "Finished idea", "project": "", "done": True},
    {"id": "1700000002.000", "ts": 1700000002.0, "text": "Third idea with ünïcode", "project": "C:\\Example\\beta",
     "done": False},
]
UNDO_FIXTURE = [
    {"ts": 1700000003.0, "label": "Idea deleted",
     "items": [{"at": 1, "item": {"id": "1699999999.000", "ts": 1699999999.0, "text": "Removed idea", "project": "",
                                  "done": False}}]},
]


def item_later(ctx):
    """Golden item: the Later notes store."""
    sys.path.insert(0, str(CORE))
    from isaya_core import notes, store
    if Path(notes.__file__).resolve().parent.parent != CORE:
        raise SystemExit(f"golden: isaya_core.notes was imported from {notes.__file__}, not from {CORE}")
    later = notes.later_path()
    data = Path(os.environ["ISAYA_DATA"])
    if later.parent.resolve() != data.resolve() or not data.resolve().is_relative_to(ctx.tmp):
        raise SystemExit("golden: the Later notes are not in the temp data folder; refusing")
    write(later, json.dumps({"v": notes.FORMAT, "notes": LATER_FIXTURE}, indent=1))  # format 1 since API 1.1; the same notes
    write(notes.undo_path(), json.dumps(UNDO_FIXTURE, indent=1))
    try:
        return {"later_list": notes.later_list(), "undo_info": notes.later_undo_info(),
                "undo_file": store.read_lenient(notes.undo_path(), [])}
    finally:
        later.unlink()
        notes.undo_path().unlink()


ITEMS = {"walk": item_walk, "ids": item_ids, "design": item_design, "later": item_later}


def _diff(want, got, where=""):
    if type(want) is not type(got):
        return [f"{where or '/'}: {want!r} != {got!r}"]
    if isinstance(want, dict):
        out = []
        for k in sorted(set(want) | set(got), key=str):
            if k not in got:
                out.append(f"{where}/{k}: missing now")
            elif k not in want:
                out.append(f"{where}/{k}: new")
            else:
                out += _diff(want[k], got[k], f"{where}/{k}")
        return out
    if isinstance(want, list):
        if len(want) != len(got):
            return [f"{where or '/'}: {len(want)} items != {len(got)} items"]
        return [d for n, (a, b) in enumerate(zip(want, got)) for d in _diff(a, b, f"{where}[{n}]")]
    return [] if want == got else [f"{where or '/'}: {want!r} != {got!r}"]


def run(mode, apps_root):
    """Run every golden item in a temporary, isolated home; `capture` stores the outputs, `check` compares them."""
    tmp = Path(tempfile.mkdtemp(prefix="isaya-golden-")).resolve()
    try:
        isolate(tmp)
        ctx = Ctx(apps_root, tmp)
        for repo in (ctx.terminal, ctx.md, ctx.db):
            if not repo.is_dir():
                print(f"golden: app folder not found: {repo}")
                return 2
        failed = False
        for name, fn in ITEMS.items():
            # JSON round trip, so tuples and lists compare the same as in the saved file
            got = json.loads(json.dumps(fn(ctx), ensure_ascii=False))
            file = GOLDEN / f"{name}.json"
            if mode == "capture":
                file.write_text(json.dumps(got, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
                print(f"golden {name}: captured")
                continue
            if not file.exists():
                print(f"golden {name}: FAIL (no saved file; run capture first)")
                failed = True
                continue
            diffs = _diff(json.loads(file.read_text(encoding="utf-8")), got)
            failed = failed or bool(diffs)
            print(f"golden {name}: " + ("same" if not diffs else f"FAIL, {len(diffs)} difference(s)"))
            for d in diffs:
                print("   ", d)
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    """Entry point: `capture` or `check` the golden outputs; returns the exit code."""
    parser = argparse.ArgumentParser(description="Capture or check the golden outputs.")
    parser.add_argument("mode", choices=["capture", "check"])
    parser.add_argument("--apps-root", default=str(CORE.parent.parent / "Apps"),
                        help="folder holding iSaya-Terminal, iSaya-md and iSaya-db")
    args = parser.parse_args(argv)
    return run(args.mode, args.apps_root)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
