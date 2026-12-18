# 0008: The "All files" walk rules are shared in walk.py

> Superseded in part by 0013: the walk rules now live in isaya-core (`isaya_core.walk`); `walk.py` is gone and no app imports Terminal code.

Status: accepted
Date: 2026-11-05

## Context
The rules for which project folders may be walked and which files are listed sat inside `server.py`. They are safety rules as
much as a listing: they keep the vault, the harness's folders and iSaya's own data out. Another iSaya app needs the same list.
A second copy of the rules could drift, and a drifted copy could show a file the rules exclude.

## Decision
- `walk.py` holds the rules: `walkable`, `project_roots`, `list_files`, `VIEW_EXT`, `SKIP_DIRS` and the limits. Other apps run
  `sys.path.append(<the Terminal's folder>)` and import it. `append`, never `insert`, so their own modules keep winning.
- The move changes nothing the dashboard lists, including the quirk that the file limit is checked after each folder, so one
  big folder can pass it.
- `server.py` keeps what only the dashboard needs: the 20 second cache, the `previews/<project>` inbox and the input-image filter.
- `list_files` applies the final "nothing inside the vault" check itself, so no caller can forget it.
- `list_files` takes `exts` and `limit`, so an app can ask for one file type without a second walker.

## Reasons and alternatives
- A separate package was rejected: the project uses the standard library only, and the app has no install step.
- An HTTP route for the file list was rejected: the other app would need the Terminal running just to list files on disk.
- Moving `temp_roots` out of `projects_registry` was rejected: it would have meant changing existing tests, and those unchanged
  tests are the proof that behaviour stayed the same.

## Consequences
- `walk.py` also loads `paths`, `projects_registry` and `vaultlib`, so an importing app must not have top-level modules with those
  names. A test pins this list.
- A change to the rules reaches every app at once. Importing nothing else from the Terminal keeps that link small.
