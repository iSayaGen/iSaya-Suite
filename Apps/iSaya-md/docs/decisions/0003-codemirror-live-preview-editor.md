# 0003: Editor: CodeMirror 6 Live Preview

Status: accepted
Date: 2026-11-05

## Context
Most of the time the files are read; sometimes they are edited by hand. Editing must never change bytes the user did not touch, because agents, git and other editors work on the same files (see 0001).

## Decision
The Page shows a read view by default. Edit switches the same page to a CodeMirror 6 editor in "Live Preview" style: Markdown renders while you type, and the Markdown signs show only on the line with the cursor. The file is saved byte for byte. Every editing helper (insert bar, "/" menu, table helpers, templates) inserts plain Markdown; callouts use GitHub's five names (NOTE, TIP, IMPORTANT, WARNING, CAUTION).

## Reasons and alternatives
- Live Preview keeps the page readable while editing, without a second preview pane.
- CodeMirror edits the text itself, so unchanged parts stay exactly as they were.
- Plain Markdown and GitHub's callouts render the same in iSaya-md, on GitHub and in other editors.
- Considered: a textarea with a side preview (simple, but two views of one page); a rich-text (WYSIWYG) editor (friendly, but it rewrites the Markdown when it saves).

## Consequences
- Rendering tables, callouts and links inside the editor is extra work (CodeMirror decorations).
- Keyboard shortcuts in edit mode are partly CodeMirror's own; the shortcut list shows them separately.
- Tab is left to the editor; heading levels are changed by typing the `#` signs.
