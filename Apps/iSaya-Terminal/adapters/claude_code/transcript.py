r"""Claude Code adapter, search part: read one raw transcript (.jsonl) into a list of turns (vault search).

  parse(path)              -> [{"role": "user" | "assistant" | "event", "ts": str | None, "text": str, "tools": [str]}]
  title_of(name, input)    -> the one-line title of a tool call (at most 100 chars)

This is the safety boundary for anything shown from a transcript: no tool output, no file contents.
Only a short whitelist of line kinds makes turns; tool results, attachments, API replays, hook and command output
and anything unknown are skipped. A tool call shows only as a title built from a few named input fields.
The list lives in memory only (never stored). Bad lines are skipped; the file is only opened "rb".
"""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from isaya_terminal.vaultlib import lp  # noqa: E402  long paths

MAX_TITLE = 100
COMPACTED = "Context compacted"
# Harness-injected tags in user text: removed with everything inside (an unclosed one: up to the end).
HARNESS_TAGS = ("system-reminder", "local-command-stdout", "local-command-stderr", "local-command-caveat",
                "task-notification", "bash-stdout", "bash-stderr", "user-prompt-submit-hook",
                "recent-project-folders", "side-sessions-event", "ide_opened_file", "ide_selection", "ide_diagnostics")
STRIP = re.compile(r"<(%s)\b[^>]*>.*?(?:</\1\s*>|\Z)" % "|".join(map(re.escape, HARNESS_TAGS)), re.S)
COMMAND = re.compile(r"<command-name>(.*?)</command-name>", re.S)
ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
BASH_INPUT = re.compile(r"<bash-input>(.*?)</bash-input>", re.S)
INTERRUPT = re.compile(r"\[Request interrupted by user[^\]]*\]")


def _short(text, n):
    """One line, at most n chars."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _base(path):
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1] if path else ""


# ---------- tool titles ----------
def title_of(name, inp):
    """One-line title of a tool call. Uses only names, paths, patterns and descriptions: never contents or output."""
    name = name if isinstance(name, str) else ""
    inp = inp if isinstance(inp, dict) else {}

    def s(*keys):
        return next((inp[k] for k in keys if isinstance(inp.get(k), str) and inp[k].strip()), "")

    if name in ("Write", "Edit", "MultiEdit", "NotebookEdit", "Read"):
        verb = {"Write": "Created", "Read": "Read"}.get(name, "Edited")
        t = f"{verb} {_base(s('file_path', 'notebook_path', 'path'))}"
    elif name in ("Bash", "PowerShell"):
        cmd = s("command").strip().splitlines()
        t = "Ran: " + (s("description") or _short(cmd[0] if cmd else "", 80))
    elif name in ("Grep", "Glob"):
        t = "Searched: " + _short(s("pattern"), 60)
    elif name == "WebFetch":
        try:
            host = urlsplit(s("url").strip()).hostname or ""
        except ValueError:
            host = ""
        t = "Fetched: " + host
    elif name == "WebSearch":
        t = "Searched the web: " + _short(s("query"), 80)
    elif name in ("Agent", "Task"):
        t = "Helper: " + _short(s("description"), 80)
    elif name == "Skill":
        t = "Skill: " + s("skill", "name")
    elif name.endswith("update_plan"):
        t = "Plan updated"
    elif name.endswith("wrap_up"):
        t = "Wrap-up"
    elif name.startswith("mcp__") and len(name.split("__")) >= 3:
        parts = name.split("__")
        t = f"{parts[-1]} ({'__'.join(parts[1:-1])})"
    else:
        t = name or "tool"
    return _short(t, MAX_TITLE)


# ---------- user text ----------
def _clean(text):
    """What the person typed: a slash command as its command line, harness tags removed, interrupt markers dropped."""
    if not isinstance(text, str):
        return ""
    cmd = COMMAND.search(text)
    if cmd:
        args = ARGS.search(text)
        return " ".join(p for p in (cmd.group(1).strip(), args.group(1).strip() if args else "") if p)
    text = STRIP.sub("", text)
    text = BASH_INPUT.sub(lambda m: m.group(1).strip(), text)  # a shell-mode line: the command as typed
    text = INTERRUPT.sub("", text)
    return text.strip()


def _user_text(content):
    """Prose of a user message: text blocks cleaned, images as [image], everything else dropped."""
    if isinstance(content, str):
        return _clean(content)
    if not isinstance(content, list):
        return ""
    parts = []
    for b in content:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(_clean(b.get("text")))
        elif isinstance(b, dict) and b.get("type") == "image":
            parts.append("[image]")
    return "\n\n".join(p for p in parts if p)


def _human(d):
    """A user line the person typed: not meta, not a summary, not a tool_result carrier, not a notification."""
    if d.get("isMeta") or d.get("isCompactSummary") or "toolUseResult" in d or "sourceToolAssistantUUID" in d:
        return False
    o = d.get("origin")
    kind = o.get("kind") if isinstance(o, dict) else o
    if kind not in (None, "human") or d.get("promptSource") == "system":
        return False
    content = (d.get("message") or {}).get("content") if isinstance(d.get("message"), dict) else None
    return not (isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content))


# ---------- the parse ----------
class _Turns:
    """Builds the list: one open assistant turn at a time; a user turn or an event closes it."""

    def __init__(self):
        self.out, self.cur, self.tool_ids, self.title = [], None, set(), None

    def close(self):
        if self.cur and (self.cur["text"] or self.cur["tools"]):
            self.cur["text"] = "\n\n".join(self.cur["text"])
            self.out.append(self.cur)
        self.cur = None

    def user(self, text, ts):
        if text:
            self.close()
            self.out.append({"role": "user", "ts": ts, "text": text, "tools": []})

    def event(self, text, ts):
        self.close()
        last = self.out[-1] if self.out else None
        if not (last and last["role"] == "event" and last["text"] == text):
            self.out.append({"role": "event", "ts": ts, "text": text, "tools": []})

    def assistant(self, content, ts):
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if not isinstance(content, list):
            return
        if self.cur is None:
            self.cur = {"role": "assistant", "ts": ts, "text": [], "tools": []}
        for b in content:
            kind = b.get("type") if isinstance(b, dict) else None
            if kind == "text" and isinstance(b.get("text"), str) and b["text"].strip():
                self.cur["text"].append(b["text"].strip())
            elif kind in ("tool_use", "server_tool_use"):
                tid = b.get("id")
                if isinstance(tid, str) and tid:
                    if tid in self.tool_ids:
                        continue
                    self.tool_ids.add(tid)
                self.cur["tools"].append(title_of(b.get("name"), b.get("input")))
            # thinking, redacted_thinking, *_tool_result and unknown blocks: dropped

    def line(self, d):
        t, ts = d.get("type"), d.get("timestamp") if isinstance(d.get("timestamp"), str) else None
        if d.get("isSidechain"):
            return
        if t == "user":
            if d.get("isCompactSummary"):
                self.event(COMPACTED, ts)
            elif _human(d):
                self.user(_user_text(d["message"].get("content")), ts)
        elif t == "assistant":
            m = d.get("message")
            if isinstance(m, dict) and m.get("model") != "<synthetic>" and not d.get("isApiErrorMessage"):
                self.assistant(m.get("content"), ts)
        elif t == "system" and d.get("subtype") == "compact_boundary":
            self.event(COMPACTED, ts)
        elif t == "custom-title":
            title = d.get("customTitle")
            if isinstance(title, str) and title.strip() and title != self.title:
                self.title = title
                self.event("Renamed: " + _short(title, MAX_TITLE - 9), None)
        elif t == "attachment":
            a = d.get("attachment")  # only a prompt typed while Claude was busy; never files, hooks or notifications
            if isinstance(a, dict) and a.get("type") == "queued_command" and a.get("commandMode") == "prompt":
                o = a.get("origin")
                if (o.get("kind") if isinstance(o, dict) else o) in (None, "human"):
                    ats = a.get("timestamp") if isinstance(a.get("timestamp"), str) else ts
                    self.user(_user_text(a.get("prompt")), ats)
        # every other line type (api-request, last-prompt, queue-operation, file-history, ...): skipped


def parse(path):
    """The turns of one Claude Code transcript, in order. Bad or unknown lines are skipped.
    Raises OSError only when the file itself cannot be opened."""
    turns, seen = _Turns(), set()
    with open(lp(path), "rb") as f:
        for raw in f:
            try:
                d = json.loads(raw)
                if not isinstance(d, dict):
                    continue
                uid = d.get("uuid")
                if isinstance(uid, str) and d.get("type") in ("user", "assistant"):
                    if uid in seen:  # the same line written twice (e.g. after a resume)
                        continue
                    seen.add(uid)
                turns.line(d)
            except Exception:  # half-written line, invalid JSON, odd shapes: skip, never raise
                continue
    turns.close()
    return turns.out
