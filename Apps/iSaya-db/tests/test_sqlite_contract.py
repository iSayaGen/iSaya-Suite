"""The shared source contract on the SQLite adapter, plus SQLite edge cases on small temp files.

SQLite differs from the reference data in one way: one file is one schema. ATTACH is
switched off (decision 0002), and a foreign key cannot point into another file. So the
builder puts the "sales" tables into "main" too, the suite's ORDERS / LINE / SHIP ids are
pointed at "main", and only the two listing tests are replaced by what SQLite really does.
"""
import sqlite3

import pytest

import tests.contract as contract
from isaya_db.adapters import open_source
from isaya_db.adapters.sqlite import OFFSET_CAP, SqliteSource
from isaya_db.source import Filter, Sort, SourceError, SourceRef, TableId
from tests.contract import DATASET, SourceContract, walk

# The builder defines each view of the dataset so that it yields the dataset's rows.
VIEWS = {"person_names": "SELECT id, name FROM person"}


def build(path, data) -> str:
    """Write `data` (the DEMO_DATA format) into a new SQLite file; every schema goes to main."""
    q = SqliteSource.quote_ident
    con = sqlite3.connect(path)
    try:
        for tables in data.values():
            for name, spec in tables.items():
                if spec["kind"] != "table":
                    continue
                parts = []
                for c in spec["columns"]:
                    col = f'{q(c["name"])} {c.get("type", "")}'
                    if c.get("nullable") is False:
                        col += " NOT NULL"
                    if c.get("default") is not None:
                        col += f' DEFAULT {c["default"]}'
                    parts.append(col)
                pk = [c["name"] for c in sorted(spec["columns"], key=lambda c: c.get("pk", 0))
                      if c.get("pk")]
                if pk:
                    parts.append(f"PRIMARY KEY ({', '.join(q(k) for k in pk)})")
                for f in spec["fks"]:
                    parts.append(f"FOREIGN KEY ({', '.join(q(k) for k in f['columns'])}) "
                                 f"REFERENCES {q(f['ref_table'][1])} "
                                 f"({', '.join(q(k) for k in f['ref_columns'])})")
                con.execute(f"CREATE TABLE {q(name)} ({', '.join(parts)})")
                marks = ", ".join("?" * len(spec["columns"]))
                con.executemany(f"INSERT INTO {q(name)} VALUES ({marks})", spec["rows"])
                for i in spec["indexes"]:
                    con.execute(f"CREATE {'UNIQUE ' if i['unique'] else ''}INDEX {q(i['name'])} "
                                f"ON {q(name)} ({', '.join(q(k) for k in i['columns'])})")
        for tables in data.values():
            for name, spec in tables.items():
                if spec["kind"] == "view":
                    con.execute(f"CREATE VIEW {q(name)} AS {VIEWS[name]}")
                    assert con.execute(f"SELECT * FROM {q(name)}").fetchall() == spec["rows"]
        con.commit()
    finally:
        con.close()
    return str(path)


def by_page_key(src, t, page, row) -> dict:
    """row_by_key with the key taken from a page row, as a viewer does."""
    return src.row_by_key(t, {k: row[page.columns.index(k)] for k in page.key_columns})


class TestSqliteContract(SourceContract):
    @pytest.fixture
    def make_source(self, tmp_path):
        made = []

        def make(data):
            path = tmp_path / f"contract{len(made)}.db"
            made.append(path)
            return open_source(SourceRef("sqlite", build(path, data), {}))
        return make

    @pytest.fixture(autouse=True)
    def _sales_in_main(self, monkeypatch):
        for const, name in (("ORDERS", "orders"), ("LINE", "order_line"), ("SHIP", "shipment")):
            monkeypatch.setattr(contract, const, TableId("main", name))

    def test_schemas(self, src):  # replaces the suite's: one file is one schema
        assert "schemas" not in src.capabilities
        assert src.list_schemas() == ["main"]

    def test_tables(self, src):  # replaces the suite's: the sales tables live in main
        main = {t.id.name: t.kind for t in src.list_tables("main")}
        assert main == {"person": "table", "enrollment": "table", "log": "table",
                        "person_names": "view", "orders": "table", "order_line": "table",
                        "shipment": "table"}
        with pytest.raises(SourceError) as e:
            src.list_tables("sales")
        assert e.value.code == "bad_request"

    def test_no_pk_rows_carry_their_key(self, src):
        """`log` has no PK: its key is the rowid, which every page row carries first."""
        log = contract.LOG
        page = src.page(log, [], [], None, 100, None)
        assert page.key_columns == ("rowid",) and page.columns[0] == "rowid"
        visible = tuple(c.name for c in src.columns(log))
        assert page.columns[1:] == visible and len(page.rows) == 6
        for row in page.rows:
            assert by_page_key(src, log, page, row) == dict(zip(visible, row[1:]))
        rows = walk(src, log, [Sort("ts", "desc")], limit=2)
        assert sorted(rows) == sorted(page.rows)  # the keyset walk is still complete


# --- SQLite specifics ---------------------------------------------------------------------

@pytest.fixture
def db(tmp_path):
    """A factory: run a SQL script into a fresh file and open it."""
    def make(script, name="edge.db"):
        path = tmp_path / name
        con = sqlite3.connect(path)
        con.executescript(script)
        con.close()
        return SqliteSource(str(path))
    return make


def T(name):
    return TableId("main", name)


def all_rows(src, t, sort=(), filters=(), search=None, limit=2):
    return walk(src, t, sort, filters, search, limit=limit)


def test_registered_and_capabilities(tmp_path):
    path = build(tmp_path / "r.db", DATASET)
    with open_source(SourceRef("sqlite", path)) as s:
        assert isinstance(s, SqliteSource)
        assert s.capabilities == {"fk_introspection", "change_token", "query"}
        assert s.execute_readonly("SELECT 1", 10, 1.0).rows == [(1,)]
        with pytest.raises(SourceError) as e:
            s.execute_readonly("DELETE FROM t", 10, 1.0)
        assert e.value.code == "refused"


def test_shadowed_rowid_name(db):
    s = db('CREATE TABLE x ("rowid" TEXT, v INTEGER);'
           "INSERT INTO x VALUES ('a', 1), ('a', 2), (NULL, 3);")
    assert s.row_key(T("x")) == ("_rowid_",)
    page = s.page(T("x"), [], [], None, 10, None)
    assert page.columns == ("_rowid_", "rowid", "v") and page.key_columns == ("_rowid_",)
    assert page.rows == [(1, "a", 1), (2, "a", 2), (3, None, 3)]
    assert s.row_by_key(T("x"), {"_rowid_": 2}) == {"rowid": "a", "v": 2}
    s2 = db('CREATE TABLE y ("rowid" TEXT, "_ROWID_" TEXT, v INTEGER);'
            "INSERT INTO y VALUES ('a', 'b', 1);", name="y.db")
    assert s2.row_key(T("y")) == ("oid",)


def test_empty_table_and_all_null_sort(db):
    s = db("CREATE TABLE e (id INTEGER PRIMARY KEY, v TEXT);"
           "CREATE TABLE n (id INTEGER PRIMARY KEY, v TEXT);"
           "INSERT INTO n (v) VALUES (NULL), (NULL), (NULL), (NULL), (NULL);")
    page = s.page(T("e"), [Sort("v", "desc")], [], "x", 10, None)
    assert page.rows == [] and page.next_cursor is None
    assert s.row_count(T("e"), 1.0).n == 0
    for d in ("asc", "desc"):
        assert [r[0] for r in all_rows(s, T("n"), [Sort("v", d)])] == [1, 2, 3, 4, 5]


def test_non_integer_pk_with_nulls_pages_completely(db):
    # A rowid table's TEXT primary key may hold several NULLs (old SQLite quirk).
    s = db("CREATE TABLE k (code TEXT PRIMARY KEY, v INTEGER);"
           "INSERT INTO k VALUES (NULL, 1), (NULL, 2), ('a', 3), (NULL, 4), ('b', 5);")
    rows = all_rows(s, T("k"), limit=1)
    assert sorted(r[-1] for r in rows) == [1, 2, 3, 4, 5]


def test_non_integer_pk_with_two_nulls_opens_each_row(db):
    # Two NULL keys: the rowid after the PK keeps them apart, so the second row opens itself.
    s = db("CREATE TABLE t (name TEXT PRIMARY KEY, v);"
           "INSERT INTO t VALUES (NULL, 'first'), (NULL, 'second');")
    assert s.row_key(T("t")) == ("name", "rowid")
    page = s.page(T("t"), [], [], None, 10, None)
    assert page.columns == ("rowid", "name", "v") and page.key_columns == ("name", "rowid")
    assert [by_page_key(s, T("t"), page, r) for r in page.rows] == [
        {"name": None, "v": "first"}, {"name": None, "v": "second"}]


def test_sort_filter_search_together_and_like_escape(db):
    s = db("CREATE TABLE p (id INTEGER PRIMARY KEY, name varchar(20), code, n REAL);"
           "INSERT INTO p VALUES (1, '50% off', 'a_b', 1.5), (2, '50 percent', 'axb', 2),"
           " (3, 'x_y', 'a\\b', NULL), (4, 'X%Y', 'A_B', 4), (5, NULL, NULL, 5);")
    assert [r[0] for r in s.page(T("p"), [], [Filter("name", "contains", "%")], None, 9, None).rows] \
        == [1, 4]
    assert [r[0] for r in s.page(T("p"), [], [Filter("code", "contains", "_")], None, 9, None).rows] \
        == [1, 4]
    assert [r[0] for r in s.page(T("p"), [], [Filter("code", "starts", "a\\")], None, 9, None).rows] \
        == [3]
    # varchar(20) is a text column for search, "code" (no type) is searched through CAST; REAL is not
    assert [r[0] for r in s.page(T("p"), [], [], "50", 9, None).rows] == [1, 2]
    assert [r[0] for r in s.page(T("p"), [], [], "a_b", 9, None).rows] == [1, 4]
    rows = all_rows(s, T("p"), [Sort("n", "desc")], [Filter("id", "gt", 1)], "x", limit=1)
    assert [r[0] for r in rows] == [4, 2, 3]


def test_quoted_names_everywhere(db):
    s = db('CREATE TABLE "we""ird name" ("the id" INTEGER PRIMARY KEY, "a ""b""" TEXT,'
           ' "c d" INTEGER REFERENCES "we""ird name"("the id"));'
           "CREATE INDEX \"i \"\"x\"\"\" ON \"we\"\"ird name\" (\"a \"\"b\"\"\");"
           "INSERT INTO \"we\"\"ird name\" VALUES (1, 'q\"t', NULL), (2, 'z', 1), (3, 'q', 2);")
    t = T('we"ird name')
    assert [c.name for c in s.columns(t)] == ["the id", 'a "b"', "c d"]
    rows = all_rows(s, t, [Sort('a "b"', "desc")], [Filter('a "b"', "starts", "q")], "q", limit=1)
    assert [r[0] for r in rows] == [1, 3]
    (fk,) = s.foreign_keys(t)
    assert fk.columns == ("c d",) and fk.ref_table == t and fk.ref_columns == ("the id",)
    assert [i.columns for i in s.indexes(t)] == [('a "b"',)]
    assert s.row_by_key(t, {"the id": 2}) == {"the id": 2, 'a "b"': "z", "c d": 1}


def test_injection_is_only_data(db):
    s = db("CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT); INSERT INTO a VALUES (1, 'x');")
    evil = "x'; DROP TABLE a; --"
    assert s.page(T("a"), [], [Filter("v", "eq", evil)], evil, 5, None).rows == []
    for bad in ('v" DESC; DROP TABLE a; --', "1=1"):
        with pytest.raises(SourceError) as e:
            s.page(T("a"), [Sort(bad)], [], None, 5, None)
        assert e.value.code == "bad_request"
    with pytest.raises(SourceError):
        s.columns(T("a; DROP TABLE a"))
    assert s.row_count(T("a"), 1.0).n == 1


def test_cursor_of_another_query_is_refused(db):
    s = db("CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT);"
           "INSERT INTO a (v) VALUES ('a'), ('b'), ('c');")
    cur = s.page(T("a"), [Sort("v")], [], None, 1, None).next_cursor
    for other in (dict(sort=[Sort("v", "desc")]), dict(search="a"),
                  dict(filters=[Filter("id", "gt", 0)])):
        with pytest.raises(SourceError) as e:
            s.page(T("a"), other.get("sort", [Sort("v")]), other.get("filters", []),
                   other.get("search"), 1, cur)
        assert e.value.code == "bad_request"


def test_keyset_cursor_after_change_stays_valid(tmp_path):
    """Chosen behaviour: a keyset cursor keeps working after the file changed. It continues
    after the last row seen, in the current data; it never repeats or invents a row."""
    path = tmp_path / "c.db"
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT);"
                      "INSERT INTO a VALUES (1,'a'), (2,'b'), (3,'c'), (4,'d');")
    con.close()
    s = SqliteSource(str(path))
    first = s.page(T("a"), [Sort("v")], [], None, 2, None)
    con = sqlite3.connect(path)
    con.executescript("DELETE FROM a WHERE id = 3; INSERT INTO a VALUES (5, 'a0'), (6, 'e');")
    con.close()
    rest = s.page(T("a"), [Sort("v")], [], None, 10, first.next_cursor)
    assert [r[0] for r in first.rows] == [1, 2]
    assert [r[0] for r in rest.rows] == [4, 6]


def test_offset_cursor_after_change_is_refused(tmp_path):
    path = tmp_path / "v.db"
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT);"
                      "INSERT INTO a VALUES (1,'a'), (2,'a'), (3,'b');"
                      "CREATE VIEW w AS SELECT v FROM a;")
    con.close()
    s = SqliteSource(str(path))
    assert s.row_key(T("w")) == ("v",)
    assert [r[0] for r in all_rows(s, T("w"), limit=1)] == ["a", "a", "b"]  # duplicates kept
    cur = s.page(T("w"), [], [], None, 1, None).next_cursor
    con = sqlite3.connect(path)
    con.execute("INSERT INTO a VALUES (4, 'c')")
    con.commit()
    con.close()
    with pytest.raises(SourceError) as e:
        s.page(T("w"), [], [], None, 1, cur)
    assert e.value.code == "bad_request"


def test_offset_cap(db, monkeypatch):
    import isaya_db.adapters.sqlite as mod
    s = db("CREATE TABLE a (v TEXT); INSERT INTO a VALUES ('a'), ('b'), ('c');"
           "CREATE VIEW w AS SELECT v FROM a;")
    monkeypatch.setattr(mod, "OFFSET_CAP", 1)
    cur = s.page(T("w"), [], [], None, 1, None).next_cursor
    cur = s.page(T("w"), [], [], None, 1, cur).next_cursor  # offset 2 > cap 1
    with pytest.raises(SourceError) as e:
        s.page(T("w"), [], [], None, 1, cur)
    assert e.value.code == "bad_request" and "1" in e.value.message
    assert OFFSET_CAP == 200_000


def test_file_deleted_between_calls(tmp_path):
    path = tmp_path / "g.db"
    sqlite3.connect(path).close()  # a 0-byte file is not SQLite to us
    with pytest.raises(SourceError) as e:
        SqliteSource(str(path))
    assert e.value.code == "not_sqlite"
    build(path.with_name("g2.db"), DATASET)
    s = SqliteSource(str(path.with_name("g2.db")))
    assert s.row_count(T("person"), 1.0).n == 12
    path.with_name("g2.db").unlink()
    for call in (lambda: s.list_tables("main"), lambda: s.page(T("person"), [], [], None, 5, None),
                 s.change_token):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "gone"


def test_unc_and_relative_locators_refused_without_disk():
    for raw in (r"\\server\share\x.db", "//server/share/x.db", r"\\?\C:\x.db", r"\\.\C:\x.db"):
        with pytest.raises(SourceError) as e:
            SqliteSource(raw)
        assert e.value.code == "refused"
    for raw in ("x.db", "", None):
        with pytest.raises(SourceError) as e:
            SqliteSource(raw)
        assert e.value.code == "bad_request"


def test_messages_never_name_the_path(tmp_path):
    path = tmp_path / "secret-name.db"
    path.write_bytes(b"not a database at all, just text")
    with pytest.raises(SourceError) as e:
        SqliteSource(str(path))
    assert "secret-name" not in str(e.value) and str(tmp_path) not in str(e.value)


def test_search_also_finds_text_in_columns_with_no_declared_type(db):
    src = db("CREATE TABLE t(a, b INTEGER); INSERT INTO t VALUES ('needle here', 1), (42, 2), ('x', 3);"
             "CREATE VIEW v AS SELECT a || '!' AS shout FROM t;")
    assert [r[1] for r in all_rows(src, T("t"), search="needle", limit=10)] == ["needle here"]
    assert [r[1] for r in all_rows(src, T("t"), search="42", limit=10)] == [42]
    assert [r[0] for r in all_rows(src, T("v"), search="needle", limit=10)] == ["needle here!"]


def test_the_change_token_of_an_unreadable_file_is_a_clean_error(db, monkeypatch):
    from isaya_db.adapters import sqlite_access
    src = db("CREATE TABLE t(a);")
    def refuse(p):
        raise PermissionError(13, "denied")
    monkeypatch.setattr(sqlite_access.os, "stat", refuse)
    with pytest.raises(SourceError) as e:
        src.change_token()
    assert e.value.code == "locked"
