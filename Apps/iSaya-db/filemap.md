# File map

- `AGENTS.md` — rules for agents working in this repo; touch when the rules change.
- `CLAUDE.md` — points Claude Code at `AGENTS.md`; do not edit.
- `ARCHITECTURE.md` — how the app is built; update when the architecture changes.
- `README.md` — what the app is, how to run it, the demo database, the read-only promise, how to test.
- `LICENSE.md` — licence text, copied from iSaya-md; do not edit.
- `icon.svg` — the app icon (hexagon family, ecosystem decision 0008); served as `/icon.svg`, the page's favicon. Text stays outlines.
- `icon.ico` — the same icon for the shortcuts, 16 to 256 px; made by the core's `tools/make_icons.py`, never edited by hand.
- `pyproject.toml` — Python package metadata and test settings.
- `.gitignore` — files git must never track.
- `.gitattributes` — keeps `isaya_db/core_boot.py` byte-identical to the core's copy (no line-ending conversion).
- `isaya_db/` — all Python code of the app.
- `isaya_db/__init__.py` — package docstring and version.
- `tools/` — helper scripts.
- `tools/probe_readonly.py` — the probe behind decision 0002: what SQLite really does on a read-only open, on temp databases it makes itself (not part of the app).
- `tools/make_demo_db.py` — builds the fictional demo database (all features and edge cases); stdlib only.
- `tools/demo_writer.py` — inserts rows into a demo database for live-reload tests; refuses any file without the marker table.
- `static/` — the page's files.
- `THIRD-PARTY.md` — bundled third-party material (the fonts and their licence).
- `tests/conftest.py` — test setup: repo root on sys.path.
- `tests/test_leaks.py` — fails on user paths and on words from `ISAYA_LEAK_WORDS`.
- `tests/test_demo_db.py` — tests for the demo generator and the demo writer.
- `docs/decisions/0000-template.md` — template for decision records.
- `isaya_db/source.py` — the source adapter contract: value types, `SourceError`, `Source` base class.
- `isaya_db/adapters/__init__.py` — adapter registry (`register`, `open_source`); importing it registers `fake` and `sqlite`.
- `isaya_db/adapters/fake.py` — in-memory fake adapter and its reference dataset `DEMO_DATA`.
- `tests/contract.py` — reusable contract suite every adapter must pass (not collected on its own).
- `tests/test_contract_fake.py` — runs the contract suite on the fake, plus registry and type tests.
- `docs/decisions/0001-source-adapter.md` — why the source adapter exists and how it works.
- `isaya_db/adapters/sqlite.py` — SQLite adapter `SqliteSource` (kind `sqlite`): listing, keys, FKs, counts, keyset paging, DDL, column statistics, SELECT-only queries.
- `isaya_db/adapters/sqlite_query.py` — the query guard of decision 0003: shape check, authorizer allow-list (actions, functions, pragmas), size limits, message cleaning.
- `docs/decisions/0003-select-only-queries.md` — how the query box runs only reading statements (four layers, pragma choice, limits).
- `isaya_db/adapters/sqlite_access.py` — the read-only recipe of decision 0002: path and header checks, connect (with the process-wide SQLite heap cap), deadline, error mapping, change token.
- `docs/decisions/0002-read-only-sqlite-access.md` — how SQLite files are read without writing (accepted; WAL choice (c)).
- `tests/test_sqlite_contract.py` — the contract suite on SQLite (sales tables in main), plus SQLite edge cases on temp files.
- `tests/test_sqlite_demo.py` — the SQLite adapter on the demo database: kinds, odd names, keys, FKs, FTS, view, blobs, walks, speed, timeout.
- `tests/test_sqlite_readonly.py` — decision 0002 ported from the probe: no writes, no new files, hot journal, ATTACH/VACUUM INTO, change token.
- `tests/test_sqlite_query.py` — decision 0003 on the adapter: what runs, every refusal, row cap, size guard, length limit, timeout, nothing changed on disk, and each layer on its own.
- `run.py` — entry point: `python run.py [--port N] [--open FILE] [--shortcut]` opens the window, `python run.py serve [--port N] [--stop-with-window]` runs the server alone.
- `local.example.json` — example of `local.json` in the data folder (only `port`; `terminal` is optional, see ARCHITECTURE.md).
- `isaya_db/settings.py` — data folder (`$ISAYA_DB_HOME`, else `%APPDATA%\iSaya-db`) and `local.json` (`port`, `terminal`; `$ISAYA_TERMINAL` wins); `load()` reads, `resolve(settings, core)` settles the Terminal folder as `local_terminal` through isaya-core; never raises, reasons name no path.
- `isaya_db/core_boot.py` — finds and loads isaya-core; a byte-for-byte copy of the core's master, never edited here.
- `isaya_db/corelink.py` — loads isaya-core for this app (message in a terminal, quiet reason when started detached).
- `isaya_db/design.py` — the design to show: the Terminal's live state (read through isaya-core) validated again, else the last good one, else the default (`default: true`); the default look is parsed from isaya-core's `web/tokens.css`.
- `docs/decisions/0004-follow-terminal-design.md` — why and how the app follows the Terminal's live design.
- `docs/decisions/0005-runs-on-isaya-core.md` — the app runs on isaya-core: folders, design and the shared web files come from it.
- `docs/decisions/0006-window-start-needs-the-core.md` — the window start needs the core (its shared launcher helpers); `run.py serve` still runs without it.
- `isaya_db/pathgate.py` — the path gate: spelling, drive type, links read on paper (targets checked before anything follows them), then the real path; one check for every path from outside.
- `isaya_db/app.py` — one running app: per-run token, heartbeat (tick, bye, ping), opened sources by id (an id from an earlier run is found again among the recent entries and re-opened through the gate), status, code fingerprint, recent files.
- `isaya_db/recent.py` — `recent.json` in the data folder: last 12 opened files, written whole with `os.replace`; handles and names for the page, never paths.
- `isaya_db/queries.py` — `queries.json` in the data folder: saved queries per source id (name, sql, ids from `secrets`), written whole with `os.replace`; a broken file is kept aside, an unreadable one fails the change.
- `isaya_db/server.py` — HTTP server on 127.0.0.1: guards, headers, CSP, token, body limits, routes (incl. recent files, `/api/hold` and `/api/quit`); `static_file(name, root=None)` is the page-file gate.
- `isaya_db/api.py` — the data routes `/api/s/<id>/...`: checks on what the page sends, calls to the source, JSON-safe values, CSV export.
- `isaya_db/launcher.py` — finds or starts the server (replaces one running older code), opens the one Chrome `--app` window where it was closed (`window.json`), hands `--open` over by id; the shared helpers are isaya-core's `launchkit` (`launcher.kit`).
- `isaya_db/runlog.py` — `server.log` (start, stop, error lines without messages) and `server.alive` in the data folder.
- `static/index.html` — the page: token `<meta>`, the three stylesheets, `js/main.js`, one empty `.shell` that main.js fills.
- `static/css/theme.css` — iSaya theme tokens (the only colour literals), base, shared button, input and tag styles.
- `static/css/shell.css` — top bar, path message, status pulse, change banner, Recent popover and list, three columns, table list (with its unfolded columns), tab bar, state cards, View popover, narrow layout.
- `static/css/grid.css` — the rows tab: headings, filter row, cells, FK pills, pager.
- `static/css/diagram.css` — the Diagram tab: cards, lines, minimap, tools.
- `static/css/panel.css` — the right column's tabs, the Row panel, "referenced by", the Table and Column tabs (lines, stat tiles, "Most common"), filter chips and their popover, the "Copied" note.
- `static/js/design.js` — follows the Terminal's design: polls `/api/design` once a second from page load, tokens on `:root`, background on `#bgNow`/`#bgNext`, 400 ms morph steps, reduced motion, default keeps the page's own look.
- `static/js/design_math.js` — the design's pure maths: smoothstep, progress, colour mix, blend from the answer's mixed tokens, `look()`.
- `static/js/api.js` — fetch wrapper that adds the token header; `renewToken()` after a server restart.
- `static/js/main.js` — boot: frame, tab and panel registries (right column: tabs Row, Column, Table), opening sources, routes, heartbeat (tick once a second, bye with the window's place on `pagehide`).
- `static/js/state.js` — shared state and the event bus.
- `static/js/router.js` — the `#/s/<id>/<schema>/<table>?...` address: parse, href, push, replace, back.
- `static/js/dom.js` — safe element helper `el`, `stateCard`, `debounce`; no markup parsing anywhere.
- `static/js/format.js` — cell rendering (NULL, EMPTY, BLOB, +N, unix dates), counts, sizes, error sentences.
- `static/js/tables.js` — the left table list with groups, find box and lazy counts; click / double click / Enter / Alt+click / drag rules, keyboard moves, and the `▸` unfold of a table's columns.
- `static/js/grid.js` — the rows tab: headings (name opens the Column tab, small box sorts), column mark, filter row, search, keyset paging, selection, states; `parseFilter`.
- `static/js/viewmenu.js` — the View popover (`Filters: Row or Chips`, `On change: Auto-refresh or Ask`, `Relation ends: Crow's foot or 1/N`).
- `static/js/reload.js` — watches the change token every 2 s; Auto-refresh in place (status, pulse, Pause) or the Ask banner.
- `static/js/recent.js` — the `Recent ▾` popover and the recent list of the "nothing open" state.
- `static/js/query.js` — the query box: editor over a highlight layer, Run, results, history, saved queries, tab or drawer placement, the suggestion drop-down, Alt+click insert of names.
- `static/js/suggest.js` — pure suggestion logic for the editor: context (after FROM / JOIN, after a table name = clause words only, after `x.`, else columns, functions and keywords; two-word keywords as one item), the suggested `FUNCTIONS` list (a subset of the server's allow-list), alias map, matching, ranking, quoting; no DOM.
- `static/js/sqlhl.js` — pure SQL text helpers: tokenizer for the highlighter, quoting a name, history list, one-line text, time words.
- `static/css/query.css` — the query box, drawer, suggestion list, popovers and undo bar (tokens only).
- `static/js/diagram.js` — the Diagram tab: cards (link tag, column tint), lines with relation ends and a hover tooltip, pan, zoom, move, fold, minimap, selection; `install(hooks)`, `loadSchema(source)`.
- `static/js/diagram_layout.js` — the diagram's pure math: card sizes, ranked and compact layout, elbow routes (with the edge of each end), fit and zoom, relation kinds, link tables, a table's neighbours.
- `static/js/rowpanel.js` — the Row panel: values, long text, blob hex, "referenced by" with lazy counts, Copy JSON; also a clicked query result row.
- `static/js/colpanel.js` — the Column tab: type, null, default, index, keys, value tiles and "Most common" from `/colstats`, Filter: not null, Sort.
- `static/js/tablepanel.js` — the Table tab: columns, points to / pointed at by with the kind of each link, indexes, Open rows, Copy CREATE.
- `static/js/relations.js` — cached `/table` answer, filters for a jump, FK click-through (`fk:follow` opens the target and selects its first row).
- `static/js/copy.js` — copy a cell, a row, the rows on screen (Copy CSV) or all matching rows (Copy all); the "Copied" note; pure CSV/JSON helpers.
- `static/js/chips.js` — filter chips with the `+ filter` popover (`state.filterUI.chips`), including `starts with`.
- `tests/test_settings.py` — data folder, port, broken files, reasons without paths.
- `tests/test_pathgate.py` — table of refused spellings (disk never touched), allowed tricky names, link and drive checks.
- `tests/test_icon.py` — `/icon.svg` sends the repo's icon, and the page uses it as favicon.
- `tests/test_server.py` — every guard, headers on errors, token, the routes (recent files, quit), an old source id found again among the recent files, no path in any answer.
- `tests/test_recent.py` — recent.json: order, cap, broken file, whole writes, failed writes, two writers, handles, `missing`.
- `tests/test_queries.py` — saved queries: store (save, list, rename, delete, undo-recreate, limits, broken file kept aside, unreadable file, failed write, sources apart) and routes (guards, 400/404/503, no path).
- `tests/test_api_diagram.py` — `GET /diagram` on the demo and wide demo: shape, nullable, unique sets, kinds, FKs match `/table`, 404, token, no path.
- `tests/test_api.py` — the data routes on a demo database: every route, check and error code, the encoder, export cap, no path in any answer.
- `tests/test_api_query.py` — `POST /query` on the demo: answer shape, encoder, limits, body checks, 422/400/504, the larger body limit of this route only, token, no SQL or path in refusals.
- `tests/test_api_details.py` — `GET /ddl` and `POST /colstats` on the demo: shapes, ties, blobs, cut text, checks, out of time, every statistics query stoppable, no path.
- `tests/test_launcher.py` — probe, start, one window to the front, a server running older code replaced, messages for a shortcut, `--open` by id, refused paths stop before anything starts.
- `tests/test_page_static.py` — the page's files: no markup parsing in js, no colour literal outside the theme tokens, references resolve, no external URLs, content types of css, fonts and js.
- `tests/test_page_static_t9.py` — copy and chip helpers under Node (CSV formula guard, quoting, blobs, cut text, JSON values, chip words, `^` starts with); skipped without Node.
- `tests/test_page_static_query.py` — `sqlhl.js` under Node (tokenizer, quoting, history, time words) and the wiring of the query box; skipped without Node.
- `tests/test_suggest_functions.py` — every function suggest.js offers is in `sqlite_query.FUNCTIONS`; skipped without Node.
- `tests/test_page_static_suggest.py` — `suggest.js` under Node (contexts, keywords and functions, aliases, ranking, quoting, no hint in strings and comments) and the wiring of suggestions, the click rules and the tab name; skipped without Node.
- `tests/test_page_static_relations.py` — relation kinds, link tables, neighbour words and line-end sides under Node; skipped without Node.
- `tests/test_design.py` — the design read through the core (live, else the Terminal's data folder, missing = default), design validation (bad values refused, last good kept), `/api/design` and its guards, `/api/status` without paths.
- `tests/test_page_static_design.py` — the morph maths of `design_math.js` under Node (skipped without Node) and the wiring (poll, layers under the frame, start at page load).
- `tests/test_core_env.py` — isaya-core's folders point inside this run's temp root, never at real data.
- `tests/test_core_route.py` — the `/core/` route serves `tokens.css` and the fonts, nothing else, behind the usual guards; the page-file gate (`static_file`) accepts and refuses the same names as the core's `webfiles.read`.
- `tests/test_runlog.py` — the run log's lines, rotation, and `run.py serve` wiring.
- `filemap.md` — this file.

## Contracts

| module | exports | events |
|---|---|---|
| isaya_db (package) | `__version__` | — |
| tools/make_demo_db.py | `make_demo(path, *, wide=False, wal=False, rows=100_000) -> Path` (raises FileExistsError on a non-demo file) | — |
| isaya_db.source | `MAX_LIMIT`, `MAX_QUERY_LIMIT`, `ERROR_CODES` (`not_sqlite`, `locked`, `timeout`, `gone`, `refused`, `corrupt`, `bad_request`, `needs_recovery`, `cantopen`), `SourceError`, `SourceRef`, `TableId`, `Table`, `Column`, `ForeignKey`, `Index`, `Count`, `Page` (`truncated` for queries), `ColumnStats`, `STAT_PARTS`, `Direction`, `Op`, `Sort`, `Filter`, `Source` (incl. `ddl(t)`, `column_stats(t, column, time_limit)`, `execute_readonly(sql, limit, time_limit)`) | — |
| isaya_db.adapters.sqlite_query | `check_shape(sql)`, `Authorizer()` (`.denied` words), `refused(words)`, `row_bytes(row)`, `too_large(heap_bytes)`, `clean_message(message)`, `FUNCTIONS`, `PRAGMAS`, `MAX_SQL_CHARS`, `MAX_VALUE_BYTES`, `MAX_RESULT_BYTES` | — |
| isaya_db.adapters | `register(kind, factory)`, `open_source(ref)` | — |
| isaya_db.adapters.fake | `FakeSource`, `DEMO_DATA` (registers kind `fake`) | — |
| isaya_db.adapters.sqlite | `SqliteSource(locator)` (registers kind `sqlite`; `.deadline` seconds per call), `OFFSET_CAP`, `SCHEMA`, `TOP_N` | — |
| isaya_db.adapters.sqlite_access | `prepare(locator) -> (Path, uri)`, `check_header(path)`, `connect(uri, seconds)`, `reading(path, uri, seconds, snapshot=True)`, `map_error(e, path, seconds)`, `change_token(path)`, `MESSAGES`, `READ_DEADLINE_S`, `BUSY_TIMEOUT_S`, `HEAP_LIMIT_BYTES` | — |
| isaya_db.settings | `DEFAULT_PORT`, `REPO`, `Settings(home, port, terminal, reasons)`, `data_home(env=None)`, `load(env=None)` | — |
| isaya_db.corelink | `load(settings, quiet=None) -> (core, reason)`; `core_boot` is the app's copy of the core loader | — |
| isaya_db.design | `Design(core, terminal=None)` (`.now()`), `DEFAULT`, `LIVE_URL` (test seam) | — |
| isaya_db.pathgate | `check(raw: str) -> Path` (raises `GateError`), `GateError(reason)` (`.reason` a word, `str()` a sentence without the path), `REASONS`, `spelling(raw)`, `drive_type(root)`, `MAX_CHARS` | — |
| isaya_db.app | `APP_NAME`, `App(settings=None)`: `.token`, `.runlog` (None or a `RunLog`), `.core`, `.design`, `.terminal_status()`, `.open(raw) -> id` (gate and adapter, raises `GateError` or `SourceError`), `.source(id) -> SourceRef \| None`, `.adapter(id) -> Source \| None`, `.sources()`, `.tick()`, `.ping()`, `.bye(page=None, where=None)`, `.status()` | — |
| isaya_db.server | `HOST`, `TOKEN_HEADER`, `TOKEN_SLOT`, `MAX_BODY`, `CSP`, `SOURCE_ROUTE`, `Answer(code, error, reason=None)`, `Handler`, `Server(app, port)` | — |
| isaya_db.queries | `Queries(home)` (`.listing(source_id)`, `.save(source_id, name, sql, item_id=None)`, `.delete(source_id, item_id)`), `QueriesError(status, error, reason)`, `FILE`, `MAX_NAME`, `MAX_SQL`, `MAX_PER_SOURCE` | — |
| isaya_db.api | `ROUTES` (`(method, name) -> handler(source, query, body)`), `STATUS` (`SourceError` code -> HTTP), `ApiError(status, error, reason=None)`, `Csv(body, truncated)`, `encode(value, row=False)`, `csv_cell(value)`, `COUNT_SECONDS`, `STATS_SECONDS`, `QUERY_SECONDS`, `QUERY_DEFAULT_LIMIT`, `QUERY_MAX_CHARS`, `QUERY_TEXT_BUDGET`, `ROUTE_MAX_BODY`, `EXPORT_ROWS`, `DEFAULT_LIMIT`, limits `MAX_SORT`, `MAX_FILTERS`, `MAX_VALUE_CHARS`, `MAX_SEARCH`, `MAX_CURSOR` | — |
| isaya_db.launcher | `size_flags(saved=None, connected=None, area=None)`, `launch(port, file=None, spawn=..., env=None, sleep=..., clock=..., area=None)`, `Stop`, `kit`, `other(port)`, `window_open(port)`, `hand_over(port, path) -> id` | — |
| isaya_db.runlog | `RunLog(folder, port)`: `.start()`, `.error(where, kind, tb)`, `.stop(reason=None)` | — |
| static/js/design.js | `start()` (once, from main.js), `follow(record)` | polls `GET /api/design` |
| static/js/design_math.js | `TOKENS`, `smooth`, `progress`, `mix`, `blend`, `look` | — |
| static/js/api.js | `api.get(path, params, options)`, `api.post(path, body, options)`, `api.renewToken()` | — |
| static/js/state.js | `state.current` `{source, table, sort, filters, search, limit, cursor, cursorStack, selected}`, `state.filterUI.chips`, `state.on/off/emit` | all events below |
| static/js/main.js | `registerTab(name, {label, mount(el), unmount()})`, `registerPanel("row" | "column" | "table", {mount(el, {setMeta, setTitle})})`, `showTab(name)`, `showPanel(name)`, `openTable(table, {sort, filters, search, limit})`, `unquote(text)` | listens `nav:back`, `source:gone`; emits `source:open {source}`, `table:open {table}`, `table:pick {table}` (from the table list, by a single click only); `pagehide` → `POST /api/bye {page, place}` |
| static/js/router.js | `parse(hash)`, `href(route)`, `push(route)`, `replace(route)`, `back()`, `start(onRoute)`, `LIMITS` | — |
| static/js/dom.js | `el(tag, attrs, ...children)`, `stateCard(kind, title, text, ...nodes)`, `debounce(fn, ms)` | — |
| static/js/format.js | `renderCell(v, name)`, `formatCount(n, exact)`, `short(n)`, `humanSize(bytes)`, `unixDate(name, n)`, `valueText(v)`, `describeError(e)` | — |
| static/js/tables.js | `mountTables(host, {onPick(table), onOpen(table), onInsert(table)})`; sets `state.tableCounts = {text(table)}` | listens `source:open`, `table:open`, `table:pick`, `tables:recount` |
| static/js/grid.js | `createGrid(ctx) -> {root, refresh(), reset()}`, `parseFilter(column, text, type)` | listens `table:open`, `view:change`, `column:pick`; emits `page:loaded {columns, key_columns, rows}`, `row:select {table, key, row, columns, quiet?}`, `fk:follow {table, fk, values}`, `column:pick {table, column}` |
| static/js/viewmenu.js | `mountViewMenu(host)`, `filterMode()`, `onChangeMode()`, `endsMode()` (`"crow"` or `"labels"`), `queryMode()` (`"tab"` or `"drawer"`) | emits `view:change {filters, onChange, ends?, querybox?}` |
| static/js/reload.js | `install({statusHost, bannerHost, grid})` | listens `source:open`, `view:change`; emits `tables:recount`, `source:gone {id}` |
| static/js/query.js | `install({registerTab, state, stage, drawerHost})`; sets `state.queryBox = {insert(...names)}` (false when the editor is not on screen) | registers the `query` tab; listens `view:change {querybox}`, `source:open`; emits `query:select {columns, row, index}` (a result row clicked), `query:result` (a run answered) |
| static/js/suggest.js | `FUNCTIONS`, `tokens(text)`, `references(text, tables)`, `aliasMap(text, tables)`, `suggest(text, caret, tables, {force})` -> `{from, to, prefix, context, items}` or null | — |
| static/js/sqlhl.js | `tokenize`, `quoteName`, `nameText`, `pushHistory`, `cleanHistory`, `oneLine`, `firstLine`, `whenText`, `KEYWORDS`, `HISTORY_MAX` | — |
| static/js/recent.js | `mountRecent(host, {onOpen, onError, onChange})`, `fillNothingOpen(host, {onOpen, onError})`, `ago(opened)` | — |
| static/js/diagram.js | `install({registerTab, showTab, openTable, state})` (registers tab `diagram`), `loadSchema(source)` (the `/diagram` tables, once per source, with `link` set on link tables) | listens `source:open`, `table:open`, `column:pick`, `view:change`; emits `table:pick {table}`, `column:pick {table, column}` |
| static/js/diagram_layout.js | `keyOf`, `clip`, `keyColumns`, `visibleColumns`, `canFold`, `cardWidth`, `cardHeight`, `ranks`, `layout`, `route` (also `s1`, `s2`: the edge side of each end), `uniqueSets`, `relationOf`, `linkOf`, `endWords`, `neighbours`, `bounds`, `fitView`, `zoomAt`, `clampK`, size and limit constants | — |
| static/js/rowpanel.js | `install({registerPanel, showPanel, openTable, state})` (registers panel `row`) | listens `row:select` (shows the Row tab unless `quiet`; a quiet one leaves a query row alone), `query:select` (shows the Row tab), `query:result` (clears a query row), `table:open`, `source:open`; emits `fk:follow` from its pills |
| static/js/colpanel.js | `install({registerPanel, showPanel, openTable, state})` (registers panel `column`) | listens `column:pick`, `source:open` |
| static/js/tablepanel.js | `install({registerPanel, showPanel, openTable, state})` (registers panel `table`) | listens `table:pick`, `source:open`; emits `table:pick` from its lines |
| static/js/relations.js | `tableMeta(table)`, `apiFilters(filters, meta)`, `eqPairs(columns, values)`, `eqFilters(columns, values)`, `install({state, openTable})` | listens `fk:follow`, `page:loaded`, `nav:back`, `source:open` |
| static/js/copy.js | `plain(v)`, `jsonValue(v)`, `csvCell(v)`, `toCsv(columns, rows)`, `showNote(text, kind)`, `copyText(text, message)`, `install({state, gridRoot})` | listens `page:loaded`, `table:open` |
| static/js/chips.js | `describe(text)`, `install({state})` (sets `state.filterUI.chips`) | — |

Each task adds its modules here.
