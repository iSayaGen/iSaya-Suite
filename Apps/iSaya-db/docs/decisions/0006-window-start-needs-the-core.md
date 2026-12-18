# 0006: The window start needs the core

Status: accepted
Date: 2026-12-10
Amends: 0005 (one consequence, for the window start only)

## Context
Decision 0005 says the app needs isaya-core, and that a detached start without it shows a one-line reason in `/api/status`.
Until now `python run.py` (the window start) also went on without a usable core in quiet mode: it started the server and opened
the window, so the page could say why.

The launcher's shared helpers (finding or starting the server, the window's browser and profile) now live in the core
(isaya-core decision 0003, `isaya_core.launchkit`), as the ecosystem's rule for shared code asks: one kit, no copies. The
launcher cannot open a window without the core any more.

## Decision
- `run.py` loads the core first and imports the launcher only after that.
- Without a usable core, a detached window start (`run.py`, `run.py --open`) prints the reason in one line on stderr and exits 1,
  like iSaya-md. The starter shows that line: the Terminal puts it on its health list. From a terminal the full message is shown,
  as before.
- `run.py serve` is unchanged: it still runs without the core, and `/api/status` and the page say why (0005).

## Reasons and alternatives
- Matches the ecosystem rule that every app needs the core and a missing core stops it with a clear message, and matches iSaya-md.
- Rejected: keep a copy of the launcher helpers in this app for the no-core case. That is the drift the shared kit removes.

## Consequences
- The rest of 0005 stands. Only its sentence on a detached start now holds for `run.py serve`, not for the window start.
- A test checks that the detached window start without the core says why in one line and never loads the launcher.
