"""Later inbox: delete and Clear done are saved at once, and Undo brings removals back (newest first), also after a reload.
The Later inbox is isaya_core.notes (shared data folder = ISAYA_DATA, here a temp folder per test)."""
import json
import time

import pytest

from isaya_terminal import notes
from isaya_core import notes as core_notes
from isaya_core import store


@pytest.fixture
def later(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", str(tmp_path))
    monkeypatch.setenv("ISAYA_HOME", str(tmp_path / "terminal-data"))  # the old place: empty
    for t in ("a", "b", "c", "d"):
        core_notes.later_add(t)
    return tmp_path


def tmp_later():
    return core_notes.later_path()


def texts():
    return [i["text"] for i in core_notes.later_list()]


def ids():
    return {i["text"]: i["id"] for i in core_notes.later_list()}


def test_delete_is_saved_at_once(later):
    core_notes.later_change(ids()["b"], "delete")
    assert texts() == ["a", "c", "d"]
    assert json.loads((later / "later.json").read_text(encoding="utf-8"))["notes"] == core_notes.later_list()  # on disk, not waiting
    assert core_notes.later_undo_info() == {"n": 1, "last": "Idea deleted"}


def test_two_deletes_in_a_row_both_stay_deleted_and_undo_newest_first(later):
    i = ids()
    core_notes.later_change(i["b"], "delete")
    core_notes.later_change(i["c"], "delete")
    assert texts() == ["a", "d"]
    core_notes.later_change("", "restore")
    assert texts() == ["a", "c", "d"]
    core_notes.later_change("", "restore")
    assert texts() == ["a", "b", "c", "d"]  # each back at its old place
    assert core_notes.later_undo_info() == {"n": 0, "last": ""}


def test_clear_done_can_be_undone_with_ticks_kept(later):
    i = ids()
    core_notes.later_change(i["a"], "done")
    core_notes.later_change(i["c"], "done")
    core_notes.later_change("", "clear_done")
    assert texts() == ["b", "d"]
    assert core_notes.later_undo_info()["last"] == "2 finished ideas cleared"
    core_notes.later_change("", "restore")
    assert [(x["text"], x["done"]) for x in core_notes.later_list()] == [("a", True), ("b", False), ("c", True), ("d", False)]


def test_nothing_removed_adds_no_undo_step(later):
    core_notes.later_change("no-such-id", "delete")
    core_notes.later_change("", "clear_done")  # nothing ticked
    assert core_notes.later_undo_info()["n"] == 0
    assert core_notes.later_change("", "restore") == core_notes.later_list() and texts() == ["a", "b", "c", "d"]


def test_restore_skips_a_note_that_is_already_back(later):
    i = ids()
    removed = [x for x in core_notes.later_list() if x["id"] == i["b"]]
    core_notes.later_change(i["b"], "delete")
    store.write_whole(tmp_later(), {"v": 1, "notes": core_notes.later_list() + removed})  # e.g. the list save failed after the undo step was written
    core_notes.later_change("", "restore")
    assert texts().count("b") == 1


def test_undo_keeps_only_the_newest_steps(later, monkeypatch):
    monkeypatch.setattr(core_notes, "UNDO_KEEP", 2)
    for t in ("a", "b", "c"):
        core_notes.later_change(ids()[t], "delete")
    assert core_notes.later_undo_info()["n"] == 2
    core_notes.later_change("", "restore")
    core_notes.later_change("", "restore")
    core_notes.later_change("", "restore")  # the oldest step (a) is gone
    assert texts() == ["b", "c", "d"]


# ---------- several writers (server, /note, iSaya-md are separate processes) ----------
CHILD = r"""
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from isaya_terminal import notes  # the Terminal's check that a usable core is loaded
from isaya_core import notes as core_notes
go = Path(sys.argv[3])
while not go.exists():
    time.sleep(0.001)
for n in range(int(sys.argv[5])):
    core_notes.later_add(f"{sys.argv[4]}-{n}")
"""


def test_processes_adding_at_the_same_moment_lose_nothing(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    repo = str(Path(notes.__file__).resolve().parent.parent)
    later_file, go = tmp_path / "later.json", tmp_path / "go"
    writers, each = 4, 60
    env = {**os.environ, "ISAYA_DATA": str(tmp_path)}
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, repo, str(later_file), str(go), f"w{w}", str(each)], env=env)
             for w in range(writers)]
    time.sleep(0.5)  # all children waiting on the go file, so they really start together
    go.touch()
    for p in procs:
        assert p.wait(timeout=120) == 0
    items = json.loads(later_file.read_text(encoding="utf-8"))["notes"]
    assert sorted(i["text"] for i in items) == sorted(f"w{w}-{n}" for w in range(writers) for n in range(each))
    assert len({i["id"] for i in items}) == len(items)  # ids stay unique, so one ✕ never removes two notes
    assert not list(tmp_path.glob("*.tmp"))


def test_threads_adding_at_once_lose_nothing(later):
    import threading
    ts = [threading.Thread(target=lambda k=k: [core_notes.later_add(f"t{k}-{n}") for n in range(30)]) for k in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(texts()) == 4 + 120
    assert len(set(ids().values())) == len(core_notes.later_list())


def test_a_save_that_fails_raises_and_leaves_the_file_as_it_was(later, monkeypatch):
    import os
    before = (later / "later.json").read_bytes()

    def held(*a, **k):
        raise PermissionError("held")
    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(os, "replace", held)
    with pytest.raises(core_notes.StoreError):
        core_notes.later_add("e")
    assert (later / "later.json").read_bytes() == before
    assert not list(later.glob("*.tmp"))


def test_an_unreadable_file_is_never_overwritten(later, monkeypatch):
    from pathlib import Path
    before = (later / "later.json").read_bytes()
    real = Path.read_bytes

    def held(self):
        if self.name == "later.json":
            raise PermissionError("held")
        return real(self)
    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(Path, "read_bytes", held)
    with pytest.raises(core_notes.StoreError):
        core_notes.later_add("e")
    monkeypatch.undo()
    assert (later / "later.json").read_bytes() == before


def test_a_broken_file_is_kept_aside(later):
    (later / "later.json").write_text("{not json", encoding="utf-8")
    core_notes.later_add("fresh")
    assert texts() == ["fresh"]
    kept = list(later.glob("later.broken-*.json"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == "{not json"


def test_pins_are_locked_and_saved_too(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "PINS", tmp_path / "pins.json")
    notes.pins_set(tmp_path / "a.html", [{"x": 0.5, "y": 1, "text": "hi"}])
    assert notes.pins_get(tmp_path / "a.html")[0]["text"] == "hi"
    assert (tmp_path / "pins.lock").exists()


# ---------- forwarders to isaya_core.notes (shared-core step 1) ----------
def test_the_later_names_are_the_cores():
    assert core_notes.StoreError is core_notes.StoreError is store.StoreError
    assert (core_notes.later_list, core_notes.later_add, core_notes.later_change, core_notes.later_undo_info) == (
        core_notes.later_list, core_notes.later_add, core_notes.later_change, core_notes.later_undo_info)
    assert (core_notes.MAX_TEXT, core_notes.UNDO_KEEP) == (core_notes.MAX_TEXT, core_notes.UNDO_KEEP)


def test_notes_in_two_places_are_refused_with_the_migrate_hint(later):
    old = later / "terminal-data"
    old.mkdir()
    (old / "later.json").write_text("[]", encoding="utf-8")
    with pytest.raises(core_notes.StoreError, match="python -m isaya_core migrate"):
        core_notes.later_add("e")
    (old / "later.json").unlink()
    (old / "later.json").mkdir()  # the tripwire after migrate is not a live file
    assert core_notes.later_add("e")["text"] == "e"


def _run_add(script, data, home, *args):
    import os
    import subprocess
    import sys
    from pathlib import Path
    repo = Path(notes.__file__).resolve().parent.parent
    env = {**os.environ, "ISAYA_DATA": str(data), "ISAYA_HOME": str(home), "PYTHONPATH": str(repo), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(script), "add", *args], capture_output=True, text=True, encoding="utf-8",
                          timeout=120, env=env)
    return done.returncode, done.stdout
