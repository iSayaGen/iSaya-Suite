# 0010: No generated Markdown library; the raw store is searched instead

Status: accepted
Date: 2026-11-11
Supersedes: 0002 (generated notes) in full; the `library\` parts of 0001, 0004 and 0006.

## Context
The vault rendered every session into a Markdown library (`library\`) meant to be opened in Obsidian: notes,
transcript parts, group and project hubs, attachments, frozen note names and edit protection. In practice the library was
not read. What was needed was to find an old session by what was said in it. The renderer was the largest single
module, ran after every sweep, and kept its own state. The raw copies in `store\` (0001) already hold everything.

## Decision
- The renderer leaves the app: no `library\`, no `isaya.py vault render`, no render after a sweep, no render lock.
  The vault is `store\` only (raw copies + metadata). Opening the vault no longer creates `library\`.
- `isaya.py vault search "TEXT" [--project NAME] [--since YYYY-MM-DD] [--limit N]` searches `store\raw\` directly.
  It is read-only: no index, no cache, no writes, and it does not create a missing vault.
- Search reads transcripts only through the provider's `parse_transcript`, the same whitelist parser the notes used:
  typed prompts and assistant prose. Tool output, file contents, thinking and subagent transcripts are never searched.
  Snippets are redacted (the same patterns as before) before they are cut.
- Output is compact by default: at most N sessions (default 10), one short snippet each, one summary line with the totals,
  so an agent that runs it does not flood its context.
- Forget (0004) removes the session's raw copies, metadata and adds the tombstone; there are no notes left to remove.
- Backup (0006) copies `store\` only.
- An existing `library\` made by an older version is no longer written, read or backed up. It can be deleted by hand;
  it never held anything that is not rebuildable from `store\`, except files a user put into `library\notes\` or edits
  saved in `library\_edited\`. Check those two folders before deleting it.
- The renderer's state files (`store\meta\render\`) are no longer read. They are left where they are.

## Reasons and alternatives
- Keeping the renderer but turning it off by default was rejected: unused code still has to be tested and kept safe.
- A search index was rejected for now: a plain scan of the raw copies is fast enough at this size and cannot go stale.
- A slash command for search was rejected: it would cost an agent turn for something the command line does for free.
- Searching raw JSON text was rejected: it would match tool output and file contents, which the parser keeps out.

## Consequences
- No Obsidian view of the history. A search window in the dashboard may come later, using the same search.
- `library\notes\` is no longer backed up. Anyone who kept their own notes there should move them before deleting `library\`.
- Search cost grows with the store; an index can be added later without changing the command.
