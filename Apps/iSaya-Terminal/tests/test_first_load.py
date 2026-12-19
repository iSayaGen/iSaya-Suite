r"""A page load does not wait for slow disk work: .md source labels are worked out once per file, the "All files" walk
runs in the background once a list exists, and the server prepares the first page load at start. Synthetic tmp folders."""
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402


@pytest.fixture
def projects(monkeypatch):
    """projects(list) sets the vault's project list; files looked up for a label are counted in calls["n"]."""
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(temp_roots=()))  # tmp_path itself lies in temp
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    monkeypatch.setattr(server.core_settings, "workspaces_root", lambda: None)
    calls = {"n": 0}
    real = server.labels.finder

    def counted(roots):
        find = real(roots)

        def one(p):
            calls["n"] += 1
            return find(p)
        return one

    monkeypatch.setattr(server.labels, "finder", counted)

    def run(rows):
        monkeypatch.setattr(server, "vault", lambda: {"projects": rows})
    run.calls = calls
    yield run
    server._src["got"] = None
    server._pf_cache.update(t=0, data=None, busy=False)


def md(folder, name="a.md"):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    f.write_text("# x\n", encoding="utf-8")
    return str(f)


def test_a_files_label_is_worked_out_once(tmp_path, projects):
    proj = tmp_path / "work" / "p"
    f = md(proj)
    projects([{"name": "P", "path": str(proj)}])
    rows = [{"preview": f, "ts": 1}, {"preview": f, "ts": 2}]
    first = server.with_source(rows)
    second = server.with_source(rows)
    assert projects.calls["n"] == 1  # two rows, two requests: one lookup on disk
    assert first == second
    assert all(r["src"] == {"project": "P", "where": "folder"} for r in second)


def test_a_new_project_folder_labels_the_file_again(tmp_path, projects):
    outer = tmp_path / "work" / "outer"
    inner = outer / "inner"
    f = md(inner)
    projects([{"name": "Outer", "path": str(outer)}])
    assert server.with_source([{"preview": f}])[0]["src"]["project"] == "Outer"
    projects([{"name": "Outer", "path": str(outer)}, {"name": "Inner", "path": str(inner)}])
    assert server.with_source([{"preview": f}])[0]["src"]["project"] == "Inner"


def test_a_cached_label_is_a_copy_per_row(tmp_path, projects):
    proj = tmp_path / "work" / "p"
    f = md(proj)
    projects([{"name": "P", "path": str(proj)}])
    server.with_source([{"preview": f}])[0]["src"]["project"] = "changed"
    assert server.with_source([{"preview": f}])[0]["src"]["project"] == "P"


def test_a_stale_file_list_is_answered_at_once_and_walked_in_the_background(monkeypatch, projects):
    gate, walked = threading.Event(), threading.Event()

    def slow_walk():
        gate.wait(5)
        server._pf_cache.update(t=time.time(), data=["new"])
        walked.set()
        return ["new"]

    monkeypatch.setattr(server, "_walk_project_files", slow_walk)
    server._pf_cache.update(t=time.time() - server.PF_FRESH - 1, data=["old"], busy=False)
    assert server.project_files() == ["old"]  # the walk is still held at the gate
    assert server.project_files() == ["old"]  # and a second request starts no second walk
    gate.set()
    assert walked.wait(5)
    for _ in range(50):  # busy is cleared right after the walk
        if not server._pf_cache["busy"]:
            break
        time.sleep(0.01)
    assert server.project_files() == ["new"] and not server._pf_cache["busy"]


def test_the_first_file_list_is_waited_for(monkeypatch, projects):
    monkeypatch.setattr(server, "_walk_project_files", lambda: ["first"])
    server._pf_cache.update(t=0, data=None, busy=False)
    assert server.project_files() == ["first"]


def test_a_failed_background_walk_keeps_the_list_and_tells_the_health_list(monkeypatch, projects):
    def broken():
        raise OSError("drive gone")

    monkeypatch.setattr(server, "_walk_project_files", broken)
    monkeypatch.setattr(server, "_reported", set())
    monkeypatch.setattr(server, "HEALTH", [])
    server._pf_cache.update(t=0, data=["old"], busy=False)
    server._pf_refresh()
    assert server._pf_cache["data"] == ["old"] and not server._pf_cache["busy"]
    assert "All files" in server.HEALTH[0]["msg"]


def test_warm_up_labels_what_the_first_page_load_asks_for(tmp_path, monkeypatch, projects):
    proj = tmp_path / "work" / "p"
    f = md(proj)
    projects([{"name": "P", "path": str(proj)}])
    monkeypatch.setattr(server, "read_events", lambda since, archive=True: ([{"preview": f, "ts": 1}], 1))
    monkeypatch.setattr(server, "archived_events", lambda: [])
    monkeypatch.setattr(server, "project_files", lambda: [])
    server.warm_up()
    assert projects.calls["n"] == 1
    server.with_source([{"preview": f}])
    assert projects.calls["n"] == 1  # the page's first /events finds the label ready


def test_warm_up_never_raises(monkeypatch, projects):
    def broken(since, archive=True):
        raise OSError("log locked")

    monkeypatch.setattr(server, "read_events", broken)
    monkeypatch.setattr(server, "_reported", set())
    monkeypatch.setattr(server, "HEALTH", [])
    server.warm_up()
    assert "first page load" in server.HEALTH[0]["msg"]


def test_md_counts_never_walks_the_project_folders(monkeypatch, projects):
    def no_walk():
        raise AssertionError("/md/counts must not walk")

    monkeypatch.setattr(server, "_walk_project_files", no_walk)
    monkeypatch.setattr(server, "_pids", {})
    server._pf_cache.update(t=0, data=None, busy=False)  # never walked: only session previews count
    assert server.listed_md() == {}
    row = {"preview": "C:/p/notes.md", "pid": "0123456789abcdef"}
    server._pf_cache.update(t=0, data=[row, {"preview": "C:/p/x.html", "pid": "fedcba9876543210"}], busy=False)  # stale list
    assert server.listed_md() == {"0123456789abcdef": "C:/p/notes.md"}  # the last walk is used as it is


def test_a_files_id_is_worked_out_once_across_walks(tmp_path, monkeypatch, projects):
    proj = tmp_path / "work" / "p"
    md(proj, "a.md")
    projects([{"name": "P", "path": str(proj)}])
    monkeypatch.setattr(server, "PREVIEWS", tmp_path / "no-inbox")
    seen = []
    real = server.preview_id
    monkeypatch.setattr(server, "preview_id", lambda p, r=None: seen.append(p) or real(p, r))
    first = server._walk_project_files()
    md(proj, "b.md")  # a new file between two walks
    second = server._walk_project_files()
    assert sorted(Path(f["preview"]).name for f in second) == ["a.md", "b.md"]
    assert sorted(Path(p).name for p in seen) == ["a.md", "b.md"]  # a.md was not looked up again
    assert first[0]["pid"] == next(f["pid"] for f in second if f["preview"] == first[0]["preview"])


def test_inbox_files_inside_the_vault_are_still_left_out(tmp_path, monkeypatch, projects):
    vault = tmp_path / "vault"
    inbox = vault / "previews"  # an inbox that lies inside the vault: its files must never be listed
    md(inbox / "P", "x.md")
    projects([])
    monkeypatch.setenv("ISAYA_VAULT", str(vault))
    monkeypatch.setattr(server, "PREVIEWS", inbox)
    assert server._walk_project_files() == []
