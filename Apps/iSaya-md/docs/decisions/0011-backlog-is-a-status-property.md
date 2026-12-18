# 0011: The backlog is a status property

Status: accepted (the drafts-folder rule is superseded by 0025)
Date: 2026-11-09

## Context
Some files are not in progress: to-do lists, ideas worth a file, plans, prompts that are ready to use. Someone wants to find them again when they pick up work, in a box of their own on Pick up. The app has no database (decision 0001), so whatever marks such a file must live in the file, where an editor or an agent can read and change it too.

## Decision
- A file is in the Backlog when its properties say `status: backlog` (any case). A file with no status in a folder named `drafts` is in it too, with a quiet "no status" tag; only the part of the path inside its root counts.
- An optional `kind:` property, one short word of at most 20 characters, shows as a small label.
- A file moves by changing that one word: `backlog` (the Backlog), `draft` (In progress), `done` (leaves Pick up). The app offers the move as a button in the file's header and on each row of the box.
- The app changes only the top-level `status` line and keeps every other byte, line endings included. It uses the existing conditional save: if the file changed on disk meanwhile, nothing is written. There is no new server route.
- When the properties cannot be read safely (a block that never closes, a line that is not `key: value`, a status over several lines), nothing is written and the person is told.
- A file with `status: backlog` never shows in In progress.

## Reasons and alternatives
Reasons: the `status` property already drives In progress, so one more word is a smaller idea than a second mechanism. A file can only be in one state, which one property guarantees. Agents and other editors already read and write properties, so they can file work into the Backlog without this app.

Alternatives considered:
- A separate flag such as `backlog: true`. It could disagree with `status` (a file both `draft` and in the backlog), and a second property to keep in step is one more thing to forget.
- A tag or a folder for every file. A folder moves the file and breaks its links; a tag needs a second place to remove it from when the work starts.
- A list kept by the app. It would be a second copy of the truth, lost with the app's data.

## Consequences
- Moving a file changes its modification time, so it also shows under Changed.
- The drafts-folder rule means a file there is in the Backlog until someone gives it another status.
- A file whose properties are broken has to be repaired by hand first; the app does not guess.
- The box follows a move within the few seconds the server takes to walk the disk again.
