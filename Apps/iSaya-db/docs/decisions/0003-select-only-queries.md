# 0003: SELECT-only queries

Status: accepted
Date: 2026-11-26

## Context
The query box lets the user type SQL against an opened SQLite file. Decision 0002 still holds:
the app never writes to, locks for long, or creates files next to a database. Typed SQL is the
widest input the app accepts, so one layer is not enough: each layer below must refuse a change
on its own, and a refusal must happen before SQLite opens any other file (ATTACH of a network
path would make Windows contact that machine).

Measured on SQLite 3.53 (Python 3.11, Windows) while designing the guard:
- The authorizer runs while a statement is compiled. `ATTACH 'x.db'` asks for `SQLITE_ATTACH`
  with the file name before anything is opened; the file is opened only when the statement runs.
  Plain `VACUUM` and `VACUUM INTO` also ask for `SQLITE_ATTACH`.
- `WITH x AS (...) DELETE ...` asks for `SQLITE_DELETE`. Schema changes ask first for a write
  (`SQLITE_INSERT`, `SQLITE_UPDATE`, `SQLITE_DELETE`) on `sqlite_master`.
- A denial comes back as a plain `SQLITE_ERROR` ("not authorized"), not `SQLITE_AUTH`.
- A pragma's table-valued function is read as table `pragma_<name>` (`SQLITE_READ`), then its
  own inner statement asks for `SQLITE_PRAGMA` with the name and argument.
  `pragma_journal_mode('delete')` fails before the `SQLITE_PRAGMA` step ("unknown database"),
  so only the `SQLITE_READ` step can refuse it.
- An FTS5 `MATCH` runs inner statements that ask for `SQLITE_PRAGMA data_version` and read the
  shadow tables.
- An unknown function fails with "no such function" before the authorizer is asked; the
  authorizer only ever sees registered names.
- `EXPLAIN ...` and a `REINDEX` with nothing to rebuild ask the authorizer nothing. Neither
  changes anything, and the shape check refuses both.
- Python's `execute` refuses a second statement after compiling the first and before running
  anything (`ProgrammingError` on 3.11).
- `printf` past the length limit gives NULL; `replace`, `group_concat` and `zeroblob` past it
  fail with `SQLITE_TOOBIG`.

## Decision
`SqliteSource.execute_readonly` runs one reading statement through four layers, each enough to
stop a change by itself:

1. **The read-only recipe of 0002**, unchanged: `mode=ro`, `query_only`, `trusted_schema=OFF`,
   `SQLITE_LIMIT_ATTACHED=0`, no extensions, one connection per call, closed before returning.
   No `BEGIN`: the single statement is its own snapshot.
2. **The authorizer allow-list** (`adapters/sqlite_query.py`, `Authorizer`). Allowed:
   `SQLITE_SELECT`, `SQLITE_RECURSIVE`, `SQLITE_READ` (except a `pragma_<name>` table whose name
   is not in the pragma list), `SQLITE_FUNCTION` for an explicit list of built-in names
   (lowercased; core scalar, aggregate, window, date and time, math, JSON, and the FTS
   helpers `match`, `bm25`, `highlight`, `snippet`, `matchinfo`, `offsets`), and `SQLITE_PRAGMA`
   for an explicit list of pragmas that only list (`table_info`, `table_xinfo`, `table_list`,
   `index_list`, `index_info`, `index_xinfo`, `foreign_key_list`, `collation_list`,
   `function_list`, `module_list`, `pragma_list`, `compile_options`, `data_version`). Everything
   else is denied, among them `ATTACH`, `DETACH`, every write and schema change, `TRANSACTION`,
   `SAVEPOINT`, `ANALYZE`, `REINDEX`, and the functions `load_extension`, `fts3_tokenizer`,
   `sqlite_log`, `optimize` (an FTS3 command that writes), `fts5*`, `rtree*`, `geopoly*` and any
   name not on the list. Each denial is recorded, so the answer is `refused` without reading
   SQLite's message.
3. **The shape check** (`check_shape`): after leading whitespace and comments, the first keyword
   is `SELECT`, `WITH` or `VALUES`; at most 100 000 characters; no NUL. A second statement is
   refused by Python's `execute`.
4. **Limits.** At most `limit` rows (default 500 in the API, at most 5000), read one at a time
   up to `limit + 1`, so `truncated` is exact (see the note of 2026-11-26 below). The 2 s deadline of 0002. A size guard: reading
   stops once the rows read so far pass 20 MB (text and blob length plus 16 bytes a cell; the
   row that passes the line is kept). `SQLITE_LIMIT_LENGTH` is 20 MB on this connection, so no
   single value can grow past it.

Answers: `refused` "Only reading queries are allowed: <words>." (the words name the action, a
pragma or a function name, never the SQL text or a path); `bad_request` with SQLite's own
message for syntax errors and unknown names (anything that looks like a file path cut out),
or a fixed sentence for two statements, `?` parameters or a value over the length limit;
`timeout` past the deadline (never a partial answer).

**Pragmas:** a pragma statement never runs (shape check). As table-valued functions only the
listing pragmas above run: they read the schema or the build and set nothing, whatever their
argument. `database_list` is left out because it holds the file's full path. `journal_mode`,
`user_version` and every pragma that can set something, or that is heavy (`integrity_check`),
is denied.

## Reasons and alternatives
- **The authorizer instead of parsing SQL.** SQLite's own compiler decides what a statement
  does, including CTEs that end in a write, views and FTS inner statements. A parser of our own
  would miss cases. The shape check is a cheap second layer, not the main one.
- **Allow-list, not deny-list,** for actions and functions: a new SQLite action code or function
  is refused until someone adds it on purpose.
- **Deny every pragma:** simpler, but FTS5 `MATCH` asks for `data_version` and would always
  fail; the listing pragmas are useful and provably read-only.
- **A raw-size guard instead of counting encoded JSON:** the adapter holds raw values, so raw
  size is what bounds memory; the API's encoder only shrinks long text and blobs.
- **A higher `SQLITE_LIMIT_LENGTH`:** the default (1 GB) lets one `zeroblob` or `replace` grow
  to a gigabyte inside a single step the deadline cannot stop.

## Consequences
- Good: four independent layers; no file is opened or created by ATTACH or VACUUM INTO, even
  with the recipe's ATTACH limit taken away (tested); refusals name the action, never the SQL.
- Bad: a stored value over 20 MB cannot be selected whole (`bad_request`; `length()` or
  `substr()` still work). A table whose rows are large stops early (about 20 MB per answer).
  A real table named `pragma_<something>` is refused as if it were a pragma function. Functions
  the build lacks stay on the list harmlessly ("no such function").
- Rules out: writes, ATTACH, VACUUM, transactions, extension loading, pragmas that set something,
  and functions not on the list, from the query box.
- Re-check the authorizer findings above after a Python or SQLite upgrade
  (`tests/test_sqlite_query.py` covers each).

## Note 2026-11-26: a cap on SQLite's memory
A review found one very wide row slipping past the 20 MB size guard, which counts a row only after
Python has copied it: `SELECT zeroblob(19000000), ...` 20 times used about 750 MB in 0.2 s
(a zeroblob grows only when it is fetched), and with SQLite's 2000 result columns one row could
need tens of GB. Rows were also fetched 64 at a time, so 64 rows of 5 MB were copied (about 320 MB)
before the guard looked at the first.

Compared: DB Browser for SQLite runs the query in `LIMIT/OFFSET` windows around the visible rows
and copies each value whole; its "symbol limit" only shortens the text it displays. DBeaver has
settings for the rows fetched in one batch, the "maximum LOB length to keep in memory" and a LOB
cache size. Python's `sqlite3` module has no such knob: it always copies a whole row. Neither tool
bounds one wide row in a way that carries over, so the lessons taken are fetching small (one row
at a time) and a hard cap.

Decided:
- `PRAGMA hard_heap_limit` 256 MB in the read-only recipe (`sqlite_access.HEAP_LIMIT_BYTES`). It
  is process-wide (browsing and every thread share it) and the pragma only lowers it. Past it
  SQLite fails with `SQLITE_NOMEM`, which Python raises as `MemoryError`; the query answers
  `bad_request` "This result is too large: ..." and the next query runs as usual. A browse past
  it answers `bad_request` too, not a server error.
- Rows are fetched one at a time, so the 20 MB guard sees each row before the next is copied.
  The look-ahead row that decides `truncated` may itself pass the cap. If it passes it while it
  is fetched (a zeroblob grows then), the rows read come back with `truncated` true. If it passes
  it while SQLite makes it (randomblob, printf), the whole answer is too large: Python 3.11 steps
  to the next row inside the fetch of the current one.

Measured (Python 3.11, SQLite 3.53, with the cap lowered to 64 MB in a child process as a scaled
stand-in): rows past the cap (zeroblob, randomblob, text; zeroblob in 2000 columns) answer in
about 0.01 to 0.15 s at a peak of about the cap (60 MB for 2000 columns). Python's copies sit
outside SQLite's heap, so a row just under the cap costs up to about 2 times its size (SQLite's
value and Python's copy), and with the look-ahead row up to about 3 times the cap. 512 MB was
measured first (about 1 to 1.5 GB at worst, and the review's zeroblob row of 20 times 19 MB still
came back at about 760 MB); the cap was lowered to 256 MB so the worst case stays at about 0.5 to
0.8 GB and that row is refused. Real blobs of a few MB and normal pages stay far below it.
64 rows of 5 MB now peak at about 30 MB instead of 320 MB.

Not covered: the deadline is not checked inside one row's straight-line code, so a row of many
expensive values that are not kept (`length(randomblob(19000000))` 120 times: about 4 to 5 s) still runs
past 2 s. Memory stays flat and other requests are answered meanwhile; the time is bounded only by
the query's length.
