"""store: the lock, the strict read, the whole write and a broken file kept aside. Ported from the Terminal's
test_notes.py (store parts). Every file lives in tmp_path."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from isaya_core import store
from isaya_core.store import StoreError

CORE = Path(__file__).resolve().parent.parent


def add(data_file, lock_file, text):
    """A read-change-write like the Terminal's later_add."""
    with store.locked(lock_file):
        items = store.read_strict(data_file, [])
        items.append(text)
        store.write_whole(data_file, items)


# ---------- read_strict ----------
def test_missing_file_gives_the_default(tmp_path):
    assert store.read_strict(tmp_path / "later.json", []) == []
    assert not list(tmp_path.iterdir())  # nothing created


def test_good_file_is_read_with_or_without_bom(tmp_path):
    f = tmp_path / "later.json"
    f.write_text(json.dumps(["a"]), encoding="utf-8-sig")
    assert store.read_strict(f, []) == ["a"]


@pytest.mark.parametrize("raw", [b"", b"{not json", b'{"a": 1}', b"\xff\xfe"])
def test_empty_broken_or_wrong_kind_is_kept_aside(tmp_path, raw):
    f = tmp_path / "later.json"
    f.write_bytes(raw)
    assert store.read_strict(f, []) == []
    kept = list(tmp_path.glob("later.broken-*.json"))
    assert len(kept) == 1 and kept[0].read_bytes() == raw
    assert not f.exists()


def test_two_broken_files_in_one_second_get_two_names(tmp_path):
    f = tmp_path / "later.json"
    for raw in (b"{one", b"{two"):
        f.write_bytes(raw)
        store.read_strict(f, [])
    assert sorted(p.read_bytes() for p in tmp_path.glob("later.broken-*.json")) == [b"{one", b"{two"]


def test_a_held_file_raises_and_is_never_overwritten(tmp_path, monkeypatch):
    f = tmp_path / "later.json"
    f.write_text('["a"]', encoding="utf-8")
    real = Path.read_bytes

    def held(self):
        if self.name == "later.json":
            raise PermissionError("held")
        return real(self)
    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(Path, "read_bytes", held)
    with pytest.raises(StoreError, match="later.json could not be read just now. Nothing was changed."):
        add(f, tmp_path / "later.lock", "b")
    monkeypatch.undo()
    assert f.read_text(encoding="utf-8") == '["a"]'


# ---------- write_whole ----------
def test_whole_write_leaves_no_temp_file(tmp_path):
    f = tmp_path / "later.json"
    store.write_whole(f, ["ü"])
    assert json.loads(f.read_text(encoding="utf-8")) == ["ü"]
    assert not list(tmp_path.glob("*.tmp"))


def test_a_save_that_fails_raises_and_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    f = tmp_path / "later.json"
    store.write_whole(f, ["a"])
    before = f.read_bytes()

    def held(*a, **k):
        raise PermissionError("held")
    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(os, "replace", held)
    with pytest.raises(StoreError, match=r"later.json could not be saved \(PermissionError\). Nothing was changed."):
        add(f, tmp_path / "later.lock", "b")
    monkeypatch.undo()
    assert f.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_a_write_interrupted_mid_file_keeps_the_old_file(tmp_path, monkeypatch):
    f = tmp_path / "later.json"
    store.write_whole(f, ["a"])
    before = f.read_bytes()
    real = json.dump

    def dies(data, fp, **kw):
        fp.write("[\n \"half")
        raise OSError("disk full")
    monkeypatch.setattr(json, "dump", dies)
    with pytest.raises(StoreError, match=r"could not be saved \(OSError\)"):
        store.write_whole(f, ["a", "b"])
    monkeypatch.setattr(json, "dump", real)
    assert f.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_str_paths_work_too(tmp_path):
    with store.locked(str(tmp_path / "x.lock")):
        store.write_whole(str(tmp_path / "x.json"), {"k": 1})
        assert store.read_strict(str(tmp_path / "x.json"), {}) == {"k": 1}
    assert store.read_lenient(str(tmp_path / "x.json"), {}) == {"k": 1}


# ---------- read_lenient ----------
def test_lenient_read_gives_the_default_for_anything_wrong(tmp_path):
    f = tmp_path / "pins.json"
    assert store.read_lenient(f, {}) == {}
    f.write_text("{broken", encoding="utf-8")
    assert store.read_lenient(f, {}) == {}
    assert f.exists()  # never moved aside by a display read


# ---------- the lock ----------
def test_the_lock_file_is_created_with_its_folder_and_kept(tmp_path):
    lock = tmp_path / "sub" / "later.lock"
    with store.locked(lock):
        assert lock.exists()
    assert lock.exists()


def test_one_lock_covers_a_group_of_files(tmp_path):
    lock, a, b = tmp_path / "later.lock", tmp_path / "later.json", tmp_path / "later-undo.json"
    with store.locked(lock):
        store.write_whole(b, [{"label": "x"}])  # undo step first, like later_change
        store.write_whole(a, [])
    assert store.read_strict(a, []) == [] and store.read_strict(b, []) == [{"label": "x"}]
    assert [p.name for p in tmp_path.glob("*.lock")] == ["later.lock"]


def test_the_lock_is_released_after_an_error(tmp_path):
    lock = tmp_path / "later.lock"
    with pytest.raises(RuntimeError):
        with store.locked(lock):
            raise RuntimeError("boom")
    with store.locked(lock):  # would time out if the lock had stayed
        pass


HOLDER = r"""
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from isaya_core import store
lock, ready, release = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
with store.locked(lock):
    ready.touch()
    end = time.time() + 30
    while not release.exists() and time.time() < end:
        time.sleep(0.01)
"""


def test_a_lock_held_by_another_process_times_out_and_nothing_is_written(tmp_path, monkeypatch):
    lock, data = tmp_path / "later.lock", tmp_path / "later.json"
    store.write_whole(data, ["a"])
    before = data.read_bytes()
    ready, release = tmp_path / "ready", tmp_path / "release"
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(CORE), str(lock), str(ready), str(release)])
    try:
        end = time.time() + 30
        while not ready.exists():
            assert proc.poll() is None and time.time() < end, "the holder did not start"
            time.sleep(0.01)
        monkeypatch.setattr(store, "LOCK_WAIT", 0.3)
        t0 = time.monotonic()
        with pytest.raises(StoreError, match="Another program holds the notes. Try again."):
            add(data, lock, "b")
        assert time.monotonic() - t0 < 5
        assert data.read_bytes() == before
    finally:
        release.touch()
        assert proc.wait(timeout=30) == 0
    add(data, lock, "b")  # free again once the holder is gone
    assert store.read_strict(data, []) == ["a", "b"]


def hold_in_thread(lock):
    """Another thread of this process holds `lock` until the returned release() is called."""
    ready, done = threading.Event(), threading.Event()

    def holder():
        with store.locked(lock):
            ready.set()
            done.wait(30)
    t = threading.Thread(target=holder)
    t.start()
    assert ready.wait(30)

    def release():
        done.set()
        t.join(30)
    return release


def test_the_message_can_name_other_files(tmp_path, monkeypatch):
    release = hold_in_thread(tmp_path / "pins.lock")
    monkeypatch.setattr(store, "LOCK_WAIT", 0.05)
    try:
        with pytest.raises(StoreError, match="The pins are busy right now. Try again."):
            with store.locked(tmp_path / "pins.lock", what="pins"):
                pass
    finally:
        release()


# ---------- nesting: one thread lock per lock path ----------
def test_two_different_lock_paths_can_be_held_at_once(tmp_path):
    a, b = tmp_path / "old" / "later.lock", tmp_path / "new" / "later.lock"
    with store.locked(a):
        with store.locked(b):
            store.write_whole(tmp_path / "x.json", [1])
    with store.locked(b):  # both free again
        with store.locked(a):
            pass


def test_the_same_lock_path_taken_twice_in_one_thread_fails_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "LOCK_WAIT", 30)  # a wait would show as a hang, not a pass
    lock = tmp_path / "later.lock"
    t0 = time.monotonic()
    with store.locked(lock):
        with pytest.raises(StoreError, match="already held here"):
            with store.locked(str(tmp_path / "." / "LATER.lock")):  # the same file spelled another way
                pass
    assert time.monotonic() - t0 < 2
    with store.locked(lock):  # the outer lock was released normally
        pass


def test_two_threads_on_one_lock_path_take_turns(tmp_path):
    lock, inside, overlap = tmp_path / "later.lock", [], []

    def work(k):
        for _ in range(20):
            with store.locked(lock):
                inside.append(k)
                if len(inside) > 1:
                    overlap.append(k)
                time.sleep(0.001)
                inside.remove(k)
    ts = [threading.Thread(target=work, args=(k,)) for k in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert overlap == []


def test_a_lock_held_by_another_thread_on_another_path_does_not_block(tmp_path, monkeypatch):
    release = hold_in_thread(tmp_path / "a.lock")
    monkeypatch.setattr(store, "LOCK_WAIT", 0.2)
    try:
        with store.locked(tmp_path / "b.lock"):
            pass
        with pytest.raises(StoreError, match="busy"):
            with store.locked(tmp_path / "a.lock"):
                pass
    finally:
        release()


CHILD = r"""
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from isaya_core import store
data, lock, go = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
while not go.exists():
    time.sleep(0.001)
for n in range(int(sys.argv[6])):
    with store.locked(lock):
        items = store.read_strict(data, [])
        items.append(f"{sys.argv[5]}-{n}")
        store.write_whole(data, items)
"""


def test_processes_writing_at_the_same_moment_lose_nothing(tmp_path):
    data, lock, go = tmp_path / "later.json", tmp_path / "later.lock", tmp_path / "go"
    writers, each = 4, 40
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, str(CORE), str(data), str(lock), str(go), f"w{w}", str(each)])
             for w in range(writers)]
    time.sleep(0.5)
    go.touch()
    for p in procs:
        assert p.wait(timeout=120) == 0
    items = json.loads(data.read_text(encoding="utf-8"))
    assert sorted(items) == sorted(f"w{w}-{n}" for w in range(writers) for n in range(each))
    assert not list(tmp_path.glob("*.tmp"))


def test_threads_writing_at_once_lose_nothing(tmp_path):
    data, lock = tmp_path / "later.json", tmp_path / "later.lock"
    ts = [threading.Thread(target=lambda k=k: [add(data, lock, f"t{k}-{n}") for n in range(30)]) for k in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(store.read_strict(data, [])) == 120


# ---------- the shared helpers notes and comments use ----------
def test_a_file_held_for_a_moment_is_read_after_all(tmp_path, monkeypatch):
    f = tmp_path / "comments.json"
    f.write_bytes(b"{}")
    real, tries = Path.read_bytes, []

    def held(self):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError("held")
        return real(self)
    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(Path, "read_bytes", held)
    assert store._read_bytes(f) == b"{}" and len(tries) == 3
    monkeypatch.undo()
    assert store._read_bytes(tmp_path / "missing.json") is None


def test_keep_aside_takes_its_stamp_from_the_clock_and_never_a_taken_name(tmp_path):
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(1000.0))
    (tmp_path / f"later.broken-{stamp}.json").write_text("older", encoding="utf-8")
    f = tmp_path / "later.json"
    f.write_text("newer", encoding="utf-8")
    aside = store._keep_aside(f, lambda: 1000.0)
    assert aside.name == f"later.broken-{stamp}-1.json" and aside.read_text(encoding="utf-8") == "newer"
    assert (tmp_path / f"later.broken-{stamp}.json").read_text(encoding="utf-8") == "older"


def test_put_back_restores_the_old_bytes_or_removes_a_new_file(tmp_path):
    f = tmp_path / "later.json"
    f.write_bytes(b"new")
    assert store._put_back(f, b"old") == "" and f.read_bytes() == b"old"
    assert store._put_back(f, None) == "" and not f.exists()
    assert not list(tmp_path.glob("*.tmp"))
