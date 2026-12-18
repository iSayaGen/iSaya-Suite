"""notes: the Later inbox in the shared data folder, the split refusal, and migrate from the Terminal's old data
folder. Every folder is a temp one: ISAYA_DATA (new place), ISAYA_HOME (old place), ISAYA_CORE_HOME (backups)."""
import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from isaya_core import notes, store
from isaya_core.store import StoreError

CORE = Path(__file__).resolve().parent.parent


@pytest.fixture
def where(tmp_path, monkeypatch):
    """(new, old, core_home) folders, each its own temp folder."""
    new, old, home = tmp_path / "Data", tmp_path / "terminal", tmp_path / "core-home"
    for d in (new, old):
        d.mkdir()
    monkeypatch.setenv("ISAYA_DATA", str(new))
    monkeypatch.setenv("ISAYA_HOME", str(old))
    monkeypatch.setenv("ISAYA_CORE_HOME", str(home))
    return new, old, home


def note(i, text="x", done=False, project=""):
    return {"id": i, "ts": float(i), "text": text, "project": project, "done": done}


def step(ts, *items, label="Idea deleted"):
    return {"ts": ts, "label": label, "items": [{"at": n, "item": it} for n, it in enumerate(items)]}


def put(p, data):
    p.write_text(json.dumps(data, indent=1), encoding="utf-8")


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def put_notes(p, items):
    """A later.json of format 1, as the inbox writes it."""
    put(p, {"v": 1, "notes": items})


def load_notes(p):
    data = load(p)
    assert data["v"] == 1
    return data["notes"]


def quiet(*a):
    pass


# ---------- the inbox ----------
def test_paths_are_in_the_shared_data_folder_and_worked_out_at_call_time(where, tmp_path, monkeypatch):
    new, _, _ = where
    assert notes.later_path() == new / "later.json"
    assert notes.undo_path() == new / "later-undo.json" and notes.lock_path() == new / "later.lock"
    monkeypatch.setenv("ISAYA_DATA", str(tmp_path / "other"))
    assert notes.later_path() == tmp_path / "other" / "later.json"


def test_a_data_folder_that_cannot_be_worked_out_is_a_store_error(where, monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", "relative\\folder")
    with pytest.raises(StoreError, match="no folder: ISAYA_DATA must be an absolute path"):
        notes.later_add("x")


def test_add_list_change_and_undo(where):
    new, _, _ = where
    a = notes.later_add("  first   idea ", "C:\\Example\\alpha")
    b = notes.later_add("second")
    assert [i["text"] for i in notes.later_list()] == ["first idea", "second"]
    assert a["project"] == "C:\\Example\\alpha" and a["done"] is False and set(a) == {"id", "ts", "text", "project", "done"}
    notes.later_change(a["id"], "done")
    notes.later_change(b["id"], "move", "C:\\Example\\beta")
    assert [(i["done"], i["project"]) for i in notes.later_list()] == [(True, "C:\\Example\\alpha"), (False, "C:\\Example\\beta")]
    dev = notes.keys.device()  # under pytest without ISAYA_ROOT there is no home root: the keys are device-only
    assert [i["project"] for i in load_notes(new / "later.json")] == [f"local:{dev}:C:\\Example\\alpha", f"local:{dev}:C:\\Example\\beta"]
    notes.later_change("", "clear_done")
    assert notes.later_undo_info() == {"n": 1, "last": "1 finished idea cleared"}
    notes.later_change("", "restore")
    assert [i["text"] for i in notes.later_list()] == ["first idea", "second"]
    assert notes.later_add("   ") is None


def test_an_unknown_action_raises_and_changes_nothing(where):
    new, _, _ = where
    a = notes.later_add("idea")
    notes.later_change(a["id"], "done")
    before = load_notes(new / "later.json")
    for action in ("Done", "toggle", "", None):
        with pytest.raises(ValueError):
            notes.later_change(a["id"], action)
    assert load_notes(new / "later.json") == before and before[0]["done"] is True


def test_entries_without_an_id_are_skipped_and_kept(where):
    new, _, _ = where
    odd = [{"text": "no id", "done": True}, "junk", {"id": 5, "done": True}, {"id": "", "done": True}]
    put_notes(new / "later.json", [note("1.000", done=True), *odd])
    for action in ("done", "undo", "move", "delete"):
        notes.later_change("x", action)
        assert load_notes(new / "later.json") == [note("1.000", done=True), *odd], action
    notes.later_change("", "clear_done")
    assert load_notes(new / "later.json") == odd and notes.later_undo_info() == {"n": 1, "last": "1 finished idea cleared"}
    notes.later_change("", "restore")
    assert load_notes(new / "later.json") == [note("1.000", done=True), *odd]


@pytest.mark.parametrize("bad", ["junk", {"label": "x"}, {"label": "x", "items": "no list"}, {"items": ["no dict"]},
                                 {"items": [{"at": 0}]}, {"items": [{"at": "0", "item": note("7.000")}]},
                                 {"items": [{"at": 0, "item": {"text": "no id"}}]}, {"items": [{"at": 0, "item": "x"}]}])
def test_an_undo_step_of_an_unknown_shape_is_never_a_crash(where, bad):
    new, _, _ = where
    good = step(1.0, note("7.000", "keep"))
    put_notes(new / "later.json", [note("1.000")])
    put(new / "later-undo.json", [good, bad])
    assert notes.later_undo_info() == {"n": 1, "last": "Idea deleted"}  # only the well-formed step counts
    with pytest.raises(StoreError, match="newest Undo step could not be read and was dropped"):
        notes.later_change("", "restore")
    assert load_notes(new / "later.json") == [note("1.000")] and load(new / "later-undo.json") == [good]
    notes.later_change("", "restore")  # never stuck: the next restore brings the good step back
    assert [i["id"] for i in load_notes(new / "later.json")] == ["7.000", "1.000"] and load(new / "later-undo.json") == []


def test_an_undo_file_that_is_not_a_list_counts_nothing(where):
    new, _, _ = where
    put(new / "later-undo.json", {"a": 1})
    assert notes.later_undo_info() == {"n": 0, "last": ""}


def test_a_new_id_never_repeats_one_held_for_undo(where, monkeypatch):
    """A clock step back must not give a new note the id of a deleted one: restore would skip the deleted note."""
    new, _, _ = where
    monkeypatch.setattr(notes.time, "time", lambda: 1700000000.0)
    first = notes.later_add("first")
    notes.later_change(first["id"], "delete")
    second = notes.later_add("second")
    assert second["id"] != first["id"]
    notes.later_change("", "restore")
    assert sorted(i["text"] for i in notes.later_list()) == ["first", "second"]


def test_a_broken_undo_file_does_not_stop_an_add(where):
    new, _, _ = where
    (new / "later-undo.json").write_text("{broken", encoding="utf-8")
    assert notes.later_add("x")["text"] == "x"
    assert (new / "later-undo.json").read_text(encoding="utf-8") == "{broken"


def test_undo_keep_is_read_at_call_time(where, monkeypatch):
    monkeypatch.setattr(notes, "UNDO_KEEP", 2)
    ids = [notes.later_add(t)["id"] for t in "abc"]
    for i in ids:
        notes.later_change(i, "delete")
    assert notes.later_undo_info()["n"] == 2


# ---------- the split refusal ----------
def test_an_old_live_file_and_a_new_one_refuse_every_call(where):
    new, old, _ = where
    put_notes(new / "later.json", [note("1.000")])
    put(old / "later.json", [note("2.000")])
    for call in (notes.later_list, notes.later_undo_info, lambda: notes.later_add("x"),
                 lambda: notes.later_change("1.000", "done")):
        with pytest.raises(StoreError, match="python -m isaya_core migrate"):
            call()
    assert load_notes(new / "later.json") == [note("1.000")] and load(old / "later.json") == [note("2.000")]


def test_the_tripwire_folder_is_not_a_live_file(where):
    new, old, _ = where
    put_notes(new / "later.json", [note("1.000")])
    (old / "later.json").mkdir()
    assert notes.later_add("x")["text"] == "x"
    assert len(notes.later_list()) == 2


def test_only_an_old_file_refuses_too_and_migrate_still_runs(where, monkeypatch, tmp_path):
    """Before migrate the inbox must not look empty, and the first add must not start a second inbox."""
    new, old, _ = where
    monkeypatch.setenv("ISAYA_ROOT", str(tmp_path))  # convert needs a home root
    put(old / "later.json", [note("2.000")])
    for call in (notes.later_list, notes.later_undo_info, lambda: notes.later_add("x"),
                 lambda: notes.later_change("2.000", "done"), lambda: notes.later_change("", "restore")):
        with pytest.raises(StoreError, match="still in the Terminal's old data folder.*python -m isaya_core migrate"):
            call()
    assert not (new / "later.json").exists() and load(old / "later.json") == [note("2.000")]
    assert run_migrate()[0]["state"] == "moved"
    with pytest.raises(StoreError, match="format 0.*python -m isaya_core migrate"):  # moved as it was: format 0, not yet converted
        notes.later_list()
    assert notes.convert(say=quiet)["state"] == "converted"
    assert notes.later_list() == [note("2.000")]


def test_the_same_folder_for_old_and_new_does_not_refuse(where, monkeypatch):
    new, _, _ = where
    monkeypatch.setenv("ISAYA_HOME", str(new))
    put_notes(new / "later.json", [note("1.000")])
    assert notes.later_list() == [note("1.000")]


def test_under_pytest_the_old_place_needs_isaya_home(where, monkeypatch):
    monkeypatch.delenv("ISAYA_HOME")
    with pytest.raises(StoreError, match="refused under pytest: set ISAYA_HOME"):
        notes.later_list()


# ---------- migrate ----------
def run_migrate():
    lines = []
    summary = notes.migrate(say=lines.append)
    return summary, lines


def backups(home):
    return sorted((home / "backups").iterdir()) if (home / "backups").exists() else []


def test_no_old_file_is_nothing_to_do(where):
    new, old, home = where
    summary, lines = run_migrate()
    assert summary == {"state": "nothing"} and "nothing to move" in lines[-1]
    assert list(new.iterdir()) == [] and list(old.iterdir()) == [] and backups(home) == []


def test_the_same_folder_is_nothing_to_do(where, monkeypatch):
    new, _, _ = where
    monkeypatch.setenv("ISAYA_HOME", str(new))
    put(new / "later.json", [note("1.000")])
    assert run_migrate()[0] == {"state": "same"}
    assert load(new / "later.json") == [note("1.000")]


def test_old_only_is_a_plain_copy_with_backup_and_tripwire(where, monkeypatch, tmp_path):
    new, old, home = where
    monkeypatch.setenv("ISAYA_ROOT", str(tmp_path))  # convert needs a home root
    items = [note("1.000", "a"), note("2.000", "b ü", done=True)]
    stack = [step(5.0, note("0.500", "gone"))]
    put(old / "later.json", items)
    put(old / "later-undo.json", stack)
    raw, raw_undo = (old / "later.json").read_bytes(), (old / "later-undo.json").read_bytes()
    summary, lines = run_migrate()
    assert summary["state"] == "moved" and summary["notes"] == 2 and summary["copied"] == 2 and summary["kept"] == []
    assert load(new / "later.json") == items and load(new / "later-undo.json") == stack
    assert (old / "later.json").is_dir() and not (old / "later-undo.json").exists()
    moved = list(old.glob("later.json.moved-*"))
    assert len(moved) == 1 and moved[0].read_bytes() == raw
    assert list(old.glob("later-undo.json.moved-*"))[0].read_bytes() == raw_undo
    [b] = backups(home)
    assert sorted(p.name for p in b.iterdir()) == ["hashes.txt", "old-later-undo.json", "old-later.json"]
    hashes = dict(reversed(line.split("  ")) for line in (b / "hashes.txt").read_text(encoding="utf-8").splitlines())
    assert hashes == {"old-later.json": hashlib.sha256(raw).hexdigest(), "old-later-undo.json": hashlib.sha256(raw_undo).hexdigest()}
    assert str(b) in lines[-1] and any(line.startswith("Checked:") for line in lines)
    # the core works on the new place once it is converted to format 1
    notes.convert(say=quiet)
    assert len(notes.later_list()) == 2 and notes.later_undo_info()["n"] == 1


def test_both_present_merge_by_id_and_the_new_one_wins(where):
    new, old, home = where
    put(new / "later.json", [note("1.000", "new text"), note("3.000", "only new")])
    put(new / "later-undo.json", [step(9.0, note("8.000"))])
    put(old / "later.json", [note("1.000", "old text", done=True), note("2.000", "only old", done=True)])
    put(old / "later-undo.json", [step(7.0, note("6.000")), step(9.0, note("8.000"))])
    summary, lines = run_migrate()
    assert summary["kept"] == ["1.000"] and summary["copied"] == 1
    assert load(new / "later.json") == [note("1.000", "new text"), note("3.000", "only new"), note("2.000", "only old", done=True)]
    assert load(new / "later-undo.json") == [step(9.0, note("8.000")), step(7.0, note("6.000"))]
    assert any("kept as they were: 1.000" in line for line in lines)
    assert sorted(p.name for p in backups(home)[0].iterdir()) == [
        "hashes.txt", "new-later-undo.json", "new-later.json", "old-later-undo.json", "old-later.json"]


def test_the_merged_undo_stack_is_trimmed(where, monkeypatch):
    new, old, _ = where
    monkeypatch.setattr(notes, "UNDO_KEEP", 2)
    put(old / "later.json", [])
    put(old / "later-undo.json", [step(float(n), note(f"{n}.000")) for n in range(1, 4)])
    run_migrate()
    assert load(new / "later-undo.json") == [step(2.0, note("2.000")), step(3.0, note("3.000"))]


@pytest.mark.parametrize("side", ["old", "new", "both"])
def test_a_missing_undo_file_on_either_side(where, side):
    new, old, _ = where
    put(old / "later.json", [note("1.000")])
    if side == "both":
        pass
    elif side == "old":
        put(new / "later-undo.json", [step(1.0, note("0.100"))])
    else:
        put(old / "later-undo.json", [step(1.0, note("0.100"))])
    run_migrate()
    if side == "both":
        assert not (new / "later-undo.json").exists()
    else:
        assert load(new / "later-undo.json") == [step(1.0, note("0.100"))]
    assert load(new / "later.json") == [note("1.000")]


def test_run_twice_the_second_is_a_no_op(where):
    new, old, home = where
    put(old / "later.json", [note("1.000")])
    run_migrate()
    before = {p.name: (p.read_bytes() if p.is_file() else "dir") for p in [*new.iterdir(), *old.iterdir()]}
    summary, lines = run_migrate()
    assert summary == {"state": "already"} and lines[-1].startswith("Already moved")
    assert {p.name: (p.read_bytes() if p.is_file() else "dir") for p in [*new.iterdir(), *old.iterdir()]} == before
    assert len(backups(home)) == 1


def test_stopped_before_the_tripwire_folder_is_finished_on_the_next_run(where):
    new, old, _ = where
    put(old / "later.json", [note("1.000")])
    run_migrate()
    (old / "later.json").rmdir()  # as if the run stopped right after the rename
    assert run_migrate()[0] == {"state": "already"}
    assert (old / "later.json").is_dir() and load(new / "later.json") == [note("1.000")]


@pytest.mark.parametrize("raw", [b"{not json", b'{"a": 1}', b""])
def test_an_old_file_that_is_not_a_json_list_is_refused_and_nothing_moves(where, raw):
    new, old, home = where
    (old / "later.json").write_bytes(raw)
    with pytest.raises(StoreError, match="Nothing was moved"):
        run_migrate()
    assert (old / "later.json").read_bytes() == raw and not list(old.glob("*.broken-*"))
    assert not (new / "later.json").exists() and backups(home) == []


def test_an_old_note_without_an_id_is_refused(where):
    new, old, _ = where
    put(old / "later.json", [note("1.000"), {"text": "no id"}])
    with pytest.raises(StoreError, match="without an id"):
        run_migrate()
    assert not (new / "later.json").exists()


def test_a_lock_held_by_another_holder_refuses_and_changes_nothing(where, monkeypatch):
    new, old, home = where
    put(old / "later.json", [note("1.000")])
    before = (old / "later.json").read_bytes()
    ready, done = threading.Event(), threading.Event()

    def holder():
        with store.locked(old / "later.lock"):
            ready.set()
            done.wait(30)
    t = threading.Thread(target=holder)
    t.start()
    assert ready.wait(30)
    monkeypatch.setattr(store, "LOCK_WAIT", 0.2)
    try:
        with pytest.raises(StoreError, match="busy"):
            run_migrate()
    finally:
        done.set()
        t.join(30)
    assert (old / "later.json").read_bytes() == before and not (new / "later.json").exists() and backups(home) == []


def test_a_failed_check_sets_no_tripwire_and_leaves_the_old_files(where, monkeypatch):
    new, old, _ = where
    put(old / "later.json", [note("1.000")])
    put(old / "later-undo.json", [step(1.0, note("0.100"))])
    before = (old / "later.json").read_bytes()
    real = notes._verify

    def broken(new_later, *a):
        put(new_later, [])  # e.g. the disk lost the write
        return real(new_later, *a)
    monkeypatch.setattr(notes, "_verify", broken)
    with pytest.raises(StoreError, match="check failed: note 1.000 is missing"):
        run_migrate()
    assert (old / "later.json").is_file() and (old / "later.json").read_bytes() == before
    assert (old / "later-undo.json").is_file() and not list(old.glob("*.moved-*"))
    monkeypatch.setattr(notes, "_verify", real)
    run_migrate()  # a re-run merges again and finishes
    assert load(new / "later.json") == [note("1.000")] and (old / "later.json").is_dir()


def test_a_backup_folder_inside_the_data_folder_is_refused(where, monkeypatch):
    new, old, _ = where
    monkeypatch.setenv("ISAYA_CORE_HOME", str(new / "core-home"))
    put(old / "later.json", [note("1.000")])
    with pytest.raises(StoreError, match="inside a data folder"):
        run_migrate()
    assert not (new / "later.json").exists() and not (new / "core-home").exists()


STALE_WRITER = r"""
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from isaya_core import store
p = Path(sys.argv[2])
store.RETRY_SLEEP = 0
try:
    with store.locked(p.with_name("later.lock")):
        items = store.read_strict(p, [])
        items.append({"id": "9.000"})
        store.write_whole(p, items)
except store.StoreError as e:
    print("refused:", e)
    sys.exit(1)
"""


def test_after_migrate_a_stale_writer_at_the_old_place_fails_loudly(where):
    _, old, _ = where
    put(old / "later.json", [note("1.000")])
    run_migrate()
    done = subprocess.run([sys.executable, "-c", STALE_WRITER, str(CORE), str(old / "later.json")],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "later.json could not be" in done.stdout
    assert (old / "later.json").is_dir() and list((old / "later.json").iterdir()) == []


# ---------- command line ----------
def cli(*args, env):
    return subprocess.run([sys.executable, "-m", "isaya_core.notes", *args], cwd=CORE, capture_output=True,
                          text=True, encoding="utf-8", timeout=60, env={**os.environ, **env})


def test_cli_add_prints_like_the_terminal(where):
    new, _, _ = where
    env = {"ISAYA_DATA": str(new), "PYTHONIOENCODING": "utf-8"}
    done = cli("add", "  park  this ", "C:\\Example\\alpha", env=env)
    assert (done.returncode, done.stdout) == (0, "Parked in Later: park this\n")
    done = cli("add", "   ", env=env)
    assert (done.returncode, done.stdout) == (0, "Nothing to park (empty text). \n")
    (new / "later.json").unlink()
    (new / "later.json").mkdir()
    done = cli("add", "x", env=env)
    assert done.returncode == 1 and done.stdout.startswith("Not parked: later.json could not be")


def test_cli_migrate_exit_codes(where):
    new, old, _ = where
    env = {"ISAYA_DATA": str(new), "PYTHONIOENCODING": "utf-8"}
    (old / "later.json").write_text("{broken", encoding="utf-8")
    done = cli("migrate", env=env)
    assert done.returncode == 1 and "Not moved:" in done.stdout
    put(old / "later.json", [note("1.000")])
    done = cli("migrate", env=env)
    assert done.returncode == 0 and "Done: 1 notes" in done.stdout
    done = cli("migrate", env=env)
    assert done.returncode == 0 and "Already moved" in done.stdout


# ---------- convert: format 0 (full paths) -> format 1 (neutral keys) ----------
@pytest.fixture
def rooted(where, tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_ROOT", str(tmp_path / "root"))
    return where[0], tmp_path / "root", where[2]


def test_convert_report_changes_nothing(rooted):
    new, root, home = rooted
    put(new / "later.json", [note("1.000", project=str(root / "Workspaces" / "a"))])
    before = (new / "later.json").read_bytes()
    lines = []
    summary = notes.convert(report=True, say=lines.append)
    assert summary["state"] == "report" and summary["bad"] == 0 and any("home:Workspaces/a" in line for line in lines)
    assert (new / "later.json").read_bytes() == before and sorted(p.name for p in new.iterdir()) == ["later.json"]


def test_convert_keeps_every_note_and_turns_projects_into_keys(rooted, tmp_path):
    new, root, home = rooted
    outside = tmp_path / "elsewhere"
    items = [note("1.000", "a", project=str(root / "Apps" / "x")), note("2.000", "b ü", done=True), note("3.000", project=str(outside)),
             note("4.000", project="not a path")]
    stack = [step(5.0, note("0.500", "gone", project=str(root / "y")))]
    put(new / "later.json", items)
    put(new / "later-undo.json", stack)
    raw = (new / "later.json").read_bytes()
    summary = notes.convert(say=quiet)
    assert summary["state"] == "converted" and summary["notes"] == 4
    stored = load_notes(new / "later.json")
    assert [i["project"] for i in stored] == ["home:Apps/x", "", f"local:{notes.keys.device()}:{outside}", "not a path"]
    assert [{k: v for k, v in i.items() if k != "project"} for i in stored] == [{k: v for k, v in i.items() if k != "project"} for i in items]
    assert notes.later_list() == items  # callers see the local paths as before
    assert load(new / "later-undo.json")[0]["items"][0]["item"]["project"] == "home:y"
    notes.later_change("", "restore")
    assert notes.later_list()[0]["project"] == str(root / "y")  # an undone note comes back with its local path
    [b] = backups(home)
    assert (b / "later.json").read_bytes() == raw
    assert notes.convert(say=quiet) == {"state": "already"}


def test_a_newer_format_and_a_broken_file(rooted):
    new, _, _ = rooted
    put(new / "later.json", {"v": 2, "notes": []})
    with pytest.raises(StoreError, match="format 2, newer"):
        notes.later_list()
    with pytest.raises(StoreError, match="format 2, newer"):
        notes.later_add("x")
    assert load(new / "later.json") == {"v": 2, "notes": []}
    (new / "later.json").write_text('{"v": 1}', encoding="utf-8")
    assert notes.later_add("x")["text"] == "x" and len(list(new.glob("later.broken-*.json"))) == 1


def test_format_0_is_refused_and_never_kept_aside(rooted):
    new, _, _ = rooted
    put(new / "later.json", [note("1.000")])
    for call in (notes.later_list, lambda: notes.later_add("x"), lambda: notes.later_change("1.000", "done")):
        with pytest.raises(StoreError, match="format 0.*python -m isaya_core migrate"):
            call()
    assert load(new / "later.json") == [note("1.000")] and not list(new.glob("*.broken-*"))


def test_a_project_key_of_another_device_is_handed_out_as_stored(rooted):
    new, _, _ = rooted
    put_notes(new / "later.json", [note("1.000", project="local:OTHER-BOX:D:/x")])
    assert notes.later_list()[0]["project"] == "local:OTHER-BOX:D:/x"
    notes.later_change("1.000", "done")
    assert load_notes(new / "later.json")[0]["project"] == "local:OTHER-BOX:D:/x"


# ---------- review fixes: checks before writing, a format-1 target, no home root ----------
def test_convert_refuses_without_a_home_root_and_changes_nothing(where):
    new, _, _ = where
    put(new / "later.json", [note("1.000", project="C:/Example/p")])
    before = (new / "later.json").read_bytes()
    assert notes.convert(report=True, say=quiet)["bad"] == 1
    with pytest.raises(StoreError, match="no home root"):
        notes.convert(say=quiet)
    assert (new / "later.json").read_bytes() == before


def test_a_failed_check_after_writing_puts_the_old_files_back(rooted, monkeypatch):
    new, root, _ = rooted
    put(new / "later.json", [note("1.000", project=str(root / "p"))])
    put(new / "later-undo.json", [step(5.0, note("0.500", project=str(root / "q")))])
    later_raw, undo_raw = (new / "later.json").read_bytes(), (new / "later-undo.json").read_bytes()
    calls, real = [], notes._check_converted

    def check(*a):
        calls.append(1)
        return "" if len(calls) == 1 else "forced"  # passes in memory, fails on what was written
    monkeypatch.setattr(notes, "_check_converted", check)
    with pytest.raises(StoreError, match="forced. The old files were put back"):
        notes.convert(say=quiet)
    assert (new / "later.json").read_bytes() == later_raw and (new / "later-undo.json").read_bytes() == undo_raw
    monkeypatch.setattr(notes, "_check_converted", real)
    assert notes.convert(say=quiet)["state"] == "converted"  # a second run starts clean


def test_a_check_that_fails_in_memory_writes_nothing(rooted, monkeypatch):
    new, root, _ = rooted
    put(new / "later.json", [note("1.000", project=str(root / "p"))])
    before = (new / "later.json").read_bytes()
    monkeypatch.setattr(notes, "_check_converted", lambda *a: "forced")
    with pytest.raises(StoreError, match="before writing: forced. Nothing was changed"):
        notes.convert(say=quiet)
    assert (new / "later.json").read_bytes() == before


def test_a_trailing_separator_comes_back_as_the_same_folder(rooted):
    new, root, _ = rooted
    put(new / "later.json", [note("1.000", project=str(root / "p") + "\\")])
    assert notes.convert(say=quiet)["state"] == "converted"
    assert notes.later_list()[0]["project"].rstrip("\\") == str(root / "p")


def test_the_terminal_folder_move_joins_a_format_1_inbox(rooted):
    new, root, _ = rooted
    _, old, _ = rooted
    old = new.parent / "terminal"
    put_notes(new / "later.json", [note("1.000", "already here", project="home:a")])
    put(old / "later.json", [note("2.000", "from the old folder", project=str(root / "b"))])
    summary, _ = run_migrate()
    assert summary["state"] == "moved"
    stored = load_notes(new / "later.json")
    assert [(i["id"], i["project"]) for i in stored] == [("1.000", "home:a"), ("2.000", "home:b")]


def test_format_v_true_is_not_format_1(where):
    new, _, _ = where
    put(new / "later.json", {"v": True, "notes": []})
    assert notes.later_list() == []  # not an inbox of a known format: nothing, and a change keeps it aside
