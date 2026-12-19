# 0024: Sessions from before the install

Status: accepted
Date: 2026-12-19

## Context
The Terminal knew only what its hooks recorded. A person who had used Claude Code before the install saw their projects and token
usage, but no older session, preview, finished task or file.

## Decision
- On the first start one popup says how many older sessions there are and asks whether to add them. "Not now" leaves a line in the
  Sessions list. A person can name another `.claude` folder there.
- They become ordinary events, through the same translation as live ones: prompts, commands, file names, plans and recaps, never tool
  output or file contents. Every feature then works with them, with no second way of reading.
- They are read in the background with rests in between, and come into the archive at the next server start.
- Never offered: a session the log already knows, one run by a script, one deleted in the desktop app (made there and no longer in its
  list), one forgotten in the vault, and a transcript in a folder that is not its own (a copy or backup). Archived ones are offered as a tick, off at first.
- A session copied from another one brings only its own part: the copied lines keep the first session's id.

## Reasons and alternatives
- Adding them at once: an event's id is its place in archive and log, so lines added to the archive move every id an open page counts by.
- A store of its own beside the log: every feature would need a second way to read.
- Without asking: the event log would fill with months of a person's history they may not want there.

## Consequences
- How far back it goes is up to Claude Code, which deletes command-line transcripts after 30 days unless `cleanupPeriodDays` says otherwise.
- A session that ran while iSaya was installed keeps only the part the hooks recorded.
- Afterwards nobody knows whether a call failed or a session waited for the person; both are left out.
