# 0020: The design state carries the whole journey

Status: accepted
Date: 2026-12-16
Supersedes parts of 0009.

## Context
0009 publishes one change ahead. When the Terminal was hidden or closed, other apps finished that change and then stayed on it,
and the Terminal restarted its wait when it came back.

## Decision
- The page publishes the journey as a whole, in an optional `journey` block: each design with its finished colours, how long a
  design stays, how long a change takes, the start time, the mode (order or random) and a seed.
- Which design shows at a moment is arithmetic on the clock and that start time. The core does it for readers, the page does the
  same for itself. Shared examples keep the two equal.
- Random mode (fewer than two designs picked): every round is a new shuffle of the group from the seed and the round number. No
  design follows itself, also between rounds.
- The start time moves only when the user changes something. Opening, hiding or waking the Terminal changes nothing.
- `morph` keeps its meaning. A reader that ignores `journey` behaves as before. The format stays `v: 1`.

## Replaced parts of 0009
- "Only one step is published ahead" and holding on the target until the next publish: now only when there is no journey.
- "A hidden page restarts its wait when it wakes" and its consequence for other apps: the wait is no longer restarted.
- The rejected alternative "publishing a whole journey ahead": it was rejected because of that restart. Without it, readers
  cannot drift from the Terminal.

## Kept from 0009
Publish only on change, nothing per frame; a hidden page never publishes; no CORS; only the Terminal writes `design.json`.

## Consequences
- The journey arithmetic exists twice (Python in the core, JavaScript in the Terminal).
- The published colours are those of the last publish. A Terminal update that changes a design's colours, or adds or removes
  designs, reaches other apps when the Terminal is next opened.
- A computer clock set back before the start time shows the first design until the clock passes it.
