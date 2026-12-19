"""Sessions from before the install: transcripts as events, the reading in the background, and the one step that adds them to the archive."""
import json
import time
from pathlib import Path

import pytest

import hook
import server
from isaya_terminal import events, paths, pastsessions, providers

providers.load(lambda p: p)  # puts the adapter's folder on the path
import past  # noqa: E402
import sidebar  # noqa: E402

DAY = 1_796_000_000  # a fixed time
CWD = r"C:\work\demo"


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))


def user(t, text, **more):
    return {"type": "user", "timestamp": iso(t), "cwd": CWD, "entrypoint": "cli", "message": {"role": "user", "content": text}, **more}


def says(t, *blocks):
    return {"type": "assistant", "timestamp": iso(t), "cwd": CWD, "entrypoint": "cli", "message": {"role": "assistant", "content": list(blocks)}}


def use(i, name, **inp):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


def text(t):
    return {"type": "text", "text": t}


def result(t, i, content):
    return user(t, [{"type": "tool_result", "tool_use_id": i, "content": content}], toolUseResult={})


def write(claude, sid, lines, folder="C--work-demo"):
    f = claude / "projects" / folder / f"{sid}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    return f


TALK = [{"type": "mode"},
        user(DAY, "Make a page"),
        says(DAY + 5, use("a", "TodoWrite", todos=[{"content": "Draw", "status": "in_progress"}])),
        result(DAY + 6, "a", "ok"),
        says(DAY + 10, text("On it."), use("b", "Write", file_path=CWD + r"\page.html", content="SECRET CONTENT")),
        result(DAY + 11, "b", "SECRET OUTPUT"),
        says(DAY + 12, use("b", "Write", file_path=CWD + r"\page.html", content="SECRET CONTENT")),  # the same call, written twice
        says(DAY + 20, use("c", "TodoWrite", todos=[{"content": "Draw", "status": "completed"}])),
        result(DAY + 21, "c", "ok"),
        says(DAY + 30, text("The page is **ready**.\n\nMore words.")),
        user(DAY + 100, "Thanks, why blue?"),
        says(DAY + 110, text("Because you asked for it."))]


# ---------- one transcript ----------
def test_an_old_session_holds_what_a_new_one_would(tmp_path):
    got = past.events_of(write(tmp_path, "s1", TALK), rest=lambda s: None)
    assert [e["kind"] for e in got] == ["start", "prompt", "plan", "edit", "plan", "done", "stop", "prompt", "stop"]
    assert all(not events.validate(e) and e["imported"] and e["cwd"] == CWD and e["session"] == "s1" for e in got)
    edit = got[3]
    assert edit["preview"] == edit["file"] == CWD + r"\page.html" and edit["ts"] == DAY + 10
    assert got[5]["recap"] == "The page is ready." and got[6]["ts"] == DAY + 30
    assert "SECRET" not in json.dumps(got)
    live = hook.to_event({"hook_event_name": "PostToolUse", "session_id": "s1", "cwd": CWD, "tool_name": "Write", "tool_input": {"file_path": edit["file"]}})
    assert {k: edit[k] for k in ("kind", "summary", "file", "preview", "tool")} == {k: live[k] for k in ("kind", "summary", "file", "preview", "tool")}


def test_the_terminals_task_list_is_a_plan_too(tmp_path):
    got = past.events_of(write(tmp_path, "s1", [user(DAY, "go"), says(DAY + 1, use("a", "TaskCreate", subject="Read")), result(DAY + 2, "a", "Task #1 created"),
                                                says(DAY + 3, use("b", "TaskUpdate", taskId="1", status="completed")), says(DAY + 4, text("Done."))]))
    assert [e["plan"] for e in got if e["kind"] == "plan"] == [[{"t": "Read", "s": "completed"}]] and "done" in [e["kind"] for e in got]


def test_a_session_where_nothing_happened_gives_nothing(tmp_path):
    assert past.events_of(write(tmp_path, "s2", [user(DAY, "x", isMeta=True)])) == []


def test_a_copied_session_brings_only_its_own_part(tmp_path):
    first = [{**d, "sessionId": "one"} for d in TALK]
    own = [{**user(DAY + 900, "Now in red"), "sessionId": "two"}, {**says(DAY + 910, text("Red it is.")), "sessionId": "two"}]
    write(tmp_path, "one", first)
    copy = write(tmp_path, "two", first * 9 + own)  # its own lines come late
    write(tmp_path, "three", first)  # copied, never used
    rows = {r["id"]: r for r in past.sessions(tmp_path)}
    assert set(rows) == {"one", "two"} and rows["two"]["first"] == DAY + 900
    assert [e["summary"] for e in past.events_of(copy)] == ["Session started (before iSaya)", "Now in red", "Red it is."]


def test_deleted_and_archived_sessions_of_the_app(tmp_path):
    for sid in ("open", "tidy", "gone", "older"):
        write(tmp_path, sid, [{**d, "entrypoint": "claude-desktop"} if "entrypoint" in d else d for d in TALK])
    write(tmp_path, "cli", TALK)
    store = tmp_path / "app" / "claude-code-sessions" / "a" / "b"
    store.mkdir(parents=True)
    (store / "local_1.json").write_text(json.dumps({"cliSessionId": "open", "priorCliSessionIds": ["older"]}))
    (store / "local_2.json").write_text(json.dumps({"cliSessionId": "tidy", "isArchived": True}))
    (store / "local_3.json").write_text("{broken")
    app = sidebar.listed(tmp_path / "app")
    assert {r["id"]: r["archived"] for r in past.sessions(tmp_path, app=app)} == {"open": False, "older": False, "tidy": True, "cli": False}
    assert sidebar.listed(tmp_path / "nothing") is None and len(past.sessions(tmp_path)) == 5  # no app here: nobody can tell


def test_a_copy_in_a_backup_folder_is_left_out(tmp_path):
    write(tmp_path, "mine", TALK)
    write(tmp_path, "copied", TALK, folder="backup of my sessions")
    assert [r["id"] for r in past.sessions(tmp_path)] == ["mine"]


def test_sessions_of_scripts_are_left_out(tmp_path):
    write(tmp_path, "mine", TALK)
    write(tmp_path, "script", [user(DAY, "x", entrypoint="sdk-cli")])
    write(tmp_path, "bad name!", TALK)
    (tmp_path / "projects" / "C--work-demo" / "broken.jsonl").write_bytes(b"{nope\n\xff")
    assert [s["id"] for s in past.sessions(tmp_path)] == ["mine"]


def test_another_folder(tmp_path):
    write(tmp_path / "old" / ".claude", "s9", TALK)
    for named in (tmp_path / "old", tmp_path / "old" / ".claude", f'"{tmp_path / "old" / ".claude" / "projects"}"'):
        assert [s["id"] for s in past.sessions(tmp_path / "none", str(named))] == ["s9"]
    for named in ("relative", str(tmp_path / "nowhere")):
        with pytest.raises(ValueError, match="projects"):
            past.sessions(tmp_path, named)


# ---------- the way into the archive ----------
class Provider:
    app = None

    def __init__(self, claude):
        self.claude = claude

    def past_sessions(self, folder=None):
        return past.sessions(self.claude, folder, self.app)

    def past_events(self, file):
        return past.events_of(file, rest=lambda s: None)


@pytest.fixture
def box(tmp_path):
    class Box:
        claude, data, known, stop = tmp_path / "claude", tmp_path / "data", set(), False
        log = tmp_path / "data" / "events.jsonl"

        def past(self):
            return pastsessions.Past(Provider(self.claude), self.data, lambda: self.known, stopping=lambda: self.stop, rest=lambda s: None)

        def yes(self, p):
            """The yes, with the reading done before it returns."""
            pastsessions._save(self.data, phase="reading", read=0, folder="", batch="1")
            p.read()
    b = Box()
    b.data.mkdir()
    write(b.claude, "s1", TALK)
    write(b.claude, "s2", TALK[:6])
    write(b.claude, "logged", TALK)
    write(b.claude, "empty", [user(DAY, "x", isMeta=True)])
    b.known.add("logged")  # the hooks recorded it, or it was forgotten
    return b


def test_from_the_question_to_the_archive(box):
    (box.data / "events-archive").mkdir()
    (box.data / "events-archive" / "meta.json").write_text('{"archived": 7, "other": 1}')
    p = box.past()
    assert p.state()["phase"] == "" and p.look() == 3 and p.state() == {"phase": "ask", "found": 3, "archived": 0, "read": 0, "folder": "", "problem": ""}
    assert pastsessions.merge(box.data, box.log) == 0  # nothing before a yes
    box.yes(p)
    assert p.state()["phase"] == "ready" and p.state()["read"] == 2
    assert pastsessions.merge(box.data, box.log) == 2
    f = box.data / "events-archive" / "0-past-1.jsonl"
    lines = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    meta = json.loads((box.data / "events-archive" / "meta.json").read_text())
    assert {e["session"] for e in lines} == {"s1", "s2"} and meta == {"archived": 7 + len(lines), "other": 1, "past": ["1"]}
    assert pastsessions.merge(box.data, box.log) == 0 and not list((box.data / "past").glob("*.jsonl"))
    box.known.update({"s1", "s2"})
    again = box.past()
    assert again.look() == 0 and again.state()["phase"] == ""  # "empty" is not offered again
    write(box.claude, "s5", TALK)
    again.look()
    assert again.state()["phase"] == "later"  # a line in the list, no second popup


def test_archived_sessions_only_when_asked_for(box, monkeypatch):
    real = past.sessions
    monkeypatch.setattr(past, "sessions", lambda *a, **k: [{**r, "archived": r["id"] != "s1"} for r in real(*a, **k)])
    p = box.past()
    p.look()
    assert (p.state()["phase"], p.state()["found"], p.state()["archived"]) == ("ask", 1, 2)
    box.yes(p)
    assert [f.stem for f in (box.data / "past").glob("*.jsonl")] == ["s1"] and pastsessions.merge(box.data, box.log) == 1
    box.known.add("s1")
    q = box.past()
    q.look()
    assert (q.state()["phase"], q.state()["found"]) == ("later", 0)  # no popup for archived ones alone
    pastsessions._save(box.data, phase="reading", archived=True, batch="2")
    q.read()
    assert [f.stem for f in (box.data / "past").glob("*.jsonl")] == ["s2"]


def test_the_same_batch_never_comes_in_twice(box):
    p = box.past()
    p.look()
    box.yes(p)
    files = sorted((box.data / "past").glob("*.jsonl"))
    assert events.add_past(files, "1", box.log) > 0
    before = (box.data / "events-archive" / "meta.json").read_bytes()  # stopped here: the files were not cleared away
    assert pastsessions.merge(box.data, box.log) == 2 and (box.data / "events-archive" / "meta.json").read_bytes() == before


def test_a_failed_step_changes_nothing(box, monkeypatch):
    p = box.past()
    p.look()
    box.yes(p)
    real = events._replace

    def fail(src, dst):
        if str(dst).endswith("meta.json"):
            raise PermissionError("busy")
        real(src, dst)
    monkeypatch.setattr(events, "_replace", fail)
    with pytest.raises(PermissionError):
        pastsessions.merge(box.data, box.log)
    assert not list((box.data / "events-archive").iterdir())
    monkeypatch.setattr(events, "_replace", real)
    assert pastsessions.merge(box.data, box.log) == 2


def test_a_reading_goes_on_after_a_restart(box):
    p = box.past()
    p.look()
    box.stop = True
    box.yes(p)
    assert p.state()["phase"] == "reading" and pastsessions.merge(box.data, box.log) == 0
    box.stop = False
    q = box.past()
    q.start()
    assert q.state()["phase"] == "ready"


def test_not_now_is_kept(box):
    p = box.past()
    p.look()
    p.decide(False)
    q = box.past()
    q.start()
    assert q.state()["phase"] == "later" and q.state()["found"] == 3


def test_the_page_answers_and_a_wrong_folder_is_said(box, monkeypatch):
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    p = box.past()
    p.look()
    monkeypatch.setattr(server, "PAST", p)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def ask(body, token=server.TOKEN):
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/past", data=json.dumps(body).encode(), headers={"X-Isaya-Token": token})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
    try:
        assert ask({"answer": "yes"}, token="wrong")[0] == 403
        assert ask({})[0] == 400 and "projects" in ask({"folder": str(box.data)})[1]
        assert ask({"answer": "no"})[1]["phase"] == "later"
        assert ask({"answer": "yes"})[0] == 200
        for _ in range(200):
            if p.state()["phase"] == "ready":
                break
            time.sleep(0.02)
        assert p.state()["phase"] == "ready"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_forgotten_sessions_are_settled(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "all_sessions", lambda wait=False: {"a": {}})
    monkeypatch.setattr(server, "vault_home", lambda: (tmp_path, ""))
    (tmp_path / "store" / "meta").mkdir(parents=True)
    (tmp_path / "store" / "meta" / "tombstones.json").write_text(json.dumps({"version": 1, "forgotten": [{"harness": "claude-code", "id": "b"}]}))
    assert server.settled_sessions() == {"a", "b"}


def test_the_real_folders_stay_out_of_the_tests():
    assert "isaya-test-" in str(paths.DATA) and Path(server.PAST.data) == paths.DATA
