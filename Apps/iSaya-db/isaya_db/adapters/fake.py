"""A fake in-memory source adapter.

It implements the whole `Source` contract honestly in Python, so the viewer and the shared
contract tests can run without any database engine. `DEMO_DATA` is the reference dataset
the contract tests use; a real adapter's test builds the same data in its own engine.

Data format: {schema: {table: spec}} where spec is
    {"kind": "table", "columns": [Column keyword dicts], "rows": [tuples],
     "fks": [{"id", "columns", "ref_table": (schema, name), "ref_columns"}],
     "indexes": [{"name", "columns", "unique"}]}
"""
from __future__ import annotations

import base64
import collections
import functools
import json

from isaya_db.adapters import register
from isaya_db.source import (
    MAX_LIMIT, NO_SUCH_COLUMN, NO_SUCH_TABLE, Column, ColumnStats, Count, Direction, Filter, ForeignKey, Index, Op, Page,
    Source, SourceError, Table, TableId,
)

_PEOPLE = [
    # id, name, city, manager_id
    (1, "Ada", "Oslo", None),
    (2, "Ben", "Rome", 1),
    (3, "Cy", "Oslo", 1),
    (4, "Dee", None, 2),
    (5, "Eli", "Rome", 2),
    (6, "Fay", "Oslo", 3),
    (7, "Gus", "Bern", 3),
    (8, "Hal", None, 4),
    (9, "Ivy", "Rome", 5),
    (10, "Jo", "Oslo", 6),
    (11, "Kit", "Bern", 6),
    (12, "Lou", "Rome", 1),
]

DEMO_DATA = {
    "main": {
        "person": {
            "kind": "table",
            "columns": [
                {"name": "id", "type": "INTEGER", "nullable": False, "pk": 1},
                {"name": "name", "type": "TEXT", "nullable": False},
                {"name": "city", "type": "TEXT"},
                {"name": "manager_id", "type": "INTEGER"},
            ],
            "rows": _PEOPLE,
            "fks": [{"id": "fk_person_manager", "columns": ("manager_id",),
                     "ref_table": ("main", "person"), "ref_columns": ("id",)}],
            "indexes": [{"name": "person_city", "columns": ("city",), "unique": False}],
        },
        "enrollment": {
            "kind": "table",
            "columns": [
                {"name": "person_id", "type": "INTEGER", "nullable": False, "pk": 1},
                {"name": "course", "type": "TEXT", "nullable": False, "pk": 2},
                {"name": "grade", "type": "INTEGER", "default": "0"},
            ],
            "rows": [(p, c, g) for p, c, g in [
                (1, "math", 5), (1, "art", 3), (2, "math", 4), (2, "art", None),
                (3, "math", 4), (4, "bio", 2), (5, "bio", 5), (5, "math", 5),
                (6, "art", 3), (7, "bio", 4),
            ]],
            "fks": [{"id": "fk_enrollment_person", "columns": ("person_id",),
                     "ref_table": ("main", "person"), "ref_columns": ("id",)}],
            "indexes": [{"name": "enrollment_grade", "columns": ("grade",), "unique": False}],
        },
        "log": {  # no primary key: row_key is all columns
            "kind": "table",
            "columns": [
                {"name": "ts", "type": "TEXT"},
                {"name": "message", "type": "TEXT"},
            ],
            "rows": [
                ("2026-01-01", "start"), ("2026-01-01", "load"), ("2026-01-02", "load"),
                ("2026-01-02", "stop"), ("2026-01-03", "start"), ("2026-01-03", "Stop now"),
            ],
            "fks": [],
            "indexes": [],
        },
        "person_names": {
            "kind": "view",
            "columns": [
                {"name": "id", "type": "INTEGER"},
                {"name": "name", "type": "TEXT"},
            ],
            "rows": [(p[0], p[1]) for p in _PEOPLE],
            "fks": [],
            "indexes": [],
        },
    },
    "sales": {
        "orders": {
            "kind": "table",
            "columns": [
                {"name": "id", "type": "INTEGER", "nullable": False, "pk": 1},
                {"name": "person_id", "type": "INTEGER", "nullable": False},
                {"name": "total", "type": "INTEGER"},
                {"name": "note", "type": "TEXT"},
            ],
            "rows": [
                (1, 1, 100, "first"), (2, 1, 250, None), (3, 2, 100, "gift"),
                (4, 3, 75, "Gift wrap"), (5, 5, 250, None), (6, 5, 10, "sample"),
            ],
            # A foreign key across schemas.
            "fks": [{"id": "fk_orders_person", "columns": ("person_id",),
                     "ref_table": ("main", "person"), "ref_columns": ("id",)}],
            "indexes": [{"name": "orders_total", "columns": ("total",), "unique": False}],
        },
        "order_line": {
            "kind": "table",
            "columns": [
                {"name": "order_id", "type": "INTEGER", "nullable": False, "pk": 1},
                {"name": "line_no", "type": "INTEGER", "nullable": False, "pk": 2},
                {"name": "sku", "type": "TEXT"},
                {"name": "qty", "type": "INTEGER"},
            ],
            "rows": [
                (1, 1, "A-1", 2), (1, 2, "B-2", 1), (2, 1, "A-1", 5),
                (3, 1, "C-3", 1), (4, 1, "B-2", 3), (5, 1, "A-1", 1),
            ],
            "fks": [{"id": "fk_line_order", "columns": ("order_id",),
                     "ref_table": ("sales", "orders"), "ref_columns": ("id",)}],
            "indexes": [{"name": "line_sku", "columns": ("sku",), "unique": False}],
        },
        "shipment": {  # a composite foreign key
            "kind": "table",
            "columns": [
                {"name": "id", "type": "INTEGER", "nullable": False, "pk": 1},
                {"name": "order_id", "type": "INTEGER"},
                {"name": "line_no", "type": "INTEGER"},
                {"name": "carrier", "type": "TEXT"},
            ],
            "rows": [(1, 1, 1, "Rail"), (2, 1, 2, "Road"), (3, 3, 1, "Road")],
            "fks": [{"id": "fk_shipment_line", "columns": ("order_id", "line_no"),
                     "ref_table": ("sales", "order_line"), "ref_columns": ("order_id", "line_no")}],
            "indexes": [{"name": "shipment_line", "columns": ("order_id", "line_no"),
                         "unique": True}],
        },
    },
}


def _is_text(col: Column) -> bool:
    t = col.type.upper()
    return "TEXT" in t or "CHAR" in t


def _value_order(v):
    """SQLite's order of non-NULL values: numbers, then text, then blobs."""
    if isinstance(v, (int, float)):
        return (0, v)
    if isinstance(v, str):
        return (1, v)
    return (2, bytes(v))


def _cmp_values(a, b) -> int:
    """NULL sorts first; values of different types order by type name."""
    if a is None or b is None:
        return (a is not None) - (b is not None)
    try:
        return (a > b) - (a < b)
    except TypeError:
        ta, tb = type(a).__name__, type(b).__name__
        return (ta > tb) - (ta < tb)


class FakeSource(Source):
    capabilities = frozenset({"schemas", "fk_introspection", "change_token"})

    def __init__(self, data: dict | None = None):
        self._data = data if data is not None else DEMO_DATA
        self._token = 0
        self._closed = False

    # --- test helper -------------------------------------------------------
    def bump(self) -> None:
        """Pretend the data changed: the change token moves."""
        self._token += 1

    # --- helpers -----------------------------------------------------------
    def _check_open(self) -> None:
        if self._closed:
            raise SourceError("gone", "source is closed")

    def _spec(self, t: TableId) -> dict:
        self._check_open()
        if not isinstance(t, TableId):
            raise SourceError("bad_request", "table id must be a TableId")
        spec = self._data.get(t.schema, {}).get(t.name)
        if spec is None:
            raise SourceError("bad_request", NO_SUCH_TABLE)
        return spec

    def _cols(self, t: TableId) -> list[Column]:
        return [Column(**c) for c in self._spec(t)["columns"]]

    def _index_of(self, t: TableId, name: str) -> int:
        for i, c in enumerate(self._spec(t)["columns"]):
            if c["name"] == name and not c.get("hidden"):  # a hidden column is not on a page
                return i
        raise SourceError("bad_request", NO_SUCH_COLUMN)

    def _fk(self, owner: TableId, f: dict) -> ForeignKey:
        return ForeignKey(f["id"], owner, tuple(f["columns"]), TableId(*f["ref_table"]),
                          tuple(f["ref_columns"]))

    # --- listing -----------------------------------------------------------
    def list_schemas(self) -> list[str]:
        self._check_open()
        return list(self._data)

    def list_tables(self, schema: str) -> list[Table]:
        self._check_open()
        if schema not in self._data:
            raise SourceError("bad_request", "There is no such schema.")
        return [Table(TableId(schema, name), spec["kind"])
                for name, spec in self._data[schema].items()]

    def columns(self, t: TableId) -> list[Column]:
        return self._cols(t)

    def primary_key(self, t: TableId) -> tuple:
        pks = sorted((c for c in self._cols(t) if c.pk), key=lambda c: c.pk)
        return tuple(c.name for c in pks)

    def foreign_keys(self, t: TableId) -> list[ForeignKey]:
        return [self._fk(t, f) for f in self._spec(t)["fks"]]

    def referenced_by(self, t: TableId) -> list[ForeignKey]:
        self._spec(t)
        out = []
        for schema, tables in self._data.items():
            for name, spec in tables.items():
                for f in spec["fks"]:
                    if TableId(*f["ref_table"]) == t:
                        out.append(self._fk(TableId(schema, name), f))
        return out

    def indexes(self, t: TableId) -> list[Index]:
        return [Index(i["name"], tuple(i["columns"]), i["unique"], i.get("partial", False))
                for i in self._spec(t)["indexes"]]

    def row_count(self, t: TableId, time_limit: float, filters=(), search=None) -> Count:
        return Count(len(self._select(t, list(filters or []), search)), True)

    def row_key(self, t: TableId) -> tuple:
        return self.primary_key(t) or tuple(c.name for c in self._cols(t))

    # --- reading rows ------------------------------------------------------
    def _matches(self, cols: list[Column], row: tuple, f: Filter, idx: int) -> bool:
        cell = row[idx]
        if f.op is Op.IS_NULL:
            return cell is None
        if f.op is Op.NOT_NULL:
            return cell is not None
        if f.value is None:
            raise SourceError("bad_request", f"filter {f.op.value} needs a value")
        if cell is None:
            return False
        if f.op in (Op.CONTAINS, Op.STARTS):
            text, needle = str(cell).lower(), str(f.value).lower()
            return needle in text if f.op is Op.CONTAINS else text.startswith(needle)
        try:
            return {Op.EQ: cell == f.value, Op.NE: cell != f.value,
                    Op.LT: cell < f.value, Op.GT: cell > f.value}[f.op]
        except TypeError:
            return False

    def _select(self, t, filters, search) -> list[tuple]:
        cols = self._cols(t)
        checks = [(f, self._index_of(t, f.column)) for f in filters]
        text_idx = [i for i, c in enumerate(cols) if _is_text(c)]
        needle = search.lower() if search else None
        out = []
        for row in self._spec(t)["rows"]:
            if not all(self._matches(cols, row, f, i) for f, i in checks):
                continue
            if needle and not any(
                    row[i] is not None and needle in str(row[i]).lower() for i in text_idx):
                continue
            out.append(tuple(row))
        return out

    @staticmethod
    def _decode_cursor(cursor: str, width: int) -> list:
        try:
            raw = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        except (ValueError, UnicodeError):
            raise SourceError("bad_request", "bad cursor") from None
        if not isinstance(raw, list) or len(raw) != width:
            raise SourceError("bad_request", "bad cursor")
        return raw

    @staticmethod
    def _encode_cursor(values: list) -> str:
        return base64.urlsafe_b64encode(json.dumps(values).encode("utf-8")).decode("ascii")

    def page(self, t, sort, filters, search, limit, cursor) -> Page:
        spec_cols = [c.name for c in self._cols(t)]
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise SourceError("bad_request", "limit must be a positive integer")
        limit = min(limit, MAX_LIMIT)
        key_cols = self.row_key(t)
        # Sort, completed with the row key so the order is total.
        order = [(s.column, s.direction is Direction.DESC) for s in sort]
        order += [(k, False) for k in key_cols if k not in {c for c, _ in order}]
        positions = [(self._index_of(t, c), desc) for c, desc in order]

        def compare(a: tuple, b: tuple) -> int:
            for i, desc in positions:
                r = _cmp_values(a[i], b[i])
                if r:
                    return -r if desc else r
            return 0

        rows = self._select(t, filters, search)
        rows.sort(key=functools.cmp_to_key(compare))
        if cursor is not None:
            after = self._decode_cursor(cursor, len(positions))
            probe = [None] * len(spec_cols)
            for (i, _), v in zip(positions, after):
                probe[i] = v
            probe = tuple(probe)
            rows = [r for r in rows if compare(r, probe) > 0]
        more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = None
        if more:
            next_cursor = self._encode_cursor([rows[-1][i] for i, _ in positions])
        return Page(tuple(spec_cols), rows, next_cursor, tuple(key_cols))

    def row_by_key(self, t: TableId, key: dict) -> dict | None:
        key_cols = self.row_key(t)
        if not isinstance(key, dict) or set(key) != set(key_cols):
            raise SourceError("bad_request", "The key must name exactly the row key's columns.")
        names = [c.name for c in self._cols(t)]
        pos = [(self._index_of(t, k), key[k]) for k in key_cols]
        for row in self._spec(t)["rows"]:
            if all(row[i] == v for i, v in pos):
                return dict(zip(names, row))
        return None

    # --- details -----------------------------------------------------------
    def ddl(self, t: TableId) -> str | None:
        """A synthetic CREATE TABLE (columns and primary key) for a table; None otherwise."""
        spec = self._spec(t)
        if spec["kind"] != "table":
            return None
        q = self.quote_ident
        parts = []
        for c in self._cols(t):
            part = q(c.name) + (f" {c.type}" if c.type else "")
            part += "" if c.nullable else " NOT NULL"
            part += "" if c.default is None else f" DEFAULT {c.default}"
            parts.append(part)
        pk = self.primary_key(t)
        if pk:
            parts.append(f"PRIMARY KEY ({', '.join(q(k) for k in pk)})")
        return f"CREATE TABLE {q(t.schema)}.{q(t.name)} ({', '.join(parts)})"

    def column_stats(self, t: TableId, column: str, time_limit: float) -> ColumnStats:
        """In memory, so always exact: `time_limit` is checked, never reached."""
        if isinstance(time_limit, bool) or not isinstance(time_limit, (int, float)):
            raise SourceError("bad_request", "time_limit must be a number of seconds")
        cols = self._cols(t)
        pos = next((i for i, c in enumerate(cols)
                    if isinstance(column, str) and c.name == column and not c.hidden), None)
        if pos is None:
            raise SourceError("bad_request", NO_SUCH_COLUMN)
        values = [row[pos] for row in self._spec(t)["rows"]]
        present = [v for v in values if v is not None]
        filled, nulls, distinct = len(present), len(values) - len(present), len(set(present))
        if "BLOB" in cols[pos].type.upper():
            return ColumnStats(filled, nulls, distinct)
        ordered = sorted(present, key=_value_order)
        numbers = present and all(isinstance(v, (int, float)) for v in present)
        common = sorted(collections.Counter(present).items(),
                        key=lambda vn: (-vn[1], _value_order(vn[0])))
        return ColumnStats(filled, nulls, distinct,
                           ordered[0] if ordered else None, ordered[-1] if ordered else None,
                           sum(present) / filled if numbers else None, tuple(common[:5]))

    def execute_readonly(self, sql: str, limit: int, time_limit: float) -> Page:
        self._check_open()
        raise SourceError("refused", "this source cannot run queries")

    def change_token(self) -> str | None:
        self._check_open()
        return str(self._token)

    def close(self) -> None:
        self._closed = True


register("fake", lambda ref: FakeSource(ref.options.get("data")))
