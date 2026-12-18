# 0017: Comments live in the shared data folder

Status: accepted
Date: 2026-12-07
Extends: 0007, 0016

## Context
Decision 0007 keeps every pin in one central `pins.json` in this app's own data folder. Comments are the person's content, like
the Later notes, which already live in isaya-core's shared data folder, the one a sync tool can carry to another device. The
comment store stays this app's own for now: no other app reads it yet.

## Decision
- `pins.json` and its `pins.lock` move to isaya-core's data folder (`places.data_folder()`). Only the place changes: the code, the
  format, the keys (full local paths) and the rules of 0007 stay as they are.
- `python run.py migrate-comments` moves the file once: both locks, a backup with a hash list in the core's own `backups` folder,
  a merge by pin id that never copies over a pin the new place already has (a byte-for-byte copy when the new place has none), a
  check of every pin id, the count per file and each copied pin, a write or check that fails puts the new place back as it was, then a tripwire at the old place (the old file renamed
  `pins.json.moved-<date>`, and a folder named `pins.json` in its place). It is safe to run again; `--report` only says what it
  would do.
- While a live `pins.json` file is still at the old place, every read and change refuses with a line naming that command, so
  comments are never in two live stores.
- `run.py pin` loads the core itself; without it, or before the move, it prints one line and exits 1.
- The move stays in this app (`pins_migrate.py`) and follows the recipe of the core's Later-notes move without changing the core.

## Reasons and alternatives
- One synced home for the person's content; the app's own data folder keeps only what belongs to this device (settings, visits,
  window place, conflicts, run log).
- Rejected: a generic move helper in `isaya_core.store`. Only the lock, backup and tripwire steps are alike; the merge and the
  checks depend on each store's shape, the Later-notes move would have to be rewired to use it, and only one app uses it now.
- Rejected: reading both places until the person moves the file. Two live stores could each take changes, and a pin could exist
  twice.

## Consequences
- Comments need isaya-core and a data folder that can be worked out; without them the page shows no comments and says why.
- Keys stay device-bound full paths. Device-neutral keys come with a second device, as a change of their own.
- `pins.lock` and the writers' `.tmp` files are per device; the sync tool must not carry them.
- The OS lock guards one device only. Two devices writing the same synced `pins.json` are not merged: until a device-neutral
  store comes, comments are changed on one device at a time.
- The file keeps its name, `pins.json`, so the shared folder must not get another app's file of that name.
