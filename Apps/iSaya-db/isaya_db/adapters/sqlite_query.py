"""The SELECT-only guard of the SQLite query box (decision 0003).

Two layers that each refuse a change on their own, on top of the read-only recipe of decision 0002:
- `check_shape`: the text is one statement that starts with SELECT, WITH or VALUES (comments and
  whitespace before it are skipped), at most MAX_SQL_CHARS characters, no NUL.
- `Authorizer`: SQLite's authorizer callback with an allow-list. It runs while a statement is
  compiled, so a denied action (ATTACH, a write, a PRAGMA, an unknown function ...) stops the
  statement before any of it runs or any file is opened. Denials are recorded, so the adapter can
  answer `refused` without reading SQLite's message text.

Nothing here touches a file. No message holds the SQL text or a path.
"""
from __future__ import annotations

import re
import sqlite3

from isaya_db.source import SourceError

MAX_SQL_CHARS = 100_000
MAX_VALUE_BYTES = 20_000_000   # SQLITE_LIMIT_LENGTH of the query connection: the largest single value
MAX_RESULT_BYTES = 20_000_000  # rows stop being read (truncated) once their values pass this size
CELL_BYTES = 16                # what each cell counts on top of its text or blob length

# Built-in functions a query may call (lowercase). Pure scalar, aggregate, window, date and time,
# math, JSON, and the full-text search helpers. Not listed, so denied: load_extension,
# fts3_tokenizer, sqlite_log, optimize (an FTS3 command that writes), fts5, fts5_*, rtree*, geopoly*,
# readfile/writefile/edit (CLI only), and every name SQLite may add later.
FUNCTIONS = frozenset({
    # core scalar
    "abs", "changes", "char", "coalesce", "concat", "concat_ws", "format", "glob", "hex", "if",
    "ifnull", "iif", "instr", "last_insert_rowid", "length", "like", "likelihood", "likely",
    "lower", "ltrim", "max", "min", "nullif", "octet_length", "printf", "quote", "random",
    "randomblob", "replace", "round", "rtrim", "sign", "sqlite_compileoption_get",
    "sqlite_compileoption_used", "sqlite_source_id", "sqlite_version", "substr", "substring",
    "subtype", "total_changes", "trim", "typeof", "unhex", "unicode", "unistr", "unistr_quote",
    "unlikely", "upper", "zeroblob",
    # aggregate
    "avg", "count", "group_concat", "string_agg", "sum", "total",
    # window
    "row_number", "rank", "dense_rank", "percent_rank", "cume_dist", "ntile", "lag", "lead",
    "first_value", "last_value", "nth_value",
    # date and time
    "date", "time", "datetime", "julianday", "unixepoch", "strftime", "timediff",
    "current_date", "current_time", "current_timestamp",
    # math
    "acos", "acosh", "asin", "asinh", "atan", "atan2", "atanh", "ceil", "ceiling", "cos", "cosh",
    "degrees", "exp", "floor", "ln", "log", "log10", "log2", "mod", "pi", "pow", "power",
    "radians", "sin", "sinh", "sqrt", "tan", "tanh", "trunc",
    # JSON
    "json", "jsonb", "json_array", "jsonb_array", "json_array_insert", "jsonb_array_insert",
    "json_array_length", "json_error_position", "json_extract", "jsonb_extract",
    "json_group_array", "jsonb_group_array", "json_group_object", "jsonb_group_object",
    "json_insert", "jsonb_insert", "json_object", "jsonb_object", "json_patch", "jsonb_patch",
    "json_pretty", "json_quote", "json_remove", "jsonb_remove", "json_replace", "jsonb_replace",
    "json_set", "jsonb_set", "json_type", "json_valid", "->", "->>",
    # full-text search: MATCH and the read-only helpers
    "match", "bm25", "highlight", "snippet", "matchinfo", "offsets",
})

# Pragmas that only list (lowercase). Reached only as table-valued functions (`pragma_table_info(...)`),
# since a PRAGMA statement fails the shape check. `data_version` is asked by FTS5 itself while it
# reads. Left out on purpose: `database_list` (it holds the file's path), and every pragma that can
# set something or is heavy (journal_mode, integrity_check, ...).
PRAGMAS = frozenset({
    "data_version", "table_info", "table_xinfo", "table_list", "index_list", "index_info",
    "index_xinfo", "foreign_key_list", "collation_list", "function_list", "module_list",
    "pragma_list", "compile_options",
})

_WORDS = {
    sqlite3.SQLITE_INSERT: "insert", sqlite3.SQLITE_UPDATE: "update", sqlite3.SQLITE_DELETE: "delete",
    sqlite3.SQLITE_ALTER_TABLE: "alter", sqlite3.SQLITE_ATTACH: "attach",
    sqlite3.SQLITE_DETACH: "detach", sqlite3.SQLITE_TRANSACTION: "transaction",
    sqlite3.SQLITE_SAVEPOINT: "savepoint", sqlite3.SQLITE_ANALYZE: "analyze",
    sqlite3.SQLITE_REINDEX: "reindex",
}
for _name in dir(sqlite3):
    if _name.startswith("SQLITE_CREATE_"):
        _WORDS[getattr(sqlite3, _name)] = "create"
    elif _name.startswith("SQLITE_DROP_"):
        _WORDS[getattr(sqlite3, _name)] = "drop"
del _name

_SAFE_NAME = re.compile(r"[a-z0-9_>-]{1,40}")
_SPACE = " \t\n\f\r"  # SQLite's whitespace
_FIRST = re.compile(r"(select|with|values)(?![A-Za-z0-9_$\x80-\U0010ffff])", re.IGNORECASE)
_PATHLIKE = re.compile(r"[A-Za-z]:[\\/]\S*|[\\/]{2}\S+|(?<![\w.])/[^\s/]+/\S*")


def refused(words) -> SourceError:
    return SourceError("refused", "Only reading queries are allowed: " + ", ".join(words) + ".")


def _bad(message: str) -> SourceError:
    return SourceError("bad_request", message)


def check_shape(sql) -> None:
    """Raise unless `sql` is text of the allowed size whose first keyword is SELECT, WITH or
    VALUES. More than one statement is refused by Python's `execute`, not here."""
    if not isinstance(sql, str):
        raise _bad("The query must be text.")
    if len(sql) > MAX_SQL_CHARS:
        raise _bad(f"A query has at most {MAX_SQL_CHARS:,} characters.")
    if "\x00" in sql:
        raise _bad("A query cannot hold a NUL character.")
    i, n = 0, len(sql)
    while i < n:
        if sql[i] in _SPACE:
            i += 1
        elif sql.startswith("--", i):
            end = sql.find("\n", i)
            i = n if end < 0 else end + 1
        elif sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            break
    if i >= n:
        raise _bad("The query is empty.")
    if not _FIRST.match(sql, i):
        raise refused(["a query starts with SELECT, WITH or VALUES"])


class Authorizer:
    """The allow-list as an authorizer callback. `denied` collects the words of every refused
    action, in order, each once. Allowed: SELECT, RECURSIVE, READ (not of a pragma table outside
    PRAGMAS), FUNCTION in FUNCTIONS, PRAGMA in PRAGMAS. Everything else is denied."""

    def __init__(self):
        self.denied: list[str] = []

    def _deny(self, word: str) -> int:
        if word not in self.denied:
            self.denied.append(word)
        return sqlite3.SQLITE_DENY

    @staticmethod
    def _named(kind: str, name) -> str:
        low = name.lower() if isinstance(name, str) else ""
        return f"{kind} {low}" if _SAFE_NAME.fullmatch(low) else kind

    def __call__(self, action, arg1, arg2, db_name, source) -> int:
        try:
            if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_READ:
                table = arg1.lower() if isinstance(arg1, str) else ""
                # A pragma's table-valued function is read as table "pragma_<name>". Gating it here
                # refuses one like pragma_journal_mode('delete') before SQLite looks at its argument.
                if table.startswith("pragma_") and table[len("pragma_"):] not in PRAGMAS:
                    return self._deny(self._named("pragma", table[len("pragma_"):]))
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION:
                name = arg2.lower() if isinstance(arg2, str) else ""
                return sqlite3.SQLITE_OK if name in FUNCTIONS else self._deny(self._named("function", name))
            if action == sqlite3.SQLITE_PRAGMA:
                name = arg1.lower() if isinstance(arg1, str) else ""
                return sqlite3.SQLITE_OK if name in PRAGMAS else self._deny(self._named("pragma", name))
            return self._deny(_WORDS.get(action, "this action"))
        except Exception:  # never let a surprise allow anything
            return self._deny("this action")


def row_bytes(row) -> int:
    """What one row counts against MAX_RESULT_BYTES: text and blob length plus CELL_BYTES a cell."""
    size = 0
    for v in row:
        size += CELL_BYTES + (len(v) if isinstance(v, (str, bytes)) else 8)
    return size


def too_large(heap_bytes: int) -> str:
    """The answer when SQLite's memory cap stopped a query (one row too wide, or too much work)."""
    return (f"This result is too large: reading it needs more than {heap_bytes // 1_000_000} MB of memory. "
            "Select fewer or smaller values, or use length() or substr().")


def clean_message(message) -> str:
    """SQLite's own message for a query it could not run, with anything like a path cut out."""
    text = _PATHLIKE.sub("<path>", str(message or "")).strip()
    return (text[:300] or "SQLite could not run this query.")
