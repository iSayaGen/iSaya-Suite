"""/api/changes and /api/visit: what is new to the person, who changed it, and that only listed files ever appear."""
import json
import os

import pytest

from conftest import write
from isaya_md import visits

T = 2_000_000_000.0
HOUR = 3600.0
JSON_HEAD = {"Content-Type": "application/json"}


def stamp(path, when):
    os.utime(path, (when, when))
    return path


def event(path, ts, kind="edit"):
    return json.dumps({"v": 0, "harness": "claude-code", "ts": ts, "session": "s", "cwd": "c", "kind": kind, "summary": "x", "file": str(path)}) + "\n"


class Setup:
    """A world with an old session behind it, a clock, and an event log the Terminal bridge points at."""

    def __init__(self, world, serve, monkeypatch, terminal):
        self.world, self.clock = world, [T]
        self.log = world.base / "terminal-data" / "events.jsonl"
        self.log.parent.mkdir()
        monkeypatch.setenv("ISAYA_HOME", str(self.log.parent))
        self.a = stamp(write(world.alpha / "a.md", "a\n"), T - 100)
        self.b = stamp(write(world.alpha / "b.md", "b\n"), T - 50)
        self.app = world.app()
        self.app.visits = visits.Visits(self.app.settings.home, clock=lambda: self.clock[0])
        self.app.visits.touch()  # yesterday's session
        self.clock[0] += 7 * HOUR
        self.client = serve(self.app)

    def changes(self):
        code, out = self.client.get_json("/api/changes")
        assert code == 200
        return out

    def names(self, out=None):
        out = out or self.changes()
        rows = {f["id"]: f["name"] for f in self.client.get_json("/api/files")[1]["files"]}
        return {rows[c["id"]]: c["by"] for c in out["changed"]}

    def post(self, body, **kw):
        return self.client.request("POST", "/api/visit", body=json.dumps(body).encode(), headers=JSON_HEAD, **kw)


@pytest.fixture
def s(world, serve, monkeypatch, terminal):
    return Setup(world, serve, monkeypatch, terminal)


def test_changes_needs_the_token(s):
    assert s.client.get("/api/changes", token=False)[0].status == 403
    assert s.post({"start": True}, token=False)[0].status == 403


def test_nothing_changed(s):
    out = s.changes()
    assert out["changed"] == [] and out["base"] == T and out["more"] == 0


def test_a_file_newer_than_the_last_visit_is_changed_and_by_you_without_a_log(s):
    stamp(s.a, s.clock[0] - 60)
    out = s.changes()
    assert s.names(out) == {"a.md": "you"} and out["agents"] is False


def test_an_edit_event_after_it_was_last_seen_makes_it_by_an_agent(s):
    stamp(s.a, s.clock[0] - 60)
    new = stamp(write(s.world.alpha / "c.md", "c\n"), s.clock[0] - 30)
    s.log.write_text(event(s.a, s.clock[0] - 59.5) + event(s.b, s.clock[0] - 10, "read") + event(s.world.alpha / "x.md", 1), encoding="utf-8")
    out = s.changes()
    assert s.names(out) == {"a.md": "agent", "c.md": "you"} and out["agents"] is True and new.exists()
    assert [c["mtime"] for c in out["changed"]] == sorted((c["mtime"] for c in out["changed"]), reverse=True)


def test_by_agent_names_the_files_an_agent_changed_last_new_to_the_person_or_not(s):
    s.log.write_text(event(s.a, T - 99.5) + event(s.b, T - 500), encoding="utf-8")  # a's newest change is the agent's; b changed after the agent
    out = s.changes()
    ids = {f["name"]: f["id"] for f in s.client.get_json("/api/files")[1]["files"]}
    assert out["by_agent"] == [ids["a.md"]] and out["changed"] == []


def test_an_old_edit_event_does_not_make_a_new_change_by_an_agent(s):
    s.log.write_text(event(s.a, T - 3 * HOUR), encoding="utf-8")  # an agent edited it, long before the last visit
    stamp(s.a, s.clock[0] - 60)  # and then someone else did
    assert s.names() == {"a.md": "you"}


def test_a_look_clears_it_until_it_changes_again(s):
    stamp(s.a, s.clock[0] - 60)
    assert "a.md" in s.names()
    assert s.post({"path": str(s.a)})[0].status == 200
    assert s.names() == {}
    s.clock[0] += 60
    stamp(s.a, s.clock[0] - 5)
    assert "a.md" in s.names()


def test_a_look_at_a_file_that_is_not_listed_is_refused(s):
    outside = write(s.world.outside / "o.md", "x\n")
    stamp(outside, s.clock[0] - 5)
    before = (s.app.visits.version, dict(s.app.visits._files))
    for path in (outside, str(s.a) + ":stream", s.world.alpha / ".." / "outside" / "o.md", write(s.world.alpha / "n.txt", "x"), "", str(s.a) + "\0"):
        assert s.post({"path": str(path)})[0].status == 403, path
    assert (s.app.visits.version, s.app.visits._files) == before
    assert str(outside) not in json.dumps(s.changes())


def test_a_visit_needs_a_path_or_start(s):
    for body in ({}, {"path": 5}, {"path": None}, {"start": "yes"}, {"id": "0123456789abcdef"}):
        assert s.post(body)[0].status == 400, body
    r, _ = s.client.request("POST", "/api/visit", body=b"{}", headers={"Content-Type": "text/plain"})
    assert r.status == 415


def test_start_is_handed_out_once(s):
    r, data = s.post({"start": True})
    out = json.loads(data)["start"]
    assert r.status == 200 and out["first_run"] is False and out["away"] == 7 * HOUR
    assert json.loads(s.post({"start": True})[1]) == {"start": None}


def test_the_tick_tells_when_who_changed_what_could_have_moved(s):
    first = s.client.get_json("/api/tick")[1]["changes"]
    assert s.client.get_json("/api/tick")[1]["changes"] == first
    s.log.write_text(event(s.a, s.clock[0]), encoding="utf-8")
    assert s.client.get_json("/api/tick")[1]["changes"] > first
    again = s.client.get_json("/api/tick")[1]["changes"]
    s.post({"path": str(s.a)})
    assert s.client.get_json("/api/tick")[1]["changes"] > again


def test_a_broken_visits_file_is_an_empty_start_not_a_crash(world, serve, terminal):
    write(world.alpha / "a.md", "a\n")
    write(world.base / "md-home" / "visits.json", "{broken")
    client = serve(world.app())
    code, out = client.get_json("/api/changes")
    assert code == 200 and out["changed"] == [] and out["base"] is None
    assert json.loads(client.request("POST", "/api/visit", body=b'{"start": true}', headers=JSON_HEAD)[1])["start"]["first_run"] is True


def test_the_vault_off_means_everything_is_yours(s, terminal, monkeypatch):
    stamp(s.a, s.clock[0] - 60)
    note = stamp(write(s.world.workbench / "n.md", "n\n"), s.clock[0] - 30)
    s.log.write_text(event(s.a, s.clock[0] - 59) + event(note, s.clock[0] - 29), encoding="utf-8")
    assert s.names()["a.md"] == "agent"
    monkeypatch.setattr(terminal.core.vault, "vault_setting", lambda *a, **k: None)
    s.clock[0] += 1
    s.world.app()  # a new app reads the same visits.json
    out = s.changes()
    assert out["agents"] is False and set(s.names(out).values()) <= {"you"} and "n.md" in s.names(out)


def test_no_log_is_a_calm_state(s):
    stamp(s.a, s.clock[0] - 60)
    assert not s.log.exists()
    out = s.changes()
    assert out["agents"] is False and s.names(out) == {"a.md": "you"}


def test_without_the_terminal_there_is_nothing_to_show(world, serve, monkeypatch):
    world.configure(terminal=str(world.base / "nothing"))
    monkeypatch.delenv("ISAYA_TERMINAL")
    client = serve(world.app())
    code, out = client.get_json("/api/changes")
    assert code == 200 and out["changed"] == [] and out["agents"] is False
    assert client.request("POST", "/api/visit", body=json.dumps({"path": "C:/nowhere/x.md"}).encode(), headers=JSON_HEAD)[0].status == 403


def test_a_hidden_pointer_only_file_is_not_a_change(s):
    ptr = stamp(write(s.world.alpha / "CLAUDE.md", "@AGENTS.md\n"), s.clock[0] - 5)
    assert ptr.exists() and "CLAUDE.md" not in s.names()


def test_a_broken_event_log_changes_nothing_else(s):
    stamp(s.a, s.clock[0] - 60)
    s.log.write_bytes(b"\xff\xfe\n{nope\n" + event(s.a, s.clock[0] - 59).encode() + b'{"kind": "edit"')
    assert s.names() == {"a.md": "agent"}
