# 0016: iSaya-md runs on isaya-core and imports no Terminal code

Status: accepted
Date: 2026-12-07
Extends: 0002

## Context
Decision 0002 made iSaya-md use the Terminal's walk rules and live design by importing modules from the Terminal's folder. The
Later notes were also imported from the Terminal. That tied this app to the Terminal's code and left fonts and tokens copied
in each app. isaya-core (its decision 0001) is now the shared library every iSaya app uses.

## Decision
- No Terminal code is imported any more. The walk rules, `is_inside`, the Terminal's folders and the path of its event log, the
  vault and its projects, the design, the start command's place, and the Later notes all come through `isaya_core`.
- Without the Terminal the app still starts and lists Lab and Knowledge (a change: before, a missing Terminal left the list
  empty). Projects are not listed, and `/api/status` says why and what to do.
- `workspaces_root` and the Terminal's folder are read from the core's `device.json`. The old values in this app's `local.json` are
  copied there once and `local.json` is left alone. When the old value differs from the shared one, the shared one is used and a
  reason line says so.
- Fonts and colour tokens come from the core's `/core/` route (`tokens.css`, the font files); the page makes no request to any
  font service and bundles no fonts.
- The Later notes go through `isaya_core.notes`, in the shared data folder.
- `pathkey.py` stays for one version as a forwarder to `isaya_core.ids`.

## Reasons and alternatives
- One place to fix a walk rule, a font or a token for every app, and this app works with the other apps missing.
- Kept: the Terminal's folder is still looked at for `launch.py`, because that is the command that starts it.
- Rejected: keep a `sys.path` import of the Terminal for the notes (the last link, and it needed the Terminal installed).

## Consequences
- The app needs the core; without it the start stops with a message (a detached start shows a one-line reason in the status).
- Where the Lab and Knowledge folders come from is unchanged (this app's `local.json`).
- Notes that still sit in the Terminal's old data folder must be moved once with `python -m isaya_core.notes migrate`; until then
  the Later notes report that in words and nothing is written.
