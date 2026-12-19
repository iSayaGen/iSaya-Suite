# File map

- `AGENTS.md` — rules for agents working in this repo; touch when the rules change.
- `CLAUDE.md` — points Claude Code at `AGENTS.md`; do not edit.
- `ARCHITECTURE.md` — layout, the two data layers and the test safety rules; update when the architecture changes.
- `README.md` — what the core is, how apps find it, the folders it uses, how to test. The install guide for all of iSaya is the repo's root `INSTALL.md`; touch it when `tools/setup.py` changes.
- `LICENSE.md` — licence text (PolyForm Shield 1.0.0); do not edit.
- `THIRD-PARTY.md` — bundled third-party material: the fonts and the Lezer packages inside `web/isaya-blocks.js`.
- `pyproject.toml` — package metadata (stdlib only, Python 3.11+, package data `web/` and `formats/`) and pytest settings.
- `.gitignore` — files git must never track (`node_modules/` too).
- `icon.svg` — the project icon (hexagon family, ecosystem decision 0008).
- `isaya_core/web/fonts/` — the four bundled fonts (JetBrains Mono 400/600, Space Grotesk 400/700, woff2), served at `/core/fonts/`; licences in `THIRD-PARTY.md`.
- `package.json`, `package-lock.json` — build tools for the browser bundle only (esbuild, the three Lezer packages, pinned exactly); `npm run build` writes `isaya_core/web/isaya-blocks.js`. Not needed to run anything.
- `web-src/` — sources of the bundle: `entry.js` (Lezer whole + the two files below), `blocks.js` (the one Markdown block parser: `blockParser`, `WikiLink`, `split`, `openDoc`, `scanDoc`, `blocks`, `lineStarts`, `lineOf`, `calloutOf`, `CALLOUT`, `CALLOUT_STYLE`), `comments-logic.js` (where a comment sits: `normalise`, `digest`, `blockRows`, `withHashes`, `similarity`, `resolve`, `pinList`, `openOf`, `needsOf`, `STATE_WORDS`, `kindWords`).
- `docs/decisions/` — decision records: 0001 the shared core, 0002 comments, neutral keys and one block parser, 0003 the launcher helpers, 0004 shortcuts and the server's lifetime, 0005 a person's own name for the apps.
- `isaya_core/__init__.py` — package docstring and `API`.
- `isaya_core/__main__.py` — `python -m isaya_core migrate [--report]`: the Later notes' moves and the comments' move, each backed up and checked.
- `isaya_core/keys.py` — device-neutral keys: `neutral(path)`, `local(key)`, `fold(key)`, `roots()`, `home()`, `device()`, `is_key(text)`.
- `isaya_core/comments.py` — the comment store (`comments.json`, `comments.lock`): `Comments` (the writer, a device-local view), `Reader` (read only), text helpers (`normalise`, `digest`, `make_anchor`, `contains`, `holds`), `migrate(report, say)` from iSaya-md's `pins.json`.
- `isaya_core/places.py` — shared folder rules: the core's own folders (`core_home()`, `_core_home(env)` for a given env, `data_folder()` with its marker check, `mark_data_folder()` for setup, `git_tree()`, `_device_settings()` the one reader of device.json, the pytest guard, the check-apps-only helper), the Terminal's data/cache rule as `terminal_folders()` (never the app folder), Claude's folders, temp roots, home, `_key`/`is_inside` (resolved path comparison), `inside(root)` (the same for many paths, the root looked up once), `RealPaths` (real places of many files of one walk, each folder looked up once), `app_folder(name)`.
- `isaya_core/ids.py` — `path_key`, `file_id` (device-local); its docstring says which path comparison is for what.
- `isaya_core/walk.py` — the "All files" rules, taking a `places.Folders` value.
- `isaya_core/labels.py` — `where` (workspace / repo / folder; repo when the root or a folder above it holds `.git`, so a monorepo's app folders count), `root_of`, `finder` (`root_of` for many files).
- `isaya_core/store.py` — shared JSON store: group lock on a sidecar (one lock per lock path; the same path taken twice in one thread raises at once), strict read, whole write, broken files kept aside; the core's one read-with-retries (`_read_bytes`) and a migrate's put-back (`_put_back`).
- `isaya_core/notes.py` — the Later inbox (later.json format 1, later-undo.json, later.lock in the data folder; `project` stored as a neutral key, handed out as a local path), the refusals (an old later.json FILE, format 0), `migrate` from the Terminal's old data folder, `convert` format 0 -> 1, CLI `add` / `migrate`.
- `isaya_core/vault.py` — the read half of the Terminal's vault.
- `isaya_core/adapters/claude_code/setupfiles.py` — the Markdown files Claude Code takes its instructions from (CLAUDE.md, what it imports, rules, agents, commands, skills).
- `isaya_core/projects.py` — the projects and their folders (`projects.json` in the shared data folder), read half.
- `isaya_core/design.py` — the live design reader and validator, the design journey's position at a moment, `DEFAULT`.
- `isaya_core/settings.py` — shared per-device settings in device.json: `workspaces_root()`, `code_root()`, `home_root()`, `roots()`, `adopt(key_path, value, source)` (writes a missing key once, marks it in `copied`).
- `isaya_core/webfiles.py` — the `/core/` file gate every app's server uses: `read(name)` -> (bytes, type) or None; only .css/.woff2/.js inside `web/`.
- `isaya_core/launchkit.py` — the launcher helpers every app shares: one `Kit(app, ping_name, repo, host, serve, app_id, token, profile)` per app (find, start or replace the server, its windows, two clicks at once; timings as attributes), plus `code_fingerprint`, `find_browser` (Chrome only), `pythonw`, `work_area`, `Stop`. Not named `launch.py`: that file marks the Terminal's folder.
- `isaya_core/lifetime.py` — `Lifetime`: the open pages of one server, its running work, and when it stops.
- `isaya_core/shortcuts.py` — the apps' shortcuts in the Start menu and on the desktop: what they say, plan, make, repair, remove; `lasting_python`.
- `isaya_core/displayname.py` — the person's own name for the apps (`profile.json` in the data folder): what may be a name, whether the question was answered, save, and filling it into a page. `tests/test_displayname.py`.
- `isaya_core/windowplace.py` — where an app's window was closed (`window.json`) and whether the next one may open there (all three apps).
- `isaya_core/windowid.py` — the taskbar identity of an app's window (`APP_IDS`); finds an app's windows and brings them to the front. Also run as a script, detached, by a launcher.
- `isaya_core/adapters/claude_code/session.py` — the `claude://` link and when it cannot be used; opens without a shell. One folder per harness.
- `isaya_core/web/` — files every app serves at `/core/`: `tokens.css` (the 17 shared tokens + `@font-face`), `fonts/` (JetBrains Mono 400/600, Space Grotesk 400/700, woff2), `isaya-blocks.js` (built by `npm run build`, never edited by hand; notices in THIRD-PARTY.md), `retry.js` (first script of every page: loads the page again when one of its files did not arrive).
- `isaya_core/formats/` — data contracts between apps: `projects.md`, `design.md`, `events.md`, `later.md`, `device.md`, `keys.md`, `comments.md`, `profile.md`.
- `tests/conftest.py` — points `ISAYA_DATA` and `ISAYA_CORE_HOME` into one temp root before any test imports the package.
- `tests/test_package.py` — the package imports and states its API.
- `tests/test_places.py` — overrides, the guard, no default from the core's place, `device.json` (missing, broken, BOM), the marker and git-tree checks, `mark_data_folder`, the check-apps helper.
- `tests/test_repo_layout.py` — the iSaya-Suite repo around the core: `Apps` and `Libs` side by side, licence copies equal to the root one, the root `.gitignore` (skipped outside the repo).
- `tests/test_datacheck.py` — snapshot and compare of `tools/datacheck.py` on temp trees, and its command line.
- `tests/test_terminal_folders.py`, `test_walk.py`, `test_ids_labels.py`, `test_store.py`, `test_vault.py`, `test_design.py`, `test_notes.py`, `test_settings.py`, `test_webfiles.py`, `test_keys.py`, `test_comments.py`, `test_launchkit.py`, `test_lifetime.py`, `test_shortcuts.py` (real shortcut files in temp folders), `test_windowid.py`, `test_windowplace.py`, `test_fast_lookup.py` (`places.inside`, `labels.finder`) — the moved and new modules.
- `tests/test_web_js.py`, `tests/js/blocks.test.mjs`, `tests/pins-vectors.json` — the bundle's node tests, a check that the bundle is what `web-src/` builds, `tests/js/retry.test.mjs` for `retry.js`, and the vectors that hold Python's and JavaScript's `normalise` and hash to the same answers. `tests/journey-vectors.json` does the same for the design journey (iSaya-Terminal's `static/journey.js`).
- `tests/test_golden_core_a.py`, `test_golden_core_b.py` — the core's walk, ids and design equal the golden outputs.
- `tests/golden/` — reference outputs the core must still match (`walk.json`, `ids.json`, `design.json`, `later.json`) and a README on how they were made.
- `tools/boot.py` — master of each app's byte-identical `core_boot.py`: find, load and check the core (a missing core is never downloaded: the message says to clone the iSaya-Suite repo); quiet mode; on a failed check it removes the core it loaded from sys.modules and sys.path. `report(app, text, window)` shows an error on stderr or in a small Windows message.
- `tools/make_icons.py` — makes each app's `icon.ico` from its `icon.svg` with headless Chrome; `--check` says whether they belong together. `tests/test_make_icons.py` checks the files in the repo.
- `tests/test_boot.py` — the bootstrap: lookup steps, API checks, nothing asked or cloned when the core is missing, quiet mode.
- `.gitattributes` — `tools/boot.py -text`, so git never rewrites its bytes.
- `tools/check-apps.ps1` — the gate: browser bundles rebuilt and compared (fails without node or node_modules), core and app tests with temp overrides (`ISAYA_NEED_NODE`), the core each app loads, real data unchanged, bootstrap copies identical to `tools/boot.py`.
- `tools/coreprobe.py` — prints which `isaya_core` an app's bootstrap loads (the gate's core guard).
- `tools/datacheck.py` — `paths`, `snapshot`, `compare` for the real-data check (reads only; writes only its output file).
- `tools/golden.py` — `capture` and `check` the golden outputs, one small function per item.
- `tools/setup.py` — sets up one device (ecosystem decisions 0006, 0011, 0012), run from a clone of the iSaya-Suite repo: checks Python, Git, Claude Code, Chrome (install folders, then PATH); writes the private folder (`home`) and the data folder (`data`) to device.json and marks the data folder; runs each app's own install; makes or repairs the shortcuts (`--desktop`, `--no-desktop`, `--remove-shortcuts`); adds the `isaya-plugins` marketplace (GitHub, or `--plugins-from` a local clone) and its plugins. Clones nothing. Plan first, one question, `--dry-run`, safe to run again. Not part of the package.
- `tests/test_setup.py` — setup in a tmp repo with a fake Git/Claude runner and a fake `isaya.py` (the only real command): refusals (layout, OneDrive, Documents, a git tree, a broken device.json), plan only without a terminal, the private-folder question, device.json keys kept, the marker, the marketplace from GitHub or a local clone, name checks, dry run, vault, venv, Chrome, the shortcuts (real files in temp folders).

## Contracts

| module | exports | events |
|---|---|---|
| isaya_core (package) | `API` | — |
| isaya_core.places | `core_home() -> Path`, `data_folder() -> Path`, `mark_data_folder(folder) -> Path` (setup only), `git_tree(folder) -> Path or None`, `MARKER`, `MARKER_FORMAT`, `PlacesError`, `CORE_DIR`, `DEVICE_FILE`; for `tools/datacheck.py` only: `_real_paths_for_check_apps() -> dict` (`core_home`, `device_json`, `data`, `data_reason`) | — |
| isaya_core.places (folders) | `Folders(data, cache, app, claude, claude_app, temp_roots)`, `terminal_folders(app=None, env=None)`, `app_folder(name, env=None)`, `APP_ENV`, `temp_roots()`, `home_dir()`, `claude_folder(env)`, `claude_app_folder(env)`, `is_inside(p, root)`, `inside(root, real=None) -> test(p)` (1.5), `RealPaths()` (1.12) | — |
| isaya_core.ids | `path_key(path) -> str`, `file_id(path) -> str` | — |
| isaya_core.keys | `neutral(path, table=None) -> str`, `local(key, table=None) -> Path or None`, `fold(key)`, `is_key(text)`, `roots()`, `home()`, `device()`, `HOME`, `LOCAL` | — |
| isaya_core.comments | `Comments(home=None, why="", clock)` (`data`, `version`, `gone`, `add`, `set_text`, `set_state`, `require`, `send`, `reopen`, `undone`, `answer`, `repin`, `delete`, `restore`, `attach`, `follow`, `clear_aside`, `trouble`), `Reader(home=None).read() -> {files, why}`, `data_home()`, `migrate(report, say)`, `normalise`, `digest`, `make_anchor`, `contains`, `holds`, `valid`, `is_pin`, `to_view`, `to_raw`, `Missing`, `Full`, `NotDone`, `NotSent`, `TooLong`, `StoreError`, `STATES`, `ANSWERS`, `ID`, `MAX_TEXT`, `MAX_BLOCK`, `MAX_PER_FILE`, `NAME`, `LOCK_NAME`, `VERSION` | — |
| isaya_core (CLI) | `python -m isaya_core migrate [--report]` (exit 1 when refused) | — |
| web/isaya-blocks.js | Lezer (`@lezer/common`, `@lezer/markdown`, `@lezer/highlight`) whole, plus `web-src/blocks.js` and `web-src/comments-logic.js` | — |
| isaya_core.walk | `VIEW_EXT`, `OPEN_ONLY_EXT`, `SKIP_DIRS`, `MAX_FILES`, `MAX_BYTES`, `MAX_DEPTH`, `walkable(r, hist, folders, refused=None)`, `refused_folders(hist, folders)` (1.12), `project_roots(projects, hist, folders)`, `list_files(roots, hist, folders, exts, limit, max_bytes)`, `list_kinds(roots, hist, folders, kinds)` (1.12) | — |
| isaya_core.labels | `where(root, workspaces_root) -> str`, `root_of(path, roots) -> root or None`, `finder(roots) -> find(path)` (1.5) | — |
| isaya_core.store | `locked(lock_path, what)`, `read_strict(p, default)`, `read_lenient(p, default)`, `write_whole(p, data)`, `keep_aside(p)`, `StoreError` | — |
| isaya_core.settings | `workspaces_root()`, `code_root()` (1.2), `home_root()`, `roots()`, `adopt(key_path, value, source)`, `LOCK_FILE` | — |
| isaya_core.webfiles | `read(name, root=None)`, `FOLDER`, `TYPES`, `NAME` | — |
| isaya_core.launchkit (1.3, 1.5) | `Kit(app, ping_name, repo, host="127.0.0.1", serve=("run.py", "serve", "--port"), app_id="", token=None, profile=None)`: `ready(port, code, spawn, sleep, clock)`, `windows(port=None)`, `front(windows)`, `wait_for_window(port=None, ...)`, `alone(port)`, `window_id(port=None)`, `post(port, target, body)`, `stop_old`, `wait_until_free`, `command`, `connection`, `ask`, `probe`, `start_server`, `wait_for_server`, `profile_folder`; `alive` and `settle` are going away; timings as attributes. `code_fingerprint(repo, patterns)`, `WITH_WINDOW`, `Stop`, `OTHER`, `BROWSERS`, `PLACES`, `QUIET`, `DETACHED`, `pythonw()`, `find_browser(env=None)`, `work_area()` | — |
| isaya_core.lifetime (1.5) | `Lifetime(window_open=None, clock)`: `seen(page)`, `bye(page)`, `loading()`, `hold() -> bool`, `pages()`, `ping()`, `work()`, `wait_idle(timeout)`, `start(stop)`, `quit(stop)`, `check()`, `stopping`; `page_id(value)`, `CLOSING_SECONDS`, `SILENCE_SECONDS`, `LOADING_SECONDS`, `HOLD_SECONDS` | — |
| isaya_core.shortcuts (1.5) | `specs(repo, python)`, `places()`, `plan(wanted, folders, desktop)`, `plan_removal(folders)`, `apply(changes)`, `ours(folder)`, `read(path)`, `write(path, link)`, `lasting_python()`, `windowless(python)`, `refresh()`, `Link`, `Change`, `ShortcutError`, `APPS`, `FLAG`, `ICON` | — |
| isaya_core.adapters.claude_code.session (1.9) | `start_session(folder, prompt, name=None, opener=None, handler=None) -> {"mode": "desktop_prefilled" or "fallback", "reason"}`, `link`, `is_local`, `units`, `has_handler`, `MAX_PROMPT`, `MAX_LINK` | — |
| isaya_core.displayname (1.8) | `name(folder=None)`, `asked(folder=None)`, `save(text, folder=None)` (ValueError, StoreError, PlacesError), `clean(text)`, `app_name(app, folder=None)`, `fill(page, folder=None)`, `BRAND`, `MAX`, `SLOT` | — |
| isaya_core.windowplace (1.7) | `clean(raw) -> place` (raises ValueError), `save(home, place)`, `load(home) -> place \| None`, `screens() -> [(w, h, box)] \| None`, `flags(place, connected) -> [Chrome flags]`, `FILE` | — |
| isaya_core.windowid (1.4, 1.5) | `start(app_id, pid)`, `find(app_id, profile=None) -> windows`, `show(windows) -> bool`, `windows_of(pid)`, `app_id_of(hwnd)`, `set_app_id(hwnd, app_id)`, `APP_IDS`; CLI `PID APP_ID` | — |
| isaya_core.notes | `later_list()`, `later_add(text, project)`, `later_change(id, action, project)` (ValueError for an action not in `ACTIONS`), `ACTIONS`, `later_undo_info()`, `later_path()`, `undo_path()`, `lock_path()`, `data_folder()`, `old_folder()`, `migrate(say)`, `convert(report, say)`, `convert_plan(items, table)`, `FORMAT`, `MAX_TEXT`, `UNDO_KEEP`, `StoreError`; CLI `python -m isaya_core.notes add <text> [project]` / `migrate` | — |
| isaya_core.adapters.claude_code.setupfiles (1.11) | `files(claude) -> {Path: lies in that folder?}` | — |
| isaya_core.projects (1.10) | `path(folder=None)`, `read(folder=None) -> (data, reason)` (PlacesError without a data folder), `NAME` | — |
| isaya_core.vault | `vault_setting(env, local_json_folder)`, `check_vault(p, app, claude, claude_app, env)`, `read_projects(vault) -> (data, reason)`, `check`, `EMPTY`, `lp`, `read_json_strict`, `projects_file`, `VAULT_UNSET` | — |
| isaya_core.design | `validate(body)`, `current(record, now)`, `position(journey, now)`, `load(path)`, `read(url, timeout, path)`, `DEFAULT`, `URL` | — |
| tools/boot.py (= app `core_boot.py`) | `load(app, need, repo, local_json=(), quiet=False) -> module or None`, `CoreError`, `CoreMissing`, `CoreMismatch`, `last_error`, `default_folder(repo)`, `report(app, text, window=False)` | — |
| tools/coreprobe.py | CLI `APP_FOLDER`: prints the folder of the isaya_core the app's core_boot loads (the gate's core guard) | — |
| tools/datacheck.py | `snapshot(paths) -> dict`, `diff(before, after) -> list`, CLI `paths [REAL_ROOT]` / `snapshot OUT PATH..` / `compare BEFORE AFTER` (exit 1 on change) | — |
| tools/make_icons.py | CLI `[--check]`: writes each app's `icon.ico`, or compares only | — |
| tools/setup.py | CLI `[--dry-run] [--yes] [--home PATH] [--code PATH] [--name TEXT] [--vault PATH] [--desktop \| --no-desktop] [--plugins-from FOLDER] [--no-plugins]`, `--remove-shortcuts [--dry-run] [--yes]`; exit 0 done, 1 a check or step failed, 2 wrong arguments, 3 only the plan shown; `main(argv, core_dir, dev)`, `tool_names(folder)` (ValueError for an unusable or unsafe name), `PLUGIN_NAME`, `Device` (env, runner, terminal, question, device_file, shortcut folders, Python: replaced in tests), `MARKET`, `GITHUB`, `PLUGINS`, `INSTALLS` | — |
| tools/golden.py | `ITEMS` (name → function(ctx)), `run(mode, apps_root)`, CLI `capture` / `check [--apps-root]` | — |
| tools/check-apps.ps1 | `-Apps <folders>`, `-RealRoot <folder holding Data>` (only before setup has run), `-DataProbe <folder under %TEMP%>`; exit 0 all green, 1 a failure, 2 cannot start | — |
