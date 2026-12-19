r"""Claude Code adapter, sessions from before iSaya was installed: their transcripts as the events the hooks would have written.

  sessions(claude, folder, app)   [{id, file, first, archived}] of every session a person ran and still has, oldest first. Left out: a
                                  script's, one made in the desktop app and deleted there (app: sidebar.listed), and a CLI transcript
                                  in a folder that is not its own (a copy somebody put there)
  events_of(file)                 its events (docs/events.md), each marked "imported"

A session copied from another one (a fork) starts with the other one's lines, which keep that one's sessionId: only its own count.

One translator for old and new: a tool call goes through hook.describe_tool, a turn's end through hook.recap_of and the rule of
hook.ended. So an old session holds what a new one holds: prompts, file names, commands and recaps, never tool output or file contents.
Helpers' own transcripts (subagents\) are not read. Not known afterwards, so left out: "needs you" and whether a call failed.
Transcripts are only read ("rb"); lines that do not parse are skipped.
"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

import hook
import transcript
import turn_end
from isaya_terminal import events

HEAD = 60  # own lines in which the first time and the way Claude Code was opened must show up
BREATHE = 500  # lines between two short rests: a long transcript must not slow the computer down


def _ts(d):
    try:
        return datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
    except (KeyError, AttributeError, TypeError, ValueError):
        return 0


def projects_folder(claude, folder=None):
    r"""The folder with the transcripts: Claude Code's own, or the one a person named (a .claude folder, its parent, or projects itself).
    ValueError with a sentence when there is none."""
    if not folder:
        return Path(claude) / "projects"
    base = Path(str(folder).strip().strip('"'))
    if base.is_absolute():
        for f in (base, base / "projects", base / ".claude" / "projects"):
            if f.name == "projects" and f.is_dir():
                return f
    raise ValueError("No Claude Code sessions there. Name the folder that holds \"projects\", usually .claude in your user folder.")


def _own(d, sid):
    return d.get("sessionId") in (None, sid)


def _in_its_folder(f, cwd):
    key = re.sub(r"[^A-Za-z0-9]", "-", str(cwd or ""))
    return not cwd or len(key) > 200 or key.lower() == f.parent.name.lower()  # over 200: Claude shortens it, nobody can tell


def sessions(claude, folder=None, app=None):
    out = []
    for f in projects_folder(claude, folder).glob("*/*.jsonl"):
        if not events.SAFE_ID.fullmatch(f.stem):
            continue
        first, talk, n = 0, None, 0
        try:
            with open(f, "rb") as fh:
                for raw in fh:
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(d, dict) or not _own(d, f.stem):
                        continue
                    n, first = n + 1, first or _ts(d)
                    if d.get("type") in ("user", "assistant"):
                        talk = d
                        break
                    if n >= HEAD:
                        break
        except OSError:
            continue
        if not first or not talk or talk.get("isSidechain") or talk.get("entrypoint") not in (None, *hook.PERSON):
            continue
        if talk.get("entrypoint") == "claude-desktop":
            if app is not None and f.stem not in app:
                continue  # deleted in the app
        elif not _in_its_folder(f, talk.get("cwd")):
            continue
        out.append({"id": f.stem, "file": str(f), "first": first, "archived": bool((app or {}).get(f.stem))})
    return sorted(out, key=lambda s: s["first"])


class _Session:
    """Builds the events of one session, line by line."""

    def __init__(self, sid):
        self.sid, self.cwd, self.ts, self.out = sid[:36], "", 0, []
        self.plan, self.tasks, self.seen = [], turn_end.Tasks(), set()
        self.turn()

    def turn(self):
        self.open, self.text, self.tools, self.changed, self.wrapped = False, "", 0, False, False

    def add(self, kind, summary, **more):
        self.out.append({"v": events.VERSION, "harness": "claude-code", "ts": self.ts, "session": self.sid, "cwd": self.cwd,
                         "kind": kind, "summary": hook.short(summary, 300), **more, "imported": True})

    def close(self):
        """The end of a turn: `done` when it finished a task, then `stop`, as the Stop hook does."""
        if self.open:
            state = {"steps": len(self.plan), "pending": self.plan.count("pending"), "tools": self.tools, "changed": self.changed, "wrapped": self.wrapped}
            if hook.ended(state, self.text):
                recap = hook.recap_of(self.text) or "Task finished"
                self.add("done", recap, recap=recap)
            self.add("stop", self.text or "Turn finished")
        self.turn()

    def user(self, d):
        if not turn_end._starts_turn(d):
            for call, text in turn_end._results(d):
                self.tasks.answer(call, text)
            return
        self.close()
        self.ts = _ts(d) or self.ts
        text = transcript._user_text((d.get("message") or {}).get("content")) if transcript._human(d) else ""
        if text:
            self.add("prompt", hook.short(text, 200))
        self.open = True

    def tool(self, b):
        name, inp = str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {}
        self.tools += 1
        kind, summary, more = hook.describe_tool(name, inp, None)
        if name in turn_end.TASK_TOOLS:
            self.tasks.create(b.get("id"), inp) if name == "TaskCreate" else self.tasks.update(inp)
            steps = self.tasks.plan()
            kind, summary, more = "plan", "Plan updated", {"plan": steps}
            self.plan, self.changed = [s["s"] for s in steps], True
            if not steps:
                return
        elif name.endswith(turn_end.PLAN_TOOL):
            self.plan, self.changed = turn_end._apply(self.plan, inp), True
        elif name == "TodoWrite":
            self.plan, self.changed = [s["s"] for s in more["plan"]], True
        elif name.endswith(turn_end.WRAP_TOOL):
            self.wrapped = True
        self.add(kind, summary, tool=name, **more)

    def assistant(self, d):
        m = d.get("message")
        if not isinstance(m, dict) or m.get("model") == "<synthetic>":
            return
        content = m.get("content")
        for b in [{"type": "text", "text": content}] if isinstance(content, str) else content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and str(b.get("text") or "").strip():
                self.open, self.text = True, b["text"]
            elif b.get("type") == "tool_use" and b.get("id") not in self.seen:
                self.seen.add(b.get("id"))
                self.open = True
                self.tool(b)


def events_of(file, rest=time.sleep):
    s = _Session(Path(file).stem)
    with open(file, "rb") as fh:
        for n, raw in enumerate(fh, 1):
            if n % BREATHE == 0:
                rest(0.01)
            if b'"user"' not in raw and b'"assistant"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("isSidechain") or d.get("type") not in ("user", "assistant") or not _own(d, Path(file).stem):
                continue
            ts = _ts(d)
            if d.get("cwd"):
                s.cwd = d["cwd"]
            if d["type"] == "user":
                if not s.out and ts:
                    s.ts = ts
                    s.add("start", "Session started (before iSaya)")
                s.user(d)  # the turn before it ends at its own last time
                s.ts = ts or s.ts
            else:
                s.ts = ts or s.ts
                s.assistant(d)
    s.close()
    real = any(e["kind"] != "start" and e["kind"] != "stop" for e in s.out)
    return [e for e in s.out if not events.validate(e)] if real else []
