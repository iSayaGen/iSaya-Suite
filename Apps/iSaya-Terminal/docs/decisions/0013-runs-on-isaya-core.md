# 0013: iSaya Terminal runs on isaya-core

Status: accepted
Date: 2026-12-07
Supersedes in part: 0008 (where the shared walk rules live)

## Context
Other iSaya apps imported the Terminal's modules (the walk rules, the design state, the notes), and fonts and design tokens were
copied between apps. isaya-core (its decision 0001) is now the one shared library. The Terminal is both a user of it and the app
whose code others used to import.

## Decision
- The rules for places, ids, the walk, labels, stores, the vault's read half and the design reader come from the core. `paths.py`
  keeps its names, loads the core in quiet mode and never raises at import. `hook.py` exits 0 and writes nothing without the
  core; `server.py` refuses to start without it and says why.
- The Later inbox moved to the core and the shared `Data\` folder. `notes.py` keeps forwarders for one version; the preview pins stay
  here, on `isaya_core.store`.
- Google Fonts are dropped. Fonts and colour tokens come from the core's `/core/` route, so the page works offline. Four font
  families the page never used are gone.
- The code folders of iSaya-md and iSaya-db are found through `places.app_folder`: the app's environment variable, else `apps` in
  the core's `device.json`, else `<root>\Apps\<name>`. The old `isaya_md` / `isaya_db` keys in `local.json` are copied once into
  `device.json` and no longer read.
- `.md` rows in Previews show a source label (`<project> ws|repo|folder`), by the same rule as iSaya-md, worked out on the server.

## Reasons and alternatives
- One place to fix a rule, so the apps cannot drift; an app no longer needs the Terminal's code.
- Kept: the Terminal's own data (events, pins, design.json, settings) stays in its own folder; only the shared Later inbox moved.
- Rejected: leave the walk rules in the Terminal (0008) and keep importing it; keep the web fonts from a font service (needs a network
  and sends every start to an outside host).

## Consequences
- The Terminal needs the core: without it the hook writes nothing and the server does not start, each with the reason.
- Notes already in the Terminal's old data folder move once with `python -m isaya_core.notes migrate`.
- A change to the walk rules is made in the core and checked against every app by its gate.
