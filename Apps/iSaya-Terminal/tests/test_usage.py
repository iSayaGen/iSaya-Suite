"""Token counting (usage.py) on synthetic transcripts: once per reply, vault copies, helpers, skills, the cache."""
import json
import time

import pytest

from adapters.claude_code import usage

NOW = time.time()


def stamp(sec):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - 3600 + sec)) + ".000Z"


def reply(mid, sec, sid="s1", tokens=(1, 2, 3, 4), skill=None):
    content = [{"type": "tool_use", "name": "Skill", "input": {"skill": skill}}] if skill else []
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    return {"type": "assistant", "sessionId": sid, "timestamp": stamp(sec), "cwd": "C:\\work\\app",
            "message": {"id": mid, "usage": dict(zip(keys, tokens)), "content": content}}


def prompt(sec, text="go", sid="s1", **more):
    return {"type": "user", "sessionId": sid, "timestamp": stamp(sec), "cwd": "C:\\work\\app",
            "message": {"content": text}, **more}


def command(sec, name, sid="s1"):
    return prompt(sec, f"<command-name>/{name}</command-name>", sid)


def write(path, *recs, mode="w"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="\n") as f:
        f.write("".join(json.dumps(r) + "\n" for r in recs))
    return path


@pytest.fixture
def box(tmp_path, monkeypatch):
    def restart():
        monkeypatch.setattr(usage, "_files", {})
        monkeypatch.setattr(usage, "_state", {"loaded": False, "built": False, "dirty": False, "saved": 0.0, "forgotten": set()})

    monkeypatch.setattr(usage, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(usage, "CACHE_FILE", tmp_path / "cache" / "usage-cache.json")
    restart()

    class Box:
        live = tmp_path / "projects" / "app"
        vault = tmp_path / "vault"
        raw = tmp_path / "vault" / "store" / "raw" / "claude-code"

    Box.restart = staticmethod(restart)
    (tmp_path / "vault" / "store" / "meta").mkdir(parents=True)
    return Box


def by_key(rows):
    return {r["key"]: r for r in rows}


def test_a_reply_written_on_several_lines_counts_once_with_all_its_tokens(box):
    write(box.live / "s1.jsonl", reply("m1", 1), reply("m1", 2), reply("m1", 3))
    row = usage.board(0)["sessions"][0]
    assert (row["total"], row["calls"], row["new"], row["write"], row["read"], row["out"]) == (10, 1, 1, 2, 3, 4)
    assert row["cwd"] == "C:\\work\\app"


def test_advisor_calls_count_but_do_not_fill_the_context(box):
    rec = reply("m1", 1)
    rec["message"]["usage"]["iterations"] = [
        {"type": "message", "input_tokens": 1, "output_tokens": 4},
        {"type": "advisor_message", "input_tokens": 500, "output_tokens": 50}]
    write(box.live / "s1.jsonl", rec, rec)
    row = usage.board(0)["sessions"][0]
    assert (row["new"], row["out"], row["total"], row["calls"]) == (501, 54, 560, 1)
    assert usage.cache()["s1"]["ctx"] == 6


def test_history_copied_into_a_fork_stays_with_the_session_it_happened_in(box):
    write(box.live / "s1.jsonl", reply("m1", 1))
    write(box.live / "s2.jsonl", reply("m1", 1, sid="s1"), reply("m2", 5, sid="s2", tokens=(0, 0, 100, 0)))
    rows = by_key(usage.board(0)["sessions"])
    assert (rows["s1"]["total"], rows["s2"]["total"]) == (10, 100)


def test_a_copy_under_the_new_sessions_id_stays_with_the_original(box):
    write(box.live / "a-fork.jsonl", reply("m1", 1, sid="a-fork"), reply("m2", 9, sid="a-fork"))
    write(box.live / "z-original.jsonl", reply("m1", 1, sid="z-original"))
    rows = by_key(usage.board(0)["sessions"])
    assert (rows["z-original"]["total"], rows["a-fork"]["total"]) == (10, 10)


def test_the_vault_adds_what_claude_deleted_and_nothing_twice(box):
    recs = (reply("m1", 1), reply("m2", 2))
    write(box.live / "s1.jsonl", *recs)
    write(box.raw / "s1" / "s1.jsonl", *recs)
    write(box.raw / "s1" / "s1.20260101T000000Z.jsonl", recs[0])  # an older version of the same transcript
    write(box.raw / "old" / "old.jsonl", reply("m3", 3, sid="old"))
    write(box.raw / "old" / "subagents" / "agent-1.jsonl", reply("m4", 4, sid="old"))
    rows = by_key(usage.board(0, box.vault)["sessions"])
    assert (rows["s1"]["total"], rows["old"]["total"], rows["old"]["helpers"]) == (20, 20, 10)
    assert str(box.raw / "s1" / "s1.jsonl") not in usage._files  # the live file already gave all of it


def test_a_forgotten_session_is_not_counted_live_or_from_the_vault(box):
    write(box.live / "s1.jsonl", reply("m1", 1))
    write(box.raw / "gone" / "gone.jsonl", reply("m2", 2, sid="gone"))
    assert len(usage.board(0, box.vault)["sessions"]) == 2
    (box.vault / "store" / "meta" / "tombstones.json").write_text(
        json.dumps({"version": 1, "forgotten": [{"id": i, "harness": "claude-code"} for i in ("gone", "s1")]}), encoding="utf-8")
    assert usage.board(0, box.vault)["sessions"] == []


def test_a_quick_skill_ends_at_the_next_typed_prompt_only(box):
    write(box.live / "s1.jsonl", command(1, "note"), reply("m1", 2),
          prompt(3, "done", origin={"kind": "task-notification"}), reply("m2", 4),
          prompt(5, "summary", isCompactSummary=True), reply("m3", 6),
          command(7, "compact"), reply("m4", 8),
          prompt(9, "next", origin={"kind": "human"}), reply("m5", 10))
    board = usage.board(0)
    assert [(r["key"], r["total"]) for r in board["skills"]] == [("note", 40)]
    assert board["sessions"][0]["total"] == 50


def test_a_build_skill_runs_on_with_its_helpers_until_another_starts(box):
    write(box.live / "s1.jsonl", prompt(1), reply("m1", 2, skill="builder"), prompt(3, "yes, run it"), reply("m2", 4),
          command(5, "other-build"), reply("m3", 6))
    write(box.live / "s1" / "subagents" / "agent-1.jsonl", reply("h1", 4), reply("h2", 20))  # started under "builder"
    board = usage.board(0, build_skills=("builder", "other-build"))
    skills = by_key(board["skills"])
    assert (skills["builder"]["total"], skills["builder"]["helpers"], skills["other-build"]["total"]) == (40, 20, 10)
    assert (board["sessions"][0]["total"], board["sessions"][0]["helpers"]) == (50, 20)
    assert by_key(usage.board(0)["skills"])["builder"]["total"] == 10  # without the rule: its own turn only


def test_a_day_range_leaves_older_days_out(box):
    old = {**reply("m1", 1), "timestamp": "2020-01-01T12:00:00.000Z"}
    write(box.live / "s1.jsonl", old, reply("m2", 2))
    assert usage.board(30)["sessions"][0]["total"] == 10
    board = usage.board(0)
    assert (board["sessions"][0]["total"], board["first"]) == (20, "2020-01-01")


def test_unchanged_files_are_not_read_again_also_after_a_restart(box, monkeypatch):
    path = write(box.live / "s1.jsonl", reply("m1", 1), reply("m0", 1))
    usage.board(0)
    starts = []
    real = usage._read
    monkeypatch.setattr(usage, "_read", lambda p, st: starts.append(st["pos"]) or real(p, st))
    box.restart()
    assert usage.board(0)["sessions"][0]["total"] == 20 and starts == []
    size = path.stat().st_size
    write(path, reply("m2", 2), mode="a")
    assert usage.board(0)["sessions"][0]["total"] == 30 and starts == [size]  # only the new part
    write(path, reply("m3", 3))  # rewritten shorter: its old numbers are replaced
    assert usage.board(0)["sessions"][0]["total"] == 10 and starts[-1] == 0


def test_a_deleted_transcript_stays_counted_and_a_broken_cache_is_rebuilt(box):
    path = write(box.live / "s1.jsonl", reply("m1", 1))
    write(box.live / "s2.jsonl", reply("m2", 2, sid="s2"))
    usage.board(0)
    path.unlink()
    box.restart()
    assert len(usage.board(0)["sessions"]) == 2
    usage.CACHE_FILE.write_text("not json", encoding="utf-8")
    box.restart()
    assert [r["key"] for r in usage.board(0)["sessions"]] == ["s2"]
