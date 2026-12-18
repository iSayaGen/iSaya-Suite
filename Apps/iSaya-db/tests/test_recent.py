"""Recent files: newest first, at most 12, written whole, a broken file is an empty list, and nothing here ever raises."""
import json
import os
import threading

import pytest

from isaya_db.recent import MAX, Recent, handle
from isaya_db.source import SourceRef


@pytest.fixture
def recent(tmp_path):
    return Recent(tmp_path / "home")


def files(tmp_path, n):
    out = []
    for i in range(n):
        f = tmp_path / "data" / f"f{i}.db"
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b"x")
        out.append(str(f))
    return out


def test_missing_file_is_an_empty_list(recent):
    assert recent.entries() == [] and recent.listing() == []


@pytest.mark.parametrize("text", ["", "{not json", "{}", '"text"', "null", '[1, "x", {"path": 5, "opened": 1}]',
                                  '[{"path": "C:\\\\x.db", "opened": true}]', '[{"path": "", "opened": 1}]'])
def test_a_broken_file_is_an_empty_list(recent, text):
    recent.file.parent.mkdir(parents=True)
    recent.file.write_text(text, encoding="utf-8")
    assert recent.entries() == []


def test_newest_first_once_each_at_most_max(recent, tmp_path):
    paths = files(tmp_path, MAX + 3)
    for i, p in enumerate(paths):
        recent.add(p, now=1000 + i)
    recent.add(paths[5].upper(), now=5000)  # the same file in other letters moves to the top
    stored = recent.entries()
    assert len(stored) == MAX
    assert stored[0]["path"] == paths[5].upper() and stored[0]["opened"] == 5000
    assert [e["path"] for e in stored[1:]] == [p for p in reversed(paths) if p != paths[5]][: MAX - 1]


def test_written_whole_through_replace_with_no_temporary_left(recent, tmp_path, monkeypatch):
    replaced = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: replaced.append((a, b)) or real(a, b))
    (path,) = files(tmp_path, 1)
    recent.add(path, now=1)
    assert replaced and replaced[0][1] == recent.file
    assert json.loads(recent.file.read_text(encoding="utf-8")) == [{"path": path, "name": "f0.db", "opened": 1}]
    assert sorted(p.name for p in recent.file.parent.iterdir()) == ["recent.json"]


def test_a_failed_write_keeps_the_old_list_and_never_raises(recent, tmp_path, monkeypatch):
    first, second = files(tmp_path, 2)
    recent.add(first, now=1)

    def locked(a, b):
        raise PermissionError("another reader has it open")
    monkeypatch.setattr(os, "replace", locked)
    recent.add(second, now=2)
    recent.remove(handle(first))
    assert [e["path"] for e in recent.entries()] == [first]
    assert sorted(p.name for p in recent.file.parent.iterdir()) == ["recent.json"]


def test_an_unwritable_folder_never_raises(tmp_path):
    blocker = tmp_path / "home"
    blocker.write_bytes(b"a file where the folder should be")
    recent = Recent(blocker)
    recent.add(str(tmp_path / "x.db"))
    assert recent.entries() == []


def test_two_writers_never_crash_and_the_list_stays_whole(recent, tmp_path):
    paths = files(tmp_path, 8)
    other = Recent(recent.file.parent)  # a second window's server on the same data folder
    errors = []

    def write(r, chunk):
        try:
            for p in chunk:
                r.add(p)
        except Exception as e:  # noqa: BLE001 - the point is that nothing escapes
            errors.append(e)
    threads = [threading.Thread(target=write, args=(recent, paths[:4])), threading.Thread(target=write, args=(other, paths[4:]))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    stored = recent.entries()
    assert 1 <= len(stored) <= 8 and all(e["path"] in paths for e in stored)


def test_handle_is_the_source_id_and_find_remove_use_it(recent, tmp_path):
    first, second = files(tmp_path, 2)
    recent.add(first, now=1)
    recent.add(second, now=2)
    assert handle(first) == SourceRef("sqlite", first).id
    assert recent.find(handle(first)) == first and recent.find("0" * 16) is None
    recent.remove(handle(first))
    assert [e["path"] for e in recent.entries()] == [second]
    recent.remove("0" * 16)
    assert [e["path"] for e in recent.entries()] == [second]


def test_listing_has_names_only_and_marks_what_is_gone(recent, tmp_path):
    here, gone = files(tmp_path, 2)
    recent.add(gone, now=1)
    recent.add(here, now=2)
    os.remove(gone)
    listing = recent.listing()
    assert listing == [
        {"id": handle(here), "name": "f0.db", "folder": "data", "opened": 2, "missing": False},
        {"id": handle(gone), "name": "f1.db", "folder": "data", "opened": 1, "missing": True},
    ]
    assert str(tmp_path) not in json.dumps(listing)


def test_a_stored_path_the_gate_now_refuses_counts_as_missing(recent):
    recent.file.parent.mkdir(parents=True)
    recent.file.write_text(json.dumps([{"path": "\\\\host\\share\\x.db", "opened": 1}]), encoding="utf-8")
    (entry,) = recent.listing()
    assert entry["missing"] is True and entry["name"] == "x.db"
