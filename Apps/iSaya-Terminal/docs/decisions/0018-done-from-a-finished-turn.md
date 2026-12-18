# 0018: `done` from a finished turn, not only a finished plan

Status: accepted (supersedes 0015)
Date: 2026-12-10

## Context
0015 made `done` on Stop only when the turn called `update_plan` and no step was left `pending`. In practice that missed
most finished work. Over three days of real sessions, the rule marked 34 of 90 sessions with a plan as finished:
- many models set a plan once and never advance it, so steps stay `pending` although the work is done;
- a last short turn ("commit") calls no plan tool, so it can never count as finished.
Those sessions kept a blinking step and sat in the board's Paused column. The Claude desktop app itself treats every
turn that ends normally as finished (its sidebar shows them idle).

## Decision
On Stop, `hook.finished_turn()` writes `done` (then `stop`) when:
- the session has a plan (a step from any turn), and
- this turn made at least one tool call on the main thread, and did not call `wrap_up` (that one already sent `done`), and
- either this turn left no step `pending` after its plan changes (0015's rule), or the turn's last message does not end
  with a question (`hook.asks()`: its last non-empty line ends with `?`).

A question at the end means the next move is the person's (a proposal, a choice), so the task is not finished yet; a plan
finished on the record still counts even when the message ends with "Commit?". Everything else in 0015 stands: plan and
turns read from the transcript (`turn_end.py`), turn boundaries, recap, any problem means no `done` and never a lost `stop`.

## Consequences
- More turns count as finished: on the same data 76 of 90 sessions instead of 34.
- A short later turn that uses a tool (a commit, a lookup that reads one file) counts as a finished task: more
  "Tasks finished" and confetti than before.
- A turn that did work but ends with a question stays unfinished (board Paused). Showing those as "Needs you" is a
  possible later step.
- Only main-thread tool calls count, so the transcript reader parses every tool-call line (0.23 s on a 46 MB transcript).
