# Architecture

The iSaya-Suite repo holds three apps and the library they share. Each part has its own `ARCHITECTURE.md`; this page holds
only the rules that span the repo.

## Layout
```
iSaya\
  Apps\iSaya-Terminal\    the live dashboard; connects to Claude Code (hooks, /note)
  Apps\iSaya-md\          Markdown reader and editor
  Apps\iSaya-db\          read-only SQLite viewer
  Libs\isaya-core\        shared library and the setup script (tools\setup.py)
  INSTALL.md              install guide for all of iSaya
  LICENSE.md              PolyForm Shield 1.0.0; each part keeps an identical copy
```

## Rules
- **`Apps\` and `Libs\` stay siblings.** An app finds the core at `$ISAYA_CORE`, else `"core"` in its `local.json`, else
  `Libs\isaya-core` two levels above the app's folder. Moving a part breaks that last step.
- **No user data in the repo.** The shared data folder is `$ISAYA_DATA`, else `"data"` in isaya-core's `device.json`;
  there is no default. That folder carries the marker `isaya-data.json` and must lie outside any git tree. The `home`
  root for neutral keys and the vault's suggested place come from the private iSaya folder (`$ISAYA_ROOT`, else
  `"home"` in `device.json`). Setup writes both keys. The root `.gitignore` also blocks `Data/` and `Vaults/`.
- **Apps meet only in the core.** No app imports another app's code; shared files are described in
  `Libs\isaya-core\isaya_core\formats\`.
- **One gate for core changes:** `Libs\isaya-core\tools\check-apps.ps1` runs every app's tests against the core and
  checks that real data stayed unchanged.
- **Every app starts and stops the same way**, by a Start menu shortcut (`isaya_core.shortcuts`, `launchkit`, `lifetime`): one
  window, brought to the front by a second click; its server stops with the last window. No app starts another one's server.
- Nothing downloads code at run time: a missing core gives a message that says to clone this repo.

`tests\test_repo_layout.py` in isaya-core checks the sibling rule, the licence copies and the root `.gitignore`.
