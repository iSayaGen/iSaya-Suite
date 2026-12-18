# 0001: One shared core library for every iSaya app

Status: accepted
Date: 2026-12-07

## Context
Several iSaya apps imported each other's code: iSaya-md and iSaya-db added the Terminal's folder to `sys.path` and imported its
modules (the walk rules, the design state, the notes). Design tokens, fonts and small helpers (path keys, file ids, JSON stores)
were copied in three places and could drift. An app could not run, or be tested, without the other apps next to it.

## Decision
One library, the package `isaya_core`, holds what more than one app needs. Each app finds it with its own copy of one bootstrap
file, `core_boot.py`. The copies are byte-identical; the master is `tools/boot.py` in this repo.

- **Lookup:** `$ISAYA_CORE`, else `"core"` in the app's `local.json`, else the `Libs` folder layout (`<root>\Libs\isaya-core`, two
  levels above the app's repo). The first step that is set wins. The bootstrap checks that `isaya_core` really loaded from that
  folder and that `API` fits: same major, minor at least the one the app needs.
- **Quiet mode** (hooks, detached starts) never raises, prompts, prints or clones. It returns nothing and keeps the reason. The
  interactive mode offers a download of the core only into the default `Libs` folder, only when the terminal can answer, and
  clones only after a yes.
- **Modules:** `places` (folders, the data folder rule, app folders), `ids`, `walk`, `labels`, `store`, `vault`, `design`, `notes`
  (the Later inbox and its migration), `settings` (`device.json`, the owner of shared per-device settings), `webfiles` (the
  `/core/` route's file gate), `web/` (`tokens.css` and four font files) and `formats/` (the data contracts).
- **Data folder:** `$ISAYA_DATA`, else `"data"` in `device.json`, else `<root>\Data` beside `Libs`. Any other layout must set it.
- **Test safety:** tests set `ISAYA_DATA` and `ISAYA_CORE_HOME`; under pytest the real defaults raise instead of returning a
  real folder.
- **The gate:** `tools/check-apps.ps1` runs the core's tests and every app's tests against this core, hashes the real data
  before and after (it must not change) and checks that the bootstrap copies are identical.
- `API = (1, 0)`. Removing or renaming is a major change, adding a minor one, with one version of warning first.

## Reasons and alternatives
- One owner per rule, so a fix lands once and all apps show the same files, colours and fonts.
- Standard library only and no install step, as the apps already work: the core is found by path, not installed.
- Rejected: keep importing the Terminal (apps would still need it running or installed); copy the helpers again (drift, as before);
  a pip package now (an install step for no gain yet; the code stays inside one package so it can become one later).
- The bootstrap cannot live inside the core, since it runs when the core may be missing. So it is a copy, and the gate checks it.

## Consequences
- Apps need the core. Each says what is missing and shows the clone command when it cannot find it.
- A change to a rule reaches every app at once, so the gate must pass before one is accepted.
- An app works with the other apps missing: apps meet only in the core and in the data formats it describes.
- Quiet mode with `ISAYA_CORE` on an unreachable network path can wait about 20 s before it gives up; harmless for an
  asynchronous hook.

Note (2026-12-10, not part of the decision): the core now lives in the iSaya-Suite repo beside `Apps\` (iSaya-ecosystem decision 0010), so the lookup's `Libs\isaya-core` is the sibling folder in the same clone. The data folder no longer has a default from the core's place, and the `home` key root comes from `device.json` (decision 0011); a missing core is no longer offered for download (decision 0012).
