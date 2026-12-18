# 0022: Test folders stay out of Pick up

Status: accepted
Date: 2026-12-10
Extends: 0011, 0015

## Context
Test corpora, fixtures and templates are Markdown files whose `status:` line is sample text. Pick up read them as real work, so sample files showed in the Backlog and In progress.

## Decision
- A file inside a folder named `tests`, `fixtures`, `corpus` or `templates` (any case) is test data. Only the part of the path inside its root counts, like the drafts-folder rule.
- Pick up's status boxes (Backlog, In progress, Parked) skip test data, whatever its status. A `drafts` folder does not win over a test folder.
- The file's header offers no Pick up move (`+ Backlog`, `✓ Done`, `Park`, `To backlog`) for test data, since the file would not show in the box it moves to.
- Everything else still shows it: the Tree, the Map, Changed, Open comments, Needs you, and the recent changes of the very first start.

## Reasons and alternatives
Reasons: the folder names are a common convention, so most projects need no setup, and the files keep their real content for the tests that read them.

Alternatives considered:
- A property such as `fixture: true` in each file. It would change the test data itself, and a corpus may test exactly what its properties say.
- A list of skipped folders in the settings. More to set up for a case the four names already cover; it can come later if a project needs another name.

## Consequences
- A real plan kept in a folder with one of these names does not show in Pick up; it needs another folder.
- Changes to test data still show under Changed, so an agent's edit there is not hidden.
