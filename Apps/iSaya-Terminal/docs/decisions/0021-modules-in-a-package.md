# 0021: The modules live in the package `isaya_terminal`

Status: accepted
Date: 2026-12-17

## Context
The app folder held 19 Python files side by side: the scripts a person or a program starts, and the modules only those scripts
use. iSaya md and iSaya db keep their modules in a package (`isaya_md`, `isaya_db`). Bare module names such as `notes`, `paths`
and `events` can also clash with others on the import path.

## Decision
- The 14 modules move to `isaya_terminal\`. Scripts, adapters and tests import them through the package, never by their bare name.
- `server.py`, `launch.py`, `hook.py` and `isaya.py` stay in the app folder: shortcuts, the hooks in Claude Code's settings and
  the docs name them by path.
- `core_boot.py` stays there too: isaya-core's `tools\coreprobe.py` and `tools\check-apps.ps1` look for the Terminal's copy there.
- The vault modules get no subfolder. `vaultlib.py` also serves the project registry, the grouping and the adapters, and the
  prefix `vault_` already keeps the others together.
- `adapters\` stays where it is: one folder per harness, with its skills and the demo.
- No compatibility copies of the old files.

## Consequences
- `paths.APP` is the folder above the package. Every path is still built from it, so no setting, hook or shortcut changes.
- The code fingerprint (`launch.CODE`) covers the package. A server from before the move is replaced at the next start.
- `tests/test_layout.py` holds the layout, the imports, the fingerprint and the place of the audio helper.
