# 0002: Generated notes: frozen names, no tool output, user edits never lost

Status: accepted
Date: 2026-10-29

## Context
The renderer writes one Markdown note per session into `library\`. Users rename groups and projects, may edit generated notes, and open the library in Obsidian, whose plugins can execute some code blocks. Transcripts can contain secrets and large tool output.

## Decision
- Note file names are frozen at first render (date + slug + harness + short id, in month folders). Project, group and title live only in YAML properties.
- Notes contain no tool output or file contents: tool calls are one-line titles. Prose runs through a redactor (common key and token patterns, private-key blocks). Fence languages that execute in Obsidian plugins are rewritten to `text`; link and tag syntax in prose is escaped.
- Before overwriting a note, the renderer compares its hash with the last-written hash. If the user edited it, the file is copied to `_edited\` first and the run reports it.

## Reasons and alternatives
- Frozen names keep links stable when titles or groups change. Names built from the current title were rejected: every rename would break links.
- Notes are for reading, not for replaying a session; the raw copy (0001) holds the full detail.
- Never overwriting edited notes was rejected: the library would drift from the store. Backup-then-overwrite keeps both.

## Consequences
- File names can look out of date after a rename; the title property is what Obsidian shows.
- The redactor is best-effort: it lowers risk, it does not make notes safe to publish.
- Lasting user notes belong in `library\notes\`, which the renderer never touches.
