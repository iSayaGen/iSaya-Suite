"""The details routes on a generated demo database: GET /ddl (the stored CREATE statement) and POST /colstats (value
statistics of one column), their checks, the encoder on their values, the deadline, and no path in any answer. Also that
every statistics query of the SQLite adapter can be stopped by the deadline."""
import sqlite3

import pytest

from isaya_db import api
from isaya_db.adapters import sqlite_access as access
from isaya_db.adapters.sqlite import SqliteSource, _stat_parts
from isaya_db.source import STAT_PARTS, TableId
from tests.test_api import FTS, T, client, demo, get, isolated, ok, open_file, post, sid  # noqa: F401  (fixtures)


def direct(demo, sql, params=()):
    """A plain read-only query on the generated demo, to compare the answers with."""
    con = sqlite3.connect(f"{demo.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def stats(client, sid, table, column):
    return post(client, sid, "colstats", {"table": T(table), "column": column})


# --- ddl -----------------------------------------------------------------------------------------

def test_ddl_of_a_table_a_view_and_a_without_rowid_table(client, sid):
    tracks = ok(get(client, sid, "ddl", schema="main", name="tracks"))
    assert set(tracks) == {"sql"} and tracks["sql"].startswith("CREATE TABLE tracks (")
    assert "FOREIGN KEY (album_id, disc_no) REFERENCES discs" in tracks["sql"]
    assert ok(get(client, sid, "ddl", schema="main", name="album_summary"))["sql"].startswith("CREATE VIEW album_summary AS")
    assert ok(get(client, sid, "ddl", schema="main", name="countries"))["sql"].endswith("WITHOUT ROWID")
    assert ok(get(client, sid, "ddl", schema="main", name='artist "alias"'))["sql"].startswith('CREATE TABLE "artist ""alias"""')


@pytest.mark.skipif(not FTS, reason="this SQLite has no FTS5")
def test_ddl_of_the_fts_table_and_its_shadow(client, sid):
    assert ok(get(client, sid, "ddl", schema="main", name="track_fts")) == {"sql": "CREATE VIRTUAL TABLE track_fts USING fts5(title)"}
    assert ok(get(client, sid, "ddl", schema="main", name="track_fts_data"))["sql"].startswith("CREATE TABLE 'track_fts_data'")


@pytest.mark.parametrize("params", [{}, {"schema": "main"}, {"name": "tracks"}, {"schema": "main", "name": "tracks", "x": "1"},
                                    {"schema": "main", "name": "nothing"}, {"schema": "other", "name": "tracks"},
                                    {"schema": "main", "name": "TRACKS"}])
def test_ddl_checks_its_parameters(client, sid, params):
    status, answer = get(client, sid, "ddl", **params)
    assert status == 400 and answer["error"] == "bad_request"


# --- colstats ------------------------------------------------------------------------------------

def test_numbers_have_an_average_and_nulls(client, sid, demo):
    answer = ok(stats(client, sid, "tracks", "duration_ms"))
    assert list(answer) == list(STAT_PARTS) + ["exact", "stopped"]
    (filled, nulls, distinct, low, high, avg), = direct(
        demo, "SELECT count(duration_ms), sum(duration_ms IS NULL), count(DISTINCT duration_ms), min(duration_ms),"
              " max(duration_ms), avg(duration_ms) FROM tracks")
    assert nulls > 0 and answer["exact"] is True and answer["stopped"] == []
    assert (answer["filled"], answer["nulls"], answer["distinct"], answer["min"], answer["max"]) == (filled, nulls, distinct, low, high)
    assert answer["avg"] == pytest.approx(avg)
    assert len(answer["top"]) == 5 and all(isinstance(v, int) and isinstance(n, int) for v, n in answer["top"])


def test_text_top_is_n_descending_then_value(client, sid, demo):
    answer = ok(stats(client, sid, "tracks", "title"))
    expected = direct(demo, "SELECT title, count(*) FROM tracks WHERE title IS NOT NULL GROUP BY title ORDER BY 2 DESC, 1 LIMIT 5")
    assert answer["top"] == [list(r) for r in expected]
    counts = [n for _, n in answer["top"]]
    assert any(a == b for a, b in zip(counts, counts[1:])), "the demo should give a tie here"
    assert answer["avg"] is None and isinstance(answer["min"], str) and answer["nulls"] == 0


def test_a_blob_column_gets_counts_only(client, sid, demo):
    answer = ok(stats(client, sid, "albums", "cover"))
    (filled, nulls), = direct(demo, "SELECT count(cover), sum(cover IS NULL) FROM albums")
    assert (answer["filled"], answer["nulls"], answer["distinct"]) == (filled, nulls, 1)
    assert answer["min"] is answer["max"] is answer["avg"] is answer["top"] is None
    assert answer["exact"] is True and answer["stopped"] == []


def test_long_text_comes_back_cut(client, sid):
    answer = ok(stats(client, sid, "albums", "liner_notes"))
    for value in [answer["min"], answer["max"]] + [v for v, _ in answer["top"]]:
        assert set(value) == {"$text", "len"} and len(value["$text"]) == api.TEXT_HEAD and value["len"] > api.PAGE_TEXT


def test_an_untyped_mixed_column_has_no_average(client, sid):
    answer = ok(stats(client, sid, "import_log", "logged_at"))
    assert answer["avg"] is None and isinstance(answer["min"], (int, float)) and isinstance(answer["max"], str)
    assert answer["top"] and all(n >= 1 for _, n in answer["top"])


def test_a_view_and_a_real_column_named_rowid(client, sid):
    assert ok(stats(client, sid, "album_summary", "tracks"))["exact"] is True
    legacy = ok(stats(client, sid, "legacy_ids", "rowid"))  # a real column: allowed
    assert legacy["filled"] == legacy["distinct"] == 10


def test_out_of_time_parts_are_stopped_and_still_200(client, sid, monkeypatch):
    monkeypatch.setattr(api, "STATS_SECONDS", 1e-6)
    answer = ok(stats(client, sid, "plays", "ms"))
    assert answer["stopped"] and answer["exact"] is False
    assert all(answer[name] is None for name in answer["stopped"])


@pytest.mark.parametrize("body", [
    {"table": T("tracks"), "column": "nothing"},
    {"table": T("tracks"), "column": "TITLE"},
    {"table": T("import_log"), "column": "rowid"},  # the row key of a table without one, not a column
    {"table": T("tracks"), "column": None},
    {"table": T("tracks"), "column": 1},
    {"table": T("tracks")},
    {"column": "title"},
    {"table": T("tracks"), "column": "title", "x": 1},
    {"table": T("nothing"), "column": "title"},
    {"table": {"schema": "main"}, "column": "title"},
    [],
])
def test_colstats_checks_its_body(client, sid, body):
    status, answer = post(client, sid, "colstats", body)
    assert status == 400 and answer["error"] == "bad_request"


def test_colstats_takes_no_query(client, sid):
    status, _ = client.call("POST", f"/api/s/{sid}/colstats?x=1", {"table": T("tracks"), "column": "title"})
    assert status == 400


# --- every part can be stopped -------------------------------------------------------------------

@pytest.mark.parametrize("table, column", [("plays", "ms"), ("tracks", "title"), ("tracks", "sample")])
def test_every_statistics_query_stops_at_the_deadline(demo, table, column):
    """Each part alone, on a connection whose deadline has passed: a part SQLite runs as one step (like a plain
    table count(*)) would finish anyway and fail here."""
    src = SqliteSource(str(demo))
    t = TableId("main", table)
    with src._read() as con:
        meta = src._meta(con, t)
    blob = column == "sample"
    parts = _stat_parts(meta, column, blob)
    assert [p for p, _, _ in parts] == (["counts", "distinct"] if blob else ["counts", "range", "distinct", "top"])
    for part, _fields, sql in parts:
        con = access.connect(src._uri, 0.0)
        try:
            with pytest.raises(sqlite3.OperationalError) as e:
                con.execute(sql).fetchall()
            assert access.errname(e.value) == "SQLITE_INTERRUPT", part
        finally:
            con.close()


# --- no paths ------------------------------------------------------------------------------------

def test_no_details_answer_holds_a_path(client, demo, monkeypatch):
    sid = open_file(client, demo)
    client.bodies.clear()
    get(client, sid, "ddl", schema="main", name="tracks")
    get(client, sid, "ddl", schema="main", name="nothing")
    stats(client, sid, "albums", "liner_notes")
    stats(client, sid, "tracks", "nothing")
    stats(client, sid, "import_log", "rowid")
    monkeypatch.setattr(api, "STATS_SECONDS", 1e-6)
    stats(client, sid, "plays", "ms")
    assert len(client.bodies) == 6
    secrets = {str(demo), str(demo.parent), demo.parent.name, demo.as_posix()}
    for data in client.bodies:
        text = data.decode("utf-8").lower()
        assert not any(s.lower() in text or s.lower().replace("\\", "\\\\") in text for s in secrets), text[:200]
