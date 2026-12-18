# 0015: Parked is a status word

Status: accepted
Date: 2026-11-19
Extends: 0011

## Context
The Backlog (decision 0011) holds files someone wants to come back to soon. Some ideas are worth keeping as a file but are not wanted for weeks or longer. In the Backlog they crowd out what is next, and marking them `done` would lose them from Pick up altogether.

## Decision
- A file is parked when its properties say `status: parked` (any case). It shows in its own box on Pick up, "Parked" ("Saved for later"), the last box on the page, full width, in a row of its own.
- A parked file never shows in the Backlog or In progress, also not when it lies in a `drafts` folder: the drafts-folder rule only counts files with no status.
- Its rows look like Backlog rows: the `kind` label, newest first. They are one flat list, without project cards.
- The order of the words is `parked` → `backlog` → `draft` → `done`. The app offers two moves: **To backlog** on each parked row and in a parked file's header, and **Park** in a Backlog file's header, next to ✓ Done.
- Both moves are the same one-line change with the conditional save as in 0011: no new route, every other byte kept, and nothing written when the properties cannot be read safely.
- On the Map, in the lead line and in the box count, parked files behave like Backlog files: they glow while Pick up is open, a pointed-at row rings its file, and the lead says "N parked". The box folds and remembers its fold like the other boxes.

## Reasons and alternatives
Reasons: one more word on the same property keeps the guarantee that a file is in exactly one state, and agents and other editors can park a file without this app.

Alternatives considered:
- A separate `parked: true` flag. It could disagree with `status`, the same reason 0011 gave against `backlog: true`.
- A fold-away part of the Backlog box. Parked files would still count in the Backlog and still sit among the files that are next.
- `status: done` with a tag. Done means finished; a parked idea is not.

## Consequences
- Parking a file changes its modification time, so it also shows under Changed.
- Pick up gets longer by one box when anything is parked; the box can be folded and stays folded.
- The very first start shows only recent changes, so Parked is not on it.
