# 0012: The Terminal's Later notes are shown in the Backlog

Status: accepted
Date: 2026-11-09

## Context
Quick ideas that do not deserve a file live in the Terminal's Later inbox (decision 0010 parks them there). The Backlog box on Pick up (decision 0011) is where a person looks for what is waiting, so these notes belong beside the files that wait. They are not files, and the app must not grow a second list of them.

## Decision
- The page shows the open notes of the Later inbox under the Backlog's files, read through the Terminal's own `notes` module on each request. This app keeps no copy.
- Ticking a note done, and putting it back with Undo, writes to the Terminal's `later.json` through the same module (`later_change`). This is a second allowed write to the Terminal's data, after parking an idea; it changes only the `done` flag of one note.
- The server sends `{id, text, group, ts}` and never a full folder path: `group` is the last folder name. It sends at most 200 notes, newest first.
- The change goes through `POST /api/later` with the normal token and Origin rules. The id must be a string of at most 40 characters that exists, and `done` must be a boolean. A write that the Terminal's save gave up on is reported as a failure.
- A note is not a file: it has no Map light, is not counted as a listed file, and its text is only ever shown as text.
- Without the Terminal the box shows its files and says nothing about notes.

## Reasons and alternatives
Reasons: the Terminal already owns these notes, its panel and `/note` write them, so reading and ticking them there keeps one truth. Ticking a note is the one thing a person wants to do from a list of waiting items, and it is as small and reversible as a file's status change.

Alternatives considered:
- Copying the notes into files. They would need syncing, and a tick in one place would be missing in the other.
- Showing them read only. The box would then be a place to look at items that cannot be dealt with where they are seen.
- Deleting a note instead of ticking it. A tick is undone by the person or the Terminal's own panel; a delete is not.

## Consequences
- A note ticked here is done in the Terminal too, and the other way round, within one heartbeat.
- The app now writes to the Terminal's data in two ways; both go through its `notes` module, so the file format stays the Terminal's business.
- The heartbeat carries a stamp of the notes file, made from its time and size. The notes are read when Pick up opens and when that stamp moves, never on a timer: a read holds the file for a moment, and the Terminal's save can fail on a held file.
