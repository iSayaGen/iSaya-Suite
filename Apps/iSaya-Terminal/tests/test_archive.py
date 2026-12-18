"""The event log's one archive path (events.py): a full log moving into the archive and the start-up archive of old
lines share one lock with every append, split lines on b"\\n" only, and never overwrite or lose archived history."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import events  # noqa: E402


def ev(ts, **more):
    return {"v": 0, "harness": "claude-code", "ts": ts, "session": "s1", "cwd": r"C:\work", "kind": "edit", "summary": "x",
            **more}


def write(log, recs):
    log.write_bytes(b"".join(json.dumps(r, ensure_ascii=False).encode("utf-8") + b"\n" for r in recs))


def lines_of(f):
    return [json.loads(x) for x in f.read_bytes().split(b"\n")[:-1]]


def archived(tmp_path):
    return json.loads((tmp_path / "events-archive" / "meta.json").read_text(encoding="utf-8"))["archived"]


def test_ts_of_takes_only_a_positive_number():
    assert events.ts_of({"ts": 5.5}) == 5.5 and events.ts_of({}) == 0 and events.ts_of({"ts": "5"}) == 0
    assert events.ts_of({"ts": True}) == 0 and events.ts_of({"ts": -1}) == 0 and events.ts_of(None) == 0


def test_archive_old_splits_on_newline_only(tmp_path):
    """U+2028, U+0085 and friends inside a summary are text, not line ends: the event stays whole, ids do not shift."""
    log, now = tmp_path / "events.jsonl", 10_000_000
    old = [ev(1000, summary="line\u2028break\u0085next\x1cend"), ev(1001)]
    new = [ev(now - 10, summary="still\u2029here")]
    write(log, old + new)
    assert events.archive_old(log, keep_days=30, now=now) == 2
    month = [f for f in (tmp_path / "events-archive").glob("*.jsonl")]
    assert len(month) == 1 and lines_of(month[0]) == old  # nothing cut in two
    assert lines_of(log) == new and archived(tmp_path) == 2


def test_archive_old_keeps_bytes_and_a_half_written_line(tmp_path):
    log, now = tmp_path / "events.jsonl", 10_000_000
    write(log, [ev(1000)])
    (tmp_path / "events-archive").mkdir()
    (tmp_path / "events-archive" / "meta.json").write_text('{"archived": 40}', encoding="utf-8")
    with open(log, "ab") as f:
        f.write(b"\xff\xfe not json\n" + json.dumps(ev(now)).encode() + b"\n" + b'{"ts": 5')  # the last one is mid-write
    assert events.archive_old(log, keep_days=30, now=now) == 2
    assert (tmp_path / "events-archive" / "unknown.jsonl").read_bytes() == b"\xff\xfe not json\n"  # byte for byte
    assert log.read_bytes() == json.dumps(ev(now)).encode() + b"\n" + b'{"ts": 5'
    assert archived(tmp_path) == 42


def test_nothing_old_changes_nothing(tmp_path):
    log = tmp_path / "events.jsonl"
    write(log, [ev(10_000_000)])
    before = log.read_bytes()
    assert events.archive_old(log, keep_days=30, now=10_000_001) == 0
    assert log.read_bytes() == before and not (tmp_path / "events-archive").exists()


def test_rotations_in_the_same_second_never_overwrite(tmp_path, monkeypatch):
    log = tmp_path / "events.jsonl"
    monkeypatch.setattr(events, "MAX_BYTES", 1)
    real = events.time.strftime
    monkeypatch.setattr(events.time, "strftime", lambda fmt, *a: "overflow-same" if fmt.startswith("overflow") else real(fmt, *a))
    for i in range(4):
        assert events.append(ev(i + 1), log=log)
    files = sorted((tmp_path / "events-archive").glob("overflow-*.jsonl"))
    assert [f.name for f in files] == ["overflow-same-2.jsonl", "overflow-same-3.jsonl", "overflow-same.jsonl"]
    got = sorted(e["ts"] for f in files for e in lines_of(f)) + [e["ts"] for e in lines_of(log)]
    assert got == [1, 2, 3, 4] and archived(tmp_path) == 3


def test_concurrent_appends_and_rotations_lose_nothing(tmp_path, monkeypatch):
    log = tmp_path / "events.jsonl"
    monkeypatch.setattr(events, "MAX_BYTES", 400)
    results = []

    def run(k):
        results.extend(events.append(ev(1 + i, session=f"t{k}"), log=log) for i in range(25))

    threads = [threading.Thread(target=run, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 200
    arch = tmp_path / "events-archive"
    moved = sum(f.read_bytes().count(b"\n") for f in arch.glob("overflow-*.jsonl"))
    assert moved + log.read_bytes().count(b"\n") == 200 and archived(tmp_path) == moved  # ids stay right


def test_a_failed_rotation_still_writes_the_event(tmp_path, monkeypatch):
    log, arch = tmp_path / "events.jsonl", tmp_path / "events-archive"
    arch.mkdir()
    (arch / "meta.json").write_text("{broken", encoding="utf-8")
    write(log, [ev(1)])
    monkeypatch.setattr(events, "MAX_BYTES", 1)
    assert events.append(ev(2), log=log)
    assert [e["ts"] for e in lines_of(log)] == [1, 2] and not list(arch.glob("overflow-*"))  # nothing moved
    assert (arch / "meta.json").read_text(encoding="utf-8") == "{broken"  # and never reset


def test_without_the_lock_the_event_is_still_written(tmp_path, monkeypatch):
    def busy(log):
        raise RuntimeError("busy")

    monkeypatch.setattr(events, "_locked", busy)
    log = tmp_path / "events.jsonl"
    assert events.append(ev(1), log=log) and [e["ts"] for e in lines_of(log)] == [1]


def test_without_a_data_folder_the_hook_stays_quiet(tmp_path):
    """APPDATA unset: paths.DATA is None. A fresh process, because events works its paths out at import."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("APPDATA", "ISAYA_HOME", "ISAYA_VAULT")}
    code = ("from isaya_terminal import events, paths; assert paths.CORE and paths.DATA is None and events.LOG is None; "
            "assert events.append({}) is False and events.archive_old() == 0")
    run = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    payload = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s1", "cwd": str(tmp_path), "prompt": "hi"})
    run = subprocess.run([sys.executable, str(ROOT / "hook.py")], input=payload, cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")


def _old_log(tmp_path, now):
    """A log with old lines in two months (one month file there already) and one new line; meta says 5."""
    log, arch = tmp_path / "events.jsonl", tmp_path / "events-archive"
    arch.mkdir()
    (arch / "meta.json").write_text('{"archived": 5}', encoding="utf-8")
    jan, mar = 1000, 1000 + 60 * 86400
    (arch / f"{time.strftime('%Y-%m', time.localtime(jan))}.jsonl").write_bytes(b'{"before": 1}\n')
    write(log, [ev(jan), ev(jan + 1), ev(mar), ev(now)])
    return log, arch


def _snapshot(tmp_path):
    return {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and p.suffix != ".lock"}


@pytest.mark.parametrize("busy", ["events.jsonl", "meta.json"])
def test_a_failed_replace_leaves_everything_as_it_was(tmp_path, monkeypatch, busy):
    """Another program holds the log or meta.json open (Windows): after every retry the move gives up whole, so the
    next start does not append the same lines twice and meta.json's count (the base of event ids) stays right."""
    from isaya_core import store
    now = 10_000_000
    log, _ = _old_log(tmp_path, now)
    before = _snapshot(tmp_path)
    real, tries = os.replace, []

    def held(src, dst):
        if os.path.basename(dst) == busy:
            tries.append(dst)
            raise PermissionError(13, "in use", str(dst))
        return real(src, dst)

    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(os, "replace", held)
    with pytest.raises(PermissionError):
        events.archive_old(log, keep_days=30, now=now)
    assert len(tries) == store.RETRIES  # tried again before giving up
    assert _snapshot(tmp_path) == before  # log, month files and meta.json byte for byte; no new file, no .tmp left
    monkeypatch.setattr(os, "replace", real)
    assert events.archive_old(log, keep_days=30, now=now) == 3 and archived(tmp_path) == 8
    archive_lines = sum(len(lines_of(f)) for f in (tmp_path / "events-archive").glob("*.jsonl"))
    assert archive_lines == 1 + 3  # the line that was there plus each old line once


def test_a_replace_busy_for_a_moment_still_moves(tmp_path, monkeypatch):
    from isaya_core import store
    now = 10_000_000
    log, _ = _old_log(tmp_path, now)
    real, fails = os.replace, [2]

    def busy_twice(src, dst):
        if os.path.basename(dst) == "events.jsonl" and fails[0]:
            fails[0] -= 1
            raise PermissionError(13, "in use", str(dst))
        return real(src, dst)

    monkeypatch.setattr(store, "RETRY_SLEEP", 0)
    monkeypatch.setattr(os, "replace", busy_twice)
    assert events.archive_old(log, keep_days=30, now=now) == 3 and archived(tmp_path) == 8
    assert [e["ts"] for e in lines_of(log)] == [now]
