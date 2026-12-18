# 0024: Starts from a shortcut, stops with its last window

Status: accepted
Date: 2026-12-16

## Context
iSaya md was started from iSaya Terminal or a console, and its server then ran until Windows was shut down. The Terminal's server
also kept running without a window, so the Map told two off states apart: window closed, and not reachable. All three apps now have
Start menu shortcuts and one shared way to start and stop (isaya-core decision 0004).

## Decision
- The launcher and the server use the core's kit and `lifetime`. Each page has an id; a pop-out's starts with `popout-`.
- The server answers before its first walk of the files. The window is there at once and the list follows.
- A click with only a pop-out open opens the main window again.
- A goodbye writes the time of the visit, because the server may stop a moment later.
- The Map knows one off state: "iSaya Terminal is closed · last design kept" (with a running journey: "· journey goes on"),
  with "Open it from the Start menu". The design record
  has no `server` field any more, and the status no start command.
- iSaya md never starts the Terminal.

## Reasons and alternatives
- Two off states were kept apart because the fix differed. Now it is the same click.
- A command to copy was dropped: the shortcut does the same, and a command is the wrong help for a person at a window.

## Consequences
- Unsaved text is safe as before: the browser asks, and Stay sends no goodbye.
- `run.py serve` by hand keeps running until it is stopped.
