r"""Claude Code adapter, end of a turn: the session's plan and what this turn did (hook.py, on Stop)

  plan_state(path) -> {"changed": bool, "steps": int, "pending": int, "tools": int, "wrapped": bool}
  task_plan(path, data) -> [{"t", "s"}]: the whole list after a TaskCreate / TaskUpdate call (the hook payload `data`)

Claude Code no longer gives every session the wrap_up tool, so the hook makes `done` itself when a turn ends
finished (decision 0018; the rule itself is in hook.finished_turn). The plan comes from the transcript, not from DATA/events.jsonl:
hooks run async, so the last plan event may still be on its way into the log when Stop is handled.

- Only the main thread's assistant tool calls count (helpers' plans and API replay lines do not); each tool call
  counts once, by its id.
- A turn starts at any user line that is not a tool result, not meta and not a compaction summary, whoever sent it
  (a person, another session, a scheduled wake-up). Starting a turn too late only misses a `done`;
  too early would send a second one, so the latest boundary wins.
- The desktop app gives update_plan; Claude Code in a plain terminal keeps its list with TaskCreate / TaskUpdate (one call per step)
  or TodoWrite (the whole list). Whichever was called last is the plan.
- changed: this turn changed the plan. tools: the main thread's tool calls in this turn.
  wrapped: this turn called wrap_up (it already sent `done`).
Reads the transcript only (opened "rb"), never writes it. Bad lines are skipped; any other problem raises,
and hook.py then sends no `done`.
"""
import json
import re

PLAN_TOOL, WRAP_TOOL = "update_plan", "wrap_up"
TASK_TOOLS = ("TaskCreate", "TaskUpdate")
STATES = ("pending", "in_progress", "completed")
CREATED = re.compile(r"Task #(\S+) created")


class Tasks:
    """The terminal's task list, rebuilt from its calls. A task gets its number in the answer to TaskCreate ("Task #3 created ...")."""

    def __init__(self):
        self.rows = {}  # number (text) -> [text, state], in the order they were made
        self.asked = {}  # tool call id -> the new task's text, until its answer is read

    def create(self, call, inp):
        self.asked[call] = str(inp.get("subject") or "")

    def answer(self, call, text):
        m = CREATED.search(text) if call in self.asked else None
        if m:
            self.rows.setdefault(m[1], [self.asked.pop(call), "pending"])

    def update(self, inp):
        row = self.rows.get(str(inp.get("taskId")))
        if row is None:
            return
        if inp.get("status") == "deleted":
            del self.rows[str(inp.get("taskId"))]
            return
        if inp.get("subject"):
            row[0] = str(inp["subject"])
        if inp.get("status") in STATES:
            row[1] = inp["status"]

    def plan(self):
        return [{"t": t, "s": s} for t, s in self.rows.values()]


def _answer_text(content):
    """A tool answer as text: a string, or a list of text blocks, or the hook's own object."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(b.get("text") or "") for b in content if isinstance(b, dict))
    return ""


def _results(d):
    msg = d.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    for b in content if isinstance(content, list) else []:
        if isinstance(b, dict) and b.get("type") == "tool_result":
            yield b.get("tool_use_id"), _answer_text(b.get("content"))


def task_plan(path, data):
    """The whole list after this call. The transcript may not hold the call or its answer yet (hooks run beside it), so the payload's are
    added; a call that is there already counts once."""
    tasks, seen = Tasks(), set()
    with open(path, "rb") as f:
        for raw in f:
            if b"TaskCreate" not in raw and b"TaskUpdate" not in raw and b"Task #" not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("isSidechain"):
                continue
            if d.get("type") == "user":
                for call, text in _results(d):
                    tasks.answer(call, text)
            elif d.get("type") == "assistant" and isinstance(d.get("message"), dict):
                for b in d["message"].get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in TASK_TOOLS and b.get("id") not in seen:
                        seen.add(b.get("id"))
                        inp = b.get("input") or {}
                        tasks.create(b.get("id"), inp) if b["name"] == "TaskCreate" else tasks.update(inp)
    inp, call = data.get("tool_input") or {}, data.get("tool_use_id") or "this call"
    if data.get("tool_name") == "TaskUpdate":
        tasks.update(inp)
    else:
        got = data.get("tool_response")
        task = got.get("task") if isinstance(got, dict) else None
        text = f"Task #{task['id']} created" if isinstance(task, dict) and task.get("id") else _answer_text(got)
        if CREATED.search(text) and CREATED.search(text)[1] not in tasks.rows:
            tasks.create(call, inp)
            tasks.answer(call, text)
    return tasks.plan()


def _starts_turn(d):
    if d.get("isSidechain") or d.get("isMeta") or d.get("isCompactSummary"):
        return False
    if "toolUseResult" in d or "sourceToolAssistantUUID" in d:
        return False
    msg = d.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return not (isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content))


def _apply(plan, inp):
    """One update_plan call, replayed like the page's applyPlan (static/2-designs.js)."""
    if inp.get("items"):
        return [str(i.get("status")) for i in inp["items"] if isinstance(i, dict)]
    if inp.get("advance"):
        if "in_progress" in plan:
            plan[plan.index("in_progress")] = "completed"
        if "pending" in plan:
            plan[plan.index("pending")] = "in_progress"
    for n in inp.get("done") or []:
        if type(n) is int and 0 < n <= len(plan):
            plan[n - 1] = "completed"
    start = inp.get("start")
    if type(start) is int and 0 < start <= len(plan):
        plan[start - 1] = "in_progress"
    return plan


def plan_state(path):
    plan, seen, changed, wrapped, tools = [], set(), False, False, 0
    tasks = Tasks()
    with open(path, "rb") as f:
        for raw in f:
            if b'"user"' not in raw and b'"tool_use"' not in raw:
                continue  # most lines (text, thinking, app records): no json parse needed
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("type") == "user":
                if _starts_turn(d):
                    changed = wrapped = False
                    tools = 0
                elif tasks.asked and not d.get("isSidechain"):
                    for call, text in _results(d):
                        tasks.answer(call, text)
                    if tasks.rows:
                        plan = [p["s"] for p in tasks.plan()]
                continue
            if d.get("type") != "assistant" or d.get("isSidechain"):
                continue
            msg = d.get("message")
            for b in (msg.get("content") if isinstance(msg, dict) else None) or []:
                if not isinstance(b, dict) or b.get("type") != "tool_use" or b.get("id") in seen:
                    continue
                seen.add(b.get("id"))
                tools += 1
                name = str(b.get("name") or "")
                if name.endswith(PLAN_TOOL):
                    plan, changed = _apply(plan, b.get("input") or {}), True
                elif name.endswith(WRAP_TOOL):
                    wrapped = True
                elif name == "TodoWrite":
                    plan, changed = [str(x.get("status")) for x in (b.get("input") or {}).get("todos") or [] if isinstance(x, dict)], True
                elif name == "TaskCreate":
                    tasks.create(b.get("id"), b.get("input") or {})
                    changed = True
                elif name == "TaskUpdate":
                    tasks.update(b.get("input") or {})
                    plan, changed = [p["s"] for p in tasks.plan()], True
    return {"changed": changed, "steps": len(plan), "pending": plan.count("pending"), "tools": tools, "wrapped": wrapped}
