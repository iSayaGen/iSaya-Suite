# 0005: iSaya-db runs on isaya-core

> Amended in part by 0006: without a usable core, a detached window start (`run.py`) now prints one line and stops; only `run.py serve` still runs and shows the reason in `/api/status`.

Status: accepted
Date: 2026-12-07
Supersedes in part: 0004 (where the default tokens come from)

## Context
Decision 0004 made iSaya-db follow the Terminal's design through a small bridge that imported the Terminal's `design_state` module, and kept
the default look in this app's `theme.css` and in a Python copy. isaya-core (its decision 0001) now holds the design reader, the
colour tokens and the fonts for every iSaya app.

## Decision
- `terminal.py` and the fake Terminal test fixture are removed. No Terminal code is imported.
- The live design is read through `isaya_core.design` (`read`, `validate`); the server still validates it again before it reaches CSS.
- The default look and the Python `DEFAULT` are parsed from the `:root` block of the core's `web/tokens.css`, not kept in this app.
  `GET /api/status` shows `look` (`ok` or a reason) for it. When the file is missing or broken the page keeps its own colours.
- Fonts and tokens are served from the core's `/core/` route; no font is bundled here and nothing loads from outside.
- The Terminal's folder comes from the core's `places.app_folder`; an old `terminal` setting in `local.json` is copied once into the shared settings.

## Reasons and alternatives
- One source of the default colours for every app, so a change reaches all of them.
- Rejected: keep a private copy of the tokens and the fonts (drift, as 0004 already had to guard against with a test).

## Consequences
- The app needs the core; without it the start stops with a message, and a detached start shows a one-line reason in `/api/status`.
- Every colour of the page must stay a token from the core's `tokens.css` (a test checks), or a morph would leave it behind.
- Decision 0004 otherwise stands: the contract, the polling, the morph on the page's own clock, no Terminal file ever written.
