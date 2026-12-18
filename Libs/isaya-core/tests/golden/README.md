# Golden outputs

What the apps' own code returned before anything moved into the core. When a function moves, the matching item in `tools/golden.py` is pointed at the core's function, and `check` must still report "same".

- Capture: `python tools/golden.py capture --apps-root <folder holding the app repos>`
- Check: `python tools/golden.py check --apps-root <same folder>` (exit 1 and one line per difference)

The script points every folder the apps read at import (`ISAYA_HOME`, `ISAYA_CACHE`, `CLAUDE_CONFIG_DIR`, `APPDATA`, `LOCALAPPDATA`, `ISAYA_MD_HOME`, `ISAYA_DB_HOME`, `ISAYA_DATA`, `ISAYA_CORE_HOME`) into one temp root before importing app code, builds its fixtures there, and removes it afterwards. It refuses a module that was not imported from the given folder.

| File | From | What |
|---|---|---|
| `walk.json` | Terminal `walk.py` | `walkable`, `project_roots`, `list_files` (view and open-only) on a fixture tree: nested repo, `.git`, hidden and skipped folders, a vault inside a project, a project in a temp-root-like folder, database sidecars, fixed mtimes. Paths are relative to the fixture; rows are sorted by path, so walk order is not captured. |
| `ids.json` | md `pathkey.key` / `file_id` (now `isaya_core.ids`, which md calls directly), Terminal `server.preview_id` | Fictional sample paths: mixed case, forward and mixed slashes, trailing separator, `..`, trailing dot, non-ASCII, UNC. |
| `design.json` | Terminal `design_state`, iSaya-db `design.DEFAULT` | `read()` with no `design.json` (`null`: the Terminal has no default of its own), a still design, a finished morph, a broken file; `current()` halfway through a morph. `read()` is pointed at a closed port, so it always uses the file. |
| `later.json` | Terminal `notes.py` | `later_list()`, `later_undo_info()` and the undo file read from a fixture of three notes, one done (format 0 when captured; the check writes the same notes as format 1). |

`preview_id` resolves the path first, then hashes it like `file_id`. So it differs from `file_id` where resolving changes the spelling: a trailing separator and `..` (see `ids.json`).
