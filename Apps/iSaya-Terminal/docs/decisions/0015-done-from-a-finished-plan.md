# 0015: `done` from a finished plan when the session has no wrap_up tool

Status: superseded by 0018
Date: 2026-12-09

## Context
The Claude Code adapter turned the session's `wrap_up` tool call into the `done` event: recap, all plan steps ticked,
"Tasks finished" count, confetti, board column Done. Since a Claude desktop app update in early December 2026, most sessions
no longer get that tool; the app ticks the last plan step itself, which no hook sees. So no `done` arrived: the last step
kept blinking, the board showed Paused, Recaps stayed empty.

## Decision
- `done` stays the one harness-neutral "finished" signal (docs/events.md). Page and server are unchanged.
- On Stop, `hook.to_events()` writes `done` and then `stop` when this turn called `update_plan`, no step is left `pending`
  after replaying the session's plan, and this turn had no `wrap_up` call (that one already sent `done`).
- The plan is read from Claude Code's transcript (`adapters/claude_code/turn_end.py`), not from `events.jsonl`: hooks run
  async, so the last plan event may not be in the log yet when Stop is handled. Main thread only; each tool call once by id.
- A turn starts at any user line that is not a tool result, meta line or compaction summary, whoever sent it. A boundary too
  late only misses a `done`; too early would send a second one, so the latest boundary wins.
- Recap: the first paragraph of the session's last message, Markdown removed, at most 400 characters.
- Any problem (no transcript, odd format, an error) means no `done` for that turn, never a lost `stop`.

## Consequences
- Turns that only answer a question (no plan) no longer count as finished; wrap_up sometimes counted them. Fewer
  "Tasks finished" than before is expected.
- Recaps are less polished than written wrap_up recaps.
- Sessions from before this change keep their missing `done` (the log is append-only); a resumed session fixes itself at its
  next finished turn.
- If Claude Code's transcript format changes, the adapter shows less (no `done`), not wrong things.
