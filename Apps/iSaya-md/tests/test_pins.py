"""Comments in iSaya-md: what a moved file does to its pins, the app, the routes, and that no `.md` is ever touched. The store itself
is isaya-core's (isaya_core.comments), tested there."""
import json
import shutil
import threading
import time
from pathlib import Path

import pytest

from conftest import REPO, write
from isaya_core import comments
from isaya_core.ids import file_id, path_key as key
from isaya_md import pins

LONG = "This paragraph has enough words in it to say where its file went, and nothing else in the world reads like it."
OTHER = "A second paragraph that also has plenty of words of its own, so that two pins have something real to go on."
BODY = f"# Title\n\n{LONG}\n\n## Notes\n\n{OTHER}\n"


# ---------- a moved file, by content

def row(path, size=100):
    return {"path": path, "id": file_id(path), "size": size}


def pin_on(block, kind="paragraph"):
    return {"el": kind, "anchor": comments.make_anchor(block, 0, "")}


def moves(wanted, texts, **kw):
    rows = [row(p, len(t)) for p, t in texts.items()]
    clear, holding = pins.find_moves(wanted, rows, lambda r: texts[r["path"]], **kw)
    return {k: r["path"] for k, r in clear.items()}, {k: sorted(r["path"] for r in rs) for k, rs in holding.items()}


def test_one_file_with_the_block_is_a_clear_match():
    clear, _ = moves({"old": [pin_on(LONG)]}, {"new": BODY, "other": "# Something else\n\nNot the same text at all.\n"})
    assert clear == {"old": "new"}


def test_a_file_copied_to_two_places_is_not_clear():
    clear, holding = moves({"old": [pin_on(LONG), pin_on(OTHER)]}, {"one": BODY, "two": BODY})
    assert clear == {} and holding == {"old": ["one", "two"]}


def test_a_second_file_with_only_one_of_the_blocks_is_enough_for_unclear():
    clear, _ = moves({"old": [pin_on(LONG), pin_on(OTHER)]}, {"one": BODY, "two": f"Quoted:\n\n{LONG}\n"})
    assert clear == {}


@pytest.mark.parametrize("pin", [pin_on("## Notes", "heading"), pin_on("Short block."), pin_on("onewordthatisverylongbutprovesnothingaboutanythingatall"),
                                 pin_on("## A very long heading that many files could have as a heading", "heading")], ids=["heading", "short", "one-word", "long-heading"])
def test_a_short_or_common_block_proves_nothing(pin):
    text = "## Notes\n\nShort block.\n\nonewordthatisverylongbutprovesnothingaboutanythingatall\n\n## A very long heading that many files could have as a heading\n"
    assert moves({"old": [pin]}, {"new": text}) == ({}, {})


def test_a_block_edited_on_the_way_does_not_stop_the_others():
    clear, _ = moves({"old": [pin_on(LONG), pin_on(OTHER)]}, {"new": f"# Title\n\n{LONG}\n\nRewritten.\n"})
    assert clear == {"old": "new"}


def test_one_quoted_paragraph_out_of_many_is_not_the_same_file():
    blocks = [pin_on(f"Paragraph number {n} says something of its own, in many more words than that.") for n in range(3)]
    clear, holding = moves({"old": blocks}, {"new": "Quoted: Paragraph number 1 says something of its own, in many more words than that.\n"})
    assert clear == {} and holding == {"old": ["new"]}


def test_two_pins_on_one_block_are_one_piece_of_evidence():
    clear, _ = moves({"old": [pin_on(LONG), pin_on(LONG), pin_on(OTHER)]}, {"new": f"{LONG}\n"})
    assert clear == {"old": "new"}  # one of two different blocks: half


def test_a_search_that_hit_its_limit_proves_nothing():
    texts = {"new": BODY, "unseen": BODY + " " * 500}
    clear, _ = moves({"old": [pin_on(LONG)]}, texts, budget=len(BODY) + 10)
    assert clear == {}


def test_a_file_that_could_not_be_read_may_be_the_second_copy():
    rows = [row("new"), row("held")]
    clear, _ = pins.find_moves({"old": [pin_on(LONG)]}, rows, lambda r: BODY if r["path"] == "new" else None)
    assert clear == {}


def test_find_moves_says_whether_it_looked_everywhere():
    rows = [row("new"), row("held")]
    status = {}
    pins.find_moves({"old": [pin_on(LONG)]}, rows, lambda r: BODY if r["path"] == "new" else None, status=status)
    assert status == {"complete": False}
    pins.find_moves({"old": [pin_on(LONG)]}, rows, lambda r: BODY, status=status)
    assert status == {"complete": True}


# ---------- the app

@pytest.fixture
def setup(world):
    world.file = write(world.alpha / "a.md", BODY)
    app = world.app()
    return world, app


def settle(app):
    app.tick()
    app.seeker.wait()
    app.seeker.search()  # the tick only starts it; a second look finds what the first one changed
    app.seeker.wait()


def pin_file(app, path, block=LONG, pos=1):
    return app.pins.add(str(path), "note", block, pos, "# Title", "paragraph")


def view_ids(app):
    return {k: [p["id"] for p in v] for k, v in app.pins_view()["files"].items()}


def test_the_tick_counts_the_store(setup):
    world, app = setup
    app.tick()
    app.seeker.wait()  # the first tick starts a search, and its end counts too
    first = app.tick()["pins"]
    assert app.tick()["pins"] == first
    comments.Comments(app.pins.home).add(str(world.file), "from another program", LONG, 1, "", "paragraph")
    assert app.tick()["pins"] != first


def test_a_moved_file_keeps_its_pins(setup):
    world, app = setup
    pin = pin_file(app, world.file)
    anchor = dict(pin["anchor"])
    settle(app)
    target = world.beta / "docs" / "moved.md"
    target.parent.mkdir()
    shutil.move(world.file, target)
    settle(app)
    view = app.pins_view()
    assert view["lost"] == []
    assert view_ids(app) == {file_id(target): [pin["id"]]}
    assert view["files"][file_id(target)][0]["anchor"] == anchor


def test_a_copy_makes_it_unclear_and_the_pins_become_lost(setup):
    world, app = setup
    pin = pin_file(app, world.file)
    one, two = world.alpha / "one.md", world.beta / "two.md"
    shutil.copy(world.file, one)
    shutil.copy(world.file, two)
    world.file.unlink()
    settle(app)
    view = app.pins_view()
    assert view["files"] == {}
    assert [p["id"] for p in view["lost"][0]["pins"]] == [pin["id"]]
    assert view["lost"][0]["path"] == str(world.file) and view["lost"][0]["name"] == "a.md"
    assert sorted(view["lost"][0]["near"]) == sorted([file_id(one), file_id(two)])


def test_the_tick_tells_when_a_search_ended(setup, monkeypatch):
    """A search that stays unclear writes nothing, so without this the page would keep saying it is still looking."""
    world, app = setup
    pin_file(app, world.file)
    app.tick()
    app.seeker.wait()
    gate = threading.Event()
    monkeypatch.setattr(pins, "find_moves", lambda *a, **k: (gate.wait(10), ({}, {}))[1])
    shutil.copy(world.file, world.alpha / "one.md")
    world.file.unlink()
    during = app.tick()["pins"]
    assert app.pins_view()["searching"] is True
    gate.set()
    app.seeker.wait()
    assert app.pins_view()["searching"] is False and app.tick()["pins"] != during


def test_a_lost_pin_on_a_short_block_stays_lost(setup):
    world, app = setup
    pin_file(app, world.file, block="## Notes", pos=2)
    shutil.move(world.file, world.alpha / "moved.md")
    settle(app)
    assert len(app.pins_view()["lost"]) == 1


def test_a_file_that_comes_back_has_its_pins_back(setup):
    world, app = setup
    pin = pin_file(app, world.file, block="## Notes", pos=2)
    aside = world.outside / "a.md"
    shutil.move(world.file, aside)
    settle(app)
    assert len(app.pins_view()["lost"]) == 1
    shutil.move(aside, world.file)
    settle(app)
    view = app.pins_view()
    assert view["lost"] == [] and view_ids(app) == {file_id(world.file): [pin["id"]]}


def test_the_pins_follow_a_file_back_again(setup):
    world, app = setup
    pin = pin_file(app, world.file)
    other = world.alpha / "moved.md"
    shutil.move(world.file, other)
    settle(app)
    shutil.move(other, world.file)
    settle(app)
    assert view_ids(app) == {file_id(world.file): [pin["id"]]}


def test_lost_pins_attach_by_hand(setup):
    world, app = setup
    pin = pin_file(app, world.file, block="## Notes", pos=2)
    target = write(world.alpha / "b.md", "# Other\n")
    group = file_id(world.file)
    world.file.unlink()
    settle(app)
    app.pins.attach(group, str(target), app.index.current().by_key)
    assert view_ids(app) == {file_id(target): [pin["id"]]}
    assert app.pins_view()["lost"] == []


def test_a_pin_on_a_listed_file_is_not_lost_and_cannot_be_attached(setup):
    world, app = setup
    pin_file(app, world.file)
    target = write(world.alpha / "b.md", "# Other\n")
    with pytest.raises(comments.Missing):
        app.pins.attach(file_id(world.file), str(target), app.index.current().by_key)


def test_without_the_project_list_nothing_moves_and_nothing_counts_as_lost(setup, monkeypatch):
    world, app = setup
    pin_file(app, world.file)
    write(world.workbench / "copy.md", BODY)
    monkeypatch.setenv("ISAYA_VAULT", str(world.base / "no-such-vault"))
    app.index.refresh_now()
    app.terminal.projects = lambda: no_projects()
    app.index.refresh_now()
    settle(app)
    view = app.pins_view()
    assert view["lost"] == [] and view["waiting"] == 1
    assert key(world.file) in app.pins.data()["files"]


def no_projects():
    from isaya_md.terminal import Projects
    return Projects("unreadable")


def test_without_a_terminal_there_is_a_clear_answer_and_no_crash(world, monkeypatch, tmp_path):
    monkeypatch.setenv("ISAYA_TERMINAL", str(tmp_path / "nothing"))
    app = world.app()
    pin_file(app, world.alpha / "a.md")
    app.tick()
    app.seeker.wait()
    view = app.pins_view()
    assert view["files"] == {} and view["lost"] == [] and view["waiting"] == 1


def test_a_missing_source_stops_the_search(setup):
    world, app = setup
    write(world.workbench / "n.md", BODY)
    pin_file(app, world.workbench / "n.md")
    moved = write(world.alpha / "n-copy.md", BODY + "\nMore.\n")
    assert moved.exists()
    shutil.rmtree(world.workbench)
    settle(app)
    assert key(world.workbench / "n.md") in app.pins.data()["files"]
    assert app.pins_view()["lost"] == [] and app.pins_view()["waiting"] == 1


def test_a_path_still_on_disk_did_not_move(setup):
    world, app = setup
    outside = write(world.outside / "a.md", BODY)
    pin_file(app, outside)
    settle(app)
    assert key(outside) in app.pins.data()["files"]


def test_the_search_runs_only_when_the_listed_paths_changed(setup, monkeypatch):
    world, app = setup
    pin_file(app, world.file, block="## Notes", pos=2)
    write(world.alpha / "keep.md", "# Keep\n")
    world.file.unlink()
    calls = []
    real = pins.find_moves
    monkeypatch.setattr(pins, "find_moves", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    settle(app)
    assert len(calls) == 1
    write(world.alpha / "keep.md", "# Keep\n\nSaved again, with new text.\n")
    settle(app)
    settle(app)
    assert len(calls) == 1
    write(world.alpha / "new.md", "# New\n")
    settle(app)
    assert len(calls) == 2


def test_nothing_is_searched_while_every_pinned_path_is_listed(setup, monkeypatch):
    world, app = setup
    pin_file(app, world.file)
    monkeypatch.setattr(pins, "find_moves", lambda *a, **k: pytest.fail("no search needed"))
    write(world.alpha / "new.md", "# New\n")
    settle(app)


def test_a_tick_does_not_wait_for_the_search(setup, monkeypatch):
    world, app = setup
    pin_file(app, world.file)
    world.file.unlink()
    gate = threading.Event()
    monkeypatch.setattr(pins, "find_moves", lambda *a, **k: (gate.wait(10), ({}, {}))[1])
    began = time.monotonic()
    app.tick()
    assert time.monotonic() - began < 5 and app.pins_view()["searching"] is True
    gate.set()
    app.seeker.wait()
    assert app.pins_view()["searching"] is False


def test_a_search_that_fails_says_so(setup, monkeypatch):
    world, app = setup
    pin_file(app, world.file)
    world.file.unlink()
    monkeypatch.setattr(pins, "find_moves", lambda *a, **k: 1 / 0)
    app.tick()
    app.seeker.wait()
    assert any("search" in n for n in app.pins_view()["notices"])


def test_a_broken_store_tells_the_person_in_the_view_and_the_status(setup):
    world, app = setup
    write(Path(app.pins.path), "{broken")
    view = app.pins_view()
    assert view["aside"] is True and "kept as comments.broken-" in view["notices"][0]
    assert any("comments.broken-" in r for r in app.status()["reasons"])
    assert "comments.broken-" not in app.pins_view()["notices"][0].split("kept as ")[0]


# ---------- the routes

def post(client, body, headers=None, **kw):
    sent = {"Content-Type": "application/json", **(headers or {})}
    answer, data = client.request("POST", "/api/pin", body=json.dumps(body).encode(), headers=sent, **kw)
    return answer.status, json.loads(data)


def add_body(path, **changes):
    return {"op": "add", "path": str(path), "text": "note", "block": LONG, "pos": 1, "heading": "# Title", "kind": "paragraph", **changes}


@pytest.fixture
def live(setup, serve):
    world, app = setup
    return world, serve(app)


def first_pin(client, path):
    return client.get_json("/api/pins")[1]["files"][file_id(path)][0]


def test_the_routes_need_the_token_and_the_origin(live):
    world, client = live
    assert client.get("/api/pins", token=False)[0].status == 403
    assert post(client, add_body(world.file), token=False)[0] == 403
    assert post(client, add_body(world.file), headers={"Origin": "https://evil.example"})[0] == 403
    answer, _ = client.request("POST", "/api/pin", body=b"op=add", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert answer.status == 415
    assert not Path(client.app.pins.path).exists()


def test_add_goes_through_the_file_list(live):
    world, client = live
    outside = write(world.outside / "x.md", BODY)
    assert post(client, add_body(outside))[0] == 403
    assert post(client, add_body(str(world.file) + ":stream"))[0] == 403
    assert post(client, add_body(world.file))[0] == 200
    pin = first_pin(client, world.file)
    assert pin["text"] == "note" and pin["state"] == "open" and len(pin["id"]) == 8


def test_the_anchor_is_made_by_the_server_from_saved_text(live):
    world, client = live
    status, answer = post(client, add_body(world.file, block="This text is only in the page, not on the disk."))
    assert status == 409 and answer["error"] == "changed"
    assert post(client, add_body(world.file, hash="f" * 32, id="deadbeef", state="done"))[0] == 200
    pin = first_pin(client, world.file)
    assert pin["id"] != "deadbeef" and pin["state"] == "open" and pin["anchor"]["hash"] != "f" * 32


@pytest.mark.parametrize("change", [{"text": ""}, {"text": "   "}, {"text": 5}, {"block": ""}, {"block": 1}, {"pos": -1}, {"pos": True}, {"pos": "1"},
                                    {"heading": None}, {"kind": "script"}, {"kind": ["paragraph"]}], ids=str)
def test_add_refuses_what_is_not_a_pin(live, change):
    world, client = live
    assert post(client, add_body(world.file, **change))[0] == 400


def test_length_caps(live):
    world, client = live
    assert post(client, add_body(world.file, text="x" * (comments.MAX_TEXT + 1)))[0] == 413
    assert post(client, add_body(world.file, block="x" * (comments.MAX_BLOCK + 1)))[0] == 413
    assert post(client, add_body(world.file, text="x" * comments.MAX_TEXT))[0] == 200


def test_a_file_has_a_limit_for_new_pins(live, monkeypatch):
    world, client = live
    monkeypatch.setattr(comments, "MAX_PER_FILE", 1)
    assert post(client, add_body(world.file))[0] == 200
    assert post(client, add_body(world.file))[0] == 413


def test_edit_done_delete_and_undo(live):
    world, client = live
    post(client, add_body(world.file))
    pin_id = first_pin(client, world.file)["id"]
    assert post(client, {"op": "edit", "id": pin_id, "text": "<b>rewritten</b>"})[0] == 200
    assert first_pin(client, world.file)["text"] == "<b>rewritten</b>"
    client.app.pins.set_state(pin_id, "needs", reason="which one?")
    assert first_pin(client, world.file)["reason"] == "which one?"
    assert post(client, {"op": "done", "id": pin_id})[0] == 200
    assert first_pin(client, world.file)["state"] == "done"
    assert post(client, {"op": "delete", "id": pin_id})[0] == 200
    assert client.get_json("/api/pins")[1]["files"] == {}
    assert post(client, {"op": "restore", "id": pin_id})[0] == 200
    assert first_pin(client, world.file)["id"] == pin_id


@pytest.mark.parametrize("body", [{"op": "edit", "id": "../x", "text": "a"}, {"op": "delete"}, {"op": "delete", "id": 7}, {"op": "nothing", "id": "00000000"}, {}], ids=str)
def test_bad_changes_are_refused(live, body):
    _, client = live
    assert post(client, body)[0] == 400


def test_an_id_that_is_not_there(live):
    _, client = live
    assert post(client, {"op": "delete", "id": "00000000"})[0] == 404


def test_repin_and_attach_go_through_the_file_list(live):
    world, client = live
    post(client, add_body(world.file))
    pin_id = first_pin(client, world.file)["id"]
    body = {"op": "repin", "id": pin_id, "path": str(world.file), "block": OTHER, "pos": 3, "heading": "## Notes", "kind": "paragraph"}
    assert post(client, body)[0] == 200
    assert first_pin(client, world.file)["anchor"]["pos"] == 3
    outside = write(world.outside / "x.md", BODY)
    assert post(client, {**body, "path": str(outside)})[0] == 403
    group = file_id(world.file)
    target = write(world.alpha / "b.md", "# B\n")
    assert post(client, {"op": "attach", "group": group, "path": str(outside)})[0] == 403
    assert post(client, {"op": "attach", "group": "nope", "path": str(target)})[0] == 400
    assert post(client, {"op": "attach", "group": group, "path": str(target)})[0] == 404  # its file is still listed
    world.file.unlink()
    assert post(client, {"op": "attach", "group": group, "path": str(target)})[0] == 200
    assert first_pin(client, target)["id"] == pin_id


def test_a_write_that_fails_reaches_the_person(live, monkeypatch):
    world, client = live
    monkeypatch.setattr(comments.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    status, answer = post(client, add_body(world.file))
    assert status == 503 and answer["error"] == "write_failed" and "could not be saved" in answer["reason"]


def test_a_comment_card_does_not_look_like_the_layouts_pin_button():
    """layout.js treats every click under [data-pin] as its own Pin button."""
    for name in ("map-comments.js", "page-pins.js", "pin-card.js"):
        source = (REPO / "static" / "js" / name).read_text("utf-8")
        assert "dataset.pin " not in source and "[data-pin" not in source


def test_the_page_box_and_the_map_share_one_card_maker():
    js = REPO / "static" / "js"
    assert "export function pinCard" in (js / "pin-card.js").read_text("utf-8")
    for name in ("map-comments.js", "page-pins.js"):
        source = (js / name).read_text("utf-8")
        assert 'from "./pin-card.js"' in source and "pinCard(" in source
    assert 'make("textarea")' not in (js / "map-comments.js").read_text("utf-8")  # the Edit area is made in the shared card only


def test_a_mark_no_longer_unfolds_the_map():
    for path in (REPO / "static" / "js").glob("*.js"):
        source = path.read_text("utf-8")
        assert "isaya-md:pin-row" not in source and "revealPin" not in source


def test_pin_text_is_never_part_of_a_url():
    source = (REPO / "static" / "js" / "pins.js").read_text("utf-8")
    assert 'api.get("/api/pins")' in source and 'api.post("/api/pin", body)' in source
    assert source.count("api.get(") == 1


# ---------- the Markdown stays as it is

def facts(folder):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file() and ".git" not in p.parts}


def test_no_pin_ever_touches_a_file_of_the_person(live):
    world, client = live
    write(world.alpha / "crlf.md", b"# Title\r\n\r\nOne line.\r\n\r\n" + LONG.encode() + b"  \r\n")
    other = write(world.beta / "b.md", "# B\n")
    roots = [world.alpha, world.beta]
    before = {p: v for r in roots for p, v in facts(r).items()}

    assert post(client, add_body(world.file))[0] == 200
    pin_id = first_pin(client, world.file)["id"]
    post(client, {"op": "edit", "id": pin_id, "text": "again"})
    post(client, {"op": "repin", "id": pin_id, "path": str(world.file), "block": OTHER, "pos": 3, "heading": "## Notes", "kind": "paragraph"})
    post(client, {"op": "delete", "id": pin_id})
    post(client, {"op": "restore", "id": pin_id})
    post(client, {"op": "done", "id": pin_id})
    client.get_json("/api/pins")
    assert {p: v for r in roots for p, v in facts(r).items()} == before

    # a moved file: the bytes go along untouched, and nothing else changes
    target = world.beta / "moved.md"
    moved = before.pop(world.file)
    shutil.move(world.file, target)
    settle(client.app)
    assert first_pin(client, target)["id"] == pin_id
    after = {p: v for r in roots for p, v in facts(r).items()}
    assert after.pop(target) == moved
    assert after == before

    # lost, and attached by hand
    group = file_id(target)
    target.unlink()
    client.app.pins.set_text(pin_id, "still here")
    settle(client.app)
    post(client, {"op": "attach", "group": group, "path": str(other)})
    assert {p: v for r in roots for p, v in facts(r).items()} == before


def test_the_app_never_writes_the_store_itself():
    """Every write of comments goes through isaya-core's store (its lock, its whole write)."""
    source = (REPO / "isaya_md" / "pins.py").read_text("utf-8")
    assert "open(" not in source and "os.replace(" not in source and "os.rename(" not in source and "json.dump" not in source
