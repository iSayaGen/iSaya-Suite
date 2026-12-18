# 0001: Source adapter between the viewer and the database

Status: accepted
Date: 2026-11-25

## Context
The viewer starts with SQLite files, but a source may later be a server connection (Postgres, MySQL), where tables live in schemas and a connection string replaces a file path. If the viewer code talked to SQLite directly, every later engine would mean changing the viewer. The app must also stay strictly read-only, and the page must not learn file paths or secrets.

## Decision
The viewer talks only to a small `Source` interface (`isaya_db/source.py`). Each engine is one adapter that implements it, registered by kind in `isaya_db/adapters/__init__.py` (`open_source(ref)`, `register(kind, factory)`). SQLite is the first real adapter; a fake in-memory adapter ships with a reusable contract test suite (`tests/contract.py`) that every adapter must pass.

## Interface summary
- `SourceRef(kind, locator, options)`: what the user opened. `locator` is a file path or a DSN without secrets. `ref.id` is the first 16 hex characters of `sha256(kind + "\0" + locator)`.
- `SourceError(code, message)` with a code from `ERROR_CODES` in `source.py` (`not_sqlite`, `locked`, `timeout`, `gone`, `refused`, `corrupt`, `bad_request`, `needs_recovery`, `cantopen`).
- Value types (frozen dataclasses with `to_dict()`): `TableId(schema, name)`, `Table`, `Column`, `ForeignKey` (composite-aware), `Index` (`name, columns, unique, partial`), `Count(n, exact)`, `Page(columns, rows, next_cursor, key_columns)`; request types `Sort`, `Filter` (enums `Direction`, `Op`; parsing a bad string raises `bad_request`).
- `Source` (abstract, context manager): `capabilities` (`schemas`, `fk_introspection`, `change_token`, `query`), `list_schemas`, `list_tables`, `columns`, `primary_key`, `foreign_keys`, `referenced_by`, `indexes`, `row_count(t, time_limit, filters, search)`, `row_key`, `page(...)`, `row_by_key`, `execute_readonly`, `change_token`, `close`, `quote_ident`.
- An unknown table or column (exact match against the adapter's own listing) is `bad_request`. Shared code holds no SQL dialect habits (no PRAGMA, no rowid assumptions outside `row_key`).

Two additions for the table and column details: `ddl(t) -> str | None` gives the statement the engine stores for a table or view (None when it keeps none), and `column_stats(t, column, time_limit) -> ColumnStats` gives `filled`, `nulls`, `distinct`, `min`, `max`, `avg` (only when every value is a number), `top` (5 most common values, ties by value), `exact` and `stopped`. Each part is its own bounded query under one overall limit; parts that run out of time come back as None and are named in `stopped` instead of failing the call, so the page always shows what was found. A blob column gets counts only. Both are pinned by the shared contract suite.

## Reasons and alternatives
- **`(schema, table)` ids.** Server engines have schemas; SQLite uses `main` (plus attached names). One id shape avoids a later change of every URL and call. Alternative: plain table names, rejected as it cannot express schemas.
- **Opaque cursors with keyset paging.** `page` sorts by the requested columns completed with `row_key` as tie-breaker, and returns a `next_cursor` the caller hands back unchanged. A walk visits each row exactly once and stays fast deep into big tables. Alternative: `OFFSET`, rejected as it slows down with depth and skips or repeats rows when data changes. The cursor's content is the adapter's business, so each engine can encode it its own way.
- **`SourceRef` ids instead of paths in URLs.** The locator (a path or DSN) never enters a URL, history or log line; the page only knows the short stable id.
- **Capabilities.** Adapters state what they can do (`query`, `change_token`, ...) so the viewer hides what is missing instead of failing; `execute_readonly` raises `refused` without `query`.
- **Contract tests shared by all adapters.** The behaviour (ties, NULL order, case-insensitive `contains`, keyset walk) is pinned once, so a new adapter is correct when it passes the same suite.

## Consequences
- Adding an engine means writing one adapter and passing the contract suite; the viewer does not change.
- A Postgres or MySQL adapter would differ in these ways: it lists real schemas (`schemas` capability); it reads the system catalogue instead of SQLite pragmas for columns, keys and indexes; it opens one connection with a read-only transaction and runs `execute_readonly` inside it with a statement timeout (the read-only rule is then enforced by the server, not only by the adapter); it takes its estimate for `row_count` from planner statistics when the exact count runs out of time; its `change_token` comes from catalogue statistics or may be `None`.
- Cursors are not portable between adapters or between a changed sort and its old cursor; a bad cursor is `bad_request`.
- Every adapter carries a little more code than a direct implementation would, in exchange for a viewer that never mentions an engine.
