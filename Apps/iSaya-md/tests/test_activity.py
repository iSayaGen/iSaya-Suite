"""activity.py: the Terminal's event log, read only and one step at a time."""
import json
import os

from isaya_md import activity
from isaya_core.ids import path_key as key


def line(file, ts, kind="edit", **extra):
    return json.dumps({"v": 0, "harness": "claude-code", "ts": ts, "session": "s", "cwd": "c", "kind": kind, "summary": "x", "file": file, **extra}) + "\n"


def log(tmp_path, *lines, name="events.jsonl"):
    p = tmp_path / name
    p.write_bytes("".join(lines).encode("utf-8"))
    return p


def test_edit_events_of_markdown_files_are_remembered(tmp_path):
    a, b = str(tmp_path / "a.md"), str(tmp_path / "b.md")
    p = log(tmp_path, line(a, 100), line(a, 200), line(b, 50), line(str(tmp_path / "c.py"), 70), line(a, 10, kind="read"))
    act = activity.Activity()
    assert act.refresh(p) is True
    assert act.last_edit(key(a)) == 200 and act.last_edit(key(b)) == 50
    assert act.last_edit(key(tmp_path / "c.py")) == 0
    assert act.last_edit("nothing") == 0


def test_only_the_new_part_is_read(tmp_path):
    a = str(tmp_path / "a.md")
    p = log(tmp_path, line(a, 1))
    act = activity.Activity()
    act.refresh(p)
    seen = act._offset
    with open(p, "ab") as f:
        f.write(line(a, 2).encode())
    v = act.version
    act.refresh(p)
    assert act.last_edit(key(a)) == 2 and act._offset > seen and act.version > v
    v = act.version
    act.refresh(p)  # nothing new: nothing read, nothing moves
    assert act.version == v


def test_a_last_line_without_its_break_waits(tmp_path):
    a = str(tmp_path / "a.md")
    whole = line(a, 5)
    p = log(tmp_path, line(a, 1), whole[:30])
    act = activity.Activity()
    act.refresh(p)
    assert act.last_edit(key(a)) == 1
    with open(p, "ab") as f:
        f.write(whole[30:].encode())
    act.refresh(p)
    assert act.last_edit(key(a)) == 5


def test_broken_lines_are_skipped(tmp_path):
    a = str(tmp_path / "a.md")
    nan = '{"kind": "edit", "file": ' + json.dumps(a) + ', "ts": NaN}\n'
    p = log(tmp_path, "{broken\n", "\n", "[]\n", '"text"\n', line(a, 3), json.dumps({"kind": "edit", "file": a, "ts": "x"}) + "\n",
            json.dumps({"kind": "edit", "file": 5, "ts": 1}) + "\n", json.dumps({"kind": "edit", "file": a, "ts": True}) + "\n", nan)
    act = activity.Activity()
    assert act.refresh(p) is True
    assert act.last_edit(key(a)) == 3


def test_invalid_utf8_does_not_stop_the_reading(tmp_path):
    a = str(tmp_path / "a.md")
    p = tmp_path / "events.jsonl"
    p.write_bytes(b"\xff\xfe junk\n" + line(a, 4).encode())
    act = activity.Activity()
    act.refresh(p)
    assert act.last_edit(key(a)) == 4


def test_a_log_cut_short_is_read_again_and_nothing_is_forgotten(tmp_path):
    a, b = str(tmp_path / "a.md"), str(tmp_path / "b.md")
    p = log(tmp_path, line(a, 1), line(a, 2), line(a, 3))
    act = activity.Activity()
    act.refresh(p)
    p.write_bytes(line(b, 9).encode())  # shorter than what was read
    act.refresh(p)
    assert act.last_edit(key(b)) == 9 and act.last_edit(key(a)) == 3


def test_a_replaced_log_of_the_same_or_bigger_size_is_read_from_its_start(tmp_path):
    a, b = str(tmp_path / "a.md"), str(tmp_path / "b.md")
    p = log(tmp_path, line(a, 1))
    act = activity.Activity()
    act.refresh(p)
    other = log(tmp_path, line(b, 7), line(b, 8), line(b, 9), name="new.jsonl")
    os.replace(other, p)
    act.refresh(p)
    assert act.last_edit(key(b)) == 9 and act.last_edit(key(a)) == 1


def test_the_whole_archive_is_read_at_the_first_look(tmp_path):
    a, b = str(tmp_path / "a.md"), str(tmp_path / "b.md")
    folder = tmp_path / activity.ARCHIVE
    folder.mkdir()
    (folder / "overflow-20260101-000000.jsonl").write_bytes(line(b, 3).encode())
    (folder / "overflow-20260201-000000.jsonl").write_bytes(line(a, 5).encode() + b"{broken\n")
    (folder / "meta.json").write_text("{}", encoding="utf-8")
    p = log(tmp_path, line(a, 2))
    act = activity.Activity()
    assert act.refresh(p) is True
    assert act.last_edit(key(a)) == 5 and act.last_edit(key(b)) == 3
    assert sorted(act.paths()) == [a, b]


def test_lines_not_read_yet_are_found_in_the_archive_after_a_move(tmp_path):
    a, b = str(tmp_path / "a.md"), str(tmp_path / "b.md")
    p = log(tmp_path, line(a, 1))
    act = activity.Activity()
    act.refresh(p)
    with open(p, "ab") as f:
        f.write(line(b, 2).encode())  # the Terminal writes this, then moves the log before the next look
    folder = tmp_path / activity.ARCHIVE
    folder.mkdir()
    os.replace(p, folder / "overflow-20260301-000000.jsonl")
    p.write_bytes(line(a, 4).encode())
    act.refresh(p)
    assert act.last_edit(key(b)) == 2 and act.last_edit(key(a)) == 4


def test_no_log_is_a_calm_empty_answer(tmp_path):
    act = activity.Activity()
    assert act.refresh(tmp_path / "missing.jsonl") is False
    assert act.refresh(None) is False
    assert act.last_edit("x") == 0


def test_a_log_that_goes_away_forgets(tmp_path):
    a = str(tmp_path / "a.md")
    p = log(tmp_path, line(a, 1))
    act = activity.Activity()
    act.refresh(p)
    p.unlink()
    assert act.refresh(p) is False
    assert act.last_edit(key(a)) == 0


def test_a_folder_instead_of_a_log_is_not_a_crash(tmp_path):
    (tmp_path / "events.jsonl").mkdir()
    assert activity.Activity().refresh(tmp_path / "events.jsonl") is False


def test_memory_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(activity, "MAX_FILES", 40)
    p = log(tmp_path, *[line(str(tmp_path / f"f{i}.md"), i + 1) for i in range(100)])
    act = activity.Activity()
    act.refresh(p)
    assert len(act._edits) <= 40
    assert act.last_edit(key(tmp_path / "f99.md")) == 100 and act.last_edit(key(tmp_path / "f0.md")) == 0


def test_a_huge_line_is_skipped_without_holding_it(tmp_path, monkeypatch):
    monkeypatch.setattr(activity, "MAX_LINE", 1000)
    monkeypatch.setattr(activity, "CHUNK", 400)
    a = str(tmp_path / "a.md")
    p = tmp_path / "events.jsonl"
    p.write_bytes(line(a, 1).encode() + b"x" * 5000 + b"\n" + line(a, 6).encode())
    act = activity.Activity()
    act.refresh(p)
    assert act.last_edit(key(a)) == 6


def test_the_reader_never_writes(tmp_path):
    a = str(tmp_path / "a.md")
    p = log(tmp_path, line(a, 1))
    before = p.read_bytes()
    activity.Activity().refresh(p)
    assert p.read_bytes() == before and sorted(x.name for x in tmp_path.iterdir()) == ["events.jsonl"]
