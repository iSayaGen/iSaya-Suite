# Architecture

iSaya Terminal is a local dashboard for AI coding agents. It does not run an agent itself: a **harness**
(Claude Code today) does the work, and iSaya shows what happens, live. It also keeps your session history in a **vault**.
It runs on `127.0.0.1` only.

```
 harness (Claude Code)                       iSaya Terminal
 ─────────────────────                       ─────────────────────────────────────────────
 hook events  ──► adapters: hook.py ──► events.jsonl (DATA) ──► server.py (core) ──► page (index.html + static/)
 ~/.claude    ◄── adapters: provider.py ◄─── questions: skills, mods, usage, names, groups ──┘
 settings.json ◄─ adapters: install.py  (isaya.py install / uninstall / status)

 transcripts ──► adapters: vault_copy.py (copier) ──► <vault>\store\   raw copies + metadata   (the truth)
                                                           │
 isaya.py vault search ◄── core: vault_search.py ◄─────────┘  read-only, through adapters: transcript.py (whitelist)
```

## Layout

```
iSaya-Terminal\
  server.py  launch.py  hook.py  isaya.py    the scripts: server, shortcut, Claude Code's hooks, command line
  core_boot.py                               finds isaya-core (a copy; the core's tools look for it here)
  isaya_terminal\                            the modules the scripts use
  adapters\                                  one folder per harness, plus the demo (replay)
  index.html  static\                        the page
  docs\  tests\
```

Below, a module named without a folder (`paths.py`, `events.py`, `grouping.py` …) is in `isaya_terminal\`. Modules are always imported
through the package (`from isaya_terminal import paths`), never by their bare name: a second name would load a second copy.
`tests/test_layout.py` holds this. Decision record: `docs/decisions/0021-modules-in-a-package.md`.

## Three parts

| Part | Files | Knows about the harness? |
|---|---|---|
| **Core** | `server.py`, `launch.py`, `isaya.py`, `core_boot.py`; in `isaya_terminal\`: `events.py`, `paths.py`, `providers.py`, `notes.py` (preview pins), `thumbs.py`, `chromeprofile.py`, `grouping.py`, `projects_registry.py`, `design_state.py`, `vaultlib.py`, `vault_search.py`, `vault_forget.py`, `vault_backup.py`, `lastfiles.py` (the files listed last, for the next start), `audio_capture.py` (the audio helper for the sound-reactive designs: WASAPI loopback, prints frequency bands); `index.html`, `static/` (incl. `isaya.css`) | No. Only iSaya events and the provider methods. |
| **Adapters** | `hook.py` (Claude Code, push), `adapters/claude_code/` (provider, installer, `sidebar.py`, `vault_copy.py`, `transcript.py`, `turn_end.py`, `watchlib.py` (the /watch library: keeps frames and captions, drops big videos)), `adapters/replay/` (demo) | Yes, each knows exactly one harness. |
| **Your data** | `%APPDATA%\iSaya` (events, pins, settings, previews; the Later notes are in the shared `Data\` folder of isaya-core) + `%LOCALAPPDATA%\iSaya` (caches) + the vault (`<vault>`, a folder you choose) | Never inside the app folder, never in git. |

## Folders (`paths.py`)

The only module that knows folders. The rules themselves live in isaya-core, the shared iSaya library (`places.terminal_folders`,
`isaya_core.vault`): `paths.py` loads it with `core_boot.py` (a byte-identical copy of the core's `tools/boot.py`; never edit it)
and keeps the names below. Nothing is created at import and the import never raises (`hook.py` imports it on every event).
`local.json` for the core's `"core"` setting is looked for in `$ISAYA_HOME`, `%APPDATA%\iSaya`, then `APP` (the core is not loaded
yet at that point). Without a usable core `paths.CORE` is `None` and `paths.CORE_ERROR` says why: `hook.py` exits 0 and writes
nothing, `launch.py` shows the full message (a small window when a shortcut started it) and starts nothing, `server.py` refuses to start, and `isaya.py` asks again out
loud, which shows the full message (it never downloads anything).

| Name | Value |
|---|---|
| `APP` | the app folder (above the package) |
| `DATA` | `$ISAYA_HOME`, else `%APPDATA%\iSaya` (even before it exists), else `None` (APPDATA unset) |
| `CACHE` | `$ISAYA_CACHE`, else `%LOCALAPPDATA%\iSaya` (even before it exists), else `None` (LOCALAPPDATA unset) |
| `CLAUDE` | `$CLAUDE_CONFIG_DIR`, else `~/.claude` (the harness) |
| `CLAUDE_APP` | `%APPDATA%\Claude`, the Claude desktop app's folder (read-only: its sidebar groups) |
| `FOLDERS` | all of these as the core's `places.Folders` value (what `isaya_core.walk` takes) |
| vault | `vault_setting()` / `open_vault()`: `$ISAYA_VAULT`, else `"vault"` in `DATA\local.json` |

**First start** (`ensure_folders()`, ecosystem decision 0006): `isaya.py install`, `server.py` (only when started,
before the modules that take `DATA`/`CACHE` at import) and `launch.py` (before the window, whose taskbar identity is set by isaya-core's `windowid`, app ID `iSayaGen.iSayaTerminal`, decision 0014; whose browser profile is in
`CACHE`) create `DATA` and `CACHE` when missing, then work the folders out again; `hook.py` does not call it, but its first event makes `DATA`
(`events.append()` creates the log's folder). An override is made only when it is an absolute path. **No data next to the
code** (decisions 0016, 0017): files in the app folder never stop the folders being made and are never moved or touched;
isaya-core never points `DATA` or `CACHE` at the app folder. While `DATA` is `None`, `events` still imports and
`events.append()` writes nothing, so the hook never breaks a session.

There is **no fallback** for the vault: unset or refused means the vault feature is off. Refused: inside the app folder,
inside a git working tree, under OneDrive, inside the harness's folders, or a drive root. `check_vault()` says why in one sentence.

## Events: the push side

A harness adapter turns what the agent does into **iSaya events** and appends them to `DATA/events.jsonl` with `events.append()`.
The format (v0: `v`, `harness`, `ts`, `session`, `cwd`, `kind`, `summary` + optional fields) is the contract: [docs/events.md](docs/events.md).
`hook.py` is the Claude Code adapter (`to_event(payload)` is a pure function). `adapters/replay/replay.py` plays a recorded session,
so the dashboard runs with no harness at all.
`done` (recap, full plan bar, "Tasks finished", confetti, board Done) comes from the session's `wrap_up` tool where it has one;
otherwise `hook.to_events()` makes it on Stop when the turn finished: the session has a plan, the turn used tools, and its
plan is finished or its last line is no question. Plan and tool calls are read from the transcript by
`adapters/claude_code/turn_end.py` (imported only there, so a failure drops only that `done`). Decision 0018.

The server reads the log incrementally and at start archives events older than 30 days to `events-archive/YYYY-MM.jsonl`
(`events.archive_old`; ids stay stable). `events.append()` also moves a log that outgrew 5 MB into the archive whole, as
`overflow-<date>-<time>.jsonl` (`-2`, `-3` … when that name is taken), at any moment. **One archive path** (`events.py`): both moves
and every append run under one OS lock on `DATA\events.lock` (isaya-core's `store.locked`), the size is checked again inside
it, lines are split on `b"
"` only and moved as bytes, and `meta.json` (read first, written by temp + replace) grows only
after the move worked. Each move is all or nothing: replaces are retried while Windows says the file is busy, and a move that still fails puts the log and the month files back as they were, so no line is archived twice and ids stay right (only if even that restore fails is the count short; no line is lost). A rotation that fails is tried on the next append; without the lock an event is still written. Lines
must carry `v` and `harness`; there is no upgrade of older lines. `events.ts_of(e)` is the one check for an event's time
(0 when it has none), so a raw line from another adapter is never a crash. So archive files appear and grow while the server runs: it keeps the archive in memory and reads it again when a file's name, size or mtime changed.
A request from an id below the archived count (a reload, a restart, `since=0`) also gets the archive's events from the last 30 days,
at most about one full log of them, newest kept (`recent_archived`), so an overflow never empties the page. Their ids count back from the archived
count in `meta.json` (sorted by time; never negative), so they are the ids the page saw before. Polls from the live part never touch the archive.
`meta.json` itself is read again only when its change time, size or file changed (`_base`), not on every poll.
The Sessions tab, the `previews/<project>` folder map and the input-image check see the same window (the last two share one pass, `_io_files`, at most every 20 s); `busy_sessions` reads the live log only. A session counts as working only between a prompt and its `stop`: a `start` (opening a finished session resumes it) or a `sub` event (the desktop app's background helper sends SubagentStop after most turns) never wakes an idle one, on the page (`ingest`) or the server. Lines split on `\n` only, as `events.py` counts them.

**Every session ever (index + details on request).** `GET /sessions` answers one small row per session in the archive and the
live log (`all_sessions`: id, cwd, harness, first/last time, last kind, count, last summary, last recap). The archive part is
folded once per archive change in a background thread (`build_index`, started at server start; `ready: false` until the first
build lands, the page asks again after 2, 4, 8 … s); the live log is folded on top when something changed. It lives in memory
only: the archive is read anyway for the file sphere. A failed build goes to the health list and is tried again.
Before the first poll lands the page also draws these rows as placeholders (`pre`, `loadEarlySessions` in `3-panels.js`), so the list is never empty while the first `/events` answer is built; the first poll drops them before it ingests. The page loads it once after its first poll and adds sessions the feed does not hold as `old` rows: they show only behind
"Older than 48 h" (a list by last use, not by group; `renderLeft` in `3-panels.js`), on selection and in their timeline; project names (`topic`), Recaps, the board, the designs' satellites and the
Later folders leave them out. An old row that gets a new event becomes a normal session. `GET /session/events?id=` returns one
session's whole history (archive + live, time order, newest 20 000); the timeline shows what the page holds at once, then
replaces it with that answer, so old sessions and long ones past the feed's 3000 events show in full.
`/groups` also groups the old sessions, with `grouping.compute(..., register=False)` and the live decision's spelling, so an old
folder never becomes a new project; a group set on an old session is saved under that session's own harness. That pass grows
with every session ever (~80 ms at 400), so it is kept while its inputs (vault, sessions, your groups, sidebar) stay the same, at
most 60 s. The page skips rows active in the last 5 minutes: the polls deliver those, so nothing is counted twice.

## Providers: the ask side

Things that are not events (installed skills, mods, memories, token usage, session names, sidebar groups) come from the harness's **provider**.
`providers.py` picks it (`$ISAYA_HARNESS` = `claude-code` | `none`); `NullProvider` defines the methods every provider has.
Each provider declares `capabilities`; `/vault` sends them to the page, which hides the panels a harness cannot fill.

| Capability | Methods | Page |
|---|---|---|
| `projects`, `memories` | `folders()` (raw folder rows: sessions with their first cwd, memories, project skills), `folder_key(path)` (the harness's folder name for a path) | Projects panel and memories, rolled up by the core (see "Projects panel"); without it: projects from the event log |
| `skills`, `mods` | `catalog()`, `mod_state`, `apply_mods` | Skills deck, Mods panel |
| `titles` | `titles()` | session names on the cards |
| `usage` | `usage_cache()`, `usage_board(days, vault, build_skills)` (`days` 0 = all time; session and skill rows) | cache badges, Token usage popup |
| `groups` | `groups()` | the harness's own sidebar groups, read-only |
| `vault` | `sweep_vault(vault, only_session=None)`, `parse_transcript(path)` | copier and search (see "The vault") |

**Sessions from before the install** (`isaya_terminal/pastsessions.py`, decision 0024): at server start `Past.look` counts the transcripts of
sessions nobody knows yet (which ones never count: the decision, `server.settled_sessions`, `past.sessions`). After one yes they are read in the background, one file per session in
`DATA\past\`, with a rest after each; a restart goes on where it stopped. `merge` runs at the next server start, before anything reads the
log: `events.add_past` makes them one file of the archive (`0-past-<batch>.jsonl`) and raises meta.json's count, which moves every event
id once. That is why it never happens while the server runs; a page that stayed open sees `past` change in `/events` and loads again.
The translation is the adapter's (`adapters/claude_code/past.py`: `hook.describe_tool`, `hook.ended`), so an old session holds what a
new one holds, marked `imported`. `POST /past`: `{answer: "yes" | "no", archived?, folder?}` or `{folder}` to look in another `.claude` folder.

**A mod's commands** (`isaya_terminal/cheatsheet.py`, decision 0022, format in `docs/cheatsheet.md`): the Mods panel shows the person's cheat
sheet, `<data>\harness\<harness>\cheatsheet.md`. `cheat_loop` in the server calls `Keeper.tick()` every 5 s:

0. `_left`: an uninstalled mod goes out of the sheet. It counts as uninstalled when this device had it (`CACHE\cheatsheet\seen.json`; the data
   folder can be shared by devices) and `provider.installed()` (None when the list cannot be read: nothing happens) has not had it for 60 s.
   What iSaya wrote goes by itself; a mod with any text of the person's own is in `state()["gone"]`, and the panel asks (`drop`: remove or keep).
1. `_collect`: drafts that came back are checked (`clean`: plain text, only commands `provider.knows`) and saved.
2. `_offer`: after the person's yes (`settings\iSaya-Terminal.json` in the data folder), up to 4 missing mods are prepared and
   `CACHE\cheatsheet\note.json` is left. `hook.cheat_note` renames it to `taken.json` (so one session gets it, and only one that starts now: skills are read at the start) and prints it as
   `additionalContext`. No answer within 20 minutes counts as a try; after 2 the button is the only way (`tries.json`).

A section the person changed (its hash no longer fits the marker) is never written. `_put` adds "Uninstall: …" (`provider.uninstall`) below the table, and the mod's
"When to use:" line goes under "## When to use what" (`tips`; which lines are iSaya's stands in one marker below that heading).
The harness's part is `adapters/claude_code/cheatskill.py`:
the mods' texts go into the installed `/isaya-cheatsheet` skill, below `install.MATERIAL`, so its helper needs no tool and asks no
permission; the helper is the installed agent `agents/isaya-cheatsheet.md`, which has no tool to run, open or fetch anything. `safe()` takes out every sign Claude Code acts on in a skill. `POST /cheatsheet`: `{auto}`, `{action: "write" | "open"}`, `{action: "remove" | "keep", id}` (an uninstalled mod) (open: in the page's
own viewer, through `list_file`; from there "Open in iSaya md" to change it: iSaya md lists the cheat sheets as a place of their own).

## Setup: the installer

`python isaya.py install` registers `hook.py` (every event) in Claude Code's `settings.json`. An older version also registered
`launch.py` at session start; install takes that entry away (decision 0019).
It only adds or removes iSaya's own entries, writes atomically and refuses unreadable files. Running it again changes nothing.
An entry is iSaya's when it runs `hook.py` / `launch.py` from this app folder or from a folder holding the Terminal's own
`isaya.py`, `hook.py` and `launch.py` (a moved copy), or from a copy that is gone (`gone_copies`: the folder does not exist any more
and its `hook.py` is registered on every event exactly as install writes it, so a moved app's old hooks are replaced, not doubled);
a folder name never counts, so other iSaya apps' and plugins' hooks stay.
Backups: `settings.json.isaya-install-bak` once (the settings from before iSaya, never replaced) and
`settings.json.isaya-install-bak-last` on every write. `install.write` is the only writer of `settings.json`: the mod switches
(`provider.apply_mods`) use it too, so both get the same backups, change-time check (right before the replace) and retries.
Skills are written through a temp file and a replace.
It also copies iSaya's skills (`adapters/claude_code/skills/`: `/note` and `/isaya-cheatsheet`, templates with `{{ISAYA_APP}}`) into
`~/.claude/skills`; installed copies carry an "installed by iSaya Terminal" marker, so a user's own skill of the same name is never touched.
The same for `adapters/claude_code/agents/` and `~/.claude/agents`.

**The hooks' Python** (`hook_python()`): iSaya needs only the standard library, so it has no venv of its own, and the
hooks must never run in a venv that belongs to another program (whichever `python` happened to be first on PATH).
Install records the Python running it, or, when that is any venv (`sys.prefix != sys.base_prefix`), the venv's base
Python (`sys._base_executable`, else `home` in its `pyvenv.cfg`). Paths are kept as given, never resolved (a link such
as uv's `cpython-3.11-...` stays the link). It refuses below 3.11 or when the chosen file is missing, before anything is
written, not even the folders; a plain version check at the top of `isaya.py` gives an old Python the same clear line
before the core is loaded. Install and `--dry-run` print the chosen Python; the change lines show the command and the
script, so a swap of the Python alone is visible. `status` names the hooks' Python and warns when it is in a venv or
gone. `launch.py` (its `pythonw.exe`), the vault sweep the Stop hook starts and `/apps/open` follow `sys.executable`,
so they run with the same Python.

**Chrome only** (`chromeprofile.find_chrome()`): looked for each time it is needed, so a later install is found without
a restart: `%ProgramFiles%`, `%ProgramFiles(x86)%`, then `%LOCALAPPDATA%` (per-user install), each with
`Google\Chrome\Application\chrome.exe`, last `chrome` on PATH; an unset variable is skipped. When it is missing,
`missing_text()` names every place looked in and says to open `http://127.0.0.1:8765` by hand: `isaya.py status` and
`install` print it, `launch.py` shows it and opens no window (see "Start and stop"), and `thumbs.get()` adds it once per
run to the health list (no thumbnails).

Before that it makes the data folders (`ensure_folders()`, see "Folders"). After it, while no vault is set (`ISAYA_VAULT`
unset, no `"vault"` in `DATA\local.json`), it asks whether to turn the vault on (Enter means yes, decision 0025) and where; the
suggested folder is `<home>\Vaults\iSaya-Vault`, where home is the private iSaya folder (isaya-core's `keys.home()`:
`$ISAYA_ROOT`, else `"home"` in `device.json`), when the checks allow it; never next to the code. An answer is
expanded like `vault_setting()` reads it and must be absolute, pass `check_vault()` and be a new or empty folder or an
existing vault (has `store\`); a refusal says why and asks again, three times at most. It is saved as `"vault"` in
`local.json` (read strictly: a broken file stops this step and is never rewritten; other keys kept; written atomically
with a `.bak`), then `open_vault()` makes `store\`. No question without a terminal (`interactive()`), in `--dry-run`, or
when a vault is set; a "no" is not stored, so the next install asks again. `--vault PATH` answers up front. `uninstall`
never touches the folders, `local.json` or the vault.

## Start and stop

`launch.py` opens the dashboard, for the shortcut (`--shortcut`: errors go into a small Windows message) and by hand. Its parts are
isaya-core's `launchkit` (`launch.kit()`): it finds the server through `GET /ping` (`{app, code, since_poll[, closed][, stopping]}`),
starts it hidden, or replaces one that runs older code (`code`, `launch.code()`: names, sizes and times of the server's files and the
core's), then brings the open window to the front or opens one. Claude Code starts nothing (decision 0019).

**The end** (`LIFE`, isaya-core's `lifetime`; only with `--stop-with-window`, which the launcher passes; `python server.py [port]` by
hand keeps running). Each page has an id (`PAGE` in `5-ui.js`), sent with every `/events` poll, and says goodbye on `pagehide`
(`POST /api/bye`, with the window's place: kept in `window.json` in the data folder, `isaya_core.windowplace`, so `launch.py` opens the next window there while that screen is connected). 5 s after the last goodbye with no page heard or loading, the server stops; without a goodbye (a crashed
browser) only after 30 minutes of silence and when Windows shows no window. Sleep does not count. `LIFE.work()` wraps what must not
be cut off: every other POST, a vault round, applying mod switches, the /watch tidy-up. `POST /api/hold` (a window is coming) and
`POST /api/quit` (finish the work, then stop) are the launcher's; all three need the page token.

- **Waiting mod switches** are kept in `DATA\mods-pending.json` while they wait. The next server takes them over (`load_pending`);
  one whose mod was changed meanwhile is dropped with a line in the Mods panel.
- **Backup, sweep, archive, reports** need no running server: they catch up at the next start (the first vault round runs 20 s
  after it). New projects are registered by the copy after each turn too (`isaya.py vault sweep --session`,
  `register_project`), so iSaya md sees them with the dashboard closed.
- **A server that came back** has a new token: `/events` carries the server's run id (`run`), and the page then takes the new token
  from `/` (`newToken`), without a reload.

## The vault

Your history of every session, kept outside the app. **One rule: raw copies are stored as-is.** There is no generated
Markdown library any more (decision 0010); you find old sessions with `isaya.py vault search`.

```
<vault>\
  store\                       the truth
    raw\<harness>\<id>\        byte-for-byte copies of transcripts (subagents, memory snapshots)
    meta\
      sessions\<harness>\      <id>.harness.json (where it came from, cwd, times, title, sidebar group, gone date)
      tombstones.json  copier-log.jsonl  backup.json
      render\                  state of the retired renderer (no longer read; left in place)
```

**Who writes what** (one writer per file):

| File | Only writer |
|---|---|
| `raw\`, `harness.json`, `copier-log.jsonl` | the copier (`vault_copy.py`) |
| `tombstones.json` | `isaya.py vault forget` (the copier only reads it) |
| `backup.json` | `vault_backup.py` |

**Safe writes** (`vaultlib.py`): temp file + `os.replace`, previous version kept as `.bak`. Reads are strict: a file that is
present but unreadable raises and is never reset, so one broken file stops its feature, not your data. Long Windows paths go through `lp()`.

### The copier

`vault_copy.sweep()` copies Claude Code's transcripts into `store\raw\`. Claude's folders are only read.

- **When:** at server start (after a short delay), then every 10 minutes; after each finished turn the Stop hook starts a detached
  single-session copy (`isaya.py vault sweep --session ID --quiet`); or by hand: `isaya.py vault sweep`.
- **Lock:** one sweep at a time (lock file in `store\meta\`; a stale one is taken over). A second sweep reports "locked" and exits.
- **Append-only:** a growing transcript is copied on. A file that shrank or was rewritten is kept as a new version, never overwritten.
- **Gone sessions are kept:** if the harness deletes a session, the copy stays and `harness.json` records a "gone" date.
- **Tombstones:** ids on your Forget list are never copied again. An unreadable `tombstones.json` stops the sweep.

### Grouping (`grouping.py`)

One decision for the server's `/groups`, the Projects panel and vault search, so they always agree.
Order: **you** (`groups.json`) > **harness sidebar** > **project registry** > **General**. Names that differ only in case,
spaces, `-` or `_` are one group. A session whose own folder has no project (scratch, temp, a folder of workspaces, home)
counts under the project of the harness folder it is stored in (`harness_hints`: matched by `folder_key`, only when exactly
one project has that folder name), so a session started in scratch and moved into a project groups with that project. The group picker on a session card saves your choice with `POST /session/group`
into `<data>\harness\<harness>\groups.json` (`groups_store.py`; 409 without a data folder or when that file is unreadable).

### Project registry (`projects_registry.py`)

`<data>\projects.json` in the shared data folder (decision 0023; iSaya md reads it too, through `isaya_core.projects`), with or without
the vault. An older version kept it and the picked groups in the vault: `open_home` copies both once, while the data folder has no
list yet, and leaves the vault's files. While that vault cannot be reached it waits: no new list ever hides the old one.

It fills itself: a working folder registers as a project on first sight. A Claude worktree counts as its parent
repo; scratch and temp folders (`scratch-…` or a plain `scratch`), a `Workspaces` folder (it only holds workspaces, each its
own project), the home folder and drive roots have no project. Projects that share a git root commit are only
a **merge suggestion**, never merged automatically. You edit with `isaya.py vault projects [--merge KEEP OTHER] [--rename ID NAME]
[--add-path ID PATH] [--remove-path ID PATH [--yes]]` (`--add-path` adds a moved or new folder that has no session yet).
`--remove-path` takes a dead or moved folder away (through the same lock and shape check), never a project's last one; when
sessions ran inside it, it says how many and refuses without `--yes`, because those sessions would register a new project
of their own. It counts them with grouping's own lookup (`grouping.session_cwds`, also used by `compute`): the event log
with its archive (latest cwd wins, `session_cwd` remap included), then the vault's `harness.json`, then the harness's transcripts. The listing marks a folder that no longer exists with `(missing)`.

### Projects panel (`grouping.project_list`)

The Projects panel and the project points on the designs come from the same decision as the session groups
(`grouping.compute`, run read-only: the panel never registers a project). The provider's `folders()` rows are the raw
material; the core names them. A session counts once, under its project; a project's memories and skills come from the
folders most of its sessions are in (a folder with only memories is matched by its name). Sessions without a project add up
in one **Scratch** row with no point on the designs. A row shows the project's first path, plus "+N paths" for the others.
Decision record: `docs/decisions/0007-projects-panel-from-the-registry.md`.

### Search (`vault_search.py`)

`isaya.py vault search "TEXT" [--project NAME] [--since YYYY-MM-DD] [--limit N]` scans `store\raw\` directly: no index,
no writes, and it never creates a missing vault (it checks the setting like `isaya.py status`). Each session's top-level
`*.jsonl` files (main, `.dup-` and older versions; never subfolders such as subagents) go through the provider's
`parse_transcript`, so only typed prompts and assistant prose are searched; the whitelist in
`adapters/claude_code/transcript.py` keeps tool output, file contents and thinking out. Case-insensitive, any whitespace
counts as one space; a file is parsed only if its raw bytes contain the longest word of the query (when that word is plain
ASCII). One hit per session (its newest matching turn, duplicates across copies counted once), newest first, at most
`--limit` (10); the snippet is redacted before it is cut; a summary line gives the totals. Projects come from
`grouping.compute(..., register=False)` with each session's recorded cwd (`harness.json`), so nothing is registered. It does not
read the live event log or the `session_cwd` remap, so a remapped session can show under another project than on the dashboard. Forgotten sessions are skipped;
an unreadable `tombstones.json` stops the search. Decision record: `docs/decisions/0010-no-markdown-library-search-the-store.md`.

### Backup (`vault_backup.py`)

`isaya.py vault backup [--target PATH]` runs robocopy on `store\` (only; an old `library\` is not backed up).
It only adds and updates: never `/MIR` or `/PURGE`, so a file deleted from the vault stays in the backup. Lock and tmp files are skipped.
Robocopy exit codes 0-7 are success. The first run needs `--target`; after that the target is remembered and the
**server backs up by itself once a day** (`vault_backup.due`, checked in each vault round after the sweep: last good backup
older than 24 h, no attempt in the last 6 h; a failure goes to the health list). The Disk window shows a row "last backup
N days ago" and the health list nags when it is more than 3 days old. Decision records: 0006, 0011.

### Forget

`isaya.py vault forget ID [--yes]` (`vault_forget.py`) removes one session for good. Without `--yes` it only shows what would go.
The **tombstone is written first**, so a crash cannot leave a session that the next sweep copies back; then its raw copies,
`harness.json` and their `.bak` files go, and the group you picked for it. Nothing else outside `store\` is touched.

## Token usage (`adapters/claude_code/usage.py`)

Reads Claude's transcripts (main and helper agents) and the vault's `store\raw\claude-code\` (read-only). Each reply
counts once, by message id; a total is new input + cache writes + cached re-reads + output, advisor calls included. Per file it keeps the replies
and the moments skills started, in memory and in `CACHE\usage-cache.json` (disposable): an unchanged file is not read
again, a grown one only from where it stopped. A vault copy whose live file already gave as many bytes is skipped. Ids
on the Forget list are left out; an unreadable `tombstones.json` keeps the vault out. Sessions and skills are added up
when asked, so the day range and the build-skill list need no re-reading (a change to a reading rule needs a new `CACHE_VERSION`); the first full read runs in the background at
server start (`ready: false` meanwhile). The server adds the project rows (`usage_board()` in `server.py`:
`grouping.compute(..., register=False)`; no project = "Scratch"). Build skills: the provider's `build_skills` (isaya-appbuilder) plus `"usage_build_skills"` in
`DATA\local.json`. The cache badges (`usage_cache()`) read only the live main transcripts.
Decision record: `docs/decisions/0012-token-counting.md`.

## Commands

| Command | What it does |
|---|---|
| `isaya.py status` | what is connected, where data and vault live |
| `isaya.py install` [`--dry-run`] [`--vault PATH`] | make the data folders, add iSaya's hooks (run by a Python outside any venv) and skills, ask about the vault while it is off |
| `isaya.py uninstall` [`--dry-run`] | remove iSaya's hooks and skills (data and vault stay) |
| `isaya.py vault sweep [--session ID]` | copy sessions into the vault now |
| `isaya.py vault search "TEXT" [--project NAME] [--since YYYY-MM-DD] [--limit N]` | find sessions by what was said (read-only) |
| `isaya.py vault backup [--target PATH]` | robocopy backup |
| `isaya.py vault forget ID [--yes]` | remove one session |
| `isaya.py vault projects [--merge A B] [--rename ID NAME] [--add-path ID PATH] [--remove-path ID PATH [--yes]]` | list projects (gone folders marked `(missing)`), merge, rename, add or remove a folder |

## Security

- Binds to `127.0.0.1`. Every request must name this server as `Host` and carry `Sec-Fetch-Site` `same-origin`, `none` or
  none at all (scripts, other apps' servers), so a website or a page on another local port cannot read the dashboard or
  trigger anything (DNS rebinding too). POSTs need the per-run page token and a matching `Origin`. Actions with side effects
  are POSTs (`/disk/open` included); bad numbers in a query (`since`, `days`) are a 400.
- **Previews run sandboxed.** Every `/file` answer carries `Content-Security-Policy: sandbox allow-scripts` and
  `X-Content-Type-Options: nosniff`, so an HTML or SVG file runs in a unique origin of its own in the preview dialog, its own
  tab (opened with `noopener`) and the headless thumbnail browser: it cannot read the dashboard, its storage or its token, and
  its requests here count as cross-site. The dialog's iframe is `sandbox="allow-scripts"`. Comment pins talk to it by message:
  only for `/file?…&pins=1` (the dialog) the server appends a small bridge script (`PIN_BRIDGE`) that posts the frame's scroll
  and size and names the element under a point; the page (`6-tools.js`) takes messages only from that frame, checks the
  numbers, keeps the element name as plain text and sends the frame only coordinates. The previewed page can fake these
  messages: they only place pins. A page with its own strict CSP blocks the bridge (pins then have no scroll or element).
  Session ids and plan states are escaped in the page's markup.
- **Files are named by their preview id, never by a path.** `/file?id=`, `/thumb?id=`, `GET /pins?id=` and `POST /pins {id}`
  (like `/apps/open` and `/md/comments`) look the id up among the files the server lists itself (`preview_path`: session
  previews, then the "All files" list), then check the file with `viewable()` (`viewable_id`). The "All files" list is
  indexed once per walk (`_pf_lookup`: its lower-case paths and `{pid: path}`), so a request is a dictionary lookup, never a
  pass over the list. `GET /pins` also answers the file's path, only for the page's copied feedback text. Thumbnails ask
  `/file?id=` too.
- `/file` serves only viewable types (html, svg, images, md) that a session wrote or that sit in a known project folder,
  and **never anything inside the vault**, even if an event or project names it. "All files" walks every folder of a project
  (`walk.walkable`), but never inside or around the harness's folders or iSaya's data and cache, never inside the vault or
  temp, never a hidden folder or one directly inside home (Documents, Downloads, AppData...). A project that lives directly in
  home therefore has no "All files" (a deliberate limit); at most 1500 viewable files and 1500 databases are listed.
  One walk lists both kinds (`walk.list_kinds`). `project_files()` waits only for the first walk: a list older than 15 s (`PF_FRESH`) is answered as it is and walked again
  in the background, one walk at a time. Only files made outside a session need the walk (session files arrive as events), so
  it runs only while "All files" is on (the page asks every 15 s; a new file shows within ~30 s) or such a file is opened;
  `/md/counts` uses the last list and never walks. Listing the folders is the cheap part (isaya-core's walk); the costly
  per-file work is done once per file: its `pid` (`_pf_pid`), the project names of the session folders once per folder, and
  the vault check only for the previews inbox (`walk.list_files` has already done it for the rest).
- **First page load:** at start the server prepares what a page asks for first (`warm_up`, a background thread beside
  `build_index`): the first `/events`, the archived previews, their `.md` labels and the "All files" walk. A page that loads
  during it still works, it only waits longer. What several requests need at once is worked out once (`_vault_scan`, `_pf_walk`,
  `_recent_lock`: the others wait for that answer), and the first token count starts 8 s later (`USAGE_FIRST`).
- **The last file list** (`isaya_terminal/lastfiles.py`): `CACHE\lastfiles.json` holds the "All files" rows and the newest row of each
  session preview (`save_last`: after `warm_up`, after a walk at most once a minute, and at the stop). `load_last` reads it before the
  first request and drops what would not be listed today (gone, in the vault, a folder that may not be walked). `/projectfiles` answers it
  with `last: true` and the page asks again; `/last-previews` fills Previews until the first poll. `viewable()` checks each file again
  as always. The page asks for the archived previews and the deleted files only after its first poll, so pictures get a free connection.
- Databases (`isaya_core.walk.OPEN_ONLY_EXT`: `.db`, `.sqlite`, `.sqlite3`, `.db3`) are listed at any size but are open-only: `VIEW_EXT` and
  `viewable()` leave them out, so `/file`, `/thumb` and `/pins` refuse them and the page never previews them (no `/file` or `/thumb` request).
  `viewable()` also reads a file's first 16 bytes (`is_database_bytes`, `DB_MAGIC`): a SQLite database or WAL under a viewable name
  (a hard link or renamed copy, `x.png`) is refused too, as is a file it cannot read. In "All files" the page (`renderRight()` in `3-panels.js`)
  shows a `.db` folder tile "Databases · n" beside the `.md` one (`dbOpen`, like `mdOpen`; the gallery key includes both). It opens a
  list: one row per database (name, project, time) whose row or iSaya-db button calls `openApp("isaya-db", pid)`, with the `pid` the server listed.
  The "DB" type chip leaves just the Databases tile; the meta line adds "· n db"; the search box matches database names. Their
  sidecars (`-wal`, `-shm`, `-journal`) are never listed.
- Harness data (transcripts, sessions, memory) is never written. Harness config changes only through `isaya.py install` / `uninstall`; one exception: the app's own `/isaya-cheatsheet` skill, after the person's yes (decision 0022).
- Mod switches are queued and written only while no session is mid-turn (atomic replace + backup, by the provider).
- The vault is refused inside the app folder, a git working tree or OneDrive, so history cannot leak into git or a cloud folder.
- `POST /apps/open` (token, Host and Origin rules as above) starts another iSaya app's `run.py`: `sys.executable` with a list of
  arguments, never a shell, detached (no console window), not waited for. A file is named by its preview id, never by a path;
  the server looks the id up among the files it lists itself (session previews, "All files") and opens only a file of a type
  that app opens (`APPS[...]["opens"]`) that `listed_openable()` allows: `viewable()`, or for a database the same listed /
  not-in-the-vault / exists checks without the type rule (so never the vault). The path is resolved and absolute, so it never
  starts with `-`, and it is one list item. Anything else is a 404 and nothing starts.

## Other iSaya apps

The ring's app buttons and the "Open in iSaya md" icon on `.md` rows in Previews start another iSaya app. `APPS` in `server.py`
lists them: iSaya md (opens `.md`) and iSaya db (opens databases, `isaya_core.walk.OPEN_ONLY_EXT`). Each entry has a `folder`, the app's id
in isaya-core's places (`iSaya-md`, `iSaya-db`: its folder, env var and `device.json` key), and a `name`, what the dashboard shows
(`iSaya md`, `iSaya db`: the space rule for display names). Each app is a repo with a `run.py` that finds or starts its own server and window and reuses a
window that is open; the Terminal only runs it: `run.py` to open the app, `run.py --open <file>` to open a file. Nothing is imported.

- **Where:** isaya-core's `places.app_folder(folder)`: `$ISAYA_MD_REPO`, else `apps` in isaya-core's `device.json`, else
  `<repo>\Apps\iSaya-md`, its sibling in the iSaya-Suite repo (iSaya-db: `$ISAYA_DB_REPO`, `iSaya-db`). `DATA\local.json` is not read for this.
  `GET /apps` answers `{apps: [{id, name, found}]}`; `found` = its `run.py` exists.
- **Source label:** every `.md` row in Previews (session previews and "All files") carries `src: {project, where}`, worked out on the
  server (`isaya_core.labels`: `where` is `ws`, `repo` or `folder`, the same rule as iSaya-md) and shown as a small label
  `<project> ws|repo|folder`. A row outside every project root has none. Looking a path up on disk is
  slow, so each root is looked up once (`labels.finder`), each file's label is worked out once (`with_source`, `_src`) and kept until the project folders or
  the workspaces folder change; a restart works them out again.
- **Preview id (`pid`):** the server adds `pid` to every preview event (`_fix`) and every "All files" row: the first 16 hex of the
  sha256 of the resolved, case-folded path, the same recipe as iSaya-md's file ids. `preview_path(pid)` turns it back into a path.
- **`POST /apps/open {"app": "isaya-md" | "isaya-db"[, "id": pid]}`:** 400 unknown app, 404 a file that is not a listed file of
  a type that app opens, 409 the repo
  is not there (with a sentence the page shows), 500 the start failed, 200 started. What `run.py` prints when it stops early
  (no browser, port taken) goes to the health list.
- **Ring switch** (`tRing` in the top bar, `4-engine.js`): flips the ring between the tool counts and one button per app.
  The icon is lit while the apps show; the choice is kept in `localStorage` (`isaya-ring`). An app whose repo is missing is dimmed and says so.

## The page

`index.html` (markup) + `static/` parts loaded in order into one global scope: `1-data.js` (data; declares the design registry `DESIGNS`),
`2-designs.js` (every design: Orb, 3D Space, Matrix; each registers itself in `DESIGNS`), `3-panels.js` (side panels, group picker), `4-engine.js` (render loop, zoom, morphs, music), `5-ui.js` (UI wiring),
`6-tools.js` (usage, pins, Later, the `.md` comment counts), `7-board.js` (board, skill flows, health, disk), `8-settings.js` (the settings window, where a new choice gets its row, and the questions asked once; decision 0026), and one ES module, `md-comments.js` (iSaya-md's comments in `.md` previews, imported on demand). Design system: [DESIGN.md](DESIGN.md).

Preview dialog (`#dlg`): a flex column, the header (title, tools, Close) keeps its height and `#dlgBody` takes the rest, so the
dialog itself never scrolls. (It used to be header + a 100 % body: the dialog could scroll, and a wheel at the end of a short
`.md` pushed the header with Close out of sight; a long unbroken file name could push Close past the edge. Long names now end in "…".)

Later inbox (isaya-core's `notes`, in the shared `Data\` folder: `later.json`; `server.py` calls it directly): ✕ and Clear done are saved on the server at once; the removed notes go on an undo stack
(`later-undo.json` beside it, newest 20). `POST /later {"action": "restore"}` puts the newest removal back at its old place, so Undo
works after a reload too. `GET`/`POST /later` answer `{items, undo: {n, last}}`. Other apps (iSaya-md) use the same core module and file (see "Shared with other iSaya apps").

Frame pacing (`pace()` in `4-engine.js`): the render loop draws on every refresh of the screen the window is on (60, 120, 144 Hz…).
It measures the time between animation frames; when refreshes are missed it first lowers the canvas resolution in steps (`RES_STEPS`, down to 62 % of full sharpness),
and only when that cannot help (the picture's JavaScript is too slow) or is used up, and the misses last at least `HALF_AFTER` (3 s), it draws at a steady half rate;
a short burst (the GPU busy for a moment) never halves the rate. After a clean stretch (`UP_WAIT`, 3 s at first) it climbs back.
A climb is judged after its first 30 frames; one that fails (within `TRY_SPAN`) goes straight back, so a failed try costs about half a second,
and makes the next wait `TRY_GROW` (3) times longer, up to 2 minutes: a machine that cannot do more in this situation stops trying.
The wait is short again when a climb holds, the window gets clearly smaller (area below 80 %), or it moves to another screen (refresh time or
`devicePixelRatio` changes); a reload starts afresh. Design changes do not reset it, so a journey does not bring the tries back. Full sharpness is the screen's own `devicePixelRatio` (at most 2).

The file dots come from `scan_vault`: every edited file that still exists on disk, newest first. A file's project is its first editor's session,
looked up in all events including the archive; this lookup never registers a project and does not change the Sessions tab. File dots shrink when there are more than 300 files.
The sphere has `N` = 2400 seats and the seat search in `buildNodes` never ends without a free one, so the page cuts the oldest files to fit and the status bar says how many are not shown.

## Shared with other iSaya apps

Other iSaya apps no longer import this folder's modules: what they shared moved to isaya-core (decision 0013), and apps meet only
there and in the data formats it describes. What stays here, read by others as data only: `design.json` (see below).

- **The "All files" rules** live in isaya-core (`isaya_core.walk`: `walkable`, `project_roots`, `list_files`, `list_kinds`, taking
  `paths.FOLDERS`); the Terminal's `walk.py` is gone. The server adds only what is the dashboard's own: its cache, the
  `previews/<project>` inbox and the input-image filter. Decision record: `docs/decisions/0008-shared-walk-rules.md`.
- **`design_state.py`: publishing the live design state.** The design, its 7 tokens and background, the colour scheme, the next morph
  and, with a design journey, the whole journey (`static/journey.js` is its clock, the same arithmetic as `isaya_core.design.position`;
  its start moves only on a change by the user; decision 0020).
  The page publishes a schedule with `POST /design` when something changes (`publishDesign` in `4-engine.js`, nothing per frame);
  the server keeps it, saves it to `DATA/design.json` (only writer) and works out progress and mixed tokens from the clock at each
  `GET /design`. So following works while the Terminal's window is hidden and its render loop is asleep. Checking, mixing and
  reading the state live in isaya-core (`isaya_core.design`: `validate`, `current`, `load`, `read(path=...)`); `design_state.py`
  keeps only `path()`, the Terminal's `design.json`. The server sends no CORS headers: an app's page asks that app's own server.
  Contract: [docs/design-state.md](docs/design-state.md). Decision record: `docs/decisions/0009-design-state-is-a-schedule.md`.
- **The person's name for the apps** ("Nova Terminal") lives in isaya-core (`isaya_core.displayname`, its decision 0005, format `formats/profile.md`). `GET /` fills it into the title and the header, and sets `isaya-ask-name` to `1` while nobody has answered: the page then opens its Welcome popup (`openName`, `7-board.js`). `POST /name {name}` saves it (`""` keeps iSaya): 400 with a sentence when it cannot be a name, 503 when it cannot be saved.
- **The quick look**: four cards in a popup (`TOUR`, `openTour`, `7-board.js`) on the first start, after the name, and from the ⓘ button. Seen once (`localStorage`, `isaya-tour`, per app window) it never opens by itself again. Each card outlines the part it talks about (`tourLit`). The first card also explains the design that is showing (`VARD.about`).
- **Words for any agent:** the page says "your agent", never a harness's name, except where the name is the fact (an example, `/note`, the source of a group). `tests/test_first_start.py` holds that.
- **The Later inbox** lives in isaya-core (`isaya_core.notes`, format `formats/later.md`) in the shared `Data\` folder. Three writers in
  separate processes: this server, the `/note` skill (`python -m isaya_core.notes add "text" [project]` with `PYTHONPATH` = the core's
  folder, which `isaya.py install` writes into the skill as `{{ISAYA_CORE}}`; it prints a line and exits 1 when it could not save) and
  iSaya-md (parks and ticks ideas). `project` is stored as a device-neutral key (isaya-core `formats/keys.md`) and handed to this app as
  the local folder, so the panel's folders and "Copy for agent" are unchanged. The save rules (an OS lock on `later.lock`, a
  fresh read under it, a whole write under a temp name of its own, `StoreError` and a 503 with its text, a broken file kept aside as
  `<name>.broken-<time>.json`) are the core's (`isaya_core.store`). Moves to a new place or format run with `python -m isaya_core migrate`;
  until then every call refuses and says so (`later.json` format 0 too).
- **iSaya-md's comments, read only** (decision 0014). isaya-core's `comments.json` (`isaya_core.comments.Reader`: no lock, nothing
  created, renamed or written; shown also without iSaya-md). `GET /md/counts` gives `{pid: {n, needs}}` for listed `.md` files with
  unfinished comments (open, sent, to review, needs you): the `💬 n` pill on `.md` rows, yellow when one needs you. `GET /md/comments?id=<pid>`
  gives `{pins, why}` of one listed, viewable `.md` file (404 otherwise), only the fields the page shows. Comments are looked up by the
  `path_key` of their path and of its resolved form (the few commented paths are resolved, never the listed ones). The page module
  `static/md-comments.js` (an ES module, imported when a `.md` preview opens) splits the text with the core's parser
  (`/core/isaya-blocks.js`), draws each block with `mdToHtml` inside `<div class="mdb" data-block="N">` (comment and reference blocks
  show nothing), places the comments with the core's comment logic (the same blocks as in iSaya-md), and draws iSaya-md's marks
  (`📍n` in the left margin, its state colours), its card on click and a list of detached comments above the text. Without the core's
  bundle the whole file is drawn as before and the comments are listed unplaced. Answering, changing or ticking happens in iSaya-md: "Open in iSaya md" is in the tool line of every `.md` preview.
- **`notes.py`: preview pins.** `pins.json` stays in this app's `DATA`, under an OS lock on `pins.lock`, written whole through
  `isaya_core.store`, keyed by `isaya_core.ids.path_key`. A save that fails raises `StoreError`; the server answers 503 with its text.

## The `/core/` route and fonts

`GET`/`HEAD /core/<file>` serves isaya-core's own `web` folder through `isaya_core.webfiles.read`: `tokens.css` and the font files
(.css, .woff2 and .js only; anything else is 404), and `isaya-blocks.js`, the core's Markdown block parser that `.md` previews use. `index.html` links `/core/tokens.css`. The Terminal does not use Google Fonts any more:
fonts and tokens come from the core, so the page works offline, and the four families it never used are gone.

## The app icon

`icon.svg` in the repo root is the Terminal's icon (the hexagon family, ecosystem decision 0008): `GET /icon.svg` sends exactly that file.
`index.html` uses it as the favicon (which also gives the app window and the taskbar their icon) and as the header logo (`.logo`), in every design and in its own fixed colours.

## Adding a harness

1. Push side: an adapter that writes v0 events (`events.append()` from Python, or append the same JSON lines from any language).
2. Ask side (optional): a provider class with `NullProvider`'s methods and the capabilities it really has; register it in `providers.load()`.
3. Vault (optional): `sweep_vault` and `parse_transcript` for the `vault` capability.
4. Setup (optional): an installer like `adapters/claude_code/install.py`.
5. Tests with recorded payloads, like `tests/test_events.py`.

## Tests

`uv run --no-project --python 3.11 --with pytest pytest tests -q` (server routes and security, event format, adapters, installer,
providers, paths, vault copier, search, forget, grouping, Projects panel, walk rules, design state, backup).
`tests/conftest.py` isolates every folder in one temp root: tests never touch real harness data, app data or a vault.
Fixtures are synthetic (no real paths or ids); the vault tests share helpers in `tests/vault_helpers.py`.

## Agents

`AGENTS.md` holds the rules for coding agents (tests, read-first list, what an agent would get wrong); `CLAUDE.md` only
contains `@AGENTS.md`, so Claude Code reads the same file. `docs/decisions/` holds one record per accepted decision
(numbered, never edited; a new record supersedes an old one). The current work state (`STATUS.md`) lives in the
maintainer's workspace, outside the repo; `.gitignore` lists it only as a safety net.

## Maintainer notes

This repo holds only finished features. Drafts, retired designs and detailed UI notes (per-design details, performance
measurements, history) live in the maintainer's private workshop folder, not in the repo. Update this file when the architecture changes.
