# 0018: The comment store and the block parser are isaya-core's

Status: accepted
Date: 2026-12-08
Supersedes: 0017
Extends: 0006, 0007, 0016

## Context
0017 moved `pins.json` into the shared data folder but kept the store, its move and the block parser in this app. The Terminal now
shows the same comments in its `.md` previews (read only), and it must place them on the same blocks. The keys were full local paths,
valid on one device only.

## Decision
- The store is isaya-core's `isaya_core.comments` (its decision 0002): `comments.json` (format 2) with device-neutral keys, in the
  shared data folder. This app writes through it: the page's routes, the hand-off, `python run.py pin`. The rules of 0007 stay
  (one central file, anchors that never change on their own, deleted pins in a trash for the undo, a broken file kept aside).
- `pins.py` keeps only what is this app's own: the search for the files of lost pins (`find_moves`, `Seeker`).
- The block parser is the core's bundle (`/core/isaya-blocks.js`): `markdown.js` keeps the renderer and takes `split`, `blocks`, the
  WikiLink and callout rules from it; the comment logic (`pins-logic.js`) moved there. The vendored editor bundle takes Lezer from the
  core's bundle (esbuild aliases, an external import), so the page holds one Lezer (0006 still holds: one vendored bundle for the
  editor).
- The move is the core's `python -m isaya_core migrate`; `run.py migrate-comments`, `pins_migrate.py` and the bridge `pathkey.py` are
  gone.
- `run.py` loads isaya-core before any module of the app, because they import it. Without it, it prints one line (from a terminal:
  the full message) and exits 1. The window that used to open without the core, saying why, is gone.

## Reasons and alternatives
- One store and one parser for every app: a comment sits on the same block in iSaya-md and in the Terminal.
- Keeping a lazy bridge to start without the core was rejected: the store itself is the core's, so without it there is nothing to
  show, and one clear line is better than a window with nothing in it.

## Consequences
- Comments, the page and `run.py pin` need isaya-core API 1.1. A lock held too long now says "The comments are busy right now. Try
  again." (the core's wording).
- The node tests load the core's bundle through `tests/js/core-hooks.mjs`; `npm run build:vendor` needs the core's bundle to exist
  only at run time, not at build time.
