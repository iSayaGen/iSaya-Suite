# 0001: Plain Markdown files where they live

Status: accepted
Date: 2026-11-05

## Context
The documents iSaya-md shows (README, STATUS, decision records, notes, post drafts, plans) already live in many folders: project workspaces, code repos, and a few shared folders. Other editors and AI agents read and write the same files. A second copy would drift from the original.

## Decision
iSaya-md is a view over `.md` files in their own folders. It never copies, mirrors or imports them. Each file's properties live in its YAML front matter. There is no database.

## Reasons and alternatives
- Any editor (Obsidian, VS Code, a plain text editor) and any agent keeps working on the same files.
- The file on disk is the single truth, so nothing has to be synced back.
- Considered: a database or index as the store (fast queries, but a second truth and lock-in); mirroring repo docs into one vault folder (simple to walk, but copies go stale).

## Consequences
- Lists, search and the Table view are built by reading the files. A cache is allowed, but only as a disposable speed-up that can always be rebuilt from the files.
- iSaya-md must handle files that change on disk while open (Reload / Keep mine).
- The folders to read come from the project list the dashboard already uses, with the same walk rules (see 0002).
- Properties are only as consistent as the files themselves; templates help, but nothing enforces a schema.
