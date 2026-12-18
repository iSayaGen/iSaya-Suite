# 0002: Read-only SQLite access

Status: accepted
Date: 2026-11-25

## Context
iSaya-db shows SQLite files that another app may be writing at the same moment. It must never
write to such a file, never leave a new file next to it (with the one exception
the user chose, see the guard in rule 3), and never hold a lock longer than one read.
The user asked to do what established tools do, so we checked three tools' source code and
tested what Python's `sqlite3` really does.

Tested on: Python 3.11.15 with its bundled SQLite 3.53.1, Windows 11, NTFS. Every claim below has an
id in brackets. `tools/probe_readonly.py` rebuilds each one on temp databases. It prints
PASS/FAIL/SKIP and exits 1 on any FAIL. On the test machine all 48 claims passed. Numbers come from
those runs and vary a little between runs.

### How other tools do it
Sources were checked on 2026-11-25 on each project's default branch.

| Tool | Library | Read-only open | Connection life | Busy timeout | WAL, locks, extra files | Change detection | Source |
|---|---|---|---|---|---|---|---|
| DB Browser for SQLite | SQLite C API | `sqlite3_open_v2(..., SQLITE_OPEN_READONLY)` for "Open Read-Only", also when the file or its folder is not writable | One handle stays open until the file is closed | None set, so a lock fails at once with SQLITE_BUSY | No special handling. It only warns about WAL files inside WSL | Optional: a file watcher on the main file only (setting `db/watcher`, off by default) | [sqlitedb.cpp](https://github.com/sqlitebrowser/sqlitebrowser/blob/master/src/sqlitedb.cpp), [MainWindow.cpp](https://github.com/sqlitebrowser/sqlitebrowser/blob/master/src/MainWindow.cpp), [Settings.cpp](https://github.com/sqlitebrowser/sqlitebrowser/blob/master/src/Settings.cpp) |
| DBeaver | sqlite-jdbc (Xerial) | A "read-only connection" sets driver property `open_mode=1` (SQLITE_OPEN_READONLY); the driver adds the URI flag | Embedded DB connections stay open ("Close idle connection is always ignored") | Driver default `busy_timeout` 3000 ms | No special handling in the SQLite plugin | None found | [SQLiteDataSource.java](https://github.com/dbeaver/dbeaver/blob/devel/plugins/org.jkiss.dbeaver.ext.sqlite/src/org/jkiss/dbeaver/ext/sqlite/model/SQLiteDataSource.java), [SQLiteConfig.java](https://github.com/xerial/sqlite-jdbc/blob/master/src/main/java/org/sqlite/SQLiteConfig.java), [Connection types](https://dbeaver.com/docs/dbeaver/Connection-Types/) |
| Beekeeper Studio | better-sqlite3 | **Not at the SQLite level.** `new Database(path)` without `readonly` opens read-write. Its read-only mode is an app-level check that classifies each SQL statement and refuses writes | Opens and closes a connection for every query (a code comment says SQLite has no connection pool) | better-sqlite3 default 5000 ms | No special handling | None found | [sqlite.ts](https://github.com/beekeeper-studio/beekeeper-studio/blob/master/apps/studio/src/lib/db/clients/sqlite.ts), [BasicDatabaseClient.ts](https://github.com/beekeeper-studio/beekeeper-studio/blob/master/apps/studio/src/lib/db/clients/BasicDatabaseClient.ts), [better-sqlite3 API](https://github.com/WiseLibs/better-sqlite3/blob/master/docs/api.md) |

Inference, not observed in the tools themselves: DB Browser and DBeaver open WAL databases with
SQLITE_OPEN_READONLY. If the owning app is closed, they will create `-wal` and `-shm` next to the
file and leave them there, because that is what SQLite does for such a reader
[R3.wal.clean_db_leaves_files].

SQLite references: [WAL](https://www.sqlite.org/wal.html) (read-only databases, checkpoint
starvation, persistence of the WAL file) and [URI filenames](https://www.sqlite.org/uri.html)
(`mode`, `immutable`, `nolock`, authority).

## Decision
Every read follows the same steps, with no state kept between reads:

1. Check the header: the first 16 bytes are `SQLite format 3\0`, read with a plain file read
   (else `not_sqlite`; a missing file is `gone`).
2. Open `mode=ro` with the recipe below.
3. Read every row of the call's bounded queries (one snapshot with `BEGIN ... COMMIT` when a call
   needs several).
4. Close.

SQLite creates a file in one case only: `-wal` and `-shm` for a WAL database whose app is closed
(the guard in rule 3, chosen by the user). Every other case creates no file. `immutable=1` is never
used on a live file.

### Rule 1: open, read, close per request
- No connection or cursor survives a request. Close with `contextlib.closing` or `try/finally`.
  `with sqlite3.connect(...)` only commits and does not close [R1.with_does_not_close].
- Rows are read in full with `fetchall()` before closing. On a rollback-journal database, a
  half-read cursor keeps its lock [R3.rb.open_cursor_blocks_writer].
- Cost on a 100k-row, 7.7 MB file, reading 100 rows by key: rollback median 0.5 ms (p95 0.7 ms);
  WAL with the owner open 0.8 ms (p95 1.0 ms). A kept connection takes 0.1 ms [R1.reopen_cost].
- Why not keep a connection, as DB Browser and DBeaver do? On Windows an open SQLite handle stops
  the owner from deleting or replacing its file: `os.remove` gives WinError 32 and `os.replace`
  gives WinError 5 [R1.open_handle_blocks_replace]. Beekeeper opens per query, and this rule
  follows it.

### Rule 2: time limit, row limit, busy timeout
- Deadline: 2.0 s per read. A progress handler checks it every 1000 VM steps and stops the read
  with SQLITE_INTERRUPT. A 300 ms deadline stopped after 305 to 309 ms [R2.deadline]. The cost is
  within noise (13.0 vs 14.2 ms on a 100k-row scan) [R2.progress_overhead].
- The adapter applies the deadline per method call and measures it with `time.perf_counter`:
  like `time.monotonic` it never goes back, but on Windows `monotonic` ticks in 15.6 ms steps,
  which makes short limits unreliable. `COUNT(*)` on a table runs as one b-tree count step, which
  the progress handler cannot stop. So the adapter counts a table with
  `SELECT count(*) FROM (SELECT 1 FROM t LIMIT -1)`: the `LIMIT` keeps SQLite from flattening it
  back into that step, the rows are stepped through, and the deadline stops the count like any
  other read (100k rows: about 6 ms; a tiny limit stopped within 2 ms of it).
- Busy timeout: `timeout=1.0` (1000 ms). On Windows the real wait is longer because of sleep
  granularity. 1000 ms waited 1.47 to 1.57 s, and 250 ms waited about 0.6 s [R2.busy_actual].
- The deadline does not run while SQLite waits on a lock. The worst case per read is the busy wait
  plus the deadline: up to about 1.8 s (1.77 s seen once) plus 2.0 s [R2.busy_wait_outside_deadline].
- Why these numbers: on a rollback-journal database our read blocks a writer for as long as the
  read runs. A 2 s deadline stays below the shortest common writer default found: sqlite-jdbc
  3 s, Python 5 s, better-sqlite3 5 s. Writers with those defaults wait instead of failing. A
  writer with no busy timeout fails on any overlap, however short. The SQLite C default is 0, and
  DB Browser sets none [R3.rb.open_cursor_blocks_writer].
- Row limit: every query the adapter runs has a `LIMIT`, with a hard maximum held as an adapter
  constant. The value belongs to the adapter and UI brief. As built: `MAX_LIMIT` (1000) per page,
  100 000 for catalogue and pragma lists. Counts return one row; `row_count` on a view or virtual
  table reads its rows in batches without keeping them, bounded by the deadline instead.

### Rule 3: journal modes
Rollback journal:
- During a read, the reader holds a SHARED lock. A writer with timeout 0 fails at once with
  SQLITE_BUSY "database is locked" [R3.rb.open_cursor_blocks_writer].
- A writer with a busy timeout waits exactly as long as the read. A 500 ms read gave a 517 to
  539 ms wait [R3.rb.writer_waits_for_reader]. The longest block is therefore the deadline.
- Reads while the owner writes leave the folder listing, `mtime_ns` and size unchanged
  [R3.rb.reads_leave_nothing].
- A folder without create permission is fine [R3.rb.readonly_folder].
- Owner crashed mid-transaction (hot journal): the read fails with `SQLITE_READONLY_ROLLBACK` and
  touches no file. The next read-write open by the owner repairs it [R3.rb.hot_journal].

WAL:
- Owner has the database open: reads see every commit, add no file and leave the main file as it
  was [R3.wal.owner_open_no_new_files].
- A reader never blocks a writer [R3.wal.reader_does_not_block_writer].
- An open read stops a checkpoint at its snapshot: PASSIVE (busy, log, done) = (0, 51, 1), and
  TRUNCATE reports busy. After the read closes, TRUNCATE completes
  [R3.wal.reader_holds_back_checkpoint]. Short reads keep this short.
- **No other connection open, so no `-wal`/`-shm` present.** A `mode=ro` reader creates
  `-wal` (0 B) and `-shm` (32 KiB) on its first SQL. Even `PRAGMA journal_mode` does this;
  connecting and setting `query_only`/`trusted_schema` do not. Both files **stay after close**,
  because a read-only connection cannot do the final checkpoint-and-delete
  [R3.wal.clean_db_leaves_files].
- If `-wal` exists but `-shm` does not, the reader creates `-shm` [R3.wal.shm_missing].
- In a folder without create permission, both of these cases fail with `SQLITE_CANTOPEN`
  [R3.wal.readonly_folder_clean, R3.wal.readonly_folder_wal_without_shm]. With the owner open,
  the same folder reads fine [R3.wal.readonly_folder_owner_open].
- No open flag prevents this creation except `immutable=1` (rule 4). `nolock=1` risks corruption
  (URI docs). Exclusive locking mode would lock the owner out (WAL docs section 8). Neither was
  probed, and both are rejected.
- Readers write read marks into `-shm`. This is part of the WAL protocol, not database content.

**Guard: chosen (c), as DB Browser and DBeaver.** A WAL database whose app is closed is opened
like any other: plain `mode=ro`, and SQLite creates `-wal` and `-shm` next to it, which stay after
close [R3.wal.clean_db_leaves_files]. The main file is never written. There is no
`wal_needs_files` refusal and no snapshot. In a folder without create permission this case fails
with SQLITE_CANTOPEN [R3.wal.readonly_folder_clean], which the adapter reports as `cantopen`.

Evidence for the alternative that was not chosen, (a) refuse: a plain read of header bytes 18-19
(2 means WAL) plus a check that `<db>-wal` and `<db>-shm` both exist refused a clean WAL database,
`-wal` without `-shm`, and a no-create folder with no change on disk [R5.guard.refuses], and let
rollback databases and WAL databases with their owner open through [R5.guard.allows].

Error codes. The sentences are what the adapter says; the UI may show them. Map errors by
`e.sqlite_errorname`, not by message text. No sentence contains the path.

| Code | When | Sentence |
|---|---|---|
| `not_sqlite` | the first 16 bytes are not the SQLite header (also a folder) | This file is not an SQLite database. |
| `gone` | the file is missing (also `SQLITE_CANTOPEN` or `SQLITE_IOERR` once it has disappeared); a closed source | The database file is no longer there. / This source is closed. |
| `locked` | `SQLITE_BUSY*` (and `SQLITE_LOCKED*`) after the busy timeout | Another app is writing to this database right now. Try again in a moment. |
| `timeout` | `SQLITE_INTERRUPT` from the deadline | This read took longer than 2 seconds and was stopped. (with the limit in use) |
| `needs_recovery` | `SQLITE_READONLY_ROLLBACK` (also `SQLITE_READONLY_RECOVERY`) | The app that writes this database stopped in the middle of a change. Open the database in that app once, then reload. |
| `cantopen` | `SQLITE_CANTOPEN*`, `SQLITE_READONLY_CANTINIT`, `SQLITE_READONLY_DIRECTORY`; `SQLITE_IOERR*` and an unreadable file get the second sentence | This database could not be opened. A WAL database whose app is closed needs two helper files (-wal, -shm) next to it, and this folder may not allow creating them. / This database file could not be read from the disk. |
| `corrupt` | `SQLITE_NOTADB`, `SQLITE_CORRUPT*` | This database file is damaged, so it cannot be read. |
| `refused` | a network path; a write SQLite refused (`SQLITE_READONLY`, `SQLITE_AUTH`, `SQLITE_PERM`); queries (not built yet) | Network paths are not opened. / This viewer only reads, and the database refused a change. / This source cannot run queries. |
| `bad_request` | any other SQLite error (for example a view whose table is missing) | SQLite could not read this table or view. |

### Rule 4: `immutable=1` and temp copies
- `immutable=1` is never used on a live file. On a live WAL file it ignores `-wal` and silently
  returns stale data: 100 rows instead of 105 [R4.immutable.misses_wal]. The URI docs warn of
  wrong results or SQLITE_CORRUPT if the file changes.
- A temp copy is not part of the default path and is not built. It would be the only way to show
  a WAL database whose app is closed without creating files next to it (option (b)). The recipe,
  should it ever be wanted:
  - Copy the bytes of the main file, plus `-wal` if present, into a private temp folder.
  - Accept the copy only if `(mtime_ns, size)` of both are equal before and after. Otherwise
    retry, up to 3 times, then `locked`.
  - Open the copy with the normal recipe. Any files SQLite makes land in the private folder, so
    `immutable` is not needed there either.
- Measured: 7.7 MB copied in 5 to 6.5 ms, first read 7.7 ms [R4.snapshot.clean_wal]. Frames in
  a leftover `-wal` are included [R4.snapshot.wal_frames]. A change during the copy is detected
  and retried [R4.snapshot.detects_change]. Larger files are expected to scale with disk speed;
  that is an extrapolation, not measured.
- The backup API cannot make this copy. It needs a `mode=ro` connection to the live file, which
  is exactly what creates the files. In the owner-open case it works (40 to 52 ms, complete
  [R4.copy.owner_open]), but there live reads need no copy. A plain byte copy in that case misses
  the `-wal` frames [R4.copy.owner_open].

### Rule 5: proof over a viewing session
A second process committed continuously while we read: 105 commits in rollback mode and 175 in WAL
mode. Neither side had an error. Then the owner stayed connected but idle, and we did 100 more
reads. The folder listing, the main file's `mtime_ns` and its size were unchanged [R5.session].

Honest list of where files can still appear or remain:
1. A WAL database whose app is closed (no `-wal`/`-shm`): SQLite creates both and they stay
   after close. Chosen (c); the main file is untouched [R3.wal.clean_db_leaves_files].
2. A WAL database with `-wal` but no `-shm` (crash leftovers): SQLite creates `-shm`
   [R3.wal.shm_missing]. With no guard there is no check-then-open race; the window measured for
   the guard [R5.guard.window] no longer matters.
3. The owner closes while our read is open. Its cleanup is skipped and its `-wal`/`-shm` stay
   until its next session, which removes them. The main file is untouched
   [R3.wal.owner_closes_during_read].
4. Readers write to an existing `-shm` (read marks).

### Rule 6: change detection
- Signature from `os.stat`, plus two small header fields read with a plain file read:
  - main file: `(mtime_ns, size, file change counter)`. The counter is bytes 24-27, raised by
    every rollback-mode commit.
  - `-wal`: `(mtime_ns, size, salts)`. The salts are bytes 16-23, renewed when the WAL restarts
    from the top.
  - A missing `-wal` and a 0-byte `-wal` both count as "none". `-shm` is left out.
- A WAL commit leaves the main file unchanged and grows `-wal` [R6.wal_commit_changes_wal_only]. A
  rollback commit changes `mtime_ns` and the counter [R6.rollback_commit_changes_main].
- `(mtime_ns, size)` alone can miss a commit. Quick in-place commits of the same size share an
  mtime: only 9 of 10 were told apart in one run, and 7 of 10 in a trial run. After a WAL restart
  the `-wal` size stays the same (4152 to 4152). The header fields told all of them apart
  [R6.same_tick_commits].
- An owner that opens without writing creates a 0-byte `-wal`. That, and our own reads, never
  change the signature [R6.empty_wal_ignored].
- A checkpoint changes the main file without changing content. That causes a harmless extra
  reload.
- The header reads here, and in the header check before every connect, open the file with a plain `open()`. On Windows that
  briefly holds a handle without delete sharing, the same effect that rule 1 avoids. It lasts
  microseconds per check instead of a whole session, so poll at a modest interval.
- `PRAGMA data_version` only works within one open connection: same connection 1 to 2, fresh
  connections 1 to 1 [R6.data_version_per_connection]. It is unusable with per-request
  connections.

### Rule 7: connect recipe
```python
p = Path(path).resolve()          # already through the path gate: a local drive
uri = p.as_uri() + "?mode=ro"
con = sqlite3.connect(uri, uri=True, timeout=1.0, isolation_level=None, check_same_thread=True)
try:
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA trusted_schema=OFF")
    con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    if hasattr(con, "enable_load_extension"):
        con.enable_load_extension(False)
    end = time.perf_counter() + 2.0   # perf_counter: see rule 2
    con.set_progress_handler(lambda: time.perf_counter() > end, 1000)
    rows = con.execute(sql_with_limit, params).fetchall()
finally:
    con.close()
```
- `as_uri()` encodes space, `#`, `%` and non-ASCII. It also leaves a literal `%20` intact, and
  `&`, `=`, `;` in names read fine [R7.uri.special_chars]. `?` cannot occur in Windows file names;
  the encoder still turns it into `%3F` [R7.uri.question_mark].
- No UNC branch: the path gate refuses `\\` and `//` paths before the adapter runs, and the
  adapter refuses them again (`refused`) before resolving, so a network path never reaches
  SQLite. The evidence stays for reference: `as_uri()` gives `file://server/...`, which SQLite
  rejects with "invalid uri authority"; `file://localhost/X$/...` fails with SQLITE_CANTOPEN; the
  `file:////server/share/...` form reads fine [R7.uri.unc_authority, R7.uri.unc_recipe].
- `isolation_level=None`: Python never sends BEGIN by itself. Explicit `BEGIN`/`COMMIT` around
  several SELECTs works when one snapshot is needed [R7.begin.snapshot].
- `check_same_thread=True` (the default) fits open, use and close inside one call.
- Writes fail with `SQLITE_READONLY` [R7.writes.rejected]. `query_only` alone blocks them too,
  as a second layer [R7.writes.query_only_alone].
- No pragma in the recipe writes. Neither does reading `journal_mode` or `data_version`
  [R7.pragmas.no_write]. `PRAGMA journal_mode=DELETE` fails with `SQLITE_IOERR_LOCK` and does not
  convert the file [R7.journal_mode_change.noop].
- `mode=ro` covers only the main file. ATTACH of a new name creates that file
  [R7.attach.creates_file_without_limit]. `VACUUM INTO` under `query_only` fails but still leaves
  an empty target file [R7.vacuum_into.query_only]. `SQLITE_LIMIT_ATTACHED=0` refuses both, and no
  file appears [R7.attach.blocked_by_limit].
- `load_extension()` is refused [R7.load_extension.off].

## Reasons and alternatives
- **Keep one connection** (DB Browser, DBeaver): 0.4 to 0.7 ms faster per read. But on Windows it
  blocks the owner from deleting or replacing its file, and a forgotten cursor keeps a lock.
  Rejected.
- **App-level read-only on a read-write connection** (Beekeeper): the file is opened read-write,
  and a read-write close can checkpoint into the main file. Rejected by the project rule that the
  app never writes.
- **Let SQLite create `-wal`/`-shm`** (what DB Browser and DBeaver effectively do): works for every
  WAL database, but leaves files next to it. Chosen by the user for WAL databases whose app is
  closed, option (c).
- **`immutable=1` on the live file**: stale or corrupt reads. **`nolock=1`**: corruption risk.
  **Exclusive locking mode**: locks the owner out. All rejected.
- **Snapshot copy as the default**: a silent fallback that shows stale data and copies private
  data to temp. Kept only as an explicit option.
- **`PRAGMA data_version`** for change detection: works per connection only.

## Consequences
- Good: the app never writes, never takes a lock longer than one bounded read, and leaves no
  file next to a database except the `-wal`/`-shm` cases in rule 5. Every refusal has a code.
- Bad: a WAL database whose app is closed gets `-wal` and `-shm` next to it, which stay after we
  close; in a folder without create permission it cannot be opened (`cantopen`). Reads cost about
  0.5 to 0.8 ms more than with a kept connection.
- Choice made: for a WAL database whose app is closed, (c) accept SQLite's helper files as DB
  Browser and DBeaver do. Not chosen: (a) refuse, (b) an explicit snapshot (still possible later).
- Rules out: kept connections or cursors, `immutable=1` on live files, ATTACH, VACUUM INTO,
  extension loading, and `PRAGMA data_version` for reloads.
- Tested on one Windows setup only. Re-run `tools/probe_readonly.py` after a Python or SQLite
  upgrade.
