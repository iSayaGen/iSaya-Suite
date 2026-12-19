"""Live Desk hook = the Claude Code adapter: turns each Claude Code hook event into one iSaya event (docs/events.md).
A Stop that ends a finished turn gives two: `done`, then `stop` (to_events, decision 0018).

Runs async from ~/.claude/settings.json, so it never slows Claude down. Never raises.
Without a usable isaya-core (paths.CORE is None) it exits 0 at once and writes nothing.
to_event() is pure (payload in, event out), so tests can feed it Claude payloads without Claude.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from isaya_terminal import paths  # never raises (its docstring); loads isaya-core; used for the vault setting

if paths.CORE is None:  # no usable isaya-core: the data folder is unknown, so write nothing and stop quietly
    if __name__ == "__main__":
        sys.exit(0)
    raise ImportError(paths.CORE_ERROR)

from isaya_terminal import events  # noqa: E402  the iSaya event format: validate / append; never raises

PREVIEW_EXT = events.PREVIEW_EXT


def short(text, n=160):
    """Collapse whitespace and cut to n characters (with an ellipsis) so a summary stays on one line."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def describe_tool(name, inp, resp):
    """Return (kind, summary, extra) for a tool call."""
    inp = inp or {}
    path = inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or ""
    if name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        extra = {"file": path}
        if Path(path).suffix.lower() in PREVIEW_EXT:
            extra["preview"] = path
        return "edit", f"{'Created' if name == 'Write' else 'Edited'} {Path(path).name}", extra
    if name == "Read":
        return "read", f"Read {Path(path).name}", {"file": path}
    if name in ("Bash", "PowerShell"):
        return "run", short(inp.get("description") or inp.get("command"), 120), {"cmd": short(inp.get("command"), 300)}
    if name in ("Grep", "Glob"):
        return "search", f"Searched for {short(inp.get('pattern'), 60)}", {}
    if name in ("WebSearch", "WebFetch"):
        return "web", short(inp.get("query") or inp.get("url"), 120), {}
    if name in ("Agent", "Task"):
        return "agent", f"Helper: {short(inp.get('description'), 80)}", {}
    if name == "Skill":
        return "skill", f"Skill: {inp.get('skill')}", {}
    if name == "Artifact":
        url = ""
        if isinstance(resp, dict):
            url = resp.get("url", "")
        return "artifact", f"Artifact {inp.get('action') or 'publish'}: {Path(inp.get('file_path') or '').name}", {"url": url}
    if name.endswith("update_plan"):
        items = inp.get("items")
        if items:
            return "plan", "Plan updated", {"plan": [{"t": i.get("content"), "s": i.get("status")} for i in items]}
        return "plan", "Plan step advanced", {"advance": True, "done": inp.get("done"), "start": inp.get("start")}
    if name == "TodoWrite":  # Claude Code in a plain terminal: the whole list each time
        return "plan", "Plan updated", {"plan": [{"t": str(i.get("content") or ""), "s": i.get("status")} for i in inp.get("todos") or [] if isinstance(i, dict)]}
    if name.endswith("wrap_up"):
        return "done", short(inp.get("recap"), 300), {"recap": inp.get("recap", "")}
    if name.startswith("mcp__Claude_Browser__") or name.startswith("mcp__claude-in-chrome__"):
        return "browser", f"Browser: {name.split('__')[-1]}", {}
    if name.startswith("mcp__"):
        return "tool", name.split("__")[-1].replace("_", " "), {}
    return "tool", name, {}


def to_event(data):
    """One Claude Code hook payload -> one iSaya event (v0)."""
    ev = data.get("hook_event_name", "")
    rec = {
        "v": events.VERSION,
        "harness": "claude-code",
        "ts": time.time(),
        "session": str(data.get("session_id") or "")[:36],
        "cwd": data.get("cwd") or "",
        "event": ev,
    }
    if ev in ("PostToolUse", "PostToolUseFailure"):
        kind, summary, extra = describe_tool(data.get("tool_name", ""), data.get("tool_input"), data.get("tool_response"))
        rec.update(kind=kind if ev == "PostToolUse" else "fail", tool=data.get("tool_name"), summary=summary, **extra)
        if data.get("agent_id"):
            rec["sub"] = True
    elif ev == "UserPromptSubmit":
        rec.update(kind="prompt", summary=short(data.get("prompt"), 200))
    elif ev == "Stop":
        rec.update(kind="stop", summary=short(data.get("last_assistant_message"), 300) or "Turn finished")
    elif ev == "SessionStart":
        rec.update(kind="start", summary=f"Session started ({data.get('source', 'new')})")
    elif ev == "SubagentStart":  # a helper's own event (sub): it never wakes an idle session
        rec.update(kind="agent", summary=f"Helper started: {data.get('agent_type', '')}", sub=True)
    elif ev == "SubagentStop":  # the desktop app's background helper sends one after most turns
        rec.update(kind="agent", summary="Helper finished", sub=True)
    elif ev == "Notification":
        rec.update(kind="wait", summary=short(data.get("message"), 160))
    else:
        rec.update(kind="other", summary=ev)
    return rec


SAFE_ID = events.SAFE_ID  # the id goes into a command line and a file name
MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
MD_LEAD = re.compile(r"^\s*(?:#{1,6}|>|[-*+]|\d+[.)])\s+")
MD_RULE = re.compile(r"\s*\|?[\s:|-]+\|?\s*")  # a table's |---|---| line
RECAP_MAX = 400
PERSON = {"cli", "claude-desktop"}  # how Claude Code was opened, when a person sits in front of it


def recap_of(text, n=RECAP_MAX):
    """The first paragraph of the session's last message as one plain line ("" if none).
    Skips code blocks and a heading standing alone."""
    for block in re.split(r"\n\s*\n", str(text or "")):
        b = block.strip()
        if not b or b.startswith("```") or (re.match(r"#{1,6}\s", b) and "\n" not in b):
            continue
        lines = [MD_LEAD.sub("", ln) for ln in b.splitlines() if not MD_RULE.fullmatch(ln)]
        t = MD_LINK.sub(r"\1", " ".join(lines))
        t = " ".join(t.replace("**", "").replace("__", "").replace("`", "").replace("|", " ").split())
        if t:
            return short(t, n)
    return ""


def transcript_of(data):
    """The session's transcript: transcript_path from the payload, else <session id>.jsonl in Claude's projects folders."""
    p = data.get("transcript_path")
    if p and Path(p).is_file():
        return Path(p)
    sid = str(data.get("session_id") or "")
    if not SAFE_ID.fullmatch(sid) or not paths.CLAUDE:
        return None
    return next(iter(sorted((Path(paths.CLAUDE) / "projects").glob(f"*/{sid}.jsonl"))), None)


def asks(text):
    """True when the message's last line is a question to the person (the next move is theirs)."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    return bool(lines) and lines[-1].rstrip("*_` )").endswith("?")


def ended(st, msg):
    """Did this turn finish a task (decision 0018)? st: turn_end.plan_state; msg: the turn's last message."""
    if not st["steps"] or not st["tools"] or st["wrapped"]:
        return False
    return bool(st["changed"] and not st["pending"]) or not asks(msg)


def finished_turn(data, stop):
    """A `done` event when this turn finished a task (no wrap_up tool any more), else None (decision 0018):
    the session has a plan, this turn used tools and did not call wrap_up, and either no plan step is left pending
    after this turn's plan changes or the last message does not end with a question.
    Never raises: any problem only means no `done`."""
    try:
        path = transcript_of(data)
        if path is None:
            return None
        sys.path.insert(0, str(paths.APP / "adapters" / "claude_code"))
        import turn_end  # here, not at the top: other events never pay for it, and its failure never drops them
        st = turn_end.plan_state(path)
        msg = data.get("last_assistant_message")
        if not ended(st, msg):
            return None
        recap = recap_of(msg) or "Task finished"
        return {**stop, "kind": "done", "summary": short(recap, 300), "recap": recap}
    except Exception:
        return None


def with_tasks(data, rec):
    """A TaskCreate / TaskUpdate call (Claude Code in a plain terminal keeps its plan that way, one step per call) as a plan event with
    the whole list. Any problem leaves the event as it was."""
    if data.get("hook_event_name") != "PostToolUse" or data.get("tool_name") not in ("TaskCreate", "TaskUpdate") or data.get("agent_id"):
        return rec
    try:
        path = transcript_of(data)
        if path is None:
            return rec
        sys.path.insert(0, str(paths.APP / "adapters" / "claude_code"))
        import turn_end
        plan = turn_end.task_plan(path, data)
        return {**rec, "kind": "plan", "summary": "Plan updated", "plan": plan} if plan else rec
    except Exception:
        return rec


def to_events(data):
    """One hook payload -> the events to write: a Stop that finishes the plan gives `done`, then `stop`."""
    rec = with_tasks(data, to_event(data))
    if data.get("hook_event_name") == "Stop":
        done = finished_turn(data, rec)
        if done:
            return [done, rec]
    return [rec]


def spawn_vault_copy(data):
    """After a finished turn: copy just this session into the vault, in a detached process. Never waits, never raises.
    Only when a vault is set; the CLI checks it and makes the folders (not the hook)."""
    try:
        sid = str(data.get("session_id") or "")
        if data.get("hook_event_name") != "Stop" or not SAFE_ID.fullmatch(sid) or not paths.vault_setting():
            return
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                 | getattr(subprocess, "CREATE_NO_WINDOW", 0))
        subprocess.Popen([sys.executable, str(paths.APP / "isaya.py"), "vault", "sweep", "--session", sid, "--quiet"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True, cwd=str(paths.APP), creationflags=flags)
    except Exception:
        pass


def cheat_note(data):
    """The cheat sheet note for this session, or "" (decision 0022): when the Terminal left one (CACHE\\cheatsheet\\note.json, only after
    the person switched that on), the next session that starts takes it: a session reads its skills when it starts, so one that runs
    already has the skill without the mods' texts. Never a session a script runs (claude -p).
    Renaming the file is the claim, so only one session gets it. Never raises."""
    try:
        if data.get("hook_event_name") != "SessionStart" or data.get("source") not in ("startup", "resume") or not paths.CACHE:
            return ""
        note = Path(paths.CACHE) / "cheatsheet" / "note.json"
        if not note.is_file() or os.environ.get("CLAUDE_CODE_ENTRYPOINT") not in PERSON:
            return ""
        taken = note.with_name("taken.json")
        os.replace(note, taken)
        os.utime(taken)
        text = json.loads(taken.read_text(encoding="utf-8")).get("text")
        return text if isinstance(text, str) else ""
    except Exception:
        return ""


def main():
    """Read one hook payload from stdin and log its events. Any failure is swallowed on purpose: a hook must never slow or break Claude."""
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace") or "{}")
        for rec in to_events(data):
            events.append(rec)
        spawn_vault_copy(data)
        note = cheat_note(data)
        if note:  # the only thing this hook ever prints: Claude Code hands it to the session
            print(json.dumps({"hookSpecificOutput": {"hookEventName": data["hook_event_name"], "additionalContext": note}}))
    except Exception:
        pass


if __name__ == "__main__":
    main()
