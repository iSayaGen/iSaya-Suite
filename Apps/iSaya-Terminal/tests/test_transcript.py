r"""Checks for the transcript parser (adapters/claude_code/transcript.py).
Everything is synthetic: lines built here, made-up ids and paths. Markers like LEAK-... must never reach the output."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
import transcript  # noqa: E402
from transcript import parse, title_of  # noqa: E402
from isaya_terminal.vaultlib import lp  # noqa: E402

TS = "2026-10-01T10:00:00.000Z"
SID = "99999999-aaaa-4bbb-8ccc-000000000009"
N = iter(range(1, 10_000))


def user(content, **kw):
    return {"type": "user", "uuid": f"u-{next(N)}", "sessionId": SID, "timestamp": kw.pop("ts", TS),
            "isSidechain": False, "message": {"role": "user", "content": content}, **kw}


def asst(mid, *blocks, **kw):
    return {"type": "assistant", "uuid": f"a-{next(N)}", "sessionId": SID, "timestamp": kw.pop("ts", TS),
            "isSidechain": False, "message": {"id": mid, "role": "assistant", "model": "demo-model",
                                              "content": list(blocks)}, **kw}


def text(t):
    return {"type": "text", "text": t}


def tool(name, tid, **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def result(tid, content):
    return user([{"type": "tool_result", "tool_use_id": tid, "content": content}],
                toolUseResult={"stdout": content}, sourceToolAssistantUUID="a-x")


def write(tmp_path, rows, name="s.jsonl"):
    p = tmp_path / name
    p.write_bytes(b"".join((r if isinstance(r, bytes) else json.dumps(r).encode()) + b"\n" for r in rows))
    return p


def everything(turns):
    """All output text and titles in one string (for leak checks)."""
    return "\n".join(t["text"] + "\n" + "\n".join(t["tools"]) for t in turns)


def U(t, ts=TS):
    return {"role": "user", "ts": ts, "text": t, "tools": []}


def A(t, tools=(), ts=TS):
    return {"role": "assistant", "ts": ts, "text": t, "tools": list(tools)}


def E(t, ts=TS):
    return {"role": "event", "ts": ts, "text": t, "tools": []}


# ---------- user turns ----------
def test_user_string_prompt(tmp_path):
    assert parse(write(tmp_path, [user("Add a hello function")])) == [U("Add a hello function")]


def test_system_reminder_stripped(tmp_path):
    rows = [user([text("<system-reminder>LEAK-REMINDER rules</system-reminder>"), text("Fix the bug")]),
            user("Before <system-reminder>\nLEAK-REMINDER2\n</system-reminder> after"),
            user("<system-reminder>LEAK-UNCLOSED and the rest")]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("Fix the bug"), U("Before  after")]
    assert "LEAK" not in everything(turns)


def test_user_template_tags_kept(tmp_path):
    assert parse(write(tmp_path, [user("Name it <slug>-<id8>.md")])) == [U("Name it <slug>-<id8>.md")]


def test_tool_result_carrier_dropped(tmp_path):
    rows = [user("Read it"), asst("m1", tool("Read", "t1", file_path=r"C:\work\demo\x.py")),
            result("t1", "LEAK-TOOL-OUTPUT secret file body"),
            result("t1", [{"type": "text", "text": "LEAK-LIST-OUTPUT"}]),
            asst("m2", text("It has one function."))]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("Read it"), A("It has one function.", ["Read x.py"])]
    assert "LEAK" not in everything(turns)


def test_slash_command_line_only(tmp_path):
    rows = [user("<command-message>my-skill</command-message>\n<command-name>/my-skill</command-name>\n"
                 "<command-args>fix the login</command-args>"),
            user("<command-name>/clear</command-name><command-message>clear</command-message><command-args></command-args>"),
            user("<local-command-stdout>LEAK-STDOUT done</local-command-stdout>"),
            user("<local-command-caveat>LEAK-CAVEAT</local-command-caveat>", isMeta=True),
            user("<bash-input>git status</bash-input>"),
            user("<bash-stdout>LEAK-BASH-OUT</bash-stdout><bash-stderr>LEAK-BASH-ERR</bash-stderr>")]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("/my-skill fix the login"), U("/clear"), U("git status")]
    assert "LEAK" not in everything(turns)


def test_image_and_interrupt(tmp_path):
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "TEVBSy1JTUFHRQ=="}}
    rows = [user([img, text("What is this?")]), user([text("[Request interrupted by user for tool use]")])]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("[image]\n\nWhat is this?")]
    assert "TEVB" not in everything(turns)


def test_meta_notification_and_peer_skipped(tmp_path):
    rows = [user("LEAK-META skill body", isMeta=True),
            user("<task-notification><result>LEAK-HELPER-RESULT</result></task-notification>",
                 origin={"kind": "task-notification"}, promptSource="system"),
            user("LEAK-PEER", origin={"kind": "peer"}),
            user("real prompt", origin={"kind": "human"}, promptSource="sdk")]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("real prompt")]
    assert "LEAK" not in everything(turns)


def test_queued_prompt_kept_attachments_dropped(tmp_path):
    def att(a):
        return {"type": "attachment", "uuid": f"t-{next(N)}", "timestamp": TS, "isSidechain": False, "attachment": a}
    rows = [user("go"), asst("m1", text("Working.")),
            att({"type": "queued_command", "commandMode": "prompt", "prompt": "also add tests", "origin": {"kind": "human"}}),
            att({"type": "queued_command", "commandMode": "task-notification", "prompt": "LEAK-QUEUED-NOTE"}),
            att({"type": "file", "filename": r"C:\work\demo\x.py", "content": "LEAK-FILE-BODY"}),
            att({"type": "hook_additional_context", "content": ["LEAK-HOOK"]}),
            asst("m2", text("Adding tests too."))]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("go"), A("Working."), U("also add tests"), A("Adding tests too.")]
    assert "LEAK" not in everything(turns)


# ---------- assistant turns ----------
def test_assistant_merged_by_id_and_until_next_user(tmp_path):
    rows = [user("Do it"),
            asst("m1", {"type": "thinking", "thinking": "LEAK-THINKING", "signature": "sig"}),
            asst("m1", text("First I look."), ts="2026-10-01T10:00:05.000Z"),
            asst("m1", tool("Grep", "t1", pattern="def hello")),
            result("t1", "LEAK-GREP-HITS"),
            asst("m2", tool("Edit", "t2", file_path="C:/work/demo/x.py", old_string="LEAK-OLD", new_string="LEAK-NEW")),
            result("t2", "LEAK-EDIT-RESULT"),
            asst("m3", text("Done.")),
            user("Thanks")]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("Do it"), A("First I look.\n\nDone.", ["Searched: def hello", "Edited x.py"]), U("Thanks")]
    assert "LEAK" not in everything(turns)


def test_thinking_only_and_synthetic_dropped(tmp_path):
    rows = [user("hi"), asst("m1", {"type": "thinking", "thinking": "LEAK-THINK", "signature": "s"}),
            asst("m2", text("LEAK-API-ERROR"), isApiErrorMessage=True),
            {**asst("m3", text("LEAK-SYNTHETIC")), "message": {"id": "m3", "model": "<synthetic>", "content": [text("LEAK-SYNTHETIC")]}},
            asst("m4", {"type": "advisor_tool_result", "tool_use_id": "x", "content": "LEAK-ADVISOR"})]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("hi")]
    assert "LEAK" not in everything(turns)


def test_duplicate_tool_use_and_line_counted_once(tmp_path):
    line = asst("m1", tool("Read", "t1", file_path="a.py"))
    rows = [user("go"), line, line, asst("m1", tool("Read", "t1", file_path="a.py"))]
    assert parse(write(tmp_path, rows)) == [U("go"), A("", ["Read a.py"])]


def test_sidechain_skipped(tmp_path):
    rows = [user("main"), asst("m1", text("LEAK-SIDE"), isSidechain=True), user("LEAK-SIDE-USER", isSidechain=True)]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("main")]
    assert "LEAK" not in everything(turns)


# ---------- events ----------
def test_compaction_event_without_summary(tmp_path):
    rows = [user("one"), asst("m1", text("ok")),
            {"type": "system", "subtype": "compact_boundary", "timestamp": TS, "content": "LEAK-BOUNDARY",
             "compactMetadata": {"trigger": "auto"}, "isSidechain": False},
            user("LEAK-SUMMARY of the whole session", isCompactSummary=True, isVisibleInTranscriptOnly=True),
            user("two")]
    turns = parse(write(tmp_path, rows))
    assert turns == [U("one"), A("ok"), E("Context compacted"), U("two")]
    assert "LEAK" not in everything(turns)


def test_custom_title_event_once_per_change(tmp_path):
    def ct(t):
        return {"type": "custom-title", "customTitle": t, "sessionId": SID}
    rows = [user("hi"), ct("Login fix"), ct("Login fix"), asst("m1", text("ok")), ct("Login fix"), ct("Login fix v2")]
    assert parse(write(tmp_path, rows)) == [U("hi"), E("Renamed: Login fix", None), A("ok"),
                                            E("Renamed: Login fix v2", None)]


def test_other_lines_skipped(tmp_path):
    rows = [{"type": "system", "subtype": "local_command", "content": "LEAK-LOCAL-CMD", "timestamp": TS},
            {"type": "system", "subtype": "stop_hook_summary", "hookInfos": ["LEAK-HOOK"], "timestamp": TS},
            {"type": "api-request-blob", "message": {"role": "user", "content": "LEAK-API"}},
            {"type": "last-prompt", "lastPrompt": "LEAK-LAST"},
            {"type": "queue-operation", "operation": "enqueue", "content": "LEAK-QUEUE"},
            {"type": "summary", "summary": "LEAK-OLD-SUMMARY"},
            {"type": "brand-new-kind", "message": {"content": "LEAK-NEW"}}]
    assert parse(write(tmp_path, rows)) == []


# ---------- robustness ----------
def test_bad_lines_skipped_and_empty_file(tmp_path):
    rows = [b"not json at all", b"[1, 2]", b'"a string"', user("kept"), {"type": "user"}, {"type": "user", "message": "x"},
            {"type": "assistant", "message": {"content": [None, 5, {"type": "tool_use"}]}},
            b'{"type": "user", "message": {"content": "LEAK-HALF']
    turns = parse(write(tmp_path, rows))
    assert turns == [U("kept"), A("", ["tool"], None)]
    assert parse(write(tmp_path, [], "empty.jsonl")) == []


def test_long_path(tmp_path):
    deep = tmp_path / ("deep-folder-" * 11) / ("deeper-folder-" * 11)  # well over 260 chars in total
    os.makedirs(lp(deep))
    p = os.path.join(str(deep), SID + ".jsonl")
    assert len(p) > 260
    with open(lp(p), "wb") as f:
        f.write(json.dumps(user("from far away")).encode() + b"\n")
    assert parse(p) == [U("from far away")]


# ---------- titles ----------
def test_titles():
    p = r"C:\work\demo\src\x.py"
    cases = [
        (("Write", {"file_path": p, "content": "LEAK-CONTENT"}), "Created x.py"),
        (("Edit", {"file_path": p, "old_string": "LEAK-A", "new_string": "LEAK-B"}), "Edited x.py"),
        (("MultiEdit", {"file_path": "C:/work/demo/y.md", "edits": [{"new_string": "LEAK"}]}), "Edited y.md"),
        (("NotebookEdit", {"notebook_path": r"C:\work\demo\n.ipynb", "new_source": "LEAK"}), "Edited n.ipynb"),
        (("Read", {"file_path": p, "offset": 5}), "Read x.py"),
        (("Bash", {"command": "pytest -q", "description": "Run the tests"}), "Ran: Run the tests"),
        (("PowerShell", {"command": "git status\nLEAK-SECOND-LINE"}), "Ran: git status"),
        (("Bash", {"command": "echo " + "y" * 200}), "Ran: " + ("echo " + "y" * 200)[:79] + "…"),
        (("Grep", {"pattern": "def x", "path": "LEAK-PATH"}), "Searched: def x"),
        (("Glob", {"pattern": "**/" + "z" * 100}), "Searched: " + ("**/" + "z" * 100)[:59] + "…"),
        (("WebFetch", {"url": "https://docs.example.com/a/b?token=LEAK", "prompt": "LEAK"}), "Fetched: docs.example.com"),
        (("WebSearch", {"query": "python long paths"}), "Searched the web: python long paths"),
        (("Agent", {"description": "Review the parser", "prompt": "LEAK-PROMPT"}), "Helper: Review the parser"),
        (("Task", {"description": "Find files"}), "Helper: Find files"),
        (("Skill", {"skill": "note", "args": "LEAK"}), "Skill: note"),
        (("mcp__ccd_turn__update_plan", {"items": [{"content": "LEAK"}]}), "Plan updated"),
        (("mcp__ccd_turn__wrap_up", {"recap": "LEAK-RECAP"}), "Wrap-up"),
        (("mcp__Claude_Browser__navigate", {"url": "LEAK"}), "navigate (Claude_Browser)"),
        (("TodoWrite", {"todos": ["LEAK"]}), "TodoWrite"),
        ((None, None), "tool"),
        (("Write", "not a dict"), "Created"),
    ]
    for (name, inp), want in cases:
        got = title_of(name, inp)
        assert got == want, (name, got)
        assert "LEAK" not in got and len(got) <= transcript.MAX_TITLE


def test_title_cap_and_one_line():
    t = title_of("Agent", {"description": "a\nb " * 80})
    assert "\n" not in t and len(t) <= 100
    assert len(title_of("x" * 300, {})) == 100


# ---------- end to end ----------
def test_three_exchange_session(tmp_path):
    t = ["2026-10-01T10:00:0%d.000Z" % i for i in range(10)]
    reminder = "<system-reminder>LEAK-CONTEXT</system-reminder>"
    rows = [
        {"type": "file-history-snapshot", "snapshot": {"trackedFileBackups": {"x.py": "LEAK-BACKUP"}}},
        user("Please add a hello function to x.py", ts=t[0], origin={"kind": "human"}),
        {"type": "custom-title", "customTitle": "Hello function", "sessionId": SID},
        asst("m1", {"type": "thinking", "thinking": "LEAK-THINK", "signature": "s"}, ts=t[1]),
        asst("m1", text("I'll read the file first."), ts=t[1]),
        asst("m1", tool("Read", "t1", file_path=r"C:\work\demo\x.py"), ts=t[1]),
        result("t1", "LEAK-FILE def old(): pass"),
        asst("m2", tool("Write", "t2", file_path=r"C:\work\demo\x.py", content="LEAK-WRITE def hello(): ..."), ts=t[2]),
        result("t2", "LEAK-WRITE-OK"),
        asst("m3", text("Added `hello()`."), ts=t[3]),
        {"type": "system", "subtype": "stop_hook_summary", "timestamp": t[3], "hookInfos": ["LEAK-HOOK"]},
        user([text(reminder), text("Now run the tests")], ts=t[4]),
        asst("m4", tool("Bash", "t3", command="pytest -q", description="Run tests"), ts=t[5]),
        result("t3", "LEAK-PYTEST 3 passed"),
        asst("m5", text("All 3 tests pass."), ts=t[6]),
        {"type": "system", "subtype": "compact_boundary", "timestamp": t[7], "content": "Conversation compacted"},
        user("LEAK-SUMMARY This session added hello()", ts=t[7], isCompactSummary=True),
        user("<command-message>my-skill</command-message>\n<command-name>/my-skill</command-name>\n"
             "<command-args>ship it</command-args>", ts=t[8]),
        user("<local-command-stdout>LEAK-STDOUT</local-command-stdout>", ts=t[8]),
        asst("m6", text("On it."), tool("mcp__ccd_turn__wrap_up", "t4", recap="LEAK-RECAP"), ts=t[9]),
        b'{"type": "assistant", "message": {"content": [{"type": "text", "text": "LEAK-HALF',
    ]
    turns = parse(write(tmp_path, rows))
    assert turns == [
        U("Please add a hello function to x.py", t[0]),
        E("Renamed: Hello function", None),
        A("I'll read the file first.\n\nAdded `hello()`.", ["Read x.py", "Created x.py"], t[1]),
        U("Now run the tests", t[4]),
        A("All 3 tests pass.", ["Ran: Run tests"], t[5]),
        E("Context compacted", t[7]),
        U("/my-skill ship it", t[8]),
        A("On it.", ["Wrap-up"], t[9]),
    ]
    assert "LEAK" not in everything(turns)
