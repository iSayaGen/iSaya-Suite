r"""Claude Code adapter, end of a turn: the session's plan and what this turn did (hook.py, on Stop)

  plan_state(path) -> {"changed": bool, "steps": int, "pending": int, "tools": int, "wrapped": bool}

Claude Code no longer gives every session the wrap_up tool, so the hook makes `done` itself when a turn ends
finished (decision 0018; the rule itself is in hook.finished_turn). The plan comes from the transcript, not from DATA/events.jsonl:
hooks run async, so the last plan event may still be on its way into the log when Stop is handled.

- Only the main thread's assistant tool calls count (helpers' plans and API replay lines do not); each tool call
  counts once, by its id.
- A turn starts at any user line that is not a tool result, not meta and not a compaction summary, whoever sent it
  (a person, another session, a scheduled wake-up). Starting a turn too late only misses a `done`;
  too early would send a second one, so the latest boundary wins.
- changed: this turn called update_plan. tools: the main thread's tool calls in this turn.
  wrapped: this turn called wrap_up (it already sent `done`).
Reads the transcript only (opened "rb"), never writes it. Bad lines are skipped; any other problem raises,
and hook.py then sends no `done`.
"""
import json

PLAN_TOOL, WRAP_TOOL = "update_plan", "wrap_up"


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
    return {"changed": changed, "steps": len(plan), "pending": plan.count("pending"), "tools": tools, "wrapped": wrapped}
