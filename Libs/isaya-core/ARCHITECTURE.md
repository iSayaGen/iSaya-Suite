# Architecture

## Layout
```
Libs\isaya-core\            in the iSaya-Suite repo, beside Apps\ (the lookup depends on it); code only, never user data
  isaya_core\               everything apps load (stays inside the package, so a pip install works later)
    __init__.py             API = (major, minor), now (1, 12)
    __main__.py             python -m isaya_core migrate [--report]: the shared data's moves, backed up and checked
    places.py               where things live: core_home, data_folder, app_folder, the Terminal's folders, temp roots
    ids.py                  path comparison (path_key) and the short file id made from a path
    keys.py                 device-neutral keys for paths stored in Data\ (<label>:<rel path>, local:<device>:<path>)
    comments.py             iSaya-md's comments on Markdown blocks: the store (comments.json), a read-only reader, the move from pins.json
    walk.py                 the "All files" rules: which project folders may be walked, which files are listed
    labels.py               where a project folder lives (workspace / repo / folder) and which root holds a file
    store.py                small JSON stores: one OS lock, a strict read, a whole write
    vault.py                the vault's read half: its setting and the check of its place
    design.py               the live design state: validate, mix at a moment, the journey's position, read; the built-in DEFAULT
    notes.py                the Later inbox (later.json format 1, undo, lock), its move from the Terminal's old folder and format 0 -> 1
    settings.py             device.json, the owner of shared per-device settings (workspaces_root, code_root, app folders, roots)
    webfiles.py             the file gate of the /core/ route: only the files of web\ (.css, .woff2, .js), nothing else
    launchkit.py            what every app's launcher shares: find, start or replace the app's own server, its one window, the code fingerprint (decisions 0003, 0004)
    lifetime.py             which pages of an app are open, its running work, and when its server stops (decision 0004)
    shortcuts.py            the apps' shortcuts: plan, make, repair, remove; only ours, known by the app ID (decision 0004)
    windowid.py             gives an app's Chrome window its own taskbar identity (an app ID set on the window; iSaya-ecosystem decision 0014), finds its windows and brings them to the front
    projects.py             the projects and their folders (projects.json in the shared data folder), read half (API 1.10)
    displayname.py          the person's own name for the apps (profile.json): read, check, save, fill into a page (decision 0005, API 1.8)
    windowplace.py          where an app's window was closed (window.json) and whether the next one may open there (API 1.7)
    adapters\claude_code\session.py   opens a Claude Code session with the prompt typed in (claude:// link); one folder per harness (API 1.9)
    adapters\claude_code\setupfiles.py   which Markdown files Claude Code takes its instructions from (API 1.11)
    web\                    tokens.css, four font files, isaya-blocks.js (the one Markdown block parser, Lezer inside; built), retry.js (first script of every page)
    formats\                descriptions of the shared data files: comments, design, device, events, keys, later, profile, projects
  web-src\                  sources of isaya-blocks.js (npm run build; package.json pins Lezer exactly)
  tests\                    pytest; tests\golden\ holds reference outputs the core must still match
  tools\boot.py             master of core_boot.py, the bootstrap every app carries a byte-identical copy of
  tools\make_icons.py       each app's icon.ico (nine sizes, 16 to 256 px) from its icon.svg; `--check` only compares
  tools\check-apps.ps1      the gate: bundles rebuilt and compared, core and app tests, real data unchanged, bootstrap copies identical
  tools\datacheck.py        snapshot and compare behind the real-data check
  tools\golden.py           capture and check the golden outputs
  tools\setup.py            sets up one device: checks, the private and data folders in device.json, the apps' own installs, the shortcuts, the plugins
  pyproject.toml
```

## How apps use it
An app finds the core with its copy of the bootstrap `core_boot.py` (master: `tools\boot.py`; never edit a copy, the gate compares them). The lookup is `$ISAYA_CORE`, then `"core"` in the app's `local.json` (both expand `~` and `%VAR%` the same way), then `Libs\isaya-core` two levels above the app's folder (the iSaya-Suite repo keeps `Apps\` and `Libs\` side by side). The bootstrap runs `sys.path.append`, checks that `isaya_core` really loaded from that folder and checks `API`: it stops with a clear message when the core is missing, the major differs or the minor is too low. A missing core is never downloaded (iSaya-ecosystem decision 0012): it ships in the repo, so the message says to clone the whole repo.
- Quiet mode (hooks) never raises, but it cannot be faster than the file system: an `$ISAYA_CORE` on an unreachable network path waited about 21 s (Windows' own timeout) before the hook exited 0.

## Rules
- One owner per rule, setting and data file; the others read through the core. No "else the other app's setting" fallbacks.
- No app imports another app's code. Apps meet only in the core and in the data formats it describes.
- Only shared code goes in. `API` covers the Python modules and `web\`: removing or renaming is a major change, adding a minor one, and something is marked as going away for one version first.
- A data file one app writes and another reads is described in `formats\`, with a format number. Readers ignore unknown fields; a newer format gets a clear reason, never an empty result.
- One helper per job inside the core: `device.json` is read only by `places._device_settings` (settings and setup add their own checks on top; `app_folder` stays lenient); a store file is read with retries only by `store._read_bytes`, set aside only by `store.keep_aside`, and a migrate puts files back only with `store._put_back`.
- Two ways to compare paths, nothing else (`ids.py` says which is for what): `ids.path_key` (case and slashes only) for paths as the apps list them, `places._key` / `places.is_inside` (resolved) for "the same real folder, or inside it", setup's checks included.

## Start and stop (decision 0004)
- A launcher: `with kit.alone(port):` (two quick clicks wait for each other) `kit.ready(...)` (a server with this code, told that a window is coming), then `kit.windows()`: bring them to the front, or open one and `kit.wait_for_window()`. A server on another port (`--port N`) gets an app ID of its own, so it is never taken for the app's.
- A server started by the kit gets `--stop-with-window` and calls `Lifetime.start(stop)`. Started by hand it only counts its pages.
- A page sends its own id with each heartbeat and with its goodbye (`pagehide`). The server calls `seen`, `bye`, and `loading` when a browser asks for the page itself (`Sec-Fetch-Dest: document`). Work that must not be cut off runs in `with life.work():`.
- Stops 5 s after the last goodbye, or after 30 minutes of silence when Windows shows no window. Time the PC slept does not count.
- A page asks for dozens of files at once. Each server lets 128 connections wait (`request_queue_size`; Python's 5 turned some away in a busy moment, and one missing module leaves a page dead). Each page loads `/core/retry.js` first: when a script or style sheet still does not arrive, it loads the page again once the server answers, five times at most, and never after the page has started.
- `code_fingerprint` covers the app's server files and the whole core, so a changed core replaces the running servers too.
- Shortcuts: ours means the app ID, never the name. `shortcuts.places()` and the kit's window calls give nothing real under pytest.

## Two data layers
- Per device: `core_home()` = `$ISAYA_CORE_HOME`, else `%APPDATA%\isaya-core`. Holds `device.json`.
- Shared content (synced): `data_folder()` = `$ISAYA_DATA`, else `"data"` in `device.json`, else `PlacesError` (no default from the core's own place: the core lives in a repo, data never does; iSaya-ecosystem decision 0011). A folder from `device.json` must exist, hold the marker `isaya-data.json` and lie outside any git tree; setup makes it so (`mark_data_folder()`).
- An empty override counts as unset; a relative path (override or `device.json`) is refused. A broken `device.json` (empty, not JSON, not an object, `data` not a string) raises; it never falls back to a default, so data is never split between two folders.
- `places` only reads, except `mark_data_folder()`, which setup calls.
- The Terminal's folders (`terminal_folders()`): data = `$ISAYA_HOME`, else `%APPDATA%\iSaya`; cache = `$ISAYA_CACHE`, else `%LOCALAPPDATA%\iSaya`; both even before the folder exists, `None` when the variable is unset. Never the app folder (the Terminal's decision 0016): the core never points data at an app's code. The walk skips only the data folder's `previews`.

## Shared data and keys
- The `home` root of the keys is the private iSaya folder: `$ISAYA_ROOT`, else `"home"` in `device.json` (`settings.home_root()`, written by setup); never the core's own place.
- Every path the core stores in `Data\` is a neutral key (`formats/keys.md`): comments (`comments.json`) and the Later notes' `project`. `projects.json`, which the Terminal writes, holds plain paths: each computer adds its own folders. Apps give and get local paths; only the core converts. Paths are never resolved, so a listed path comes back with the same `path_key`.
- A key never leaves its root: a relative part with `:`, `.`, `..` or nothing is refused, and `local()` checks the joined path is still below the root (Data\ comes by sync, so a bad key must not name a file elsewhere).
- One writer API per file (`comments.Comments`, `notes.*`); apps that only show data read it with `comments.Reader` (no lock, nothing created).
- `python -m isaya_core migrate` is the one command for moving data to a new format: backup with hashes in `<core home>\backups\`, a check of every entry, a tripwire at the old file; `--report` changes nothing.

## The browser bundle
- `web/isaya-blocks.js` is the one Markdown block parser of every app (decision 0002): Lezer whole plus `web-src/blocks.js` and `web-src/comments-logic.js`. An app's own bundle takes Lezer from it (esbuild alias + external `/core/isaya-blocks.js`), so a page holds one Lezer; block numbers are the same in every app.
- The Lezer versions are pinned exactly: a bump can move block borders.

## Test safety
- While pytest runs a test (`PYTEST_CURRENT_TEST` set), `core_home()` and `data_folder()` raise unless their override is set. Every app's `tests\conftest.py` sets both to the run's temp folder before app modules import.
- `keys.home()` under pytest is only `$ISAYA_ROOT` (else no home root).
- `tools\check-apps.ps1` hashes the real `device.json` and data folder (size, mtime, SHA256) before and after the runs, with fresh temp overrides for the child runs, and fails on any change. `-DataProbe <folder under %TEMP%>` is its self-test. `-RealRoot <folder>` is for a device where setup has not run: when `device.json` names no data folder, the real data is `<folder>\Data` (`datacheck.py paths [REAL_ROOT]`); the gate prints the real paths it watches. A core-guard step (`tools\coreprobe.py`) fails the run when an app loads an `isaya_core` other than the gate's own core folder.

## Device setup (tools\setup.py)
- Run from a clone of the iSaya-Suite repo (`<repo>\Libs\isaya-core` beside `<repo>\Apps`); any other layout stops it before anything runs. It clones nothing (iSaya-ecosystem decision 0012).
- Order: checks (Python 3.11+, Git, Claude Code, Chrome); the private folder (`--home`, else `"home"` in `device.json`, else asked; refused under OneDrive, Documents or inside a git tree), the data folder (`"data"`, else `<home>\Data`) and the Code folder (`"code_root"`: `--code`, else the folder above the iSaya-Suite repo, never the user folder or a drive root; a repo outside it is a note): missing keys are added to `device.json` under its lock, and the data folder gets its marker; the name for the apps (`--name`, else asked once at a terminal, else left to the Terminal's first start; decision 0005); each app's own install (`INSTALLS`: only the Terminal's `isaya.py install`, run with the same Python, which its hooks then use; a virtual environment needs its own yes); then the shortcuts (`isaya_core.shortcuts`: Start menu, the desktop when asked for; repaired in place, also a taskbar pin; run by a lasting Python, never one of a virtual environment); then the marketplace `isaya-plugins` (GitHub `iSayaGen/iSaya-Plugins`, or `--plugins-from <local clone>`) and its plugins through `claude plugin`. A marketplace of that name from another source is left alone with a message. Names read from a local clone must be `[A-Za-z0-9][A-Za-z0-9._-]*` (they go on a `claude` command line, which may be a `.cmd`). Chrome is looked for where the apps look (install folders, then PATH). Every step checks first, so a second run does only what this device still lacks.
- The plan comes first and one question; `--yes` answers it, and without a terminal and without `--yes` only the plan is shown (exit 3). `--dry-run` adds the Terminal's own dry run and writes nothing (an unset private folder shows the suggestion).
- `--remove-shortcuts` takes ours away again and does nothing else; a taskbar pin is only named.
- It never deletes or overwrites anything but its own shortcuts: `device.json` gets only missing keys, the data folder only its marker and the name for the apps; `~\.claude` changes only through the apps' install commands and `claude plugin`.
- Its real command runner refuses to run under pytest; the tests give their own.