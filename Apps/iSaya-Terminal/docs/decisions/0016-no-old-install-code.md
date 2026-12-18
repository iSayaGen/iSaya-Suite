# 0016: No code for older installs

Status: accepted (supersedes ecosystem decision 0006 point 3 "an older install keeps using it" and the local.json app keys of 0013)
Date: 2026-12-09

## Context
The first public release should carry no transitional code. Several pieces only served installs from before the data
folders and the event format existed: data kept next to the code (`OLD_DATA` / `OLD_CACHE`, the "kept" state, "older install"
in `status`), the `isaya_md` / `isaya_db` keys in `local.json` copied into isaya-core's `device.json` (`adopt_app_folders`),
the dashboard's old folder name `live-desk` (installer match, project alias, page alias), the `notes.py` command of the old
`/note` skill, and `events.upgrade` for event lines written before `v0`.

## Decision
- Remove all of it. Existing data is moved into `%APPDATA%\iSaya` and `%LOCALAPPDATA%\iSaya`, and archive lines without
  `v` are rewritten once, outside the app, keeping the line count (event ids depend on it), before updating.
- `ensure_folders()` always makes `%APPDATA%\iSaya` and `%LOCALAPPDATA%\iSaya` (or the overrides); files in the app folder
  never stop it and are never touched.
- Data never goes into the app folder: `events.append()` writes nothing while the data folder resolves to the app folder
  (isaya-core's folder rule still falls back to it until the folder exists).
- An installer hook entry is the Terminal's only when it runs `hook.py` / `launch.py` from this app folder or from a folder
  that holds the Terminal's own `isaya.py`, `hook.py` and `launch.py`. A folder name never counts.
- Event lines must carry `v` and `harness` (docs/events.md); lines without them are read as they are, never upgraded.

## Consequences
- Someone on a pre-release install must move their data by hand before updating.
- Old sessions that ran in the `live-desk` folder show that name on the page; grouping follows the vault's project registry.
- isaya-core's `terminal_folders` fallback to the app folder is left for isaya-core to drop.
