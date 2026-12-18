"""comments: the comment store (moved here from iSaya-md), its device-local view of neutral keys, the read-only reader and
the move from iSaya-md's pins.json. Every folder is a temp one."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from isaya_core import comments, ids, keys, store as core_store

REPO = Path(__file__).resolve().parent.parent


def write(path, data):
    Path(path).write_bytes(data)


VECTORS = json.loads((Path(__file__).parent / "pins-vectors.json").read_text(encoding="utf-8"))
LONG = "This paragraph has enough words in it to say where its file went, and nothing else in the world reads like it."
OTHER = "A second paragraph that also has plenty of words of its own, so that two pins have something real to go on."
BODY = f"# Title\n\n{LONG}\n\n## Notes\n\n{OTHER}\n"


def norm_file(text):
    return comments.normalise(text)


def add(store, path="C:/x/a.md", text="note", block=LONG, pos=1, heading="# Title", kind="paragraph"):
    return store.add(path, text, block, pos, heading, kind)


@pytest.fixture
def store(tmp_path):
    return comments.Comments(tmp_path)


# ---------- text

@pytest.mark.parametrize("case", VECTORS, ids=lambda c: c["name"])
def test_normalise_and_hash_follow_the_shared_vectors(case):
    assert comments.normalise(case["text"]) == case["norm"]
    assert comments.digest(case["norm"]) == case["hash"]


def test_a_block_lies_in_its_normalised_file_whatever_the_line_endings():
    text = BODY.replace("\n", "\r\n")
    assert comments.contains(norm_file(text), comments.normalise(LONG))
    assert comments.holds(norm_file(text), comments.make_anchor(LONG, 1, "# Title"))


def test_holds_wants_the_whole_block_and_not_a_piece_of_a_word():
    anchor = comments.make_anchor("some words here", 0, "")
    assert comments.holds("x some words here y", anchor)
    assert not comments.holds("awesome words here", anchor)
    assert not comments.holds("some words hereafter", anchor)
    assert not comments.holds("some words", anchor)  # shorter than the block: no reading past the end


def test_a_block_longer_than_the_sample_is_found_by_its_hash():
    block = " ".join(f"word{i}" for i in range(1000))
    anchor = comments.make_anchor(block, 0, "")
    assert len(anchor["sample"]) == comments.SAMPLE and anchor["size"] == len(block)
    assert comments.holds(f"before {block} after", anchor)
    assert not comments.holds(f"before {block[:-1]}x after", anchor)


# ---------- the store

def test_a_pin_has_the_terminals_fields_plus_anchor_and_state(store):
    pin = add(store)
    assert {"x", "y", "text", "el", "ts"} <= set(pin)
    assert pin["state"] == "open" and pin["el"] == "paragraph" and pin["anchor"]["pos"] == 1
    assert pin["anchor"]["hash"] == comments.digest(comments.normalise(LONG))
    assert pin["anchor"]["heading"] == "# Title"
    assert pin["anchor"]["excerpt"] == LONG[:comments.MAX_EXCERPT]
    stored = json.loads(Path(store.path).read_text("utf-8"))
    assert stored["v"] == 2 and [e["path"] for e in stored["files"].values()] == [f"local:{keys.device()}:C:/x/a.md"]
    assert store.data()["files"][ids.path_key("C:/x/a.md")]["path"] == r"C:\x\a.md"  # callers see the local path


def test_ids_differ_over_all_files(store):
    ids = {add(store, path=f"C:/x/{n}.md")["id"] for n in range(20)}
    assert len(ids) == 20


def test_fields_it_does_not_know_are_kept(store):
    pin = add(store)
    data = json.loads(Path(store.path).read_text("utf-8"))
    entry = next(iter(data["files"].values()))
    entry["pins"][0]["future"] = {"keep": True}
    entry["future"] = 1
    Path(store.path).write_text(json.dumps(data), "utf-8")
    store.set_text(pin["id"], "changed")
    again = next(iter(json.loads(Path(store.path).read_text("utf-8"))["files"].values()))
    assert again["pins"][0]["future"] == {"keep": True} and again["future"] == 1


def test_every_change_starts_from_what_another_program_wrote(tmp_path):
    one, two = comments.Comments(tmp_path), comments.Comments(tmp_path)
    add(one)
    add(two)
    add(one)
    assert len(one.data()["files"][ids.path_key("C:/x/a.md")]["pins"]) == 3


def test_a_change_leaves_no_temp_files(store, tmp_path):
    add(store)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["comments.json", "comments.lock"]


def test_a_write_that_fails_is_reported_and_leaves_the_store_as_it_was(store, tmp_path, monkeypatch):
    add(store)
    before = Path(store.path).read_bytes()
    monkeypatch.setattr(comments.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(comments.StoreError):
        add(store)
    assert Path(store.path).read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_a_file_held_for_a_moment_is_written_after_all(store, monkeypatch):
    real, tries = os.replace, []

    def held(*a):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError
        return real(*a)
    monkeypatch.setattr(comments.os, "replace", held)
    monkeypatch.setattr(core_store, "RETRY_SLEEP", 0)
    add(store)
    assert len(tries) == 3


@pytest.mark.parametrize("bad", [b"{broken", b"[]", b'{"v": 1}', b'{"v": 1, "files": {}}', b"\xff\xfe",
                                 b'{"v": 1, "files": {"a": {"path": "a", "pins": [{"id": "x"}]}}}'])
def test_a_broken_file_is_kept_aside_and_never_overwritten(tmp_path, bad):
    store = comments.Comments(tmp_path)
    Path(store.path).write_bytes(bad)
    assert store.data()["files"] == {}
    kept = list(tmp_path.glob("comments.broken-*.json"))
    assert len(kept) == 1 and kept[0].read_bytes() == bad
    assert store.data()["aside"] == [kept[0].name]
    add(store)  # and the app goes on
    assert kept[0].read_bytes() == bad


def test_a_name_that_is_taken_is_never_used(tmp_path):
    store = comments.Comments(tmp_path, clock=lambda: 1000.0)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(1000.0))
    (tmp_path / f"comments.broken-{stamp}.json").write_text("older", "utf-8")
    Path(store.path).write_text("newer", "utf-8")
    store.data()
    assert (tmp_path / f"comments.broken-{stamp}.json").read_text("utf-8") == "older"
    assert (tmp_path / f"comments.broken-{stamp}-1.json").read_text("utf-8") == "newer"


def test_the_line_about_a_broken_file_can_be_put_away_and_the_file_stays(tmp_path):
    store = comments.Comments(tmp_path)
    Path(store.path).write_text("{", "utf-8")
    store.data()
    store.clear_aside()
    assert store.data()["aside"] == []
    assert len(list(tmp_path.glob("comments.broken-*.json"))) == 1


def test_a_file_that_cannot_be_read_is_not_broken_and_nothing_is_written(store, monkeypatch):
    add(store)
    before = Path(store.path).read_bytes()
    monkeypatch.setattr(store, "_load", lambda: (_ for _ in ()).throw(OSError("held")))
    with pytest.raises(comments.StoreError):
        add(store)
    assert Path(store.path).read_bytes() == before
    assert not list(Path(store.home).glob("comments.broken-*"))


def test_reading_gives_the_last_good_answer_when_the_file_cannot_be_read(store, monkeypatch):
    pin = add(store)
    assert store.data()["files"]
    write(Path(store.path), Path(store.path).read_bytes() + b" ")  # it looks changed
    monkeypatch.setattr(store, "_load", lambda: (_ for _ in ()).throw(OSError("held")))
    assert store.data()["files"][ids.path_key("C:/x/a.md")]["pins"][0]["id"] == pin["id"]
    assert "could not be read" in store.trouble
    monkeypatch.undo()
    store.data()
    assert store.trouble == ""


def test_the_version_moves_with_any_program(tmp_path):
    mine, other = comments.Comments(tmp_path), comments.Comments(tmp_path)
    start = mine.version()
    assert mine.version() == start
    add(other)
    moved = mine.version()
    assert moved != start and mine.version() == moved
    add(mine)
    assert mine.version() != moved


def test_delete_waits_in_the_trash_and_undo_brings_it_back(store):
    pin = add(store)
    keep = add(store, text="other")
    store.delete(pin["id"])
    assert [p["id"] for p in store.data()["files"][ids.path_key("C:/x/a.md")]["pins"]] == [keep["id"]]
    store.restore(pin["id"])
    assert {p["id"] for p in store.data()["files"][ids.path_key("C:/x/a.md")]["pins"]} == {pin["id"], keep["id"]}
    with pytest.raises(comments.Missing):
        store.restore(pin["id"])


def test_the_last_pin_of_a_file_can_be_deleted_and_undone(store):
    pin = add(store)
    store.delete(pin["id"])
    assert store.data()["files"] == {}
    store.restore(pin["id"])
    assert store.data()["files"][ids.path_key("C:/x/a.md")]["path"] == r"C:\x\a.md"


def test_state_report_and_reason_for_the_harness(store):
    pin = add(store)
    store.set_state(pin["id"], "needs", report="did it", reason="which one?")
    saved = store.data()["files"][ids.path_key("C:/x/a.md")]["pins"][0]
    assert (saved["state"], saved["report"], saved["reason"]) == ("needs", "did it", "which one?")
    with pytest.raises(ValueError):
        store.set_state(pin["id"], "nonsense")
    with pytest.raises(comments.Missing):
        store.set_state("00000000", "done")


def test_repin_is_the_only_thing_that_changes_an_anchor(store):
    pin = add(store)
    before = dict(pin["anchor"])
    store.set_text(pin["id"], "x")
    store.set_state(pin["id"], "sent")
    assert store.data()["files"][ids.path_key("C:/x/a.md")]["pins"][0]["anchor"] == before
    store.repin(pin["id"], "C:/x/a.md", OTHER, 3, "## Notes", "paragraph")
    now = store.data()["files"][ids.path_key("C:/x/a.md")]["pins"][0]["anchor"]
    assert now["hash"] == comments.digest(comments.normalise(OTHER)) and now["pos"] == 3


# ---------- between programs

HOLD = """
import sys, time
from isaya_core import comments
store = comments.Comments(sys.argv[1])
with store._locked():
    print("held", flush=True)
    time.sleep(60)
"""

ADDS = """
import sys
from isaya_core import comments
store = comments.Comments(sys.argv[1])
for n in range(int(sys.argv[2])):
    store.add("C:/x/a.md", f"{sys.argv[3]}-{n}", "some block", n, "", "paragraph")
"""


def spawn(code, *args, **kw):
    return subprocess.Popen([sys.executable, "-c", code, *map(str, args)], cwd=str(REPO), stdout=subprocess.PIPE, text=True, **kw)


def test_a_lock_left_by_a_dead_process_blocks_nothing(tmp_path):
    holder = spawn(HOLD, tmp_path)
    assert holder.stdout.readline().strip() == "held"
    store = comments.Comments(tmp_path)
    holder.kill()
    holder.wait()
    began = time.monotonic()
    add(store)
    assert time.monotonic() - began < 2


def test_a_lock_that_is_held_too_long_is_an_error_and_not_a_wait_for_ever(tmp_path, monkeypatch):
    holder = spawn(HOLD, tmp_path)
    try:
        assert holder.stdout.readline().strip() == "held"
        monkeypatch.setattr(core_store, "LOCK_WAIT", 0.2)
        with pytest.raises(comments.StoreError):
            add(comments.Comments(tmp_path))
    finally:
        holder.kill()
        holder.wait()


def test_programs_that_write_at_once_lose_nothing(tmp_path):
    workers = [spawn(ADDS, tmp_path, 25, name) for name in "abc"]
    store = comments.Comments(tmp_path)
    threads = [threading.Thread(target=lambda n=n: [add(store, text=f"t{n}-{i}") for i in range(10)]) for n in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for w in workers:
        assert w.wait(60) == 0
    texts = [p["text"] for p in store.data()["files"][ids.path_key("C:/x/a.md")]["pins"]]
    assert len(texts) == 105 and len(set(texts)) == 105



# ---------- neutral keys and the local view

@pytest.fixture
def rooted(tmp_path, monkeypatch):
    """A data folder and an iSaya root of their own; every path below lives under the root."""
    data, root = tmp_path / "Data", tmp_path / "root"
    data.mkdir()
    monkeypatch.setenv("ISAYA_DATA", str(data))
    monkeypatch.setenv("ISAYA_ROOT", str(root))
    monkeypatch.setenv("ISAYA_CORE_HOME", str(tmp_path / "core-home"))
    return data, root


def raw(data):
    return json.loads((data / comments.NAME).read_text("utf-8"))


def test_the_file_holds_neutral_keys_and_callers_see_local_paths(rooted):
    data, root = rooted
    doc = str(root / "Workspaces" / "Demo" / "Plan.md")
    s = comments.Comments()
    pin = add(s, path=doc)
    stored = raw(data)
    assert list(stored["files"]) == ["home:workspaces/demo/plan.md"]
    assert stored["files"]["home:workspaces/demo/plan.md"]["path"] == "home:Workspaces/Demo/Plan.md"
    view = s.data()["files"][ids.path_key(doc)]
    assert view["path"] == doc and view["pins"][0]["id"] == pin["id"]
    s.delete(pin["id"])
    assert raw(data)["trash"][0]["path"] == "home:Workspaces/Demo/Plan.md"
    s.restore(pin["id"])
    assert s.data()["files"][ids.path_key(doc)]["pins"][0]["id"] == pin["id"]


def test_entries_of_another_device_are_kept_and_not_shown(rooted):
    data, root = rooted
    other = {"path": "local:OTHER-BOX:D:\\Elsewhere\\x.md", "pins": [{**PIN, "id": "aaaaaaaa"}], "future": 1}
    unknown = {"path": "music:songs/a.md", "pins": [{**PIN, "id": "bbbbbbbb"}]}
    trash = {"path": "local:OTHER-BOX:D:\\x.md", "pin": {**PIN, "id": "cccccccc"}, "at": 1.0}
    (data / comments.NAME).write_text(json.dumps({"v": 2, "files": {"local:other-box:d:\\elsewhere\\x.md": other,
                                                                       "music:songs/a.md": unknown}, "trash": [trash], "aside": [], "top": 7}), "utf-8")
    s = comments.Comments()
    assert s.data()["files"] == {} and s.data()["trash"] == []
    add(s, path=str(root / "a.md"))
    after = raw(data)
    assert after["files"]["local:other-box:d:\\elsewhere\\x.md"] == other and after["files"]["music:songs/a.md"] == unknown
    assert after["trash"] == [trash] and after["top"] == 7 and len(after["files"]) == 3
    assert {p["id"] for p in s.data()["files"][ids.path_key(root / "a.md")]["pins"]} != set()


def test_the_trash_cut_drops_the_oldest_whichever_device_deleted_it(rooted):
    data, root = rooted
    mine = [{"path": "home:a.md", "pin": {**PIN, "id": f"{n:08x}"}, "at": 100.0 + n} for n in range(comments.TRASH_KEEP)]
    theirs = {"path": "local:OTHER-BOX:D:\\x.md", "pin": {**PIN, "id": "cccccccc"}, "at": 9000.0}  # deleted a minute ago
    odd = {"path": "local:OTHER-BOX:D:\\y.md", "pin": {**PIN, "id": "dddddddd"}}  # no time: counts as the oldest
    (data / comments.NAME).write_text(json.dumps({"v": 2, "files": {}, "trash": [odd, theirs] + mine, "aside": []}), "utf-8")
    s = comments.Comments(clock=lambda: 9100.0)
    s.delete(add(s, path=str(root / "a.md"))["id"])
    ids_ = [t["pin"]["id"] for t in raw(data)["trash"]]
    assert len(ids_) == comments.TRASH_KEEP and "cccccccc" in ids_ and "dddddddd" not in ids_
    assert "00000000" not in ids_ and "00000001" not in ids_  # the two oldest of this device went instead


def test_two_keys_of_one_file_become_one_entry_and_no_pin_is_lost(rooted):
    data, root = rooted
    doc = root / "a.md"
    dev = keys.device()
    (data / comments.NAME).write_text(json.dumps({"v": 2, "files": {
        "home:a.md": {"path": "home:a.md", "pins": [{**PIN, "id": "aaaaaaaa"}]},
        f"local:{dev.lower()}:{str(doc).lower()}": {"path": f"local:{dev}:{doc}", "pins": [{**PIN, "id": "bbbbbbbb"}]}},
        "trash": [], "aside": []}), "utf-8")
    s = comments.Comments()
    assert sorted(p["id"] for p in s.data()["files"][ids.path_key(doc)]["pins"]) == ["aaaaaaaa", "bbbbbbbb"]
    s.set_text("aaaaaaaa", "changed")
    assert list(raw(data)["files"]) == ["home:a.md"] and len(raw(data)["files"]["home:a.md"]["pins"]) == 2


def test_a_newer_format_is_refused_and_left_as_it_is(rooted):
    data, _ = rooted
    (data / comments.NAME).write_text('{"v": 3, "files": {}}', "utf-8")
    s = comments.Comments()
    with pytest.raises(comments.StoreError, match="format 3, newer"):
        add(s)
    assert (data / comments.NAME).read_text("utf-8") == '{"v": 3, "files": {}}' and not list(data.glob("*.broken-*"))
    assert s.data()["files"] == {} and "newer" in s.trouble


def test_a_live_pins_json_refuses_every_call_and_names_migrate(rooted):
    data, _ = rooted
    (data / "pins.json").write_text(json.dumps({"v": 1, "files": {}, "trash": [], "aside": []}), "utf-8")
    s = comments.Comments()
    with pytest.raises(comments.StoreError, match="still in pins.json.*python -m isaya_core migrate"):
        add(s)
    assert not (data / comments.NAME).exists()
    (data / comments.NAME).write_text(json.dumps(comments._empty()), "utf-8")
    with pytest.raises(comments.StoreError, match="two files"):
        add(s)
    assert comments.Reader().read() == {"files": {}, "why": comments.SPLIT}


def test_no_folder_is_a_store_error_with_its_reason(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", "relative\\x")
    s = comments.Comments()
    with pytest.raises(comments.StoreError, match="no folder"):
        add(s)


# ---------- the reader: read only

def test_the_reader_never_creates_locks_renames_or_writes(rooted):
    data, root = rooted
    r = comments.Reader()
    assert r.read() == {"files": {}, "why": ""} and list(data.iterdir()) == []
    doc = root / "Doc.md"
    add(comments.Comments(), path=str(doc))
    (data / comments.LOCK_NAME).unlink()
    before = sorted(p.name for p in data.iterdir())
    got = r.read()
    assert [p["text"] for p in got["files"][ids.path_key(doc)]["pins"]] == ["note"] and got["why"] == ""
    assert sorted(p.name for p in data.iterdir()) == before  # no comments.lock, no temp file
    (data / comments.NAME).write_text("{broken", "utf-8")
    assert r.read()["files"] == {} and "could not be understood" in r.read()["why"]
    assert (data / comments.NAME).read_text("utf-8") == "{broken" and sorted(p.name for p in data.iterdir()) == before
    (data / comments.NAME).write_text('{"v": 9, "files": {}}', "utf-8")
    assert "format 9" in r.read()["why"]


def test_the_reader_follows_changes(rooted):
    data, root = rooted
    s, r = comments.Comments(), comments.Reader()
    add(s, path=str(root / "a.md"))
    assert len(r.read()["files"][ids.path_key(root / "a.md")]["pins"]) == 1
    add(s, path=str(root / "a.md"), text="a longer second note")
    assert len(r.read()["files"][ids.path_key(root / "a.md")]["pins"]) == 2


# ---------- migrate: pins.json (format 1) -> comments.json (format 2)

PIN = {"id": "00000000", "x": 0.0, "y": 0.0, "text": "t", "el": "paragraph", "ts": 1.0, "state": "open",
       "anchor": comments.make_anchor(LONG, 1, "Title")}


def v1(entries, trash=()):
    return {"v": 1, "files": {ids.path_key(p): {"path": str(p), "pins": pins_} for p, pins_ in entries.items()},
            "trash": [{"path": str(p), "pin": pin, "at": 5.0} for p, pin in trash], "aside": []}


def run(report=False):
    lines = []
    return comments.migrate(report=report, say=lines.append), lines


def test_migrate_report_changes_nothing_and_names_every_key(rooted):
    data, root = rooted
    doc = root / "Workspaces" / "a.md"
    (data / "pins.json").write_text(json.dumps(v1({doc: [{**PIN, "id": "aaaaaaaa"}]})), "utf-8")
    before = {p.name: p.read_bytes() for p in data.iterdir()}
    summary, lines = run(report=True)
    assert summary["state"] == "report" and summary["bad"] == 0
    assert any("ok  home:Workspaces/a.md" in line for line in lines)
    assert {p.name: p.read_bytes() for p in data.iterdir()} == before  # not even a lock file


def test_migrate_moves_every_comment_verifies_and_sets_the_tripwire(rooted, tmp_path):
    data, root = rooted
    a, b, gone = root / "Workspaces" / "a.md", tmp_path / "outside" / "b.md", root / "gone.md"
    a.parent.mkdir(parents=True)
    a.write_text("x", "utf-8")
    old = v1({a: [{**PIN, "id": "aaaaaaaa", "future": [1]}, {**PIN, "id": "bbbbbbbb", "state": "needs", "reason": "?"}],
              b: [{**PIN, "id": "cccccccc"}], gone: [{**PIN, "id": "dddddddd"}]},
             trash=[(a, {**PIN, "id": "eeeeeeee"})])
    raw_old = json.dumps(old).encode()
    (data / "pins.json").write_bytes(raw_old)
    summary, lines = run()
    assert summary["state"] == "moved" and summary["pins"] == 4
    assert (data / "pins.json").is_dir() and [p.read_bytes() for p in data.glob("pins.json.moved-*")] == [raw_old]
    stored = raw(data)
    assert sorted(e["path"] for e in stored["files"].values()) == sorted(
        ["home:Workspaces/a.md", "home:gone.md", f"local:{keys.device()}:{b}"])
    view = comments.Comments().data()
    for p, entry in old["files"].items():
        assert view["files"][p]["pins"] == entry["pins"]  # every pin byte for byte, on the same file
    assert [t["pin"]["id"] for t in view["trash"]] == ["eeeeeeee"]
    [backup] = (tmp_path / "core-home" / "backups").iterdir()
    assert (backup / "old-pins.json").read_bytes() == raw_old and (backup / "hashes.txt").exists()
    assert any(line.startswith("Checked:") for line in lines)
    assert run()[0] == {"state": "already"}  # a second run changes nothing
    assert comments.Reader().read()["why"] == ""


def test_migrate_merges_by_id_and_the_new_store_wins(rooted):
    data, root = rooted
    a = root / "a.md"
    s = comments.Comments()
    kept = add(s, path=str(a), text="new")
    (data / "pins.json").write_text(json.dumps(v1({a: [{**PIN, "id": kept["id"], "text": "old"}, {**PIN, "id": "ffffffff"}]})), "utf-8")
    summary, lines = run()
    pins_ = {p["id"]: p["text"] for p in comments.Comments().data()["files"][ids.path_key(a)]["pins"]}
    assert pins_ == {kept["id"]: "new", "ffffffff": "t"} and any("kept as they were" in line for line in lines)


@pytest.mark.parametrize("bad", [b"{broken", b'{"v": 2, "files": {}}', json.dumps({"v": 1, "files": {"k": {"path": "C:\\\\a.md", "pins": [
    {**PIN, "id": "aaaaaaaa"}, {**PIN, "id": "aaaaaaaa"}]}}, "trash": [], "aside": []}).encode()])
def test_migrate_refuses_a_bad_old_file_and_moves_nothing(rooted, bad):
    data, _ = rooted
    (data / "pins.json").write_bytes(bad)
    with pytest.raises(comments.StoreError, match="Nothing was moved"):
        run()
    assert (data / "pins.json").read_bytes() == bad and not (data / comments.NAME).exists()


def test_migrate_refuses_when_a_path_would_not_come_back(rooted, monkeypatch):
    data, root = rooted
    (data / "pins.json").write_text(json.dumps(v1({root / "a.md": [PIN]})), "utf-8")
    monkeypatch.setattr(comments.keys, "local", lambda key, table=None: None)
    assert run(report=True)[0]["bad"] == 1
    with pytest.raises(comments.StoreError, match="would not come back"):
        run()
    assert (data / "pins.json").is_file() and not (data / comments.NAME).exists()


def test_migrate_finishes_a_missing_tripwire_and_nothing_is_nothing(rooted):
    data, _ = rooted
    assert run()[0] == {"state": "nothing"}
    (data / "pins.json.moved-20260101").write_text("{}", "utf-8")
    assert run()[0] == {"state": "already"} and (data / "pins.json").is_dir()


def test_the_command_line_runs_both_moves(rooted, tmp_path):
    data, root = rooted
    (data / "pins.json").write_text(json.dumps(v1({root / "a.md": [PIN]})), "utf-8")
    (data / "later.json").write_text(json.dumps([{"id": "1.000", "ts": 1.0, "text": "x", "project": str(root / "p"), "done": False}]), "utf-8")
    env = {**os.environ, "PYTHONPATH": str(REPO), "ISAYA_HOME": str(tmp_path / "terminal"), "ISAYA_MD_HOME": str(tmp_path / "md-home"),
           "APPDATA": str(tmp_path / "appdata")}  # the child runs without the pytest guard: every folder it could look at is temp
    env.pop("PYTEST_CURRENT_TEST", None)
    out = subprocess.run([sys.executable, "-m", "isaya_core", "migrate", "--report"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert (data / "pins.json").is_file() and isinstance(json.loads((data / "later.json").read_text("utf-8")), list)
    out = subprocess.run([sys.executable, "-m", "isaya_core", "migrate"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert (data / "pins.json").is_dir() and json.loads((data / "later.json").read_text("utf-8"))["notes"][0]["project"] == "home:p"


# ---------- review fixes ----------

def test_the_old_file_in_isaya_mds_own_folder_is_moved_too(rooted, tmp_path, monkeypatch):
    """A device where iSaya-md's step-1 move never ran: pins.json is still in its own folder. It refuses, then moves."""
    data, root = rooted
    md = tmp_path / "md-home"
    md.mkdir()
    monkeypatch.setenv("ISAYA_MD_HOME", str(md))
    (md / "pins.json").write_text(json.dumps(v1({root / "a.md": [{**PIN, "id": "aaaaaaaa"}]})), "utf-8")
    with pytest.raises(comments.StoreError, match="still in pins.json"):
        add(comments.Comments(), path=str(root / "a.md"))
    assert "still in pins.json" in comments.Reader().read()["why"]
    assert run()[0]["state"] == "moved"
    assert (md / "pins.json").is_dir() and (md / "pins.json" / comments.TRIPWIRE_NOTE).is_file()
    assert [p["id"] for p in comments.Comments().data()["files"][ids.path_key(root / "a.md")]["pins"]] == ["aaaaaaaa"]


def test_two_live_old_files_are_refused(rooted, tmp_path, monkeypatch):
    data, root = rooted
    md = tmp_path / "md-home"
    md.mkdir()
    monkeypatch.setenv("ISAYA_MD_HOME", str(md))
    for folder in (data, md):
        (folder / "pins.json").write_text(json.dumps(v1({root / "a.md": [PIN]})), "utf-8")
    with pytest.raises(comments.StoreError, match="two old files"):
        run()
    assert (data / "pins.json").is_file() and (md / "pins.json").is_file() and not (data / comments.NAME).exists()


def test_a_failed_check_after_writing_puts_comments_json_back(rooted, monkeypatch):
    data, root = rooted
    s = comments.Comments()
    add(s, path=str(root / "b.md"))
    before = (data / comments.NAME).read_bytes()
    (data / "pins.json").write_text(json.dumps(v1({root / "a.md": [{**PIN, "id": "aaaaaaaa"}]})), "utf-8")
    real, calls = comments._check, []

    def check(*a):
        calls.append(1)
        return "" if len(calls) == 1 else "forced"
    monkeypatch.setattr(comments, "_check", check)
    with pytest.raises(comments.StoreError, match="forced. comments.json was put back"):
        run()
    assert (data / comments.NAME).read_bytes() == before and (data / "pins.json").is_file()
    monkeypatch.setattr(comments, "_check", real)
    assert run()[0]["state"] == "moved"  # a second run starts clean


def test_every_deleted_pin_survives_the_move_even_past_the_trash_limit(rooted):
    data, root = rooted
    s = comments.Comments()
    for n in range(comments.TRASH_KEEP):
        p = add(s, path=str(root / "b.md"), text=f"n{n}")
        s.delete(p["id"])
    old_trash = [(root / "a.md", {**PIN, "id": f"{n:08x}"}) for n in range(5)]
    (data / "pins.json").write_text(json.dumps(v1({root / "a.md": [{**PIN, "id": "aaaaaaaa"}]}, trash=old_trash)), "utf-8")
    assert run()[0]["state"] == "moved"
    trash_ids = {t["pin"]["id"] for t in raw(data)["trash"]}
    assert {f"{n:08x}" for n in range(5)} <= trash_ids and len(trash_ids) == comments.TRASH_KEEP + 5


def test_migrate_refuses_without_a_home_root(rooted, monkeypatch):
    data, root = rooted
    (data / "pins.json").write_text(json.dumps(v1({root / "a.md": [PIN]})), "utf-8")
    monkeypatch.delenv("ISAYA_ROOT")
    assert run(report=True)[0]["bad"] == 1
    with pytest.raises(comments.StoreError, match="no home root"):
        run()
    assert (data / "pins.json").is_file() and not (data / comments.NAME).exists()


def test_a_relative_path_is_a_bad_row_never_a_traceback(rooted):
    data, _ = rooted
    old = {"v": 1, "files": {"rel/a.md": {"path": "rel/a.md", "pins": [PIN]}}, "trash": [], "aside": []}
    (data / "pins.json").write_text(json.dumps(old), "utf-8")
    assert run(report=True)[0]["bad"] == 1
    with pytest.raises(comments.StoreError, match="would not come back"):
        run()


def test_format_v_true_is_not_a_store():
    assert not comments.valid({"v": True, "files": {}}, 1)
