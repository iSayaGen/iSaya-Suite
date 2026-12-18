"""The Later notes in Pick up: GET and POST /api/later, through isaya_core.notes. A temp later.json only, never the real one."""
import json

import pytest

from conftest import write

JSON_HEAD = {"Content-Type": "application/json"}


class Ctx:
    def __init__(self, world, serve, monkeypatch, terminal):
        self.world, self.terminal = world, terminal
        self.later = world.base / "isaya-data" / "later.json"  # the core's shared data folder
        self.later.parent.mkdir()
        (world.base / "terminal-data").mkdir()  # the Terminal's data folder: no old later.json in it
        monkeypatch.setenv("ISAYA_DATA", str(self.later.parent))
        monkeypatch.setenv("ISAYA_HOME", str(world.base / "terminal-data"))
        self.serve = serve
        self.client = serve(world.app())

    def put(self, items):
        write(self.later, json.dumps({"v": 1, "notes": items}))  # later.json format 1 (isaya_core formats/later.md)

    def items(self):
        return json.loads(self.later.read_text(encoding="utf-8"))["notes"]

    def post(self, body, **kw):
        r, data = self.client.request("POST", "/api/later", body=json.dumps(body).encode(), headers=JSON_HEAD, **kw)
        return r.status, json.loads(data)


@pytest.fixture
def c(world, serve, monkeypatch, terminal):
    return Ctx(world, serve, monkeypatch, terminal)


def note(i, ts, text="x", project="", done=False):
    return {"id": i, "ts": ts, "text": text, "project": project, "done": done}


def test_the_heartbeat_says_when_the_notes_file_changed(c):
    c.put([note("1.000", 100)])
    first = c.client.get_json("/api/tick")[1]["later"]
    assert first and c.client.get_json("/api/tick")[1]["later"] == first
    c.put([note("1.000", 100), note("2.000", 200)])
    assert c.client.get_json("/api/tick")[1]["later"] != first
    c.later.unlink()
    assert c.client.get_json("/api/tick")[1]["later"] is None


def test_the_open_notes_newest_first_with_a_group_and_no_path(c):
    c.put([note("1.000", 100, "old", str(c.world.alpha)), note("2.000", 300, "done one", done=True), note("3.000", 200, "<b>x</b>", "D:\\work\\Apps\\beta\\"), note("4.000", 400, "new")])
    code, out = c.client.get_json("/api/later")
    assert code == 200 and out["available"] is True
    assert [(i["id"], i["group"]) for i in out["items"]] == [("4.000", "General"), ("3.000", "beta"), ("1.000", "alpha-dev")]
    assert out["items"][1]["text"] == "<b>x</b>" and out["items"][0]["ts"] == 400
    assert set(out["items"][0]) == {"id", "text", "group", "ts"}
    assert "work" not in json.dumps(out) and str(c.world.base) not in json.dumps(out)


def test_at_most_200_and_odd_entries_are_skipped(c):
    c.put([note(f"{n}.0", n) for n in range(250)] + ["junk", {"id": 5}, {"id": "x", "text": 3}])
    out = c.client.get_json("/api/later")[1]
    assert len(out["items"]) == 200 and out["items"][0]["id"] == "249.0"


def test_no_notes_file_is_an_empty_list_that_is_available(c):
    assert c.client.get_json("/api/later")[1] == {"available": True, "items": []}


def test_tick_and_untick(c):
    c.put([note("1.0", 1, "a"), note("2.0", 2, "b")])
    assert c.post({"id": "1.0", "done": True}) == (200, {"ok": True})
    assert [i["done"] for i in c.items()] == [True, False]
    assert [i["id"] for i in c.client.get_json("/api/later")[1]["items"]] == ["2.0"]
    assert c.post({"id": "1.0", "done": False})[0] == 200  # a done note can be put back
    assert [i["done"] for i in c.items()] == [False, False]


def test_an_unknown_id_is_404_and_changes_nothing(c):
    c.put([note("1.0", 1)])
    before = c.later.read_bytes()
    assert c.post({"id": "9.9", "done": True})[0] == 404
    assert c.later.read_bytes() == before


def test_bad_bodies_are_400(c):
    c.put([note("1.0", 1)])
    for body in ({"id": "1.0", "done": "yes"}, {"id": "1.0", "done": 1}, {"id": "1.0"}, {"done": True}, {"id": 1.0, "done": True}, {"id": "", "done": True}, {"id": "1" * 41, "done": True}):
        assert c.post(body)[0] == 400, body
    assert c.items()[0]["done"] is False


def test_the_token_and_origin_rules_apply(c):
    c.put([note("1.0", 1)])
    assert c.client.get("/api/later", token=False)[0].status == 403
    r, _ = c.client.request("POST", "/api/later", body=b'{"id": "1.0", "done": true}', headers=JSON_HEAD, token=False)
    assert r.status == 403
    r, _ = c.client.request("POST", "/api/later", body=b'{"id": "1.0", "done": true}', headers={**JSON_HEAD, "Origin": "http://evil.example"})
    assert r.status == 403
    r, _ = c.client.request("POST", "/api/later", body=b'{"id": "1.0", "done": true}', headers={"Content-Type": "text/plain"})
    assert r.status != 200
    assert c.items()[0]["done"] is False


def test_a_failed_write_is_reported(c, monkeypatch):
    c.put([note("1.0", 1)])
    from isaya_core import notes

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(notes, "later_change", boom)
    code, out = c.post({"id": "1.0", "done": True})
    assert code == 500 and out["error"] == "write_failed" and "OSError" in out["reason"]


def test_a_save_that_did_not_reach_the_file_is_not_called_success(c, monkeypatch):
    c.put([note("1.0", 1)])
    from isaya_core import notes
    monkeypatch.setattr(notes, "later_change", lambda *a, **k: None)  # a save that did not reach the file
    code, out = c.post({"id": "1.0", "done": True})
    assert code == 500 and "could not be written" in out["reason"]


def test_without_the_terminal_the_notes_still_list_add_and_tick(c, monkeypatch):
    """The Later notes need only the core: with the Terminal's folder gone, Pick up still lists, parks and ticks them."""
    c.put([note("1.0", 1, "a")])
    c.world.configure(terminal=str(c.world.base / "nothing"))
    monkeypatch.delenv("ISAYA_TERMINAL")
    app = c.world.app()
    assert app.terminal.found is False
    client = c.serve(app)
    assert client.get_json("/api/later") == (200, {"available": True, "items": [{"id": "1.0", "text": "a", "group": "General", "ts": 1}]})
    assert app.terminal.later_add("b") == ""
    r, data = client.request("POST", "/api/later", body=b'{"id": "1.0", "done": true}', headers=JSON_HEAD)
    assert r.status == 200 and json.loads(data) == {"ok": True}
    assert [(i["text"], i["done"]) for i in c.items()] == [("a", True), ("b", False)]
    r, data = client.request("POST", "/api/later", body=b'{"id": "1.0", "done": "x"}', headers=JSON_HEAD)
    assert r.status == 400


def test_notes_in_two_places_are_unavailable_and_a_tick_says_why(c):
    """Before migrate: an old live later.json in the Terminal's data folder next to a new one. Nothing is changed."""
    c.put([note("1.0", 1)])
    write(c.world.base / "terminal-data" / "later.json", "[]")
    before = c.later.read_bytes()
    assert c.client.get_json("/api/later")[1] == {"available": False, "items": []}
    code, out = c.post({"id": "1.0", "done": True})
    assert code == 503 and out["error"] == "no_terminal" and "python -m isaya_core migrate" in out["reason"]
    assert c.later.read_bytes() == before


def test_a_store_error_keeps_its_text_in_add_and_set(c, monkeypatch):
    """Not migrated yet: later_add and later_set say what the core says (run migrate), not only the class name."""
    write(c.world.base / "terminal-data" / "later.json", "[]")
    t = c.world.app().terminal
    assert "python -m isaya_core migrate" in t.later_add("x")
    from isaya_core import notes
    monkeypatch.setattr(notes, "later_change", lambda *a, **k: (_ for _ in ()).throw(notes.StoreError("Run migrate first.")))
    assert t.later_set("1.0", True) == "Run migrate first."
    monkeypatch.setattr(notes, "later_change", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    assert t.later_set("1.0", True) == "The note could not be changed (OSError)."
    assert not c.later.exists()
