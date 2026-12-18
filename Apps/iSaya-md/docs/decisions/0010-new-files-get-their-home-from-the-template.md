# 0010: New files get their home from the template

Status: accepted
Date: 2026-11-06

## Context
+ New makes a file from a template, or parks an idea. Asking where each file should go adds a step to something that should be quick. Letting the page name a folder is worse: the page shows untrusted files and holds a token that can write.

## Decision
- The template decides the home, and the panel asks only when that is unclear.
- Learning notes and post drafts go to Knowledge, and plans to the Lab.
- A decision record goes to `docs/decisions` in the code folder of the current project, else in its workspace, with the next free number. The current project comes from the open file, then the lit arm. With none, or with several code folders, the panel asks.
- An idea goes to the Terminal's Later inbox, not into a file, and the panel always shows its group.
- The page sends a home key the server offered, never a path. An existing file is never replaced.
- A missing Knowledge or Lab folder is made only when the person presses Create, and only when the folder around it exists.

## Reasons and alternatives
Reasons: most new files have one right home, so one line saying where the file will land is enough. A key from a list the server built leaves a page nothing to bend.

Alternatives considered:
- A folder picker on every new file. It is flexible, but it asks a question that nearly always has the same answer, and it needs paths from the page.
- A copy of the ideas in this app. It would need syncing, and a tick in one place would be missing in the other.

## Consequences
- A file that belongs elsewhere is moved by hand after it is made.
- A decision record has no properties, like every other record, so it does not show under In progress.
- Knowledge stays a plain folder. Keeping it in git is left open, and nothing here depends on it.
