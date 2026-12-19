r"""The files listed before the last stop are shown right after a start (isaya_terminal/lastfiles.py). Synthetic tmp folders."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import lastfiles, paths  # noqa: E402
import server  # noqa: E402


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(temp_roots=()))  # tmp_path itself lies in temp
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    monkeypatch.setattr(server, "LAST_FILE", tmp_path / "cache" / "lastfiles.json")
    monkeypatch.setattr(server, "PREVIEWS", tmp_path / "inbox")
    monkeypatch.setattr(server, "_last", {"files": None, "previews": [], "low": frozenset(), "pids": {}, "saved": 0.0})
    monkeypatch.setattr(lastfiles, "_saved", {})
    server._pf_cache.update(t=0, data=None, busy=False)
    yield tmp_path
    server._pf_cache.update(t=0, data=None, busy=False)


def row(path, root=None, **more):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<p>x</p>", encoding="utf-8")
    return {"preview": str(path), "ts": 1.5, "cwd": str(root or path.parent), "pid": server.preview_id(path), **more}


def load(world, hist=None):
    return lastfiles.load(server.LAST_FILE, hist, paths.FOLDERS, server.PREVIEWS)


def shown(rows):
    return sorted(Path(r["preview"]).name for r in rows)


def test_rows_come_back_with_their_label_and_nothing_else(world):
    proj = world / "work" / "p"
    r = row(proj / "a.md", project="P", src={"project": "P", "where": "folder"})
    assert lastfiles.save(server.LAST_FILE, [{**r, "cmd": "secret"}], [r])
    assert not lastfiles.save(server.LAST_FILE, [r], [r])  # unchanged: not written again
    assert load(world) == {"files": [r], "previews": [r]}


def test_a_row_that_would_not_be_listed_today_is_dropped(world):
    proj, hist = world / "work" / "p", world / "work" / "vault"
    good, gone = row(proj / "a.html"), row(proj / "gone.html")
    Path(gone["preview"]).unlink()
    bad = [gone, row(hist / "v.html", world / "work"), row(world / "else" / "x.html", proj), row(proj / "key.env"),
           {**good, "pid": "nope"}, {**good, "src": "P"}, {**good, "ts": True}, {**good, "preview": "a.html"}, "row", None]
    lastfiles._saved.clear()
    server.LAST_FILE.parent.mkdir(parents=True)
    server.LAST_FILE.write_text(json.dumps({"version": lastfiles.VERSION, "files": [good, *bad], "previews": [good, gone, bad[1]]}), encoding="utf-8")
    got = load(world, str(hist))
    assert shown(got["files"]) == ["a.html"] and shown(got["previews"]) == ["a.html"]


def test_a_folder_that_may_not_be_walked_any_more_is_dropped_but_the_inbox_stays(world, monkeypatch):
    data = world / "work" / "data"
    files = [row(data / "a.html"), row(server.PREVIEWS / "P" / "b.html", world / "somewhere")]
    lastfiles.save(server.LAST_FILE, files, [])
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(data=str(data)))
    assert shown(load(world)["files"]) == ["b.html"]


@pytest.mark.parametrize("text", [None, "", "{", "[]", '{"version": 0, "files": []}', '{"version": 1, "files": 3, "previews": {}}'])
def test_a_missing_or_broken_file_is_an_empty_list(world, text):
    if text is not None:
        server.LAST_FILE.parent.mkdir(parents=True)
        server.LAST_FILE.write_text(text, encoding="utf-8")
    assert load(world) == {"files": [], "previews": []}


def test_after_a_start_the_last_list_is_answered_and_its_files_open_without_the_log(world, monkeypatch):
    proj = world / "work" / "p"
    a, b = row(proj / "a.html"), row(world / "other" / "b.html")
    lastfiles.save(server.LAST_FILE, [a], [b])
    server.load_last()
    monkeypatch.setattr(server, "_pf_refresh", lambda: None)  # the walk in the background is not part of this
    monkeypatch.setattr(server, "with_source", lambda rows: pytest.fail("the saved rows have their labels"))
    monkeypatch.setattr(server, "all_events", lambda: pytest.fail("must not wait for the event log"))
    assert server.project_rows(server.project_files()) == [a]
    assert server.viewable_id(a["pid"]) == Path(a["preview"]).resolve()
    assert server.viewable_id(b["pid"]) == Path(b["preview"]).resolve()
    monkeypatch.setenv("ISAYA_VAULT", str(world / "other"))
    assert server.viewable_id(b["pid"]) is None  # checked again for each request


def test_a_fresh_walk_replaces_the_last_list(world, monkeypatch):
    proj = world / "work" / "p"
    lastfiles.save(server.LAST_FILE, [row(proj / "a.html")], [])
    server.load_last()
    row(proj / "b.html")
    monkeypatch.setattr(server, "vault", lambda: {"projects": [{"name": "P", "path": str(proj)}]})
    assert shown(server.fresh_files()) == ["a.html", "b.html"]
    assert server.project_files() is not server._last["files"]


def test_the_newest_row_of_each_session_preview_is_kept(world, monkeypatch):
    old = row(world / "work" / "p" / "a.html", kind="edit")
    gone = row(world / "work" / "p" / "gone.html")
    Path(gone["preview"]).unlink()
    monkeypatch.setattr(server, "all_events", lambda: [old, {**old, "ts": 9}, gone, {"kind": "stop", "ts": 10}])
    server.save_last()
    (kept,) = load(world)["previews"]
    assert kept["ts"] == 9 and "kind" not in kept


def test_a_list_that_cannot_be_kept_only_tells_the_health_list(world, monkeypatch):
    monkeypatch.setattr(server, "all_events", lambda: 1 / 0)
    monkeypatch.setattr(server, "_reported", set())
    monkeypatch.setattr(server, "HEALTH", [])
    server.save_last()
    assert "next start" in server.HEALTH[0]["msg"]


def ask_together(fn, n=4):
    out, threads = [], []
    for _ in range(n):
        threads.append(threading.Thread(target=lambda: out.append(fn())))
        threads[-1].start()
    for t in threads:
        t.join(10)
    return out


def test_requests_at_the_same_time_share_one_scan_and_one_walk(world, monkeypatch):
    calls = []

    def scan():
        calls.append("scan")
        time.sleep(.1)
        return {"projects": []}

    def walk():
        calls.append("walk")
        time.sleep(.1)
        server._pf_cache.update(t=time.time(), data=[])
        return server._pf_cache["data"]
    monkeypatch.setattr(server, "scan_vault", scan)
    monkeypatch.setattr(server, "_vault_cache", (0.0, None))
    monkeypatch.setattr(server, "_walk_project_files", walk)
    assert ask_together(server.vault) == [{"projects": []}] * 4
    assert ask_together(server.project_files) == [[]] * 4
    assert calls == ["scan", "walk"]
