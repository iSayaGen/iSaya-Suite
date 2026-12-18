"""Reusable contract tests every source adapter must pass.

Not collected on its own (the file name does not match test_*.py). An adapter's test module
subclasses `SourceContract` under a name starting with "Test" and overrides the
`make_source` fixture:

    class TestMyAdapter(SourceContract):
        @pytest.fixture
        def make_source(self):
            return lambda data: build_my_source_from(data)   # data has the DEMO_DATA format

`DATASET` is the reference data (format described in isaya_db/adapters/fake.py). A real
adapter's builder loads it into its own engine (the schema "main" is the default schema, the
"sales" schema may be an attached database or a real schema). Views carry their rows in the
data; a builder defines the view so that it yields the same rows.
"""
import json

import pytest

from isaya_db.adapters.fake import DEMO_DATA as DATASET
from isaya_db.source import (
    MAX_LIMIT, STAT_PARTS, Column, ColumnStats, Count, Filter, Page, Sort, Source, SourceError,
    Table, TableId,
)

PERSON = TableId("main", "person")
ENROLL = TableId("main", "enrollment")
LOG = TableId("main", "log")
VIEW = TableId("main", "person_names")
ORDERS = TableId("sales", "orders")
LINE = TableId("sales", "order_line")
SHIP = TableId("sales", "shipment")


def ids(page):
    return [r[0] for r in page.rows]


def walk(src, t, sort=(), filters=(), search=None, limit=3):
    """Follow next_cursor to the end; return all rows in order."""
    rows, cursor, guard = [], None, 0
    while True:
        page = src.page(t, list(sort), list(filters), search, limit, cursor)
        assert isinstance(page, Page)
        assert len(page.rows) <= limit
        rows.extend(page.rows)
        cursor = page.next_cursor
        guard += 1
        assert guard < 1000, "paging does not end"
        if cursor is None:
            return rows


class SourceContract:
    @pytest.fixture
    def make_source(self):
        raise NotImplementedError("override make_source in the adapter's test class")

    @pytest.fixture
    def src(self, make_source):
        source = make_source(DATASET)
        assert isinstance(source, Source)
        yield source
        source.close()

    # --- listing -----------------------------------------------------------
    def test_schemas(self, src):
        assert "schemas" in src.capabilities
        assert set(src.list_schemas()) == {"main", "sales"}

    def test_tables(self, src):
        main = {t.id.name: t for t in src.list_tables("main")}
        assert set(main) == {"person", "enrollment", "log", "person_names"}
        assert all(isinstance(t, Table) and t.id.schema == "main" for t in main.values())
        assert main["person"].kind == "table"
        assert main["person_names"].kind == "view"
        assert {t.id.name for t in src.list_tables("sales")} == {"orders", "order_line", "shipment"}

    def test_unknown_schema(self, src):
        with pytest.raises(SourceError) as e:
            src.list_tables("nope")
        assert e.value.code == "bad_request"

    def test_columns(self, src):
        cols = src.columns(PERSON)
        assert [c.name for c in cols] == ["id", "name", "city", "manager_id"]
        assert all(isinstance(c, Column) for c in cols)
        by = {c.name: c for c in cols}
        assert by["id"].pk == 1 and by["name"].pk == 0
        assert by["name"].nullable is False and by["city"].nullable is True
        assert by["name"].type.upper() == "TEXT"
        assert by["id"].hidden is False and by["id"].generated is False
        assert {c.name: c.default for c in src.columns(ENROLL)}["grade"] == "0"

    def test_primary_key(self, src):
        assert src.primary_key(PERSON) == ("id",)
        assert src.primary_key(ENROLL) == ("person_id", "course")
        assert src.primary_key(LOG) == ()

    def test_row_key(self, src):
        assert src.row_key(PERSON) == ("id",)
        # a PK that may repeat (SQLite: NULLs in a rowid table's non-INTEGER PK) gets the row id after it
        assert src.row_key(ENROLL) in (("person_id", "course"), ("person_id", "course", "rowid"))
        key = src.row_key(LOG)  # no PK: the engine's own row id, or all columns
        assert key == ("rowid",) or key == ("ts", "message")

    def test_foreign_keys_out(self, src):
        assert "fk_introspection" in src.capabilities
        fks = src.foreign_keys(PERSON)
        assert [(f.table, f.columns, f.ref_table, f.ref_columns) for f in fks] == [
            (PERSON, ("manager_id",), PERSON, ("id",))]
        (cross,) = src.foreign_keys(ORDERS)
        assert cross.ref_table == PERSON and cross.columns == ("person_id",)
        (comp,) = src.foreign_keys(SHIP)
        assert comp.columns == ("order_id", "line_no")
        assert comp.ref_table == LINE and comp.ref_columns == ("order_id", "line_no")
        assert src.foreign_keys(LOG) == []

    def test_foreign_keys_in(self, src):
        got = {(f.table, f.columns) for f in src.referenced_by(PERSON)}
        assert got == {(PERSON, ("manager_id",)), (ENROLL, ("person_id",)),
                       (ORDERS, ("person_id",))}
        assert {f.table for f in src.referenced_by(LINE)} == {SHIP}
        assert src.referenced_by(SHIP) == []

    def test_indexes(self, src):
        by = {i.name: i for i in src.indexes(SHIP)}
        assert any(i.columns == ("order_id", "line_no") and i.unique for i in by.values())
        assert any(i.columns == ("city",) and not i.unique for i in src.indexes(PERSON))

    def test_row_count(self, src):
        c = src.row_count(PERSON, 5.0)
        assert isinstance(c, Count) and c.n == 12 and c.exact is True
        assert src.row_count(LOG, 5.0).n == 6

    @pytest.mark.parametrize("table, filters, search", [  # table by its constant's name: an adapter may repoint it
        ("PERSON", [], None),
        ("PERSON", [Filter("city", "eq", "Oslo")], None),
        ("PERSON", [Filter("city", "is_null")], None),
        ("PERSON", [Filter("city", "not_null"), Filter("id", "gt", 3)], None),
        ("PERSON", [], "o"),
        ("PERSON", [Filter("id", "gt", 3)], "oslo"),
        ("PERSON", [Filter("name", "contains", "zzz")], None),
        ("ENROLL", [Filter("person_id", "eq", 1)], None),
        ("LOG", [Filter("message", "starts", "st")], None),
        ("VIEW", [Filter("id", "lt", 5)], None),
        ("ORDERS", [Filter("note", "contains", "gift")], None),
    ])
    def test_row_count_with_filters_equals_a_walk(self, src, table, filters, search):
        t = globals()[table]
        c = src.row_count(t, 5.0, filters, search)
        assert isinstance(c, Count) and c.exact is True
        assert c.n == len(walk(src, t, filters=filters, search=search))

    def test_row_count_with_filters_by_keyword(self, src):
        assert src.row_count(PERSON, 5.0, filters=[Filter("city", "eq", "Rome")]).n == 4
        assert src.row_count(PERSON, 5.0, search="").n == 12

    def test_row_count_unknown_filter_column(self, src):
        with pytest.raises(SourceError) as e:
            src.row_count(PERSON, 5.0, [Filter("nope", "eq", 1)])
        assert e.value.code == "bad_request"

    # --- sorting -----------------------------------------------------------
    def test_default_order_is_row_key(self, src):
        assert ids(src.page(PERSON, [], [], None, 100, None)) == list(range(1, 13))

    def test_page_shape(self, src):
        page = src.page(PERSON, [], [], None, 5, None)
        assert page.columns == ("id", "name", "city", "manager_id")
        assert page.key_columns == ("id",)
        assert all(isinstance(r, tuple) for r in page.rows)
        assert page.rows[0] == (1, "Ada", "Oslo", None)
        assert page.next_cursor is not None
        json.dumps(page.to_dict())  # JSON-friendly

    def test_sort_asc_with_ties_and_nulls(self, src):
        rows = src.page(PERSON, [Sort("city", "asc")], [], None, 100, None).rows
        cities = [r[2] for r in rows]
        assert cities == [None, None, "Bern", "Bern", "Oslo", "Oslo", "Oslo", "Oslo",
                          "Rome", "Rome", "Rome", "Rome"]
        for a, b in zip(rows, rows[1:]):  # ties fall back to the row key, ascending
            if a[2] == b[2]:
                assert a[0] < b[0]

    def test_sort_desc_with_ties_and_nulls(self, src):
        rows = src.page(PERSON, [Sort("city", "desc")], [], None, 100, None).rows
        cities = [r[2] for r in rows]
        assert cities == ["Rome"] * 4 + ["Oslo"] * 4 + ["Bern"] * 2 + [None] * 2
        for a, b in zip(rows, rows[1:]):
            if a[2] == b[2]:
                assert a[0] < b[0]

    def test_sort_two_columns(self, src):
        rows = src.page(ORDERS, [Sort("total", "desc"), Sort("id", "desc")], [], None,
                        100, None).rows
        assert [r[0] for r in rows] == [5, 2, 3, 1, 4, 6]

    # --- filters and search ---------------------------------------------------
    def f(self, src, t, column, op, value=None, sort=()):
        return src.page(t, list(sort), [Filter(column, op, value)], None, 100, None)

    def test_filter_eq_ne(self, src):
        assert ids(self.f(src, PERSON, "city", "eq", "Bern")) == [7, 11]
        # ne never matches NULL cells
        assert ids(self.f(src, PERSON, "city", "ne", "Oslo")) == [2, 5, 7, 9, 11, 12]

    def test_filter_lt_gt(self, src):
        assert ids(self.f(src, PERSON, "id", "lt", 3)) == [1, 2]
        assert ids(self.f(src, PERSON, "id", "gt", 10)) == [11, 12]

    def test_filter_contains_starts(self, src):
        assert ids(self.f(src, ORDERS, "note", "contains", "gift")) == [3, 4]  # case-insensitive
        assert ids(self.f(src, ORDERS, "note", "starts", "gi")) == [3, 4]
        assert ids(self.f(src, ORDERS, "note", "starts", "ift")) == []

    def test_filter_null(self, src):
        assert ids(self.f(src, PERSON, "city", "is_null")) == [4, 8]
        assert len(self.f(src, PERSON, "city", "not_null").rows) == 10

    def test_filters_combine(self, src):
        page = src.page(PERSON, [], [Filter("city", "eq", "Rome"), Filter("id", "gt", 5)],
                        None, 100, None)
        assert ids(page) == [9, 12]

    def test_search(self, src):
        assert ids(src.page(ORDERS, [], [], "gift", 100, None)) == [3, 4]
        assert ids(src.page(PERSON, [], [], "oslo", 100, None)) == [1, 3, 6, 10]
        assert ids(src.page(PERSON, [], [], "zzz", 100, None)) == []
        assert len(src.page(PERSON, [], [], None, 100, None).rows) == 12
        assert len(src.page(PERSON, [], [], "", 100, None).rows) == 12

    def test_search_ignores_non_text_columns(self, src):
        assert ids(src.page(ORDERS, [], [], "250", 100, None)) == []

    def test_search_with_filter(self, src):
        page = src.page(PERSON, [], [Filter("id", "gt", 3)], "oslo", 100, None)
        assert ids(page) == [6, 10]

    # --- paging ------------------------------------------------------------
    def test_walk_default(self, src):
        rows = walk(src, PERSON, limit=5)
        assert [r[0] for r in rows] == list(range(1, 13))

    def test_walk_non_unique_sort_no_duplicates(self, src):
        for direction in ("asc", "desc"):
            for limit in (1, 2, 3, 5, 11, 12, 13):
                rows = walk(src, PERSON, [Sort("city", direction)], limit=limit)
                keys = [r[0] for r in rows]
                assert sorted(keys) == list(range(1, 13)), (direction, limit)
                assert len(set(keys)) == 12
                one = src.page(PERSON, [Sort("city", direction)], [], None, 100, None).rows
                assert rows == one  # a walk equals the one-page order

    def test_walk_composite_key(self, src):
        rows = walk(src, ENROLL, [Sort("grade", "desc")], limit=3)
        assert len(rows) == 10 and len({(r[0], r[1]) for r in rows}) == 10

    def test_walk_no_pk_table(self, src):
        rows = walk(src, LOG, [Sort("ts", "desc")], limit=2)
        assert len(rows) == 6 and len(set(rows)) == 6

    def test_walk_with_filter_and_search(self, src):
        rows = walk(src, PERSON, [Sort("name", "desc")],
                    [Filter("id", "gt", 2)], "o", limit=2)
        assert sorted(r[0] for r in rows) == [3, 5, 6, 9, 10, 12]

    def test_last_page_has_no_cursor(self, src):
        assert src.page(PERSON, [], [], None, 12, None).next_cursor is None
        assert src.page(PERSON, [], [], None, 11, None).next_cursor is not None

    def test_max_limit_cap(self, src):
        assert MAX_LIMIT == 1000
        page = src.page(PERSON, [], [], None, MAX_LIMIT + 500, None)
        assert len(page.rows) == 12 and page.next_cursor is None

    def test_bad_limit(self, src):
        for bad in (0, -1):
            with pytest.raises(SourceError) as e:
                src.page(PERSON, [], [], None, bad, None)
            assert e.value.code == "bad_request"

    def test_bad_cursor(self, src):
        with pytest.raises(SourceError) as e:
            src.page(PERSON, [], [], None, 5, "not-a-cursor")
        assert e.value.code == "bad_request"

    def test_view_pages(self, src):
        assert src.primary_key(VIEW) == ()
        assert len(walk(src, VIEW, limit=5)) == 12

    # --- row_by_key ----------------------------------------------------------
    @staticmethod
    def _page_key(src, t, **pk):
        """The row key of the row with these PK values, taken from a page row as a viewer
        does (a row key may hold the engine's row id after the PK)."""
        page = src.page(t, [], [Filter(k, "eq", v) for k, v in pk.items()], None, 1, None)
        return {k: page.rows[0][page.columns.index(k)] for k in page.key_columns}

    def test_row_by_key_found(self, src):
        assert src.row_by_key(PERSON, {"id": 2}) == {
            "id": 2, "name": "Ben", "city": "Rome", "manager_id": 1}
        assert src.row_by_key(ENROLL, self._page_key(src, ENROLL, person_id=2, course="art")) == {
            "person_id": 2, "course": "art", "grade": None}

    def test_row_by_key_not_found(self, src):
        assert src.row_by_key(PERSON, {"id": 999}) is None
        key = {k: 1 for k in src.row_key(ENROLL)} | {"person_id": 2, "course": "nope"}
        assert src.row_by_key(ENROLL, key) is None

    def test_row_by_key_uses_page_key_columns(self, src):
        page = src.page(LOG, [], [], None, 1, None)
        row = page.rows[0]
        key = {k: row[page.columns.index(k)] for k in page.key_columns} \
            if all(k in page.columns for k in page.key_columns) else None
        if key is not None:  # an engine whose row key is a real column
            assert src.row_by_key(LOG, key) is not None

    # --- bad requests --------------------------------------------------------
    def test_unknown_table(self, src):
        bad = [TableId("main", "nope"), TableId("nope", "person"), TableId("main", "PERSON")]
        for t in bad:
            for call in (lambda: src.columns(t), lambda: src.primary_key(t),
                         lambda: src.foreign_keys(t), lambda: src.referenced_by(t),
                         lambda: src.indexes(t), lambda: src.row_count(t, 1.0),
                         lambda: src.row_key(t),
                         lambda: src.page(t, [], [], None, 5, None),
                         lambda: src.row_by_key(t, {"id": 1})):
                with pytest.raises(SourceError) as e:
                    call()
                assert e.value.code == "bad_request"

    def test_unknown_column(self, src):
        for kwargs in (
            {"sort": [Sort("nope", "asc")]},
            {"sort": [Sort("CITY", "asc")]},  # exact match only
            {"filters": [Filter("nope", "eq", 1)]},
        ):
            with pytest.raises(SourceError) as e:
                src.page(PERSON, kwargs.get("sort", []), kwargs.get("filters", []),
                         None, 5, None)
            assert e.value.code == "bad_request"
        with pytest.raises(SourceError) as e:
            src.row_by_key(PERSON, {"nope": 1})
        assert e.value.code == "bad_request"

    def test_bad_enum_strings(self, src):
        with pytest.raises(SourceError) as e:
            Sort("city", "sideways")
        assert e.value.code == "bad_request"
        with pytest.raises(SourceError) as e:
            Filter("city", "like", "x")
        assert e.value.code == "bad_request"

    # --- details: ddl and column statistics -------------------------------------
    def test_ddl(self, src):
        sql = src.ddl(PERSON)
        assert isinstance(sql, str) and sql.upper().startswith("CREATE TABLE") and "person" in sql
        view = src.ddl(VIEW)
        assert view is None or view.upper().startswith("CREATE VIEW")
        for t in (TableId("main", "nope"), TableId("nope", "person"), TableId("main", "PERSON")):
            with pytest.raises(SourceError) as e:
                src.ddl(t)
            assert e.value.code == "bad_request"

    def test_column_stats_numbers(self, src):
        s = src.column_stats(ENROLL, "grade", 5.0)
        assert isinstance(s, ColumnStats)
        assert (s.filled, s.nulls, s.distinct, s.min, s.max) == (9, 1, 4, 2, 5)
        assert s.avg == pytest.approx(35 / 9)
        assert s.top == ((4, 3), (5, 3), (3, 2), (2, 1))  # n descending, ties by value
        assert s.exact is True and s.stopped == ()
        assert json.loads(json.dumps(s.to_dict()))["top"][0] == [4, 3]

    def test_column_stats_text_with_ties(self, src):
        s = src.column_stats(PERSON, "city", 5.0)
        assert (s.filled, s.nulls, s.distinct, s.min, s.max, s.avg) == (10, 2, 3, "Bern", "Rome", None)
        assert s.top == (("Oslo", 4), ("Rome", 4), ("Bern", 2))

    def test_column_stats_top_is_five(self, src):
        s = src.column_stats(PERSON, "id", 5.0)
        assert s.top == tuple((i, 1) for i in range(1, 6))
        assert (s.distinct, s.avg) == (12, pytest.approx(6.5))

    def test_column_stats_of_a_view(self, src):
        s = src.column_stats(VIEW, "name", 5.0)
        assert (s.filled, s.nulls, s.distinct, s.min, s.max) == (12, 0, 12, "Ada", "Lou")

    def test_column_stats_blob_and_empty(self, make_source):
        data = {"main": {
            "b": {"kind": "table", "fks": [], "indexes": [],
                  "columns": [{"name": "id", "type": "INTEGER", "nullable": False, "pk": 1},
                              {"name": "data", "type": "BLOB"}, {"name": "v", "type": "TEXT"}],
                  "rows": [(1, bytes([1, 2]), None), (2, None, None), (3, bytes([1, 2]), None),
                           (4, bytes([255]), None)]},
            "e": {"kind": "table", "fks": [], "indexes": [],
                  "columns": [{"name": "id", "type": "INTEGER", "nullable": False, "pk": 1},
                              {"name": "v", "type": "REAL"}],
                  "rows": []},
        }}
        with make_source(data) as src:
            blob = src.column_stats(TableId("main", "b"), "data", 5.0)
            assert (blob.filled, blob.nulls, blob.distinct) == (3, 1, 2)  # counts only
            assert (blob.min, blob.max, blob.avg, blob.top) == (None, None, None, None)
            assert blob.exact is True and blob.stopped == ()
            for s in (src.column_stats(TableId("main", "b"), "v", 5.0),
                      src.column_stats(TableId("main", "e"), "v", 5.0)):
                assert (s.filled, s.distinct, s.min, s.max, s.avg, s.top) == (0, 0, None, None, None, ())
            assert src.column_stats(TableId("main", "b"), "v", 5.0).nulls == 4
            assert src.column_stats(TableId("main", "e"), "v", 5.0).nulls == 0

    def test_column_stats_refuses(self, src):
        for t, column in ((PERSON, "nope"), (PERSON, "CITY"), (PERSON, None), (PERSON, 1),
                          (LOG, "rowid"),  # the engine's row id is a key, not a column
                          (TableId("main", "nope"), "id"), (TableId("main", "PERSON"), "id")):
            with pytest.raises(SourceError) as e:
                src.column_stats(t, column, 5.0)
            assert e.value.code == "bad_request", (t, column)
        for limit in ("1", None, True):
            with pytest.raises(SourceError) as e:
                src.column_stats(PERSON, "id", limit)
            assert e.value.code == "bad_request"

    @pytest.mark.parametrize("table, column", [("PERSON", "city"), ("ENROLL", "grade")])
    def test_column_stats_out_of_time_is_consistent(self, src, table, column):
        """A tiny limit may stop parts (SQLite) or none (in memory): each field is either the
        full answer's or None with its name in `stopped`."""
        t = globals()[table]
        full, s = src.column_stats(t, column, 5.0), src.column_stats(t, column, 1e-9)
        assert s.stopped == tuple(n for n in STAT_PARTS if n in s.stopped)
        assert s.exact is (not s.stopped)
        for name in STAT_PARTS:
            if name in s.stopped:
                assert getattr(s, name) is None, name
            elif name == "avg":
                assert s.avg == pytest.approx(full.avg)
            else:
                assert getattr(s, name) == getattr(full, name), name

    # --- the rest ------------------------------------------------------------
    def test_execute_readonly(self, src):
        if "query" in src.capabilities:
            page = src.execute_readonly("SELECT 1", 10, 5.0)
            assert isinstance(page, Page)
        else:
            with pytest.raises(SourceError) as e:
                src.execute_readonly("SELECT 1", 10, 5.0)
            assert e.value.code == "refused"

    def test_change_token(self, src):
        if "change_token" in src.capabilities:
            token = src.change_token()
            assert isinstance(token, str) and src.change_token() == token
        else:
            assert src.change_token() is None

    def test_capabilities_known(self, src):
        assert isinstance(src.capabilities, frozenset)
        assert src.capabilities <= {"schemas", "fk_introspection", "change_token", "query"}

    def test_quote_ident(self, src):
        assert src.quote_ident("a") == '"a"'
        assert src.quote_ident('we"ird') == '"we""ird"'

    def test_context_manager_closes(self, make_source):
        with make_source(DATASET) as s:
            assert s.list_schemas()
        with pytest.raises(SourceError) as e:
            s.list_schemas()
        assert e.value.code == "gone"
        s.close()  # closing twice is harmless
