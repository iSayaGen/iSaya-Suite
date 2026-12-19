r"""Checks for the "All files" walk rules. The first half goes through server.project_files(): it was written against the
old code in server.py and pins what the dashboard lists, quirks included, so moving the rules could not change them.
The second half checks isaya_core.walk (the shared rules) with the Terminal's folders. Fixtures are synthetic; only tmp
folders are read."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402
from isaya_core import walk  # noqa: E402


@pytest.fixture
def listing(monkeypatch):
    """listing(projects) -> the rows project_files() gives for these projects, with no vault set."""
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(temp_roots=()))  # tmp_path itself lies in temp
    monkeypatch.delenv("ISAYA_VAULT", raising=False)

    def run(projects):
        monkeypatch.setattr(server, "vault", lambda: {"projects": projects})
        server._pf_cache.update(t=0, data=None)
        return server.project_files()

    yield run
    server._pf_cache.update(t=0, data=None)


def touch(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_bytes(b"")


def names(rows):
    return sorted(Path(r["preview"]).name for r in rows)


def test_rows_name_their_file_time_root_and_project(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    touch(root / "docs", "a.md")
    (row,) = listing([{"path": str(root), "name": "Demo"}])
    assert set(row) == {"preview", "ts", "cwd", "project", "pid"}  # pid: the id the page sends instead of a path
    assert row["preview"] == str(root / "docs" / "a.md") and row["cwd"] == str(root) and row["project"] == "Demo"
    assert row["ts"] == (root / "docs" / "a.md").stat().st_mtime


def test_only_viewable_types_are_listed_in_any_case(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    keep = ("a.html", "b.htm", "c.svg", "d.png", "e.jpg", "f.jpeg", "g.gif", "h.webp", "i.md", "J.MD")
    touch(root, *keep, "code.py", ".env", "notes.txt", "data.json", "key.pem")
    assert names(listing([{"path": str(root), "name": "Demo"}])) == sorted(keep)


def test_hidden_and_noise_folders_are_not_walked(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    skipped = ("node_modules", "__pycache__", "venv", "site-packages", "dist", "build", "app-profile", "app-profile-zen",
               "thumb-profile", "thumbs", ".git", ".venv", ".hidden")
    for d in skipped:
        touch(root / d, "skipped.md")
        touch(root / "deeper" / d, "skipped.md")
    touch(root / "src", "kept.md")
    assert names(listing([{"path": str(root), "name": "Demo"}])) == ["kept.md"]


def test_the_walk_stops_six_folders_below_the_root(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    touch(root / "1" / "2" / "3" / "4" / "5" / "6", "six.md")
    touch(root / "1" / "2" / "3" / "4" / "5" / "6" / "7", "seven.md")
    assert names(listing([{"path": str(root), "name": "Demo"}])) == ["six.md"]


def test_files_of_15_mb_or_more_are_left_out(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    touch(root, "small.png", "big.png")
    os.truncate(root / "small.png", 14_999_999)
    os.truncate(root / "big.png", 15_000_000)
    assert names(listing([{"path": str(root), "name": "Demo"}])) == ["small.png"]


def test_the_cap_is_checked_after_each_folder_and_may_overshoot(tmp_path, listing):
    first, second = tmp_path / "work" / "one", tmp_path / "work" / "two"
    touch(first / "a", *[f"{i}.md" for i in range(1501)])  # one past the cap: the whole folder stays
    touch(first / "b", "after.md")
    touch(second, "other.md")
    rows = listing([{"path": str(first), "name": "One"}, {"path": str(second), "name": "Two"}])
    assert len(rows) == 1501 and "after.md" not in names(rows) and "other.md" not in names(rows)


def test_reaching_the_cap_exactly_does_not_stop_the_walk(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    touch(root / "a", *[f"{i}.md" for i in range(1500)])
    touch(root / "b", "after.md")
    rows = listing([{"path": str(root), "name": "Demo"}])
    assert len(rows) == 1501 and "after.md" in names(rows)


def test_a_folder_shared_by_two_projects_belongs_to_the_first(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    touch(root, "a.md")
    rows = listing([{"name": "First", "paths": [str(root)]}, {"name": "Second", "paths": [str(root)]}])
    assert [r["project"] for r in rows] == ["First"]


def test_paths_win_over_the_single_path_and_refused_roots_are_dropped(tmp_path, listing):
    good, single = tmp_path / "work" / "good", tmp_path / "work" / "single"
    touch(good, "good.md")
    touch(single, "single.md")
    touch(tmp_path / "work" / ".hidden", "hidden.md")
    rows = listing([{"name": "Demo", "path": str(single), "paths": [str(good), str(tmp_path / "work" / ".hidden")]}])
    assert names(rows) == ["good.md"]


def test_a_previews_folder_next_to_the_code_is_an_ordinary_folder(tmp_path, listing, monkeypatch):
    root = tmp_path / "work" / "app"
    touch(root / "previews", "direct.md")
    touch(root / "previews" / "some-project", "inside.md")
    touch(root / "src", "kept.md")
    monkeypatch.setattr(server, "HERE", root)
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(app=root))
    assert names(listing([{"path": str(root), "name": "App"}])) == ["direct.md", "inside.md", "kept.md"]  # data never lives there


def test_a_link_into_the_vault_is_not_listed(tmp_path, listing, monkeypatch):
    root, hist = tmp_path / "work" / "demo", tmp_path / "work" / "history"
    touch(root, "mine.md")
    touch(hist, "secret.md")
    try:
        os.symlink(hist / "secret.md", root / "link.md")
    except OSError:
        pytest.skip("this account may not create links")
    assert names(listing([{"path": str(root), "name": "Demo"}])) == ["link.md", "mine.md"]  # control: no vault set
    monkeypatch.setenv("ISAYA_VAULT", str(hist))
    assert names(listing([{"path": str(root), "name": "Demo"}])) == ["mine.md"]


# ---------- isaya_core.walk with the Terminal's folders ----------
def no_temp():
    return paths.FOLDERS._replace(temp_roots=())  # tmp_path itself lies in temp


def test_the_server_uses_the_shared_rules():
    assert server.VIEW_EXT is walk.VIEW_EXT and server.walk is walk and walk.__name__ == "isaya_core.walk"


def test_the_walk_refuses_exactly_the_data_folder_and_the_app_folder_has_no_previews_rule(tmp_path):
    data, app = tmp_path / "work" / "data", tmp_path / "work" / "app"
    touch(data / "sub", "inside.md")
    touch(tmp_path / "work" / "data-next-door", "next.md")
    touch(app / "previews" / "some-project", "inside.md")
    touch(app / "src", "kept.md")
    folders = no_temp()._replace(data=data, app=app)
    assert not walk.walkable(data, None, folders) and not walk.walkable(data / "sub", None, folders)
    assert not walk.walkable(tmp_path / "work", None, folders)  # would contain the data folder
    assert walk.walkable(tmp_path / "work" / "data-next-door", None, folders)  # only that folder, not its neighbours
    assert walk.walkable(app, None, folders)
    rows = walk.list_files({str(app): "App"}, None, folders)
    assert sorted(Path(f["path"]).name for f in rows) == ["inside.md", "kept.md"]
    assert paths.FOLDERS.data == paths.DATA and paths.FOLDERS.app == paths.APP  # the server passes the Terminal's own


def test_list_files_can_ask_for_one_type_and_a_lower_limit(tmp_path):
    root = tmp_path / "work" / "demo"
    touch(root / "a", "one.md", "pic.png")
    touch(root / "b", "two.md")
    folders = no_temp()
    roots = walk.project_roots([{"name": "Demo", "paths": [str(root)]}], None, folders)
    assert roots == {str(root): "Demo"}
    assert names([{"preview": f["path"]} for f in walk.list_files(roots, None, folders, exts={".md"})]) == ["one.md", "two.md"]
    assert len(walk.list_files(roots, None, folders, limit=0)) == 2  # folder a passes the limit, folder b is not walked


def test_list_files_drops_a_file_that_resolves_into_the_vault(tmp_path, monkeypatch):
    """The same check as the link test above, for accounts that may not create links: the folder is fine, one file is not."""
    root, hist = tmp_path / "work" / "demo", tmp_path / "history"
    touch(root, "mine.md", "link.md")
    inside = walk.inside
    monkeypatch.setattr(walk, "inside", lambda r, real=None: lambda p: Path(p).name == "link.md" or inside(r, real)(p))
    rows = walk.list_files({str(root): "Demo"}, hist, paths.FOLDERS)
    assert [Path(f["path"]).name for f in rows] == ["mine.md"]


# ---------- databases: listed at any size, open-only; their sidecars never ----------
def test_databases_of_any_size_are_listed_without_their_sidecars(tmp_path, listing):
    root = tmp_path / "work" / "demo"
    dbs = ("a.db", "b.sqlite", "c.sqlite3", "d.db3", "E.DB", "big.db")
    touch(root, *dbs, "big.png", "a.db-wal", "a.db-shm", "a.db-journal", "B.SQLITE-WAL", "notes-wal.md", "x-shm.md", "Thumbs.db", "ehthumbs.db")
    os.truncate(root / "big.db", 16_000_000)  # sparse: over the 15 MB cap, still listed
    os.truncate(root / "big.png", 16_000_000)  # a viewable file that big is still left out
    assert names(listing([{"path": str(root), "name": "Demo"}])) == sorted([*dbs, "notes-wal.md", "x-shm.md"])


def test_isaya_md_listing_is_unchanged_by_databases(tmp_path):
    """iSaya-md asks for exts={".md"} with the default size cap: databases and sidecars next to its files change nothing."""
    root = tmp_path / "work" / "demo"
    touch(root, "one.md", "big.md", "music.db", "music.db-wal", "music.db-shm", "two.sqlite")
    os.truncate(root / "big.md", 15_000_000)
    folders = no_temp()
    roots = walk.project_roots([{"name": "Demo", "paths": [str(root)]}], None, folders)
    assert names([{"preview": f["path"]} for f in walk.list_files(roots, None, folders, exts={".md"})]) == ["one.md"]
    assert walk.VIEW_EXT.isdisjoint(walk.OPEN_ONLY_EXT) and server.OPEN_ONLY_EXT is walk.OPEN_ONLY_EXT
