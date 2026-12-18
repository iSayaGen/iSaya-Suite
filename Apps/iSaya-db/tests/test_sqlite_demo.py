"""The SQLite adapter on the generated demo database: every table kind and odd case."""
import sqlite3
import time

import pytest

from isaya_db.adapters.sqlite import SqliteSource
from isaya_db.source import Count, Filter, Sort, SourceError, TableId
from tests.contract import walk
from tools.make_demo_db import _fts5_available, make_demo

ROWS = 5000
FTS = _fts5_available()


def T(name):
    return TableId("main", name)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make_demo(tmp_path_factory.mktemp("demo") / "demo.db", rows=ROWS)


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    return make_demo(tmp_path_factory.mktemp("big") / "demo.db", rows=100_000)


@pytest.fixture
def src(demo):
    with SqliteSource(str(demo)) as s:
        yield s


def test_every_table_listed_with_its_kind(src):
    kinds = {t.id.name: t.kind for t in src.list_tables("main")}
    plain = {"_isaya_demo", "countries", "genres", "artists", "albums", "discs", "tracks",
             "staff", "playlists", "playlist_tracks", "import_log", "returns", "order",
             'artist "alias"', "legacy_ids", "plays"}
    assert {n for n, k in kinds.items() if k == "table"} == plain
    assert kinds["album_summary"] == "view"
    if FTS:
        assert kinds["track_fts"] == "virtual"
        shadows = {n for n, k in kinds.items() if k == "shadow"}
        assert shadows == {f"track_fts_{s}" for s in ("data", "idx", "content", "docsize", "config")}
    assert {n for n, k in kinds.items() if k == "system"} <= {"sqlite_sequence", "sqlite_stat1"}


def test_wide_demo_lists_and_links(tmp_path):
    path = make_demo(tmp_path / "wide.db", wide=True, rows=10)
    with SqliteSource(str(path)) as s:
        names = {t.id.name for t in s.list_tables("main")}
        assert {f"t{i:03d}" for i in range(120)} <= names
        assert {f.table.name for f in s.referenced_by(T("t001"))} == {"t003", "t004"}
        (up,) = s.foreign_keys(T("t004"))
        assert up.ref_table == T("t001") and up.ref_columns == ("id",)


@pytest.mark.parametrize("name, sort_col", [("order", "unit price"), ('artist "alias"', "alias")])
def test_odd_names_readable_sortable_filterable(src, name, sort_col):
    t = T(name)
    assert sort_col in [c.name for c in src.columns(t)]
    rows = walk(src, t, [Sort(sort_col, "desc")], limit=7)
    n = src.row_count(t, 2.0).n
    assert len(rows) == n and len({r[0] for r in rows}) == n
    i = [c.name for c in src.columns(t)].index(sort_col)
    vals = [r[i] for r in rows]
    nonnull = [v for v in vals if v is not None]
    assert nonnull == sorted(nonnull, reverse=True) and vals[len(nonnull):] == [None] * (n - len(nonnull))
    some = nonnull[0]
    page = src.page(t, [], [Filter(sort_col, "eq", some)], None, 100, None)
    assert page.rows and all(r[i] == some for r in page.rows)


def test_legacy_ids_key_is_not_the_rowid_column(src):
    t = T("legacy_ids")
    assert src.row_key(t) == ("id",)
    page = src.page(t, [Sort("rowid", "desc")], [], None, 3, None)
    assert page.columns == ("id", "rowid", "note")
    assert [r[1] for r in page.rows] == ["OLD-1010", "OLD-1009", "OLD-1008"]
    assert src.row_by_key(t, {"id": 3})["rowid"] == "OLD-1003"


@pytest.mark.parametrize("name", ["countries", "import_log"])
def test_without_rowid_and_no_pk_page_completely(src, name):
    t = T(name)
    n = src.row_count(t, 2.0).n
    key = src.row_key(t)
    assert key == (("code",) if name == "countries" else ("rowid",))
    with src._read() as con:  # WITHOUT ROWID: no rowid found (not the string 'rowid')
        assert (src._meta(con, t).rowid is None) == (name == "countries")
    for d in ("asc", "desc"):
        sort_col = "region" if name == "countries" else "status"
        rows = walk(src, t, [Sort(sort_col, d)], limit=3)
        everything = src.page(t, [], [], None, 1000, None).rows
        assert len(rows) == n == len(everything)
        assert sorted(map(repr, rows)) == sorted(map(repr, everything))  # each row once


def test_import_log_rows_open_by_their_key(src):
    """No PK: the key is the rowid, carried as each page row's first column."""
    t = T("import_log")
    visible = tuple(c.name for c in src.columns(t))
    page = src.page(t, [Sort("status", "desc")], [], None, 1000, None)
    assert page.key_columns == ("rowid",) and page.columns == ("rowid",) + visible
    assert len({r[0] for r in page.rows}) == len(page.rows) == src.row_count(t, 2.0).n
    for row in page.rows:
        key = {k: row[page.columns.index(k)] for k in page.key_columns}
        assert src.row_by_key(t, key) == dict(zip(visible, row[1:]))
    assert src.row_by_key(t, {"rowid": 10**9}) is None


def test_mixed_type_sort_column_walks_once(src):
    """import_log.logged_at holds text, int, float, '' and NULL."""
    t = T("import_log")
    one = src.page(t, [Sort("logged_at")], [], None, 1000, None).rows
    for d in ("asc", "desc"):
        for limit in (1, 3, 7):
            rows = walk(src, t, [Sort("logged_at", d)], limit=limit)
            assert len(rows) == 40
            assert sorted(map(repr, rows)) == sorted(map(repr, one))
            if d == "asc" and limit == 3:
                assert rows == one


def test_composite_fk_and_self_reference(src):
    fks = {f.ref_table.name: f for f in src.foreign_keys(T("tracks"))}
    assert fks["discs"].columns == ("album_id", "disc_no")
    assert fks["discs"].ref_columns == ("album_id", "disc_no")
    assert fks["genres"].columns == ("genre_id",) and fks["genres"].ref_columns == ("id",)
    (self_ref,) = src.foreign_keys(T("staff"))
    assert self_ref.ref_table == T("staff") and self_ref.columns == ("manager_id",)
    incoming = {(f.table.name, f.columns) for f in src.referenced_by(T("staff"))}
    assert incoming == {("staff", ("manager_id",)), ("playlists", ("curator_id",))}
    assert {(f.table.name, f.columns) for f in src.referenced_by(T("discs"))} == {
        ("tracks", ("album_id", "disc_no"))}
    pt = {f.ref_table.name for f in src.foreign_keys(T("playlist_tracks"))}
    assert pt == {"playlists", "tracks"}


@pytest.mark.skipif(not FTS, reason="FTS5 not in this SQLite")
def test_fts_virtual_table(src):
    t = T("track_fts")
    cols = src.columns(t)
    assert [(c.name, c.hidden) for c in cols][:1] == [("title", False)]
    assert any(c.hidden for c in cols)
    assert src.row_key(t) == ("rowid",)
    rows = walk(src, t, [Sort("title")], limit=200)
    assert len(rows) == src.row_count(t, 2.0).n
    assert src.page(t, [], [], None, 5, None).columns == ("rowid", "title")  # key first


def test_view_pages(src):
    t = T("album_summary")
    assert src.primary_key(t) == ()
    rows = walk(src, t, [Sort("tracks", "desc")], limit=17)
    assert len(rows) == 90 == src.row_count(t, 2.0).n


def test_blobs_come_back_as_bytes(src):
    row = src.row_by_key(T("albums"), {"id": 1})
    assert isinstance(row["cover"], bytes) and row["cover"].startswith(b"\x89PNG")
    page = src.page(T("tracks"), [], [Filter("id", "eq", 1)], None, 1, None)
    assert isinstance(page.rows[0][8], bytes) and len(page.rows[0][8]) == 200 * 1024


def test_blob_sort_walk(src):
    """A cursor that carries a BLOB value (sample column) round-trips."""
    rows = walk(src, T("tracks"), [Sort("sample", "desc")], limit=50)
    assert len(rows) == src.row_count(T("tracks"), 2.0).n == len({r[0] for r in rows})


def test_plays_keyset_walk_non_unique_sort(src):
    rows = walk(src, T("plays"), [Sort("track_id", "desc")], limit=1000)
    assert len(rows) == ROWS and len({r[0] for r in rows}) == ROWS
    keys = [(-r[1], r[0]) for r in rows]
    assert keys == sorted(keys)


def test_page_from_100k_rows_is_fast(big):
    with SqliteSource(str(big)) as s:
        t = T("plays")
        first = s.page(t, [Sort("id", "desc")], [], None, 50, None)
        times = []
        for _ in range(5):
            t0 = time.perf_counter()
            s.page(t, [Sort("id", "desc")], [], None, 50, first.next_cursor)
            times.append(time.perf_counter() - t0)
        assert min(times) < 0.1, times
        assert s.row_count(t, 2.0).n == 100_000


def test_slow_read_hits_timeout(demo):
    with SqliteSource(str(demo)) as s:
        s.deadline = 1e-6
        with pytest.raises(SourceError) as e:
            s.page(T("plays"), [Sort("played_at")], [], "zzz", 50, None)
        assert e.value.code == "timeout"
    with SqliteSource(str(demo)) as s:
        c = s.row_count(T("album_summary"), 1e-6)  # a view: a lower bound, not exact
        assert c.exact is False and 0 <= c.n < 90


def test_table_count_is_stepped_so_the_deadline_applies(big):
    """A plain COUNT(*) is one `Count` step the deadline cannot stop; ours must not be."""
    with SqliteSource(str(big)) as s:
        t = T("plays")
        with s._read() as con:
            meta = s._meta(con, t)
            ops = [r[1] for r in con.execute("EXPLAIN " + s._count_sql(meta)).fetchall()]
        assert "Count" not in ops
        times = []
        for _ in range(3):
            t0 = time.perf_counter()
            assert s.row_count(t, 2.0) == Count(100_000, True)
            times.append(time.perf_counter() - t0)
        assert min(times) < 0.5, times  # well under the 2 s deadline
        for limit in (0, 1e-6):
            t0 = time.perf_counter()
            c = s.row_count(t, limit)
            elapsed = time.perf_counter() - t0
            assert c.exact is False and c.n == 100_000  # max(rowid): no deletes here
            assert elapsed < limit + 0.05, elapsed


def test_table_count_estimate(demo, tmp_path):
    """The table estimate path, called directly: sqlite_stat1 when present, else max(rowid)."""
    with SqliteSource(str(demo)) as s:
        meta = None
        with s._read() as con:
            meta = s._meta(con, T("plays"))
        assert s._estimate(meta) == ROWS
    path = tmp_path / "stat.db"
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE a (id INTEGER PRIMARY KEY, v TEXT); CREATE INDEX av ON a(v);"
                      "INSERT INTO a (v) VALUES ('x'), ('y'), ('z'); ANALYZE;"
                      "DELETE FROM a WHERE id = 3;")
    con.close()
    with SqliteSource(str(path)) as s:
        with s._read() as con:
            meta = s._meta(con, T("a"))
        assert s._estimate(meta) == 3  # stat1 is from before the delete: an estimate
        kinds = {t.id.name: t.kind for t in s.list_tables("main")}
        assert kinds["sqlite_stat1"] == "system"
