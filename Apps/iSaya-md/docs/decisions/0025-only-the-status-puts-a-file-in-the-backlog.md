# 0025: Only the status puts a file in the Backlog

Status: accepted
Date: 2026-12-16
Supersedes: the drafts-folder rule of 0011 (the rest of 0011 stands)

## Context
0011 also put a file with no status into the Backlog when it lay in a folder named `drafts`. Such folders mostly hold output (versions of a text, mockups, trials), not work someone wants to come back to, so the box filled with files nobody would pick up.

## Decision
- A file is in the Backlog only when its properties say `status: backlog` (any case). The folder it lies in does not count.
- The "no status" tag on Backlog rows is gone.

## Reasons and alternatives
Reasons: the Backlog is for work that waits, such as ideas, to-dos and plans still to run. Saying so in the file is one clear act; a folder name cannot tell a to-do from a by-product.

Alternatives considered:
- Keep the rule and give each by-product a status. Every new version or mockup would need one.
- Skip only some file names, such as README. A guess that misses the next kind of by-product.

## Consequences
- A to-do kept in `drafts` without a status no longer shows on Pick up; it needs `status: backlog`.
- Such files still show in the Tree, on the Map and under Changed.
