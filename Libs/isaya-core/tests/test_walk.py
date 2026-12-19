"""The "All files" walk, ported from the Terminal's tests (tmp folders only, Folders passed in)."""
import os
from pathlib import Path

import pytest

from isaya_core import places, walk


def F(tmp_path, **kw):
    base = dict(data=tmp_path / "data", cache=tmp_path / "cache", app=tmp_path / "app", claude=tmp_path / "claude",
                claude_app=None, temp_roots=())
    base.update(kw)
    return places.Folders(**base)


def touch(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_bytes(b"")


def names(rows):
    return sorted(Path(r["path"]).name for r in rows)


def listing(tmp_path, projects, hist=None, folders=None, **kw):
    folders = folders or F(tmp_path)
    roots = walk.project_roots(projects, hist, folders)
    return walk.list_files(roots, hist, folders, **kw)


def test_rows_name_their_file_time_root_and_project(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root / "docs", "a.md")
    (row,) = listing(tmp_path, [{"path": str(root), "name": "Demo"}])
    assert row == {"path": str(root / "docs" / "a.md"), "ts": (root / "docs" / "a.md").stat().st_mtime,
                   "root": str(root), "project": "Demo"}


def test_only_viewable_types_are_listed_in_any_case(tmp_path):
    root = tmp_path / "work" / "demo"
    keep = ("a.html", "b.htm", "c.svg", "d.png", "e.jpg", "f.jpeg", "g.gif", "h.webp", "i.md", "J.MD")
    touch(root, *keep, "code.py", ".env", "notes.txt", "data.json", "key.pem")
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}])) == sorted(keep)


def test_hidden_and_noise_folders_are_not_walked(tmp_path):
    root = tmp_path / "work" / "demo"
    for d in (*walk.SKIP_DIRS, ".git", ".venv", ".hidden"):
        touch(root / d, "skipped.md")
        touch(root / "deeper" / d, "skipped.md")
    touch(root / "src", "kept.md")
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}])) == ["kept.md"]


def test_depth_limit(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root / "1" / "2" / "3" / "4" / "5" / "6", "six.md")
    touch(root / "1" / "2" / "3" / "4" / "5" / "6" / "7", "seven.md")
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}])) == ["six.md"]


def test_size_limit_and_open_only_any_size(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root, "small.png", "big.png", "big.db")
    os.truncate(root / "small.png", 14_999_999)
    os.truncate(root / "big.png", 15_000_000)
    os.truncate(root / "big.db", 16_000_000)
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}])) == ["small.png"]
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}], exts=walk.OPEN_ONLY_EXT, max_bytes=None)) == ["big.db"]


def test_the_file_limit_is_checked_after_each_folder_and_may_overshoot(tmp_path):
    first, second = tmp_path / "work" / "one", tmp_path / "work" / "two"
    touch(first / "a", *[f"{i}.md" for i in range(1501)])
    touch(first / "b", "after.md")
    touch(second, "other.md")
    rows = listing(tmp_path, [{"path": str(first), "name": "One"}, {"path": str(second), "name": "Two"}])
    assert len(rows) == 1501 and "after.md" not in names(rows) and "other.md" not in names(rows)


def test_reaching_the_limit_exactly_does_not_stop_the_walk(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root / "a", *[f"{i}.md" for i in range(1500)])
    touch(root / "b", "after.md")
    rows = listing(tmp_path, [{"path": str(root), "name": "D"}])
    assert len(rows) == 1501 and "after.md" in names(rows)


def test_a_lower_limit_and_one_type(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root / "a", "one.md", "pic.png")
    touch(root / "b", "two.md")
    p = [{"name": "D", "paths": [str(root)]}]
    assert names(listing(tmp_path, p, exts={".md"})) == ["one.md", "two.md"]
    assert len(listing(tmp_path, p, limit=0)) == 2


def test_a_folder_shared_by_two_projects_belongs_to_the_first_and_paths_win(tmp_path):
    root, single = tmp_path / "work" / "demo", tmp_path / "work" / "single"
    touch(root, "a.md")
    touch(single, "s.md")
    folders = F(tmp_path)
    r = walk.project_roots([{"name": "First", "paths": [str(root)]}, {"name": "Second", "paths": [str(root)]}], None, folders)
    assert r == {str(root): "First"}
    r = walk.project_roots([{"name": "D", "path": str(single), "paths": [str(root)]}], None, folders)
    assert r == {str(root): "D"}


def test_databases_sidecars_and_thumbs_db(tmp_path):
    root = tmp_path / "work" / "demo"
    dbs = ("a.db", "b.sqlite", "c.sqlite3", "d.db3", "E.DB")
    touch(root, *dbs, "a.db-wal", "a.db-shm", "a.db-journal", "B.SQLITE-WAL", "notes-wal.md", "x-shm.md",
          "Thumbs.db", "ehthumbs.db", "ehthumbs_vista.db")
    got = listing(tmp_path, [{"path": str(root), "name": "D"}], exts=walk.VIEW_EXT | walk.OPEN_ONLY_EXT, max_bytes=None)
    assert names(got) == sorted([*dbs, "notes-wal.md", "x-shm.md"])
    assert walk.VIEW_EXT.isdisjoint(walk.OPEN_ONLY_EXT)


def test_the_previews_folder_under_data_is_not_walked_into_and_the_app_folder_has_no_rule(tmp_path):
    root = tmp_path / "work" / "app"
    touch(root / "previews" / "proj", "inside.md")  # next to the code: an ordinary folder, walked
    touch(root / "src", "kept.md")
    touch(root / "data" / "previews" / "proj", "inside2.md")
    touch(root / "data" / "previews", "d.md")
    # walkable() would refuse a root that holds the data folder, so hand list_files the root directly
    folders = F(tmp_path, app=root, data=root / "data")
    got = walk.list_files({str(root): "A"}, None, folders)
    assert names(got) == ["d.md", "inside.md", "kept.md"]  # direct files stay; subfolders of data\previews are not walked


def test_a_previews_folder_elsewhere_is_walked(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root / "previews", "x.md")
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}])) == ["x.md"]


def test_no_app_or_data_folder_means_no_previews_rule_and_no_crash(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root, "a.md")
    folders = F(tmp_path, app=None, data=None, cache=None)
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}], folders=folders)) == ["a.md"]


def test_the_vault_is_never_listed_and_a_link_into_it_is_dropped(tmp_path):
    root, hist = tmp_path / "work" / "demo", tmp_path / "work" / "demo" / "vault"
    touch(root, "mine.md")
    touch(hist / "store", "session.md")
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}], hist=str(hist))) == ["mine.md"]
    other = tmp_path / "work" / "history"
    touch(other, "secret.md")
    try:
        os.symlink(other / "secret.md", root / "link.md")
    except OSError:
        pytest.skip("this account may not create links")
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}])) == ["link.md", "mine.md"]
    assert names(listing(tmp_path, [{"path": str(root), "name": "D"}], hist=str(other))) == ["mine.md"]


# ---------- walkable: what it refuses ----------
def test_the_data_folder_is_refused_in_both_directions(tmp_path):
    data = tmp_path / "work" / "data"
    touch(data / "inside", "a.md")
    touch(tmp_path / "work" / "other", "b.md")
    f = F(tmp_path, data=data)
    assert not walk.walkable(data, None, f)  # exactly the data folder
    assert not walk.walkable(data / "inside", None, f)  # inside it
    assert not walk.walkable(tmp_path / "work", None, f)  # around it
    assert walk.walkable(tmp_path / "work" / "other", None, f)
    assert walk.project_roots([{"name": "D", "paths": [str(data)]}], None, f) == {}


@pytest.mark.parametrize("which", ["cache", "claude", "claude_app"])
def test_cache_and_claude_folders_are_refused(tmp_path, which):
    d = tmp_path / "work" / which
    touch(d, "a.md")
    assert not walk.walkable(d, None, F(tmp_path, **{which: d}))
    assert walk.walkable(d, None, F(tmp_path))


def test_temp_roots_the_vault_hidden_missing_and_shallow_are_refused(tmp_path):
    work = tmp_path / "work"
    touch(work / "p", "a.md")
    touch(work / ".h", "a.md")
    f = F(tmp_path)
    assert walk.walkable(work / "p", None, f)
    assert not walk.walkable(work / "p", None, F(tmp_path, temp_roots=(str(work),)))
    assert not walk.walkable(work / "p", str(work), f)  # inside the vault
    assert not walk.walkable(work / ".h", None, f)
    assert not walk.walkable(work / "missing", None, f)
    assert not walk.walkable("C:\\", None, f)


def test_a_folder_right_inside_home_is_refused(tmp_path, monkeypatch):
    home = tmp_path / "work" / "home"
    touch(home / "Documents", "a.md")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    assert not walk.walkable(home / "Documents", None, F(tmp_path))
    assert walk.walkable(home / "Documents", None, F(tmp_path)) is False
    touch(home / "Documents" / "proj", "a.md")
    assert walk.walkable(home / "Documents" / "proj", None, F(tmp_path))


def test_importing_the_walk_reads_no_env_and_makes_no_folders(tmp_path):
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k not in ("APPDATA", "LOCALAPPDATA", "ISAYA_HOME")}
    code = "import isaya_core.walk, isaya_core.places, isaya_core.ids, isaya_core.labels"
    root = Path(places.__file__).resolve().parent.parent
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env={**env, "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"},
                   check=True)
    assert list(tmp_path.iterdir()) == []


def test_several_kinds_in_one_pass_are_the_same_lists_as_one_by_one(tmp_path):
    a, b = tmp_path / "work" / "a", tmp_path / "work" / "b"
    touch(a, "1.md", "2.html", "x.db", "x.db-wal", "no.txt")
    touch(a / "sub", "3.md", "y.sqlite")
    touch(b, "4.md", "z.db")
    roots, folders = {str(a): "A", str(b): "B"}, F(tmp_path)
    for limit in (walk.MAX_FILES, 0, 1, 2):
        kinds = [(walk.VIEW_EXT, limit, walk.MAX_BYTES), (walk.OPEN_ONLY_EXT, 1, None), ({".md"}, limit, 1)]
        alone = [walk.list_files(roots, None, folders, exts=e, limit=n, max_bytes=m) for e, n, m in kinds]
        assert walk.list_kinds(roots, None, folders, kinds) == alone
