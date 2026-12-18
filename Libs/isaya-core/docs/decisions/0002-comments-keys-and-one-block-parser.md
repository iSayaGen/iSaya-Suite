# 0002: Comments, device-neutral keys and one Markdown block parser live in the core

Status: accepted
Date: 2026-12-08
Extends: 0001

## Context
iSaya-md's comments sit on blocks of Markdown files. The Terminal should show them in its `.md` previews, read only, while iSaya-md
keeps writing them. Until now the store (`pins.json`), its rules and the block parser that says where a comment sits were iSaya-md's
own, and every path the shared data folder held (comments, the Later notes' `project`) was a full local path, valid on one device.

## Decision
- **Comment store:** `isaya_core.comments`, file `comments.json` (format 2, `formats/comments.md`) with `comments.lock` in the shared
  data folder. `Comments` is the writer (an OS lock around every read-change-write, a whole write, a broken file kept aside, a newer
  format refused). `Reader` is for apps that only show comments: no lock, nothing created, renamed or written.
- **Neutral keys:** `isaya_core.keys` (`formats/keys.md`). A path inside a root is `<label>:<relative path>`; `home` is the iSaya
  folder (`$ISAYA_ROOT`, else the parent of `Libs`), more roots come from `roots` in `device.json`. A path in no root is
  `local:<device>:<path>`; on another device it has no path, and stores keep such entries untouched. Paths are never resolved, so a
  listed path comes back with the same `path_key`. Only the core converts: apps hand over and get back local paths.
- **Later notes:** `later.json` format 1 (`{"v": 1, "notes": [...]}`), `project` a neutral key. A format-0 file is refused with a
  line naming migrate, never kept aside.
- **One move:** `python -m isaya_core migrate [--report]` moves the Later notes (from the Terminal's old folder if needed), converts
  `later.json` to format 1 and moves iSaya-md's `pins.json` into `comments.json`: both locks, a backup with hashes in the core's
  `backups` folder, a check of every note and every comment (per file, anchors byte for byte, the deleted ones, the set whose file is
  gone), a tripwire at the old file. A path whose key would not come back as the same file refuses the run.
- **One block parser:** `web/isaya-blocks.js`, built from `web-src/` with `npm run build`, carries Lezer (`@lezer/common`,
  `@lezer/markdown`, `@lezer/highlight`, pinned exactly) and the core's block scan (`blocks`, `split`, the WikiLink and callout rules)
  and comment logic (`normalise`, `resolve`, `pinList`, ...). Apps load it from `/core/isaya-blocks.js`; an app's own bundle takes
  Lezer from it (esbuild alias plus external), so a page holds one Lezer. The `/core/` gate serves `.js` for it.
- API (1, 1).

## Reasons and alternatives
- A second app reading `pins.json` with its own copy of the rules was rejected: two readers of one format would drift, and the
  Terminal's own renderer split blocks differently, so marks landed beside the wrong block.
- `local:<path>` without a device name was rejected: a reader could not tell a path of this device from one of another and would
  show another device's comments as lost.
- Keys folded to lower case on every device were rejected for `path`: a case-sensitive device would get back a path that does not
  exist. The store keys entries by the folded form and keeps the key as written.
- Converting keys in every app was rejected: one owner per rule.

## Consequences
- `comments.lock`, `later.lock` and the writers' `.tmp` files are per device; a sync tool must not carry them.
- Every app that shows Markdown blocks needs the core's bundle; `tools/check-apps.ps1` rebuilds it (and iSaya-md's bundle) and fails
  when a build differs, or node or `node_modules` is missing.
- A Lezer bump is a change of its own: it can move block borders, and every comment's block number depends on them.
