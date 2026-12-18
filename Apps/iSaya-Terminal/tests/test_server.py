"""Checks for server.py: the "external judge" that says a change still works, without trusting anyone's word for it.

Run from the app folder:  uv run --no-project --python 3.11 --with pytest pytest tests -q
The HTTP tests start a real server on a free port in a background thread (the dashboard's own server is not touched).
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402


def fid(f):
    """A file's preview id: /file, /thumb and /pins name files by it, never by a path."""
    return server.preview_id(f)


def as_preview(*files):
    """Register files as a session wrote them (what _fix does for a preview event); returns a function that undoes it."""
    keys = {fid(f): str(Path(f).resolve()) for f in files}
    server._allowed.update(p.lower() for p in keys.values())
    server._pids.update(keys)

    def undo():
        server._allowed.difference_update(p.lower() for p in keys.values())
        for k in keys:
            server._pids.pop(k, None)
    return undo


# ---------- pure helpers ----------
def test_skill_flow_stages_and_steps():
    md = """---
name: demo
description: x
---
Intro text is not a stage.

## Setup
1. Install the **tool**
2. Check `config`

```bash
## not a heading inside code
- not a step
```

### Run
- first
- second
"""
    flow = server.skill_flow(md)
    assert [s["title"] for s in flow] == ["Setup", "Run"]
    assert flow[0]["steps"] == ["Install the tool", "Check config"]  # markdown marks are stripped
    assert flow[1]["steps"] == ["first", "second"]


def test_skill_flow_caps_long_steps():
    flow = server.skill_flow("## A\n" + "\n".join(f"- step {i} " + "x" * 200 for i in range(20)))
    assert len(flow[0]["steps"]) == 8
    assert all(len(s) <= 111 for s in flow[0]["steps"])


def test_project_root_rolls_subfolders_up():
    roots = [r"C:\work\demo-app", r"C:\work"]
    assert server.project_root(r"C:\work\demo-app\frontend", [r"C:\work\demo-app"]) == r"C:\work\demo-app"
    assert server.project_root(r"C:\other\x", roots) == r"C:\other\x"


def test_health_keeps_newest_50():
    server.HEALTH.clear()
    for i in range(60):
        server.health_add("page", f"err {i}")
    assert len(server.HEALTH) == 50 and server.HEALTH[0]["msg"] == "err 59"
    server.HEALTH.clear()


# ---------- the event log rolling into the archive while the server runs ----------
@pytest.fixture
def fresh_log(tmp_path, monkeypatch):
    """The server's log and archive in a temp folder, with nothing read yet (both caches are shared module state)."""
    archive = tmp_path / "events-archive"
    monkeypatch.setattr(server, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setattr(server, "ARCHIVE", archive)
    monkeypatch.setattr(server, "META", archive / "meta.json")
    monkeypatch.setattr(server, "_live", {"pos": 0, "lines": 0, "recs": [], "ids": []})
    monkeypatch.setattr(server, "_archive", {"recs": None, "sig": None})
    monkeypatch.setattr(server, "_recent", {"got": None})
    monkeypatch.setattr(server, "_index", {"got": None, "t": 0.0})
    return server.LOG


def edit_event(i):
    return {"ts": 1000.0 + i, "session": "s1", "cwd": r"C:\work", "kind": "edit", "summary": "edit", "file": rf"C:\work\f{i}.md"}


def edited(recs):
    return [e["file"] for e in recs]


def month_file(name, *numbers):
    server.ARCHIVE.mkdir(exist_ok=True)
    with open(server.ARCHIVE / name, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(edit_event(i)) + "\n" for i in numbers)


def test_log_moved_to_the_archive_stays_visible_while_the_server_runs(fresh_log, monkeypatch):
    for i in range(3):
        server.events_fmt.append(edit_event(i), log=fresh_log)
    assert len(server.all_events()) == 3  # the server is running: the (empty) archive has been read
    _, cursor = server.read_events(0)

    monkeypatch.setattr(server.events_fmt, "MAX_BYTES", 1)  # the next append finds the log full and moves it
    assert server.events_fmt.append(edit_event(3), log=fresh_log)

    assert len(list(server.ARCHIVE.glob("overflow-*.jsonl"))) == 1 and fresh_log.read_bytes().count(b"\n") == 1
    assert edited(server.all_events()) == [rf"C:\work\f{i}.md" for i in range(4)]  # none lost, none twice
    new, nxt = server.read_events(cursor)  # the page's cursor carries on across the move
    assert edited(new) == [r"C:\work\f3.md"] and nxt == 4


def test_archive_is_read_again_only_when_its_files_change(fresh_log):
    month_file("2026-01.jsonl", 0)
    first = server.archived_events()
    assert edited(first) == [r"C:\work\f0.md"]
    assert server.archived_events() is first  # nothing changed: the cached list, no second read

    month_file("2026-01.jsonl", 1)  # archive_old() appends to a month that already has a file
    assert edited(server.archived_events()) == [r"C:\work\f0.md", r"C:\work\f1.md"]

    month_file("2026-02.jsonl", 2)  # a new file
    assert len(server.archived_events()) == 3


def test_archive_that_cannot_be_read_right_now_keeps_what_it_has(fresh_log, monkeypatch):
    month_file("2026-01.jsonl", 0)
    server.archived_events()
    month_file("2026-02.jsonl", 1)

    def locked(*a, **k):
        raise PermissionError("in use")

    with monkeypatch.context() as m:
        m.setattr(server.Path, "read_text", locked)
        assert len(server.archived_events()) == 1
    assert len(server.archived_events()) == 2  # the next call tries again


# ---------- every session ever: the all-time index (/sessions) and one session's events (/session/events) ----------
def ev_at(sid, ts, kind="edit", **more):
    return {"ts": ts, "session": sid, "cwd": rf"C:\work\{sid}", "kind": kind, "summary": f"{kind} {ts}", **more}


def archive_file(name, *recs):
    server.ARCHIVE.mkdir(exist_ok=True)
    with open(server.ARCHIVE / name, "a", encoding="utf-8") as f:
        f.writelines(json.dumps({"v": 0, "harness": "claude-code", **r}) + "\n" for r in recs)


def test_every_session_ever_is_one_row(fresh_log):
    archive_file("2025-01.jsonl", ev_at("old", 1000), ev_at("old", 1001, "done", recap="old work"), ev_at("both", 1002),
                 ev_at("waited", 1003, "wait"))
    server.ARCHIVE.joinpath("meta.json").write_text(json.dumps({"archived": 4}), encoding="utf-8")
    server.events_fmt.append({**ev_at("both", 5000, "prompt"), "cwd": r"C:\work\moved"}, log=fresh_log)
    server.events_fmt.append(ev_at("new", 5001), log=fresh_log)
    rows = server.all_sessions(wait=True)
    assert set(rows) == {"old", "both", "waited", "new"}
    assert rows["old"]["count"] == 2 and rows["old"]["recap"]["recap"] == "old work" and rows["old"]["kind"] == "done"
    both = rows["both"]
    assert both["count"] == 2 and both["first"] == 1002 and both["last"] == 5000 and both["cwd"] == r"C:\work\moved"
    assert rows["waited"]["kind"] == "stop"  # an old wait never shows as "needs you"
    assert rows["new"]["harness"] == "claude-code"


def test_the_index_counts_each_event_once_across_an_overflow(fresh_log, monkeypatch):
    for i in range(3):
        server.events_fmt.append(ev_at("s1", time.time() - 60 + i), log=fresh_log)
    assert server.all_sessions(wait=True)["s1"]["count"] == 3
    monkeypatch.setattr(server.events_fmt, "MAX_BYTES", 1)  # the next append moves the whole log into the archive
    server.events_fmt.append(ev_at("s1", time.time()), log=fresh_log)
    assert server.all_sessions()["s1"]["count"] <= 4  # before the rebuild lands: maybe a few missing, never twice
    assert server.all_sessions(wait=True)["s1"]["count"] == 4


def test_a_failed_build_is_reported_and_tried_again(fresh_log, monkeypatch):
    server.HEALTH.clear()
    server._reported.clear()
    with monkeypatch.context() as m:
        m.setattr(server, "archived_events", lambda: 1 / 0)
        assert server.all_sessions(wait=True) is None
    assert any("session index" in e.get("msg", "") for e in server.HEALTH)
    server.events_fmt.append(ev_at("s1", 1000), log=fresh_log)
    assert "s1" in server.all_sessions(wait=True)


def test_one_sessions_events_come_from_archive_and_log_in_time_order(fresh_log):
    archive_file("overflow-1.jsonl", ev_at("s1", 2000), ev_at("other", 2001), ev_at("s1", 1000))
    server.events_fmt.append(ev_at("s1", 3000), log=fresh_log)
    server.read_events(0)  # a page has loaded: the recent tail must not come back twice
    assert [e["ts"] for e in server.session_events("s1")] == [1000, 2000, 3000]
    assert server.session_events("nobody") == []


# ---------- the files on the designs ----------
class FolderProvider(server.providers.NullProvider):
    """A harness with folder rows, so scan_vault does not fall back to the event log's sessions."""
    capabilities = {"projects"}

    def folders(self):
        return []


def test_files_that_no_longer_exist_are_left_out(fresh_log, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PROVIDER", server.providers.NullProvider())
    kept, gone = tmp_path / "kept.md", tmp_path / "gone.md"
    kept.write_text("x", encoding="utf-8")
    for i, f in enumerate((kept, gone)):
        server.events_fmt.append({**edit_event(i), "file": str(f)}, log=fresh_log)
    assert [f["path"] for f in server.scan_vault()["files"]] == [str(kept)]


def test_every_existing_file_is_sent_newest_first(fresh_log, monkeypatch):
    monkeypatch.setattr(server, "PROVIDER", server.providers.NullProvider())
    monkeypatch.setattr(server, "file_exists", lambda p: True)
    month_file("2026-01.jsonl", *range(350))
    files = server.scan_vault()["files"]
    assert len(files) == 350 and files[0]["path"] == r"C:\work\f349.md"


def test_a_file_keeps_its_project_when_its_session_is_only_in_the_archive(fresh_log, monkeypatch):
    monkeypatch.setattr(server, "PROVIDER", FolderProvider())
    monkeypatch.setattr(server, "_sess", {"next": 0, "map": {}})
    monkeypatch.setattr(server, "file_exists", lambda p: True)
    month_file("2026-01.jsonl", 0)
    assert [f["project"] for f in server.scan_vault()["files"]] == ["work"]
    assert "s1" not in server.session_index()  # an archived month (older than KEEP_DAYS) stays out of the Sessions tab


def restart(monkeypatch):
    """What a server restart (or a fresh page on a fresh server) starts from: nothing read yet."""
    monkeypatch.setattr(server, "_live", {"pos": 0, "lines": 0, "recs": [], "ids": []})
    monkeypatch.setattr(server, "_archive", {"recs": None, "sig": None})
    monkeypatch.setattr(server, "_recent", {"got": None})
    monkeypatch.setattr(server, "_sess", {"next": 0, "map": {}})


def test_history_survives_a_log_overflow_and_a_reload(fresh_log, monkeypatch):
    # a real log just over events.MAX_BYTES (5 MB): three sessions, written straight to the file for speed
    now, pad = time.time() - 3600, "x" * 280
    lines = [json.dumps({"v": 0, "harness": "claude-code", "ts": now + i * 0.01, "session": f"s{i % 3 + 1}",
                         "cwd": rf"C:\work\p{i % 3 + 1}", "kind": "edit", "summary": pad, "file": rf"C:\work\f{i}.md"})
             for i in range(server.events_fmt.MAX_BYTES // 430 + 50)]
    fresh_log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert server.events_fmt.MAX_BYTES < fresh_log.stat().st_size < server.events_fmt.MAX_BYTES * 1.1
    before = {e["file"]: e["id"] for e in server.read_events(0)[0]}
    assert len(before) == len(lines)

    # the next hook event finds the log full: the real rotation moves it whole into the archive
    assert server.events_fmt.append({"ts": time.time(), "session": "s4", "cwd": r"C:\work\p4", "kind": "edit",
                                     "summary": "after", "file": r"C:\work\after.md"}, log=fresh_log)
    assert len(list(server.ARCHIVE.glob("overflow-*.jsonl"))) == 1 and fresh_log.read_bytes().count(b"\n") == 1
    assert server._base() == len(lines)

    restart(monkeypatch)  # the page reloads on a restarted server
    assert {"s1", "s2", "s3", "s4"} <= set(server.session_index())
    events, nxt = server.read_events(0)
    old, live = events[:-1], events[-1]
    assert len(old) > 0.9 * len(lines)  # about one full log of recent history comes back
    assert all(before[e["file"]] == e["id"] for e in old)  # every id is the one the page saw before the overflow
    assert old[-1]["id"] == len(lines) - 1 and live["id"] == len(lines) and nxt == len(lines) + 1
    assert "id" not in server.archived_events()[0]  # the shared archive list carries no ids

    def untouched(*a, **k):
        raise AssertionError("a poll from the live part read the archive")

    monkeypatch.setattr(server, "archived_events", untouched)
    assert server.read_events(nxt) == ([], nxt)  # polling stays incremental


def test_archived_history_older_than_keep_days_stays_out(fresh_log):
    month_file("2026-01.jsonl", 0)  # ts from 1970: far older than KEEP_DAYS
    server.ARCHIVE.joinpath("meta.json").write_text(json.dumps({"archived": 1}), encoding="utf-8")
    assert server.read_events(0) == ([], 1)


def test_archive_without_its_count_gets_no_negative_ids(fresh_log):
    server.ARCHIVE.mkdir()
    (server.ARCHIVE / "overflow-1.jsonl").write_text("".join(json.dumps({**edit_event(i), "ts": time.time() - 60 + i}) + "\n"
                                                         for i in range(3)), encoding="utf-8")
    server.ARCHIVE.joinpath("meta.json").write_text(json.dumps({"archived": 2}), encoding="utf-8")  # one line short
    events, nxt = server.read_events(0)
    assert [e["id"] for e in events] == [0, 1] and edited(events) == [r"C:\work\f1.md", r"C:\work\f2.md"] and nxt == 2


def test_a_line_with_a_unicode_line_separator_is_one_event(fresh_log):
    server.events_fmt.append({**edit_event(0), "summary": "a\u2028b"}, log=fresh_log)
    server.events_fmt.append(edit_event(1), log=fresh_log)
    assert [e["id"] for e in server.read_events(0)[0]] == [0, 1]  # ids follow events.py's line count


# ---------- the real HTTP server ----------
@pytest.fixture(scope="module")
def base():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def get(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def post(url, body, token=None, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"X-Isaya-Token": token} if token else {}),
                                          **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def test_later_not_migrated_is_a_503_with_its_text_not_a_500(base, tmp_path, monkeypatch):
    """Notes still in the Terminal's old data folder: GET and POST /later answer 503 {"error": text naming migrate};
    the guard's 500 and its health entry stay out."""
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    (old / "later.json").write_text("[]", encoding="utf-8")
    monkeypatch.setenv("ISAYA_HOME", str(old))
    monkeypatch.setenv("ISAYA_DATA", str(new))
    server.HEALTH.clear()
    code, raw = get(base + "/later")
    assert code == 503 and "python -m isaya_core migrate" in json.loads(raw)["error"]
    req = urllib.request.Request(base + "/later", data=json.dumps({"action": "add", "text": "x"}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Isaya-Token": server.TOKEN})
    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(req, timeout=10)
    assert caught.value.code == 503 and "migrate" in json.loads(caught.value.read())["error"]
    assert server.HEALTH == [] and not (new / "later.json").exists()


def test_a_non_ascii_token_is_refused_not_a_500(base):
    import http.client
    from urllib.parse import urlparse
    u = urlparse(base)
    c = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    c.putrequest("POST", "/later")
    c.putheader("X-Isaya-Token", "tök€n".encode("utf-8"))
    c.putheader("Content-Type", "application/json")
    c.putheader("Content-Length", "2")
    c.endheaders(b"{}")
    r = c.getresponse()
    assert r.status == 403
    c.close()


def test_page_carries_token(base):
    code, page = get(base + "/")
    assert code == 200 and server.TOKEN.encode() in page and b"7-board.js" in page
    assert b"__ISAYA_APP__" not in page  # the app folder is filled in for the offline screen


def test_draft_pages_are_gone(base):
    for path in ("/zen", "/ideas", "/grow"):  # drafts live in the private Lab, never in the app
        assert get(base + path)[0] == 404


def test_session_routes_answer(base):
    assert get(base + "/session/events?id=..%2Fx")[0] == 400
    code, body = get(base + "/session/events?id=nobody-here")
    assert code == 200 and json.loads(body) == {"events": []}
    code, body = get(base + "/sessions")
    assert code == 200 and set(json.loads(body)) == {"ready", "sessions"}


def test_static_cannot_escape_its_folder(base):
    assert get(base + "/static/1-data.js")[0] == 200
    assert get(base + "/static/../server.py")[0] == 404
    assert get(base + "/static/..%5Cserver.py")[0] == 404


def test_file_refuses_files_no_session_wrote(base):
    assert get(base + "/file?id=" + fid(Path(server.__file__)))[0] == 404
    assert get(base + "/file?path=" + str(Path(server.__file__).resolve()))[0] == 404  # a path names nothing


def test_post_needs_the_token(base):
    assert post(base + "/later", {"action": "add", "text": "x"})[0] == 403
    assert post(base + "/health", {"msg": "x"}, token="wrong")[0] == 403


def test_other_host_names_are_refused(base):
    # DNS rebinding: a website whose name points at 127.0.0.1 still sends its own name as Host
    assert get(base + "/", {"Host": "evil.example:" + base.rsplit(":", 1)[1]})[0] == 403
    assert get(base + "/events", {"Host": "evil.example"})[0] == 403
    assert get(base + "/", {"Host": "localhost:" + base.rsplit(":", 1)[1]})[0] == 200


def test_cross_site_requests_are_refused(base):
    assert get(base + "/events", {"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert get(base + "/events", {"Sec-Fetch-Site": "same-origin"})[0] == 200
    assert get(base + "/events", {"Sec-Fetch-Site": "none"})[0] == 200  # typed into the address bar


def test_post_from_another_origin_is_refused(base):
    assert post(base + "/health", {"msg": "x"}, server.TOKEN, {"Origin": "http://evil.example"})[0] == 403
    assert post(base + "/health", {"clear": True}, server.TOKEN, {"Origin": base})[0] == 200


def test_viewable_only_allows_preview_types(tmp_path):
    secret = tmp_path / ".env"
    secret.write_text("KEY=1", encoding="utf-8")
    server._allowed.add(str(secret.resolve()).lower())  # even if an event names it
    try:
        assert not server.viewable(secret.resolve())
    finally:
        server._allowed.discard(str(secret.resolve()).lower())


def test_health_roundtrip(base):
    code, d = post(base + "/health", {"msg": "boom", "at": "test.js:1"}, server.TOKEN)
    assert code == 200 and d["errors"][0]["msg"] == "boom" and d["errors"][0]["where"] == "page"
    code, d = post(base + "/health", {"clear": True}, server.TOKEN)
    assert code == 200 and d["errors"] == []


def test_unknown_skill_is_404(base):
    assert get(base + "/skill?name=__no_such_skill__")[0] == 404


def test_known_skill_has_a_flow(base):
    skills = json.loads(get(base + "/vault")[1])["skills"]
    assert any(s["name"] == "demo-skill" for s in skills)  # the synthetic skill from conftest.py
    code, body = get(base + "/skill?name=" + urllib.request.quote(skills[0]["name"]))
    d = json.loads(body)
    assert code == 200 and d["name"] == skills[0]["name"] and isinstance(d["stages"], list)


class FakeGroups:
    name, capabilities = "fake", frozenset({"groups"})

    def groups(self):
        return {"s-1": "Customize Claude"}  # that session lives in a scratch folder (...\scratch-abc): only the sidebar knows its group


@pytest.fixture
def no_sessions(monkeypatch):
    """An empty event log for /groups (other tests may have appended events to the shared test log)."""
    monkeypatch.setattr(server, "read_events", lambda since: ([], 0))
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    server._sess.update(next=0, map={})
    server._home["asked"] = False
    yield
    server._sess.update(next=0, map={})
    server._home["asked"] = False


def test_groups_route_shape_and_fallbacks(base, monkeypatch, no_sessions):
    monkeypatch.setattr(server, "PROVIDER", FakeGroups())
    status, body = get(base + "/groups")
    side = {"group": "Customize Claude", "source": "sidebar"}
    assert status == 200 and json.loads(body) == {"s-1": {**side, "auto": side}}
    monkeypatch.setattr(server, "PROVIDER", server.providers.NullProvider())
    assert json.loads(get(base + "/groups")[1]) == {}


def test_groups_route_with_a_broken_config_is_empty(base, monkeypatch, tmp_path, no_sessions):
    sys.path.insert(0, str(Path(server.__file__).resolve().parent / "adapters" / "claude_code"))
    from provider import ClaudeCodeProvider
    (tmp_path / "claude_desktop_config.json").write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(server, "PROVIDER", ClaudeCodeProvider(tmp_path, str, None, tmp_path))
    assert get(base + "/groups") == (200, b"{}")


# ---------- the history vault is never shown, even when an event or a project scan names a file in it ----------
def test_file_refuses_files_inside_the_vault(base, tmp_path, monkeypatch):
    vault_dir = tmp_path / "vault"
    note = vault_dir / "library" / "note.md"
    page = vault_dir / "store" / "page.html"
    for f in (note, page):
        f.parent.mkdir(parents=True)
        f.write_text("# private history", encoding="utf-8")
    undo = as_preview(note, page)  # as if a session had written them
    try:
        monkeypatch.delenv("ISAYA_VAULT", raising=False)
        for f in (note, page):  # control: without a vault the same files are served
            assert get(base + "/file?id=" + fid(f))[0] == 200
        monkeypatch.setenv("ISAYA_VAULT", str(vault_dir).upper())  # another spelling of the same folder
        for f in (note, page):
            assert get(base + "/file?id=" + fid(f))[0] == 404
            assert not server.viewable(f.resolve())
    finally:
        undo()


def test_project_files_skip_a_vault_inside_a_project(tmp_path, monkeypatch):
    monkeypatch.setattr(server.paths, "FOLDERS", server.paths.FOLDERS._replace(temp_roots=()))  # tmp_path itself lies in temp
    proj = tmp_path / "proj"
    (proj / "docs").mkdir(parents=True)
    (proj / "docs" / "readme.md").write_text("# mine", encoding="utf-8")
    (proj / "history" / "library").mkdir(parents=True)
    (proj / "history" / "library" / "session.md").write_text("# vault note", encoding="utf-8")
    monkeypatch.setattr(server, "vault", lambda: {"projects": [{"path": str(proj), "name": "proj"}]})
    monkeypatch.setenv("ISAYA_VAULT", str(proj / "history"))
    server._pf_cache.update(t=0, data=None)
    try:
        listed = {Path(f["preview"]).name for f in server.project_files()}
        assert "readme.md" in listed and "session.md" not in listed
        server._pf_cache.update(t=0, data=None)
        monkeypatch.setattr(server, "vault", lambda: {"projects": [{"path": str(proj / "history"), "name": "h"}]})
        assert not [f for f in server.project_files() if f["project"] == "h"]  # a project root inside the vault is not walked at all
    finally:
        server._pf_cache.update(t=0, data=None)


def test_status_reports_the_vault(base, monkeypatch):
    monkeypatch.delenv("ISAYA_VAULT", raising=False)  # conftest unsets it too, and there is no local.json
    server._home["asked"] = False  # vault_home() keeps its answer: ask again
    try:
        status = json.loads(get(base + "/status")[1])["vault"]
        assert status == {"on": False, "path": "", "reason": server.vault_home()[1], "last_sweep": server.last_sweep(),
                          "backup_days": None}
        assert status["reason"].startswith("Vault off: ")
    finally:
        server._home["asked"] = False


# ---------- other iSaya apps: POST /apps/open starts run.py; a file goes by its preview id, never by its path ----------
def post_answer(url, body):
    """POST with the token; (status, JSON answer) also for refusals, whose answer post() drops."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Isaya-Token": server.TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class FakeProc:
    returncode = 0

    def communicate(self, timeout=None):
        return b"", b""


@pytest.fixture
def md_app(tmp_path, monkeypatch):
    """A fake iSaya-md repo, a recording spawn (nothing real starts) and one listed .md and .html preview."""
    repo = tmp_path / "iSaya-md"
    repo.mkdir()
    (repo / "run.py").write_text("# fake", encoding="utf-8")
    monkeypatch.setenv("ISAYA_MD_REPO", str(repo))
    monkeypatch.setenv("ISAYA_DB_REPO", str(tmp_path / "no-isaya-db"))  # never the real repo next to this one
    calls = []
    monkeypatch.setattr(server, "spawn", lambda args, **kw: calls.append((args, kw)) or FakeProc())
    docs = tmp_path / "docs"
    docs.mkdir()
    md, page = docs / "Notes.md", docs / "page.html"
    md.write_text("# notes", encoding="utf-8")
    page.write_text("<p>x</p>", encoding="utf-8")
    added = [server._fix({"v": 0, "harness": "test", "ts": 1, "session": "s", "cwd": str(docs), "kind": "edit",
                          "summary": "x", "preview": str(f)}) for f in (md, page)]
    yield {"repo": repo, "calls": calls, "md": md.resolve(), "page": page.resolve(), "ids": [r["pid"] for r in added]}
    for f in (md, page):
        server._allowed.discard(str(f.resolve()).lower())
    for r in added:
        server._pids.pop(r["pid"], None)


def test_preview_events_carry_an_id_not_only_a_path(md_app):
    assert md_app["ids"][0] == server.preview_id(md_app["md"]) and len(md_app["ids"][0]) == 16
    assert server.preview_id(str(md_app["md"]).upper()) == md_app["ids"][0]  # another spelling of the same file
    assert server.preview_path(md_app["ids"][0]) == md_app["md"]


def test_apps_lists_the_apps_and_whether_each_is_there(base, md_app, monkeypatch):
    assert json.loads(get(base + "/apps")[1])["apps"] == [{"id": "isaya-md", "name": "iSaya md", "found": True},
                                                          {"id": "isaya-db", "name": "iSaya db", "found": False}]
    monkeypatch.setenv("ISAYA_MD_REPO", str(md_app["repo"] / "missing"))
    assert json.loads(get(base + "/apps")[1])["apps"][0]["found"] is False
    monkeypatch.setenv("ISAYA_DB_REPO", str(md_app["repo"]))  # a folder with a run.py
    assert json.loads(get(base + "/apps")[1])["apps"][1]["found"] is True


def test_open_app_needs_the_token(base, md_app):
    assert post(base + "/apps/open", {"app": "isaya-md"})[0] == 403
    assert post(base + "/apps/open", {"app": "isaya-md"}, server.TOKEN, {"Origin": "http://evil.example"})[0] == 403
    assert md_app["calls"] == []


def test_open_app_starts_run_py_detached_without_a_shell(base, md_app):
    code, out = post(base + "/apps/open", {"app": "isaya-md"}, server.TOKEN)
    assert code == 200 and out["ok"]
    (args, kw), = md_app["calls"]
    assert args == [sys.executable, str(md_app["repo"] / "run.py")]
    assert kw["cwd"] == str(md_app["repo"]) and kw["creationflags"] == server.DETACHED and not kw.get("shell")


def test_open_a_listed_md_file_by_its_id(base, md_app):
    code, out = post(base + "/apps/open", {"app": "isaya-md", "id": md_app["ids"][0]}, server.TOKEN)
    assert code == 200 and "Notes.md" in out["msg"]
    assert md_app["calls"][0][0] == [sys.executable, str(md_app["repo"] / "run.py"), "--open", str(md_app["md"])]


def test_open_refuses_anything_that_is_not_a_listed_md_file(base, md_app, tmp_path):
    other = tmp_path / "secret.md"
    other.write_text("# not listed", encoding="utf-8")
    for bad in (str(md_app["md"]), str(other), server.preview_id(other), md_app["ids"][1], "0" * 16, ["x"], 5):
        assert post(base + "/apps/open", {"app": "isaya-md", "id": bad}, server.TOKEN)[0] == 404, bad
    for bad_app in ("other", None, ["isaya-md"]):
        assert post(base + "/apps/open", {"app": bad_app}, server.TOKEN)[0] == 400
    assert md_app["calls"] == []


def test_open_refuses_a_listed_md_file_inside_the_vault(base, md_app, monkeypatch):
    monkeypatch.setenv("ISAYA_VAULT", str(md_app["md"].parent))
    assert post(base + "/apps/open", {"app": "isaya-md", "id": md_app["ids"][0]}, server.TOKEN)[0] == 404
    assert md_app["calls"] == []


def test_open_a_file_from_all_files_by_its_id(base, md_app, tmp_path, monkeypatch):
    extra = tmp_path / "proj" / "Plan.md"
    extra.parent.mkdir()
    extra.write_text("# plan", encoding="utf-8")
    monkeypatch.setattr(server, "project_files", lambda: [{"preview": str(extra), "pid": server.preview_id(extra)}])
    assert post(base + "/apps/open", {"app": "isaya-md", "id": server.preview_id(extra)}, server.TOKEN)[0] == 200
    assert md_app["calls"][0][0][-1] == str(extra.resolve())


def test_a_missing_app_says_so_and_starts_nothing(base, md_app, monkeypatch):
    monkeypatch.setenv("ISAYA_MD_REPO", str(md_app["repo"] / "missing"))
    code, out = post_answer(base + "/apps/open", {"app": "isaya-md"})
    assert code == 409 and "not found" in out["msg"] and md_app["calls"] == []


def test_a_failed_start_is_an_answer_not_a_crash(base, md_app, monkeypatch):
    def broken(args, **kw):
        raise OSError("no python")
    monkeypatch.setattr(server, "spawn", broken)
    code, out = post_answer(base + "/apps/open", {"app": "isaya-md"})
    assert code == 500 and not out["ok"]


def test_run_py_errors_go_to_the_health_list():
    class Failed(FakeProc):
        returncode = 1

        def communicate(self, timeout=None):
            return b"", b"Neither Chrome nor Edge was found.\n"
    server.HEALTH.clear()
    server._report_exit("iSaya md", Failed())
    assert server.HEALTH[0]["msg"] == "iSaya md: Neither Chrome nor Edge was found."
    server.HEALTH.clear()


# ---------- iSaya-db: databases are listed and open-only (opened in iSaya-db, never shown or served here) ----------
@pytest.fixture
def db_app(tmp_path, monkeypatch, md_app):
    """A fake iSaya-db repo next to the fake iSaya-md, databases listed by "All files", one database and two sidecars
    named by a session event, and one database nobody lists. Nothing real starts (md_app's recording spawn)."""
    repo = tmp_path / "iSaya-db"
    repo.mkdir()
    (repo / "run.py").write_text("# fake", encoding="utf-8")
    monkeypatch.setenv("ISAYA_DB_REPO", str(repo))
    data = tmp_path / "data"
    data.mkdir()
    listed = [data / n for n in ("music.db", "-x.db", "it's & a;b.sqlite", "old.db3", "new.SQLITE3")]
    evented = data / "made.db"
    sidecars = [data / "music.db-wal", data / "music.db-shm", data / "music.db-journal"]
    unlisted = data / "hidden.db"
    for f in (*listed, evented, *sidecars, unlisted):
        f.write_bytes(b"SQLite format 3\x00")
    monkeypatch.setattr(server, "project_files", lambda: [{"preview": str(f), "pid": server.preview_id(f)} for f in listed])
    added = [server._fix({"v": 0, "harness": "test", "ts": 1, "session": "s", "cwd": str(data), "kind": "edit",
                          "summary": "x", "preview": str(f)}) for f in (evented, *sidecars)]
    yield {**md_app, "db_repo": repo, "listed": [f.resolve() for f in listed], "evented": evented.resolve(),
           "sidecars": [f.resolve() for f in sidecars], "unlisted": unlisted.resolve()}
    for f in (evented, *sidecars):
        server._allowed.discard(str(f.resolve()).lower())
    for r in added:
        server._pids.pop(r["pid"], None)


def test_open_a_listed_database_in_isaya_db(base, db_app):
    for f in (*db_app["listed"], db_app["evented"]):
        code, out = post_answer(base + "/apps/open", {"app": "isaya-db", "id": server.preview_id(f)})
        assert code == 200 and f.name in out["msg"], f
    for (args, kw), f in zip(db_app["calls"], (*db_app["listed"], db_app["evented"])):
        assert args == [sys.executable, str(db_app["db_repo"] / "run.py"), "--open", str(f)]
        assert kw["cwd"] == str(db_app["db_repo"]) and not kw.get("shell") and kw["creationflags"] == server.DETACHED


def test_an_odd_database_name_stays_one_argument(base, db_app):
    """A name that starts with "-" or holds a quote, & or ; reaches run.py as one argument, the absolute path."""
    for f in db_app["listed"][1:3]:
        assert post(base + "/apps/open", {"app": "isaya-db", "id": server.preview_id(f)}, server.TOKEN)[0] == 200
    for (args, _), f in zip(db_app["calls"], db_app["listed"][1:3]):
        assert args[2:] == ["--open", str(f)] and not args[3].startswith("-")
        echo = subprocess.run([sys.executable, "-c", "import sys, json; print(json.dumps(sys.argv[1:]))", *args[2:]],
                              capture_output=True, text=True, check=True)
        assert json.loads(echo.stdout) == ["--open", str(f)]  # what a real process receives


def test_open_refuses_what_is_not_a_listed_database(base, db_app):
    bad = [str(db_app["listed"][0]), server.preview_id(db_app["unlisted"]), *[server.preview_id(f) for f in db_app["sidecars"]],
           server.preview_id(db_app["md"]), "0" * 16]  # a path, unlisted, sidecars, a listed .md, unknown
    for b in bad:
        assert post(base + "/apps/open", {"app": "isaya-db", "id": b}, server.TOKEN)[0] == 404, b
    for f in (db_app["listed"][0], db_app["evented"]):  # and iSaya-md opens no database
        assert post(base + "/apps/open", {"app": "isaya-md", "id": server.preview_id(f)}, server.TOKEN)[0] == 404
    assert db_app["calls"] == []


def test_open_refuses_a_listed_database_inside_the_vault(base, db_app, monkeypatch):
    monkeypatch.setenv("ISAYA_VAULT", str(db_app["evented"].parent))
    for f in (db_app["listed"][0], db_app["evented"]):
        assert post(base + "/apps/open", {"app": "isaya-db", "id": server.preview_id(f)}, server.TOKEN)[0] == 404
    assert db_app["calls"] == []


def test_databases_and_sidecars_are_never_shown_or_served(base, db_app):
    for f in (db_app["listed"][0], db_app["evented"], *db_app["sidecars"]):
        assert not server.viewable(f)
        assert get(base + "/file?id=" + fid(f))[0] == 404, f
        assert get(base + "/thumb?id=" + fid(f))[0] == 404, f
        assert post(base + "/pins", {"id": fid(f), "pins": []}, server.TOKEN)[0] == 400, f


def test_database_bytes_under_a_viewable_name_are_never_served(base, md_app, tmp_path, monkeypatch):
    """A hard link or a renamed copy of a database (or its WAL) named .png/.html/.md is listed like any file of that
    type, but its bytes are a database: /file, /thumb, /pins and iSaya-md refuse it. An ordinary picture still loads."""
    data = tmp_path / "views"
    data.mkdir()
    db = data / "music.db"
    db.write_bytes(b"SQLite format 3\x00" + b"\x00" * 100)
    os.link(db, data / "linked.png")  # the same bytes under a viewable name (no admin rights needed)
    (data / "copy.html").write_bytes(db.read_bytes())
    (data / "copy.md").write_bytes(db.read_bytes())
    (data / "wal.png").write_bytes(b"\x37\x7f\x06\x82" + b"\x00" * 28)  # a WAL sidecar's header
    (data / "real.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8)
    disguised = [data / n for n in ("linked.png", "copy.html", "copy.md", "wal.png")]
    listed = [*disguised, data / "real.png"]
    monkeypatch.setattr(server, "project_files", lambda: [{"preview": str(f), "pid": server.preview_id(f)} for f in listed])
    for f in disguised:
        assert not server.viewable(f), f
        assert get(base + "/file?id=" + fid(f))[0] == 404, f
        assert get(base + "/thumb?id=" + fid(f))[0] == 404, f
        assert post(base + "/pins", {"id": fid(f), "pins": []}, server.TOKEN)[0] == 400, f
    assert post(base + "/apps/open", {"app": "isaya-md", "id": server.preview_id(data / "copy.md")}, server.TOKEN)[0] == 404
    assert md_app["calls"] == []
    assert get(base + "/file?id=" + fid(data / "real.png"))[0] == 200


def test_usage_board_days_zero_means_all_time(base, monkeypatch):
    asked = []

    class Spy(server.providers.NullProvider):
        def usage_board(self, days, vault=None, build_skills=()):
            asked.append(days)
            return super().usage_board(days)

    monkeypatch.setattr(server, "PROVIDER", Spy())
    for query in ("?days=0", "?days=-5", "?days=999", ""):
        get(base + "/usage/board" + query)
    assert asked == [0, 1, 90, 7]


def test_usage_board_adds_sessions_up_per_project(fresh_log, monkeypatch):
    def row(sid, total):
        return {"key": sid, "cwd": "C:\\work\\app", **dict.fromkeys(server.USAGE_SUMS, 0), "total": total}

    class Two(server.providers.NullProvider):
        def usage_board(self, days, vault=None, build_skills=()):
            return {**super().usage_board(days), "sessions": [row("a", 5), row("b", 2)]}

    monkeypatch.setattr(server, "PROVIDER", Two())
    board = server.usage_board(0)
    assert [(p["key"].lower(), p["total"]) for p in board["projects"]] == [("app", 7)]
    assert [r["project"].lower() for r in board["sessions"]] == ["app", "app"]


# ---------- release review fixes: sandboxed previews, stricter fetch rule, bad numbers, raw lines ----------
def test_file_answers_run_sandboxed_and_only_the_dialog_gets_the_pin_bridge(base, tmp_path):
    page, pic = tmp_path / "demo.html", tmp_path / "pic.svg"
    page.write_text("<!DOCTYPE html><p>hi</p>", encoding="utf-8")
    pic.write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", encoding="utf-8")
    undo = as_preview(page, pic)
    try:
        for f in (page, pic):
            with urllib.request.urlopen(base + "/file?id=" + fid(f), timeout=10) as r:
                assert r.headers["Content-Security-Policy"] == "sandbox allow-scripts"
                assert r.headers["X-Content-Type-Options"] == "nosniff"
                assert r.read() == f.read_bytes()  # the browser tab and the thumbnails get the file as it is
        status, body = get(base + "/file?pins=1&id=" + fid(page))
        assert status == 200 and body.startswith(page.read_bytes()) and body.endswith(server.PIN_BRIDGE)
        assert get(base + "/file?pins=1&id=" + fid(pic))[1] == pic.read_bytes()  # html only
        assert rb"\s+" in server.PIN_BRIDGE and b"token" not in server.PIN_BRIDGE.lower()
    finally:
        undo()


def test_same_site_pages_are_refused(base):
    assert get(base + "/events", {"Sec-Fetch-Site": "same-site"})[0] == 403  # a page on another local port
    assert get(base + "/thumb?id=0123456789abcdef", {"Sec-Fetch-Site": "same-site"})[0] == 403
    assert get(base + "/events")[0] == 200  # no header: a script or another iSaya app's server


def test_disk_open_is_a_post_with_the_token(base, monkeypatch):
    opened = []
    monkeypatch.setattr(server.os, "startfile", lambda p: opened.append(p), raising=False)
    monkeypatch.setattr(server, "_disk", {**server._disk, "items": [{"path": str(Path(server.__file__).parent)}]})
    assert get(base + "/disk/open?path=" + urllib.request.quote(str(Path(server.__file__).parent)))[0] == 404
    assert post(base + "/disk/open", {"path": str(Path(server.__file__).parent)})[0] == 403
    assert post(base + "/disk/open", {"path": r"C:\Windows"}, server.TOKEN)[0] == 200 and opened == []  # not on the list
    assert post(base + "/disk/open", {"path": str(Path(server.__file__).parent)}, server.TOKEN)[0] == 200
    assert opened == [str(Path(server.__file__).parent)]


def test_get_pins_only_for_a_viewable_file(base):
    assert get(base + "/pins?id=" + fid(Path(server.__file__)))[0] == 404
    assert get(base + "/pins?id=../server.py")[0] == 404


def test_bad_numbers_are_a_400_not_a_500(base):
    before = len(server.HEALTH)
    assert get(base + "/events?since=abc")[0] == 400
    assert get(base + "/usage/board?days=week")[0] == 400
    assert len(server.HEALTH) == before  # no health entry


def test_busy_sessions_takes_a_line_without_a_time(fresh_log):
    fresh_log.write_text(json.dumps({"session": "raw", "cwd": r"C:\work", "kind": "edit", "summary": "x"}) + "\n"
                         + json.dumps({"session": "raw2", "kind": "edit", "summary": "x", "cwd": None}) + "\n", encoding="utf-8")
    assert server.busy_sessions() == []  # no time = long ago, never a crash


def test_busy_sessions_ignores_a_helper_or_a_resume_after_the_turn(fresh_log):
    """A turn ended (stop/done), then the app's background helper finished or the session was opened again: not busy."""
    ts = time.time() - 10  # past the 3 s quiet window, well inside the 5 min stale limit

    def ev(s, kind, **x):
        return json.dumps({"v": 0, "harness": "t", "ts": ts, "session": s, "cwd": rf"C:\work\{s}", "kind": kind, "summary": "x", **x})
    fresh_log.write_text("\n".join([
        ev("a", "run"), ev("a", "done"), ev("a", "stop"), ev("a", "agent", sub=True),
        ev("b", "stop"), ev("b", "start"),
        ev("c", "run"), ev("c", "agent", sub=True),  # a real helper mid-turn: still busy
    ]) + "\n", encoding="utf-8")
    assert server.busy_sessions() == ["c"]


def test_pins_are_named_by_id_and_answer_the_path(base, tmp_path):
    """POST and GET /pins name the file by its preview id; GET also gives its path (the page's copied feedback text)."""
    page = tmp_path / "board.html"
    page.write_text("<p>hi</p>", encoding="utf-8")
    undo = as_preview(page)
    try:
        pin = {"x": 0.5, "y": 10, "text": "move this"}
        assert post(base + "/pins", {"id": fid(page), "pins": [pin]}, server.TOKEN)[0] == 200
        assert post(base + "/pins", {"path": str(page), "pins": [pin]}, server.TOKEN)[0] == 400  # a path names nothing
        code, body = get(base + "/pins?id=" + fid(page))
        got = json.loads(body)
        assert code == 200 and got["path"] == str(page.resolve()) and [p["text"] for p in got["pins"]] == ["move this"]
    finally:
        undo()


def test_a_listed_file_is_found_by_id_without_a_pass_over_the_list(monkeypatch):
    """The "All files" list is indexed once per walk: lower-case paths and {pid: path}, rebuilt only for a new list."""
    rows = [{"preview": f"C:\\p\\f{i}.html", "pid": f"{i:016x}"} for i in range(3)]
    monkeypatch.setattr(server, "project_files", lambda: rows)
    monkeypatch.setattr(server, "_pids", {})
    first = server._pf_lookup()
    assert server._pf_lookup() is first  # the same list: not built again
    assert "c:\\p\\f1.html" in first[1] and first[2][f"{2:016x}"] == "C:\\p\\f2.html"
    assert server.preview_path(f"{1:016x}") == Path("C:\\p\\f1.html").resolve()


def test_meta_json_is_read_again_only_when_it_changed(tmp_path, monkeypatch):
    meta = tmp_path / "meta.json"
    monkeypatch.setattr(server, "META", meta)
    monkeypatch.setattr(server, "_meta", {"got": None})
    assert server._base() == 0  # missing
    meta.write_text('{"archived": 7}', encoding="utf-8")
    assert server._base() == 7
    reads = []
    monkeypatch.setattr(server, "load_json", lambda p, d: reads.append(p) or {"archived": 99})
    assert server._base() == 7 and reads == []  # unchanged: no read
    meta.write_text('{"archived": 120}', encoding="utf-8")
    assert server._base() == 99 and len(reads) == 1
