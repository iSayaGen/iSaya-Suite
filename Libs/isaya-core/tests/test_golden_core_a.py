"""The core's walk and id outputs equal tests/golden/walk.json and ids.json (made from the apps' own code).

The fixture builders are imported from tools/golden.py (not edited); only temp folders are touched."""
import importlib.util
import json
import os
import tempfile
from pathlib import Path


from isaya_core import ids, places, walk

CORE = Path(__file__).resolve().parent.parent
GOLDEN = CORE / "tests" / "golden"

spec = importlib.util.spec_from_file_location("golden_tool", CORE / "tools" / "golden.py")
golden = importlib.util.module_from_spec(spec)
spec.loader.exec_module(golden)

ENV_NAMES = ["CLAUDE_CONFIG_DIR", "ISAYA_HOME", "ISAYA_CACHE", "APPDATA", "LOCALAPPDATA", "ISAYA_MD_HOME", "ISAYA_DB_HOME",
             "ISAYA_DATA", "ISAYA_CORE_HOME", "ISAYA_HARNESS", "ISAYA_VAULT", "ISAYA_TERMINAL", "ISAYA_MD_REPO", "ISAYA_DB_REPO"]


def _saved(name):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def test_walk_matches_the_golden_output(tmp_path, monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.setenv(name, "x")  # so monkeypatch restores each one afterwards
    tmp = tmp_path.resolve()
    golden.isolate(tmp)
    base = Path(tempfile.mkdtemp(prefix="walk-", dir=tmp)).resolve()
    projects, vault = golden._walk_fixture(base)
    folders = places.terminal_folders(app=tmp / "app", env=os.environ)._replace(temp_roots=(str(base / "fake-temp"),))
    assert folders.data == tmp / "terminal-data" and folders.cache == tmp / "terminal-cache"
    rel = lambda p: Path(p).resolve().relative_to(base).as_posix()  # noqa: E731
    hist = str(vault)

    def rows(found):
        return sorted(({"path": rel(f["path"]), "ts": f["ts"], "root": rel(f["root"]), "project": f["project"]}
                       for f in found), key=lambda r: r["path"])

    roots = walk.project_roots(projects, hist, folders)
    got = {
        "walkable": {p["name"]: [walk.walkable(r, hist, folders) for r in (p.get("paths") or ([p["path"]] if p.get("path") else []))]
                     for p in projects},
        "roots": {rel(k): v for k, v in sorted(roots.items())},
        "view_files": rows(walk.list_files(roots, hist, folders)),
        "open_only_files": rows(walk.list_files(roots, hist, folders, exts=walk.OPEN_ONLY_EXT, max_bytes=None)),
        "limit_2": len(walk.list_files(roots, hist, folders, limit=2)),
    }
    got = json.loads(json.dumps(got, ensure_ascii=False))
    assert golden._diff(_saved("walk.json"), got) == []


def test_ids_match_the_golden_output():
    want = _saved("ids.json")
    got = golden._each(ids.file_id)
    assert got == want["md_file_id"]
    assert {p: ids.path_key(p) for p in golden.SAMPLE_PATHS} == want["md_key"]
    # the Terminal's preview_id resolves first, then hashes: same recipe on the resolved path (only where the spelling stays)
    for p in golden.SAMPLE_PATHS:
        if not isinstance(want["terminal_preview_id"][p], str) or want["terminal_preview_id"][p].startswith("error"):
            continue
        assert ids.file_id(Path(p).resolve()) == want["terminal_preview_id"][p]
