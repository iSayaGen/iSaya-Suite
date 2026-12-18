"""Checks for the iSaya event format (docs/events.md): the Claude Code adapter (hook.py) and the replay adapter
both produce valid v0 events, and the format check catches broken ones."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "replay"))
from isaya_terminal import events  # noqa: E402
import hook  # noqa: E402
import replay  # noqa: E402

DEMO = ROOT / "adapters" / "replay" / "demo.jsonl"


def claude(**payload):
    return {"session_id": "s-1", "cwd": r"C:\work\demo-app", **payload}


# ---------- Claude Code adapter ----------
def test_claude_payloads_become_valid_events():
    cases = [
        (claude(hook_event_name="SessionStart", source="new"), "start"),
        (claude(hook_event_name="UserPromptSubmit", prompt="make it calmer " * 40), "prompt"),
        (claude(hook_event_name="PostToolUse", tool_name="Write", tool_input={"file_path": r"C:\work\demo-app\index.html"}), "edit"),
        (claude(hook_event_name="PostToolUse", tool_name="PowerShell", tool_input={"command": "ls", "description": "List"}), "run"),
        (claude(hook_event_name="PostToolUse", tool_name="mcp__ccd_turn__update_plan",
                tool_input={"items": [{"content": "Do it", "status": "in_progress"}]}), "plan"),
        (claude(hook_event_name="PostToolUse", tool_name="mcp__ccd_turn__update_plan", tool_input={"advance": True}), "plan"),
        (claude(hook_event_name="PostToolUse", tool_name="mcp__ccd_turn__wrap_up", tool_input={"recap": "All done."}), "done"),
        (claude(hook_event_name="PostToolUseFailure", tool_name="Bash", tool_input={"command": "false"}), "fail"),
        (claude(hook_event_name="Notification", message="Claude needs your permission"), "wait"),
        (claude(hook_event_name="Stop", last_assistant_message="Finished."), "stop"),
        (claude(hook_event_name="SomethingNew"), "other"),
    ]
    for payload, kind in cases:
        e = hook.to_event(payload)
        assert e["kind"] == kind and e["harness"] == "claude-code"
        assert events.validate(e) == [], (kind, events.validate(e))


def test_claude_edit_of_html_is_a_preview_but_code_is_not():
    html = hook.to_event(claude(hook_event_name="PostToolUse", tool_name="Edit", tool_input={"file_path": r"C:\w\a.html"}))
    py = hook.to_event(claude(hook_event_name="PostToolUse", tool_name="Edit", tool_input={"file_path": r"C:\w\a.py"}))
    assert html["preview"] == r"C:\w\a.html" and "preview" not in py and py["file"] == r"C:\w\a.py"


# ---------- the format check ----------
def good():
    return {"v": 0, "harness": "claude-code", "ts": time.time(), "session": "s", "cwd": "C:\\x", "kind": "edit",
            "summary": "Created a.html", "file": "C:\\x\\a.html", "preview": "C:\\x\\a.html"}


def test_validate_accepts_a_good_event():
    assert events.validate(good()) == []


def test_validate_catches_broken_events():
    def problems(**change):
        e = {**good(), **change}
        return events.validate({k: v for k, v in e.items() if v is not ...})
    assert problems(kind="explode")
    assert problems(session=...)
    assert problems(ts="yesterday")
    assert problems(harness="Claude Code")
    assert problems(preview="C:\\x\\.env")
    assert problems(plan=[{"t": "x", "s": "maybe"}])
    assert problems(summary="x" * 301)
    assert problems(id=5)  # only the server numbers events
    assert problems(v=1)


def test_append_writes_one_line_and_never_raises(tmp_path):
    log = tmp_path / "data" / "events.jsonl"
    assert events.append(good(), log)
    assert events.append({"summary": "x" * 70_000}, log) is False  # too long: dropped, no crash
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["kind"] == "edit"


# ---------- replay adapter ----------
def test_demo_fixture_is_valid():
    planned, problems = replay.build(replay.load(DEMO), DEMO.parent, time.time(), "t1")
    assert problems == [] and len(planned) > 10
    kinds = {e["kind"] for _, e in planned}
    assert {"start", "prompt", "plan", "edit", "wait", "done", "stop"} <= kinds
    for _, e in planned:
        if e.get("preview"):
            assert Path(e["preview"]).is_file()  # the demo files exist, so Previews can show them


def test_replay_writes_into_the_named_log(tmp_path):
    log = tmp_path / "events.jsonl"
    assert replay.main([str(DEMO), "--into", str(log), "--instant"]) == 0
    recs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert len(recs) == len(replay.load(DEMO))
    assert all(r["harness"] == "replay" and r["session"].startswith("replay-demo-") for r in recs)
    assert all(events.validate(r) == [] for r in recs)
    assert abs(recs[-1]["ts"] - time.time()) < 60 and recs[0]["ts"] <= recs[-1]["ts"]


def test_replay_refuses_the_real_log(monkeypatch, capsys):
    monkeypatch.delenv("ISAYA_HOME", raising=False)
    assert replay.main(["--instant"]) == 2
    assert "Refusing" in capsys.readouterr().out


def test_replay_rejects_a_broken_fixture(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"dt": 0, "kind": "explode", "summary": "x", "cwd": "."}\n', encoding="utf-8")
    assert replay.main([str(bad), "--into", str(tmp_path / "e.jsonl"), "--instant"]) == 1
    assert not (tmp_path / "e.jsonl").exists()


def test_helper_start_and_finish_are_sub_events():
    """The desktop app's background helper sends SubagentStop after most turns: marked sub, so it never wakes an idle session."""
    for name in ("SubagentStart", "SubagentStop"):
        e = hook.to_event(claude(hook_event_name=name, agent_type="general"))
        assert e["kind"] == "agent" and e["sub"] is True and events.validate(e) == []
