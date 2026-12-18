"""The source adapter contract: the only way the viewer talks to a database.

The viewer sees these types and the `Source` interface, never an engine. Each engine
(SQLite first, maybe Postgres or MySQL later) is one adapter that implements `Source`.
Shared code must not contain SQL dialect habits: no PRAGMA, no rowid assumptions
(those live in `Source.row_key` of the adapter that has them).
"""
from __future__ import annotations

import abc
import enum
import hashlib
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

MAX_LIMIT = 1000
MAX_QUERY_LIMIT = 5000  # the row cap of execute_readonly (MAX_LIMIT is page()'s)

ERROR_CODES = frozenset(
    {"not_sqlite", "locked", "timeout", "gone", "refused", "corrupt", "bad_request",
     "needs_recovery", "cantopen"}
)
CAPABILITIES = frozenset({"schemas", "fk_introspection", "change_token", "query"})
TABLE_KINDS = frozenset({"table", "view", "virtual", "shadow", "system"})


class SourceError(Exception):
    """An adapter failure with a stable `code` and a human `message`."""

    def __init__(self, code: str, message: str = ""):
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code: {code!r}")
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message or code.replace("_", " ")


def _plain(value: Any) -> Any:
    """Turn a contract value into JSON-friendly data."""
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    return value


class _Plain:
    def to_dict(self) -> dict:
        return _plain(self)


@dataclass(frozen=True)
class SourceRef(_Plain):
    """What the user opened. `locator` is a file path (SQLite) or a DSN without secrets."""

    kind: str
    locator: str
    options: dict = field(default_factory=dict, hash=False, compare=False)

    @property
    def id(self) -> str:
        """Stable id for URLs. The locator itself never goes into a URL."""
        digest = hashlib.sha256((self.kind + "\0" + self.locator).encode("utf-8"))
        return digest.hexdigest()[:16]


@dataclass(frozen=True)
class TableId(_Plain):
    """A table or view: the schema and its name."""
    schema: str
    name: str


@dataclass(frozen=True)
class Table(_Plain):
    id: TableId
    kind: str = "table"  # table | view | virtual | shadow | system

    def __post_init__(self):
        if self.kind not in TABLE_KINDS:
            raise ValueError(f"unknown table kind: {self.kind!r}")


@dataclass(frozen=True)
class Column(_Plain):
    """One column as the engine declares it (`type` is the declared type text, not a normalised one)."""
    name: str
    type: str = ""
    nullable: bool = True
    default: str | None = None
    pk: int = 0  # 0 = not part of the primary key, else 1-based position
    hidden: bool = False
    generated: bool = False


@dataclass(frozen=True)
class ForeignKey(_Plain):
    """One (possibly composite) foreign key. `table` is the table that holds it."""

    id: str
    table: TableId
    columns: tuple
    ref_table: TableId
    ref_columns: tuple


@dataclass(frozen=True)
class Index(_Plain):
    name: str
    columns: tuple
    unique: bool = False
    partial: bool = False  # a WHERE clause: unique only among the rows it covers


@dataclass(frozen=True)
class Count(_Plain):
    """A row count; `exact` is False when it is an estimate because the time limit ran out."""
    n: int
    exact: bool = True


@dataclass(frozen=True)
class Page(_Plain):
    """Rows as tuples in `columns` order, plus the cursor for the next page."""
    columns: tuple
    rows: list
    next_cursor: str | None = None
    key_columns: tuple = ()
    truncated: bool = False  # execute_readonly only: rows were left out (row cap or size guard)


STAT_PARTS = ("filled", "nulls", "distinct", "min", "max", "avg", "top")


@dataclass(frozen=True)
class ColumnStats(_Plain):
    """Value statistics of one column. A field is None when it is unknown: its part ran out
    of time (then its name is in `stopped`), or it does not apply (`avg` of a column whose
    values are not all numbers; `min`, `max`, `avg` and `top` of a blob column)."""

    filled: int | None = None    # non-NULL values
    nulls: int | None = None     # NULL values
    distinct: int | None = None  # distinct non-NULL values
    min: Any = None
    max: Any = None
    avg: float | None = None
    top: tuple | None = None     # up to 5 (value, n): most common non-NULL values, ties by value
    exact: bool = True           # every part finished (stopped is empty)
    stopped: tuple = ()          # names from STAT_PARTS whose part ran out of time, in that order


class Direction(enum.Enum):
    ASC = "asc"
    DESC = "desc"


class Op(enum.Enum):
    EQ = "eq"
    NE = "ne"
    LT = "lt"
    GT = "gt"
    CONTAINS = "contains"
    STARTS = "starts"
    IS_NULL = "is_null"
    NOT_NULL = "not_null"


def _parse_enum(enum_cls, value, what: str):
    if isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(value)
    except ValueError:
        raise SourceError("bad_request", f"unknown {what}: {value!r}") from None


@dataclass(frozen=True)
class Sort(_Plain):
    column: str
    direction: Direction = Direction.ASC

    def __post_init__(self):
        object.__setattr__(self, "direction", _parse_enum(Direction, self.direction, "direction"))


@dataclass(frozen=True)
class Filter(_Plain):
    column: str
    op: Op
    value: Any = None

    def __post_init__(self):
        object.__setattr__(self, "op", _parse_enum(Op, self.op, "filter op"))


NO_SUCH_TABLE = "There is no such table."    # the sentences for an unknown name: they never repeat it
NO_SUCH_COLUMN = "There is no such column."


class Source(abc.ABC):
    """A read-only database as the viewer sees it.

    Rules for every adapter:
    - Unknown table or column (exact match against its own listing) -> SourceError("bad_request",
      NO_SUCH_TABLE or NO_SUCH_COLUMN). The API relies on this check: it does not read the listing first.
    - `limit` above MAX_LIMIT is capped to MAX_LIMIT; below 1 is bad_request.
    - `contains` and `starts` compare text case-insensitively; comparisons with NULL never match
      (use is_null / not_null). Ascending order puts NULL first, descending puts NULL last.
    - `search` is "contains" over the text columns (declared type contains TEXT or CHAR),
      any column matching is enough. None or "" means no search.
    - Paging is keyset: the sort is always completed with `row_key` (ascending) as tie-breaker, so a walk
      over `next_cursor` visits every row exactly once. A cursor is opaque and adapter-defined.
    """

    capabilities: frozenset = frozenset()

    @abc.abstractmethod
    def list_schemas(self) -> list[str]:
        """The schema names (SQLite has one, "main")."""

    @abc.abstractmethod
    def list_tables(self, schema: str) -> list[Table]:
        """Tables and views of one schema, each with its kind (see TABLE_KINDS)."""

    @abc.abstractmethod
    def columns(self, t: TableId) -> list[Column]:
        """The columns of `t` in table order, hidden and generated ones flagged."""

    @abc.abstractmethod
    def primary_key(self, t: TableId) -> tuple:
        """Column names of the primary key in key order; empty when there is none."""

    @abc.abstractmethod
    def foreign_keys(self, t: TableId) -> list[ForeignKey]:
        """Outgoing foreign keys of `t`."""

    @abc.abstractmethod
    def referenced_by(self, t: TableId) -> list[ForeignKey]:
        """Incoming foreign keys: those of other tables that point at `t`."""

    @abc.abstractmethod
    def indexes(self, t: TableId) -> list[Index]:
        """The indexes of `t`."""

    @abc.abstractmethod
    def row_count(self, t: TableId, time_limit: float, filters: list[Filter] = (),
                  search: str | None = None) -> Count:
        """Exact count, or an estimate (exact=False) when `time_limit` seconds run out.
        `filters` and `search` follow the same rules as in `page()`: the count equals the
        number of rows a full page walk with them returns."""

    @abc.abstractmethod
    def row_key(self, t: TableId) -> tuple:
        """Columns that identify a row: the PK, else ("rowid",) if the engine has one,
        else all columns. When the PK may repeat (SQLite: a rowid table's non-INTEGER PK can
        hold several NULLs), the engine's row id follows it, e.g. ("name", "rowid")."""

    @abc.abstractmethod
    def page(self, t: TableId, sort: list[Sort], filters: list[Filter],
             search: str | None, limit: int, cursor: str | None) -> Page:
        """One page of rows, sorted and filtered; `next_cursor` is None on the last page. The rules are in the class docstring."""

    @abc.abstractmethod
    def row_by_key(self, t: TableId, key: dict) -> dict | None:
        """`key` maps every column of `row_key(t)` to a value."""

    @abc.abstractmethod
    def ddl(self, t: TableId) -> str | None:
        """The statement the engine stores for `t` (for SQLite its CREATE TABLE / VIEW /
        VIRTUAL TABLE text), or None when the engine has none."""

    @abc.abstractmethod
    def column_stats(self, t: TableId, column: str, time_limit: float) -> ColumnStats:
        """Statistics of one visible column of `t` (a key column that is not a real column,
        like SQLite's rowid, is bad_request).

        - `filled` + `nulls` is the number of rows; `distinct` counts non-NULL values.
        - `min`, `max` in the engine's own order; `avg` only when every non-NULL value is a
          number (None for no values); `top` the 5 most common non-NULL values as (value, n),
          n descending, ties by value ascending.
        - A blob column (declared type contains BLOB) gets the counts only: `min`, `max`,
          `avg` and `top` are None. An untyped column is not a blob column.
        - Parts run one after another under one overall limit, min(`time_limit`, the
          adapter's read deadline). When it runs out, the unfinished parts are None and their
          names are in `stopped`; `exact` is False. The call never waits past the limit.
        """

    @abc.abstractmethod
    def execute_readonly(self, sql: str, limit: int, time_limit: float) -> Page:
        """Run one reading statement and return at most `limit` of its rows.

        Adapters without the `query` capability raise SourceError("refused"). With it:
        - Only a reading statement runs (the adapter's own guard decides; for SQLite one
          SELECT, WITH or VALUES statement). Anything else -> SourceError("refused"), whose
          message never repeats the SQL text or holds a path.
        - `limit` below 1 is bad_request; above MAX_QUERY_LIMIT it is capped to MAX_QUERY_LIMIT.
        - The answer is a `Page` with `columns` in result order (names may repeat), `rows` as
          tuples, no cursor, no key columns, and `truncated` True when rows were left out (more
          than `limit`, or the adapter's result-size guard stopped reading).
        - The statement runs under min(`time_limit`, the adapter's read deadline); past it
          -> SourceError("timeout"), never a partial answer.
        - A statement the engine cannot compile or run (syntax, unknown table) -> bad_request.
        """

    @abc.abstractmethod
    def change_token(self) -> str | None:
        """Changes whenever the data changed; None if the adapter cannot tell."""

    @abc.abstractmethod
    def close(self) -> None:
        """Release the file. Safe to call twice; later reads raise SourceError("gone")."""

    @staticmethod
    def quote_ident(name: str) -> str:
        """SQL-style identifier quoting: wrap in double quotes, double any inner quote."""
        return '"' + name.replace('"', '""') + '"'

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
