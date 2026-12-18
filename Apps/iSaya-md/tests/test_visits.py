"""visits.py: what the person has seen, the session, and the file on disk."""
import json
import time

from isaya_md import visits

HOUR = 3600.0
T0 = 1_800_000_000.0  # some day, midday


def make(tmp_path, now=T0):
    clock = [now]
    v = visits.Visits(tmp_path, clock=lambda: clock[0])
    return v, clock


def test_the_very_first_start_has_no_baseline_and_changes_nothing(tmp_path):
    v, _ = make(tmp_path)
    s = v.session()
    assert s["first_run"] and s["first_day"] and s["base"] is None and s["away"] is None
    assert v.changed("a", T0 + 5) == (False, None)  # nothing is "newer than the last visit" when there was none
    assert (tmp_path / "visits.json").is_file()


def test_a_file_never_seen_counts_when_newer_than_the_last_visit(tmp_path):
    v, clock = make(tmp_path)
    v.touch()
    clock[0] += 2 * HOUR
    v2 = visits.Visits(tmp_path, clock=lambda: clock[0])
    s = v2.session()
    assert s["base"] == T0 and not s["first_run"] and s["away"] == 2 * HOUR
    assert v2.changed("old", T0 - 10) == (False, T0)
    assert v2.changed("new", T0 + 10) == (True, T0)


def test_a_seen_file_counts_only_when_newer_than_the_mtime_last_seen(tmp_path):
    v, clock = make(tmp_path)
    v.touch()
    v.look("a", 500.0)
    assert v.changed("a", 500.0)[0] is False
    assert v.changed("a", 499.0)[0] is False
    changed, since = v.changed("a", 500.5)
    assert changed and since == T0


def test_a_look_is_remembered_across_runs(tmp_path):
    v, clock = make(tmp_path)
    v.look("a", 10.0)
    clock[0] += 10
    again = visits.Visits(tmp_path, clock=lambda: clock[0])
    assert again.changed("a", 10.0)[0] is False
    assert again.changed("a", 11.0)[0] is True


def test_a_session_keeps_its_baseline_while_it_lasts(tmp_path):
    v, clock = make(tmp_path)
    v.touch()
    clock[0] += 3 * HOUR
    first = v.session()
    for _ in range(5):  # looks and beats inside the session never move the baseline
        clock[0] += 60
        v.touch()
        v.look("x", 1.0)
    assert v.session()["base"] == first["base"] == T0


def test_a_reload_or_a_restart_inside_the_session_is_the_same_session(tmp_path):
    v, clock = make(tmp_path)
    v.touch()
    clock[0] += 3 * HOUR
    assert v.take_start()["away"] == 3 * HOUR
    clock[0] += 30
    v.touch()
    restarted = visits.Visits(tmp_path, clock=lambda: clock[0])  # the server was restarted
    assert restarted.session()["base"] == T0
    assert restarted.take_start() is None  # handed out once per session, and it stays handed


def test_start_is_handed_out_once(tmp_path):
    v, _ = make(tmp_path)
    first = v.take_start()
    assert first == {"first_run": True, "first_day": True, "away": None}
    assert v.take_start() is None


def test_first_start_of_the_day(tmp_path):
    v, clock = make(tmp_path)
    v.touch()
    clock[0] += 1800  # half an hour later, the same day (midday)
    assert v.take_start()["first_day"] is False
    clock[0] += 36 * HOUR
    assert v.take_start()["first_day"] is True


def test_a_broken_file_is_an_empty_start(tmp_path):
    for junk in ("{not json", "[]", "null", '{"last_visit": "x", "files": 5}', "", '{"last_visit": NaN}'):
        (tmp_path / "visits.json").write_text(junk, encoding="utf-8")
        v = visits.Visits(tmp_path, clock=lambda: T0)
        assert v.session()["first_run"] is True


def test_bad_records_are_dropped_and_good_ones_kept(tmp_path):
    (tmp_path / "visits.json").write_text(json.dumps({"v": 1, "last_visit": T0, "files": {
        "ok": {"mtime": 5, "at": T0}, "bad": {"mtime": "x", "at": 1}, "worse": 3, "nan": {"mtime": float("nan"), "at": 1}}}), encoding="utf-8")
    v = visits.Visits(tmp_path, clock=lambda: T0 + 1)
    assert v.changed("ok", 6)[0] is True
    assert len(v._files) == 1


def test_the_file_is_written_whole_and_leaves_no_temp(tmp_path):
    v, _ = make(tmp_path)
    for i in range(20):
        v.look(f"f{i}", float(i))
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["visits.json"]
    data = json.loads((tmp_path / "visits.json").read_text(encoding="utf-8"))
    assert len(data["files"]) == 20 and data["session"]["first_run"] is True


def test_a_write_that_fails_does_not_crash_and_the_memory_still_answers(tmp_path):
    blocker = tmp_path / "home"
    blocker.write_text("a file where the data folder should be", encoding="utf-8")
    v = visits.Visits(blocker, clock=lambda: T0)
    v.look("a", 1.0)
    v.touch()
    assert v.changed("a", 2.0)[0] is True


def test_the_records_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(visits, "MAX_FILES", 50)
    v, clock = make(tmp_path)
    for i in range(80):
        clock[0] += 1
        v.look(f"f{i}", 1.0)
    assert len(v._files) <= 50
    assert "f79" in v._files and "f0" not in v._files  # the oldest looks go first


def test_a_clock_that_went_back_does_not_start_a_session(tmp_path):
    v, clock = make(tmp_path)
    v.touch()
    clock[0] -= 3 * HOUR
    assert v.session()["first_run"] is True  # the running session, not a new one
    assert v.session()["base"] is None


def test_real_clock_default_works(tmp_path):
    v = visits.Visits(tmp_path)
    v.touch()
    assert abs(json.loads((tmp_path / "visits.json").read_text(encoding="utf-8"))["last_visit"] - time.time()) < 5
