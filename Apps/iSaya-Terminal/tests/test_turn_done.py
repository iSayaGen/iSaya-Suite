"""The Claude Code adapter makes the `done` event itself when a turn ends with the session's plan finished
(hook.to_events on Stop, adapters/claude_code/turn_end.py). Synthetic transcripts only."""
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
from isaya_terminal import events  # noqa: E402
import hook  # noqa: E402
from isaya_terminal import paths  # noqa: E402
import turn_end  # noqa: E402

PLAN, WRAP = "mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up"
_ids = itertools.count(1)


def human(text="do the thing"):
    return {"type": "user", "isSidechain": False, "origin": {"kind": "human"}, "promptSource": "sdk",
            "message": {"role": "user", "content": text}}


def automated(text="a note from another session"):
    return {"type": "user", "isSidechain": False, "origin": {"kind": "channel"}, "promptSource": "system",
            "message": {"role": "user", "content": text}}


def meta(text="[please continue]"):
    return {"type": "user", "isSidechain": False, "isMeta": True, "message": {"role": "user", "content": text}}


def result(tid="toolu_x"):
    return {"type": "user", "isSidechain": False, "toolUseResult": {}, "sourceToolAssistantUUID": "u",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}


def call(name, inp, sidechain=False, tid=None, kind="assistant"):
    tid = tid or f"toolu_{next(_ids)}"
    return {"type": kind, "isSidechain": sidechain,
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def items(*states):
    return {"items": [{"content": f"Step {i}", "status": s} for i, s in enumerate(states, 1)]}


ADV = {"advance": True}


def write(tmp_path, *lines, name="s-1.jsonl"):
    p = tmp_path / name
    compact = (",", ":")  # as Claude Code writes its transcripts
    p.write_text("".join((x if isinstance(x, str) else json.dumps(x, separators=compact)) + "\n" for x in lines),
                 encoding="utf-8")
    return p


def stop(path=None, msg="All set: the file is written.\n\nWant me to commit?", **extra):
    data = {"session_id": "s-1", "cwd": r"C:\work\demo-app", "hook_event_name": "Stop", "last_assistant_message": msg}
    if path is not None:
        data["transcript_path"] = str(path)
    return {**data, **extra}


def kinds(data):
    return [e["kind"] for e in hook.to_events(data)]


FINISHED = (human(), call(PLAN, items("in_progress", "pending")), result(), call(PLAN, ADV), result())


# ---------- when done is made ----------
def test_turn_that_finishes_the_plan_gives_done_then_stop(tmp_path):
    evs = hook.to_events(stop(write(tmp_path, *FINISHED)))
    assert [e["kind"] for e in evs] == ["done", "stop"]
    done = evs[0]
    assert events.validate(done) == [] and done["session"] == "s-1" and done["cwd"] == r"C:\work\demo-app"
    assert done["recap"] == "All set: the file is written." and done["summary"] == done["recap"]
    assert done["ts"] <= evs[1]["ts"]


def test_step_still_pending_gives_only_stop(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending", "pending")), call(PLAN, ADV))
    assert kinds(stop(p)) == ["stop"]


def test_done_and_start_numbers_are_replayed(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending", "pending")),
              call(PLAN, {"done": [1, 2], "start": 3}))
    assert kinds(stop(p)) == ["done", "stop"]
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending", "pending")), call(PLAN, {"done": [1]}))
    assert kinds(stop(p)) == ["stop"]


def test_plan_from_an_earlier_turn_is_kept_and_finished_now(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending")), human("go on"), call(PLAN, ADV))
    assert kinds(stop(p)) == ["done", "stop"]


# ---------- when it must not be made ----------
def test_chat_turn_after_a_finished_plan_gives_only_stop(tmp_path):
    assert kinds(stop(write(tmp_path, *FINISHED, human("thanks, what next?")))) == ["stop"]


def test_automated_turn_after_a_finished_plan_gives_only_stop(tmp_path):
    assert kinds(stop(write(tmp_path, *FINISHED, automated()))) == ["stop"]


def test_meta_line_inside_the_turn_is_not_a_new_turn(tmp_path):
    assert kinds(stop(write(tmp_path, *FINISHED, meta()))) == ["done", "stop"]


def test_wrap_up_in_this_turn_already_sent_done(tmp_path):
    assert kinds(stop(write(tmp_path, *FINISHED, call(WRAP, {"recap": "Done."})))) == ["stop"]


def test_wrap_up_of_an_earlier_turn_does_not_block(tmp_path):
    p = write(tmp_path, *FINISHED, call(WRAP, {"recap": "Done."}), human("again"),
              call(PLAN, items("in_progress")))
    assert kinds(stop(p)) == ["done", "stop"]


def test_helper_plans_are_ignored(tmp_path):
    assert kinds(stop(write(tmp_path, human(), call(PLAN, items("in_progress"), sidechain=True)))) == ["stop"]
    p = write(tmp_path, *FINISHED, call(PLAN, items("in_progress", "pending"), sidechain=True))
    assert kinds(stop(p)) == ["done", "stop"]


def test_repeated_tool_calls_count_once(tmp_path):
    a = call(PLAN, ADV)
    tid = a["message"]["content"][0]["id"]
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending", "pending")), a,
              call(PLAN, ADV, tid=tid, kind="api-request-blob"), call(PLAN, ADV, tid=tid))
    assert kinds(stop(p)) == ["stop"]


def test_no_plan_at_all_gives_only_stop(tmp_path):
    assert kinds(stop(write(tmp_path, human(), call("Write", {"file_path": "a.txt"})))) == ["stop"]


# ---------- shows less, never wrong ----------
def test_missing_or_broken_transcript_gives_only_stop(tmp_path):
    assert kinds(stop(tmp_path / "nope.jsonl")) == ["stop"]
    assert kinds(stop(tmp_path)) == ["stop"]  # a folder, not a file
    assert kinds(stop()) == ["stop"]  # no path and nothing in the projects folders
    p = write(tmp_path, "{broken", *FINISHED, "not json either")
    assert kinds(stop(p)) == ["done", "stop"]  # bad lines are skipped


def test_failure_in_the_done_path_still_writes_stop(tmp_path, monkeypatch):
    def boom(_):
        raise RuntimeError("x")
    monkeypatch.setattr(turn_end, "plan_state", boom)
    assert kinds(stop(write(tmp_path, *FINISHED))) == ["stop"]


def test_other_events_are_unchanged(tmp_path):
    data = {"session_id": "s-1", "cwd": "C:\\w", "hook_event_name": "PostToolUse", "tool_name": "Read",
            "tool_input": {"file_path": "C:\\w\\a.py"}}
    assert kinds(data) == ["read"]


def test_transcript_found_by_session_id_without_a_path():
    folder = Path(paths.CLAUDE) / "projects" / "C--work-demo-app"
    folder.mkdir(parents=True, exist_ok=True)
    f = write(folder, *FINISHED, name="s-find.jsonl")
    try:
        assert kinds(stop(session_id="s-find")) == ["done", "stop"]
        assert kinds(stop(session_id="../s-find")) == ["stop"]  # unsafe id: no lookup
    finally:
        f.unlink()


# ---------- the recap ----------
def test_recap_is_the_first_paragraph_without_markdown():
    r = hook.recap_of
    assert r("**Fixed.** The `bar` now [fills](a.md) up.\n\nMore text.") == "Fixed. The bar now fills up."
    assert r("## Result\n\nIt works.") == "It works."  # a heading alone is no recap
    assert r("```\ncode\n```\n\n- one\n- two") == "one two"
    assert r("| a | b |\n|---|---|\n| 1 | 2 |") == "a b 1 2"
    assert len(r("word " * 200)) <= 400
    assert r("") == "" and r(None) == ""


def test_empty_last_message_gets_a_plain_recap(tmp_path):
    evs = hook.to_events(stop(write(tmp_path, *FINISHED), msg=""))
    assert evs[0]["kind"] == "done" and evs[0]["recap"] == "Task finished"


# ---------- decision 0018: a plan that was never ticked, a last turn without a plan call ----------
def test_plan_never_advanced_but_the_turn_ends_with_a_report_gives_done(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending", "pending")), result(), call("Bash", {"command": "x"}))
    assert kinds(stop(p, msg="Renamed in 41 files; tests pass.")) == ["done", "stop"]


def test_same_turn_ending_with_a_question_gives_only_stop(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending", "pending")), call("Bash", {"command": "x"}))
    assert kinds(stop(p, msg="Here is the proposal.\n\n**Shall I go ahead?**")) == ["stop"]


def test_later_turn_without_a_plan_call_that_does_work_gives_done(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending")), human("commit"),
              call("Bash", {"command": "git commit"}), result())
    assert kinds(stop(p, msg="Committed as abc1234.")) == ["done", "stop"]


def test_finished_plan_ending_with_a_question_still_gives_done(tmp_path):
    assert kinds(stop(write(tmp_path, *FINISHED), msg="All set.\n\nCommit?")) == ["done", "stop"]


def test_turn_without_tools_gives_only_stop(tmp_path):
    p = write(tmp_path, human(), call(PLAN, items("in_progress", "pending")), human("what does X mean?"))
    assert kinds(stop(p, msg="X means the thing.")) == ["stop"]


def test_asks_reads_only_the_last_line():
    assert hook.asks("Done.\n\nShall I commit?") and hook.asks("**Commit now?**") and hook.asks("Want it? `yes`?")
    assert not hook.asks("Is it done? Yes, all tests pass.") and not hook.asks("") and not hook.asks(None)
    assert not hook.asks("```\nwhy?\n```")
