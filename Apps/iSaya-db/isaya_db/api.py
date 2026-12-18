"""The data routes under /api/s/<id>/: what the page may ask of an opened source, checked before the adapter sees it.

Every route here gets a `Source` (already found by id) and the request's query or JSON body, and gives back JSON-ready data
(or `Csv` for an export). What the page sends is checked strictly first: exact fields, types, sizes, a table from the source's
own listing. The adapter checks names again (two layers). Values go back through one encoder, so the page gets plain JSON:
no NaN, no integer JavaScript would round, no megabytes of blob. Strings are never HTML-escaped here: the page shows them
with textContent.
"""
import csv
import io
import math
import re
import time
from dataclasses import dataclass

from .source import MAX_LIMIT, MAX_QUERY_LIMIT, NO_SUCH_COLUMN, NO_SUCH_TABLE, Filter, Op, Sort, TableId

COUNT_SECONDS = 1.0  # time limit of a count, fixed here: the page cannot ask for more
STATS_SECONDS = 2.0  # time limit of column statistics: the read deadline (decision 0002), fixed here too
QUERY_SECONDS = 2.0  # time limit of a query (decision 0003): the read deadline, fixed here
QUERY_DEFAULT_LIMIT = 500
QUERY_MAX_CHARS = 100_000
EXPORT_ROWS = 10_000
DEFAULT_LIMIT = 50
MAX_SORT = 4
MAX_FILTERS = 20
MAX_VALUE_CHARS = 1000  # a filter value
MAX_SEARCH = 200
MAX_CURSOR = 4096
SAFE_INT = 2**53 - 1  # JavaScript's Number.MAX_SAFE_INTEGER
INT64 = (-2**63, 2**63 - 1)  # what SQLite can bind; a bigger number is refused here, not by the driver
PAGE_TEXT = 2000  # text in a page longer than this comes back shortened ...
ROW_TEXT = 1_000_000  # ... in a single row only past this many characters
TEXT_HEAD = 200  # the start of a shortened text
QUERY_TEXT_BUDGET = 5_000_000  # characters of long text a query answer sends whole (for the row panel); then as a page
PAGE_BLOB_HEX = 64  # bytes of a blob shown as hex in a page
ROW_BLOB_HEX = 4096  # and in a single row

# SourceError code -> HTTP status
STATUS = {"bad_request": 400, "gone": 404, "needs_recovery": 409, "not_sqlite": 422, "cantopen": 422, "corrupt": 422,
          "refused": 422, "locked": 423, "timeout": 504}

OPS = frozenset(op.value for op in Op)
NO_VALUE = frozenset({Op.IS_NULL.value, Op.NOT_NULL.value})
DIRECTIONS = frozenset({"asc", "desc"})
INT_TEXT = re.compile(r"-?[0-9]{1,19}")


class ApiError(Exception):
    """A refused request: HTTP status, a short `error` word and a sentence that never repeats what was sent."""

    def __init__(self, status, error, reason=None):
        super().__init__(error)
        self.status = status
        self.error = error
        self.reason = reason


def bad(reason):
    """A 400 answer; `reason` is shown to the person, so it never holds a path or the SQL text."""
    return ApiError(400, "bad_request", reason)


@dataclass(frozen=True)
class Csv:
    """An export: the CSV text as UTF-8, and whether rows were left out."""

    body: bytes
    truncated: bool


# --- values out ---------------------------------------------------------------------------------

def encode(value, row=False):
    """One cell as JSON-safe data. `row` is the single-row view, which keeps more text and more of a blob."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if -SAFE_INT <= value <= SAFE_INT else {"$int": str(value)}
    if isinstance(value, float):
        if math.isnan(value):
            return {"$float": "nan"}
        if math.isinf(value):
            return {"$float": "inf" if value > 0 else "-inf"}
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
        return {"$blob": len(data), "hex": data[:ROW_BLOB_HEX if row else PAGE_BLOB_HEX].hex()}
    if isinstance(value, str):
        return value if len(value) <= (ROW_TEXT if row else PAGE_TEXT) else {"$text": value[:TEXT_HEAD], "len": len(value)}
    raise TypeError("a value type no adapter should give")


def csv_cell(value):
    """One cell of an export: NULL is empty, a blob says its size, anything else is its text.
    Text that a spreadsheet would run as a formula (starts with = + - @, tab or CR) gets a leading '."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<blob {len(bytes(value))} bytes>"
    if isinstance(value, str) and value[:1] in FORMULA_START:
        return "'" + value
    return str(value)


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# --- checks on what comes in --------------------------------------------------------------------

def _fields(body, required=(), optional=()):
    """The body is an object with all of `required`, any of `optional`, and nothing else."""
    if not isinstance(body, dict):
        raise bad("The request must be a JSON object.")
    if not set(required) <= set(body):
        raise bad("A required field is missing.")
    if not set(body) <= set(required) | set(optional):
        raise bad("The request has a field this route does not know.")
    return body


def _query(q, names):
    """The query string has exactly the parameters `names`, each once."""
    if set(q) != set(names) or any(len(q[n]) != 1 for n in names):
        raise bad("Unknown, missing or repeated query parameters.")
    return {n: q[n][0] for n in names}


def _table(source, raw):
    """A `{schema, name}` of this source's schemas. Whether the table exists is checked by the adapter call that uses it
    (contract: an unknown table or column is bad_request with NO_SUCH_TABLE / NO_SUCH_COLUMN), so a request opens one
    connection, not three (one to list the tables, one for the columns, one for the data)."""
    if not isinstance(raw, dict) or set(raw) != {"schema", "name"} or not all(isinstance(raw[k], str) for k in raw):
        raise bad("A table is {schema, name}, both text.")
    if raw["schema"] not in source.list_schemas():
        raise bad(NO_SUCH_TABLE)
    return TableId(raw["schema"], raw["name"])


def _number(value):
    if isinstance(value, int) and not INT64[0] <= value <= INT64[1]:
        raise bad("A number is too large.")
    if isinstance(value, float) and not math.isfinite(value):
        raise bad("A number must be finite.")
    return value


def _filter_value(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, str):
        if len(value) > MAX_VALUE_CHARS:
            raise bad(f"A filter value has at most {MAX_VALUE_CHARS} characters.")
        return value
    raise bad("A filter value is text, a number, true/false or null.")


def _key_value(value):
    """A key value as a page holds it: plain JSON, or the encoder's lossless forms of a big integer or a non-finite float."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, dict) and set(value) == {"$int"} and isinstance(value["$int"], str):
        if not INT_TEXT.fullmatch(value["$int"]):
            raise bad("A key value is not a whole number.")
        return _number(int(value["$int"]))
    if isinstance(value, dict) and set(value) == {"$float"} and value["$float"] in ("nan", "inf", "-inf"):
        if value["$float"] == "nan":
            raise bad("A key value cannot be NaN: it never equals a row.")
        return float(value["$float"])
    raise bad("A key value is text, a number, true/false, null, {$int} or {$float}.")


def _column(raw):
    """A column name as text; the adapter checks that it is a visible column of the table."""
    if not isinstance(raw, str):
        raise bad(NO_SUCH_COLUMN)
    return raw


def _sort(raw):
    if not isinstance(raw, list) or len(raw) > MAX_SORT:
        raise bad(f"Sort is a list of at most {MAX_SORT} items.")
    out = []
    for item in raw:
        _fields(item, ("column", "direction"))
        if not isinstance(item["direction"], str) or item["direction"] not in DIRECTIONS:
            raise bad("A sort direction is asc or desc.")
        out.append(Sort(_column(item["column"]), item["direction"]))
    return out


def _filters(raw):
    if not isinstance(raw, list) or len(raw) > MAX_FILTERS:
        raise bad(f"Filters are a list of at most {MAX_FILTERS} items.")
    out = []
    for item in raw:
        _fields(item, ("column", "op"), ("value",))
        op = item["op"]
        if not isinstance(op, str) or op not in OPS:
            raise bad("Unknown filter operator.")
        value = _filter_value(item.get("value"))
        if value is None and op not in NO_VALUE:
            raise bad("This filter needs a value.")
        out.append(Filter(_column(item["column"]), op, value))
    return out


def _search(raw):
    if raw is None or (isinstance(raw, str) and len(raw) <= MAX_SEARCH):
        return raw
    raise bad(f"Search is text of at most {MAX_SEARCH} characters, or null.")


def _limit(raw):
    if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= MAX_LIMIT:
        raise bad(f"The limit is a whole number from 1 to {MAX_LIMIT}.")
    return raw


def _cursor(raw):
    if raw is None or (isinstance(raw, str) and len(raw) <= MAX_CURSOR):
        return raw
    raise bad("Bad cursor.")


def _rows_query(source, body, extra=()):
    """table, sort, filters and search of a page or an export, checked."""
    _fields(body, ("table",), ("sort", "filters", "search", *extra))
    search = _search(body.get("search"))
    t = _table(source, body["table"])
    return t, _sort(body.get("sort", [])), _filters(body.get("filters", [])), search


# --- the routes ---------------------------------------------------------------------------------

def schema(source, q, body):
    """GET schema: the source's capabilities and every table with its kind."""
    _query(q, ())
    schemas = source.list_schemas()
    tables = [{"schema": t.id.schema, "name": t.id.name, "kind": t.kind} for s in schemas for t in source.list_tables(s)]
    return {"capabilities": sorted(source.capabilities), "schemas": schemas, "tables": tables}


def table(source, q, body):
    """GET table: columns, keys, foreign keys (both directions) and indexes of one table."""
    t = _table(source, _query(q, ("schema", "name")))
    plain = lambda items: [item.to_dict() for item in items]  # noqa: E731
    return {"columns": plain(source.columns(t)), "primary_key": list(source.primary_key(t)), "row_key": list(source.row_key(t)),
            "foreign_keys": plain(source.foreign_keys(t)), "referenced_by": plain(source.referenced_by(t)),
            "indexes": plain(source.indexes(t))}


def diagram(source, q, body):
    """Every table and view with its columns (and whether each may be NULL), its unique column sets and its foreign keys in one
    answer, for the schema diagram and the relation kinds."""
    _query(q, ())
    out = []
    for s in source.list_schemas():
        for t in source.list_tables(s):
            if t.kind not in ("table", "view"):
                continue
            # Column sets whose values are unique (the primary key, then each unique index), for the page's one-to-one test.
            unique = []
            if t.kind == "table":
                pk = list(source.primary_key(t.id))
                if pk:
                    unique.append(pk)
                unique += [list(i.columns) for i in source.indexes(t.id) if i.unique and not i.partial and i.columns and None not in i.columns]
            out.append({
                "schema": t.id.schema, "name": t.id.name, "kind": t.kind,
                "columns": [{"name": c.name, "type": c.type, "pk": c.pk > 0, "nullable": c.nullable}
                            for c in source.columns(t.id) if not c.hidden],
                "unique_sets": unique,
                "foreign_keys": [{"id": fk.id, "columns": list(fk.columns),
                                  "ref_table": {"schema": fk.ref_table.schema, "name": fk.ref_table.name},
                                  "ref_columns": list(fk.ref_columns)} for fk in source.foreign_keys(t.id)],
            })
    return {"tables": out}


def count(source, q, body):
    """POST count: rows matching the filters and search; an estimate when the time limit runs out."""
    _query(q, ())
    _fields(body, ("table",), ("filters", "search"))
    search = _search(body.get("search"))
    t = _table(source, body["table"])
    filters = _filters(body.get("filters", []))
    c = source.row_count(t, COUNT_SECONDS, filters, search)
    return {"n": c.n, "exact": c.exact}


def page(source, q, body):
    """POST page: one page of rows, values made JSON-safe by `encode`."""
    _query(q, ())
    t, sort, filters, search = _rows_query(source, body, ("limit", "cursor"))
    limit, cursor = _limit(body.get("limit", DEFAULT_LIMIT)), _cursor(body.get("cursor"))
    p = source.page(t, sort, filters, search, limit, cursor)
    return {"columns": list(p.columns), "key_columns": list(p.key_columns),
            "rows": [[encode(v) for v in r] for r in p.rows], "next_cursor": p.next_cursor}


def row(source, q, body):
    """POST row: one full row by its row key (404 when it is gone)."""
    _query(q, ())
    _fields(body, ("table", "key"))
    t = _table(source, body["table"])
    key = body["key"]
    if not isinstance(key, dict):
        raise bad("The key must name exactly the row key's columns.")  # the adapter checks the names
    found = source.row_by_key(t, {k: _key_value(v) for k, v in key.items()})
    if found is None:
        raise ApiError(404, "missing")
    return {"row": {k: encode(v, row=True) for k, v in found.items()}}


def export(source, q, body):
    """POST export: the filtered rows as CSV, page by page, at most EXPORT_ROWS."""
    _query(q, ())
    t, sort, filters, search = _rows_query(source, body)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    cursor, n, first = None, 0, True
    while True:
        p = source.page(t, sort, filters, search, min(MAX_LIMIT, EXPORT_ROWS - n), cursor)
        if first:
            writer.writerow(p.columns)
            first = False
        writer.writerows([csv_cell(v) for v in r] for r in p.rows)
        n += len(p.rows)
        cursor = p.next_cursor
        if cursor is None or n >= EXPORT_ROWS:
            break
    return Csv(out.getvalue().encode("utf-8"), cursor is not None)


def ddl(source, q, body):
    """GET ddl: the CREATE statement the engine stored for a table or view."""
    t = _table(source, _query(q, ("schema", "name")))
    return {"sql": source.ddl(t)}


def colstats(source, q, body):
    """Values through the encoder like a page's cells; the counts are plain numbers."""
    _query(q, ())
    _fields(body, ("table", "column"))
    t = _table(source, body["table"])
    s = source.column_stats(t, _column(body["column"]), STATS_SECONDS)
    return {"filled": s.filled, "nulls": s.nulls, "distinct": s.distinct, "min": encode(s.min), "max": encode(s.max),
            "avg": encode(s.avg), "top": None if s.top is None else [[encode(v), n] for v, n in s.top],
            "exact": s.exact, "stopped": list(s.stopped)}


def query(source, q, body):
    """{sql, limit?}: one reading statement (decision 0003). The adapter's guard decides what may run; here only the
    body's shape is checked. Duplicate column names stay: `columns` is a list in result order."""
    _query(q, ())
    _fields(body, ("sql",), ("limit",))
    sql, limit = body["sql"], body.get("limit", QUERY_DEFAULT_LIMIT)
    if not isinstance(sql, str) or not sql.strip() or len(sql) > QUERY_MAX_CHARS:
        raise bad(f"The query is text of 1 to {QUERY_MAX_CHARS:,} characters.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_QUERY_LIMIT:
        raise bad(f"The limit is a whole number from 1 to {MAX_QUERY_LIMIT}.")
    started = time.perf_counter()
    p = source.execute_readonly(sql, limit, QUERY_SECONDS)
    ms = round((time.perf_counter() - started) * 1000)
    return {"columns": list(p.columns), "rows": _query_rows(p.rows), "truncated": bool(p.truncated), "ms": ms}


def _query_rows(rows):
    """A query's rows through the encoder, except long text: a query row has no key to ask /row for later, so text up to
    ROW_TEXT goes whole while the answer's QUERY_TEXT_BUDGET lasts (in row order); past it, shortened as in a page.
    Blobs stay at a page's hex."""
    budget = QUERY_TEXT_BUDGET
    out = []
    for r in rows:
        cells = []
        for v in r:
            if isinstance(v, str) and PAGE_TEXT < len(v) <= min(ROW_TEXT, budget):
                budget -= len(v)
                cells.append(v)
            else:
                cells.append(encode(v))
        out.append(cells)
    return out


def token(source, q, body):
    """GET token: a value that changes when the data does, so the page knows when to reload."""
    _query(q, ())
    return {"token": source.change_token()}


# (method, name in /api/s/<id>/<name>) -> handler(source, query, body)
ROUTES = {("GET", "diagram"): diagram, ("GET", "schema"): schema, ("GET", "table"): table, ("GET", "token"): token, ("POST", "count"): count,
          ("POST", "page"): page, ("POST", "row"): row, ("POST", "export"): export, ("GET", "ddl"): ddl, ("POST", "colstats"): colstats,
          ("POST", "query"): query}
# Routes whose body may be larger than server.MAX_BODY: 100 000 characters of SQL, each up to 12 bytes as a JSON escape.
ROUTE_MAX_BODY = {"query": 1_300_000}
