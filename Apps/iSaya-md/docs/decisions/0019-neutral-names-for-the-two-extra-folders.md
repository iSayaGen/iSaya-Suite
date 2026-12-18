# 0019: Neutral names for the two extra folders

Status: accepted
Date: 2026-12-09
Extends: 0010, 0016

## Context
The settings `lab` and `knowledge` were named after one person's folders. A public user has no "Lab" or "Knowledge", and the names
told them nothing about what the folders are for.

## Decision
- The two folders are called `workbench` (a working folder for plans and files that belong to no single project) and `library`
  (notes and drafts). The names are used everywhere: the settings in `local.json`, a file row's `source`, the Map and Tree
  labels, the arm ids (`src:workbench`, `src:library`), the + New homes, and the tests.
- An existing `local.json` with `lab` or `knowledge` keeps working. The old key is read when the new one is missing, and a note in
  the status says to rename it. When both are set, the new one wins and the note says the old one is ignored.
- The app never rewrites `local.json`. The old keys stay until the person renames them.
- Records 0010 and 0016 keep their old wording; this record names what those words mean now.

## Reasons and alternatives
- Renaming only the settings and labels would leave `lab` and `knowledge` in the API and the page state, so the old names would
  stay visible to anyone reading the code.
- Rewriting `local.json` on first read would lose the person's file if the write went wrong, for a small gain.
- `plans` and `notes` were rejected: `notes` clashes with the Later notes, and `plans` is too narrow.

## Consequences
- Page state saved by an older version (the Tree's scope and which groups were open) may fall back to its defaults once.
