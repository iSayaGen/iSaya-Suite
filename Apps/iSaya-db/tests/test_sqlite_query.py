"""Decision 0003 on the SQLite adapter: `execute_readonly` runs one reading statement and nothing else.

Each layer is tested on its own (shape check, authorizer on a plain read-write connection) and then all of them together
through the adapter. Generated databases only (the demo or temp files).
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import tracemalloc
from contextlib import closing
from pathlib import Path

import pytest

from isaya_db.adapters import sqlite_query as query
from isaya_db.adapters.sqlite import SqliteSource
from isaya_db.source import MAX_QUERY_LIMIT, Page, SourceError
from tools.make_demo_db import _fts5_available, make_demo

FTS = _fts5_available()
ENDLESS = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT count(*) FROM c"
UNC = "\\\\no-such-host.invalid\\share\\x.db"  # never reached: the authorizer denies at compile time

# Every refused statement of the brief, with the words the refusal must name (None: the shape check refuses it).
REFUSED = [
    ("INSERT INTO genres VALUES (99, 'x')", None),
    ("UPDATE genres SET name = 'x'", None),
    ("DELETE FROM genres", None),
    ("CREATE TABLE z (a)", None),
    ("DROP TABLE genres", None),
    ("ATTACH 'x.db' AS x", None),
    (f"ATTACH '{UNC}' AS x", None),
    ("VACUUM INTO 'x.db'", None),
    ("PRAGMA journal_mode=delete", None),
    ("BEGIN", None),
    ("SAVEPOINT a", None),
    ("WITH x AS (SELECT 1) DELETE FROM genres", "delete"),
    ("WITH x AS (SELECT 1) INSERT INTO genres SELECT 98, 'y' FROM x", "insert"),
    ("WITH x AS (SELECT 1) UPDATE genres SET name = 'y'", "update"),
    ("SELECT * FROM pragma_journal_mode('delete')", "pragma journal_mode"),
    ("SELECT * FROM pragma_journal_mode", "pragma journal_mode"),
    ("SELECT * FROM pragma_database_list", "pragma database_list"),
    ("SELECT load_extension('x')", "function load_extension"),
    ("SELECT fts3_tokenizer('simple')", "function fts3_tokenizer"),
    ("SELECT sqlite_log(1, 'x')", "function sqlite_log"),
    ("SELECT LOAD_EXTENSION('x')", "function load_extension"),
]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make_demo(tmp_path_factory.mktemp("query-demo") / "demo.db", rows=5000)


@pytest.fixture
def src(demo):
    with SqliteSource(str(demo)) as s:
        yield s


def run(src, sql, limit=500, seconds=2.0):
    return src.execute_readonly(sql, limit, seconds)


def refusal(src, sql, code="refused"):
    with pytest.raises(SourceError) as e:
        run(src, sql)
    assert e.value.code == code, (sql, e.value.code, e.value.message)
    return e.value.message


def disk(folder):
    """Every file of the folder with its size and mtime."""
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(folder.iterdir())}


def plain(path, sql):
    """A plain read-only connection, to compare with."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as con:
        return con.execute(sql).fetchall()


# --- what runs -----------------------------------------------------------------------------------

def test_capability_and_plain_select(src, demo):
    assert "query" in src.capabilities
    p = run(src, "SELECT id, name FROM genres ORDER BY id")
    assert isinstance(p, Page) and p.columns == ("id", "name") and not p.truncated
    assert p.rows == plain(demo, "SELECT id, name FROM genres ORDER BY id")
    assert p.next_cursor is None and p.key_columns == ()


def test_with_values_and_duplicate_columns(src):
    assert run(src, "WITH x(a) AS (SELECT 2) SELECT a, a * 2 AS a FROM x").rows == [(2, 4)]
    assert run(src, "WITH x(a) AS (SELECT 2) SELECT a, a * 2 AS a FROM x").columns == ("a", "a")
    p = run(src, "VALUES (1, 'a'), (2, NULL)")
    assert p.columns == ("column1", "column2") and p.rows == [(1, "a"), (2, None)]
    assert run(src, "  -- a note\n /* and a block */ select 1").rows == [(1,)]
    assert run(src, "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c WHERE n < 5) SELECT sum(n) FROM c").rows == [(15,)]


def test_join_window_json_and_dates(src, demo):
    sql = ("SELECT al.title, ar.name FROM albums al JOIN artists ar ON ar.id = al.artist_id "
           "ORDER BY al.id LIMIT 5")
    assert run(src, sql).rows == plain(demo, sql)
    sql = "SELECT id, row_number() OVER (ORDER BY id DESC), rank() OVER (ORDER BY name) FROM genres ORDER BY id"
    assert run(src, sql).rows == plain(demo, sql)
    p = run(src, "SELECT json_extract('{\"a\": [1, 2]}', '$.a[1]'), '{\"b\": 3}' ->> 'b', json_array(1, 2)")
    assert p.rows == [(2, 3, "[1,2]")]
    assert run(src, "SELECT date('2024-02-28', '+1 day'), strftime('%Y', '2024-05-01'), "
                    "unixepoch('1970-01-02')").rows == [("2024-02-29", "2024", 86400)]
    assert run(src, "SELECT ABS(-3), Json_Extract('[5]', '$[0]'), Upper('a')").rows == [(3, 5, "A")]
    assert run(src, "SELECT count(*), avg(ms) IS NOT NULL, max(played_at) FROM plays").rows[0][0] == 5000


def test_schema_listing_pragmas_and_the_catalogue_are_allowed(src):
    names = [r[1] for r in run(src, "SELECT * FROM pragma_table_info('genres')").rows]
    assert names == ["id", "name"]
    assert run(src, "SELECT count(*) FROM sqlite_master WHERE name = 'plays'").rows == [(1,)]


@pytest.mark.skipif(not FTS, reason="this SQLite has no FTS5")
def test_full_text_search_runs(src, demo):
    word = plain(demo, "SELECT title FROM track_fts LIMIT 1")[0][0].split()[0]
    p = run(src, f"SELECT rowid, highlight(track_fts, 0, '[', ']'), bm25(track_fts) FROM track_fts "
                 f"WHERE track_fts MATCH '\"{word}\"' LIMIT 3")
    assert p.rows and all("[" in r[1] for r in p.rows)


# --- limits --------------------------------------------------------------------------------------

def test_row_cap_truncates_a_100k_row_select(src):
    sql = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c WHERE n < 100000) SELECT n FROM c"
    p = run(src, sql, limit=500)
    assert len(p.rows) == 500 and p.truncated and p.rows[-1] == (500,)
    p = run(src, sql, limit=10**9)  # capped
    assert len(p.rows) == MAX_QUERY_LIMIT and p.truncated
    exact = run(src, "SELECT id FROM plays", limit=5000)
    assert len(exact.rows) == 5000 and not exact.truncated  # exactly the limit: nothing left out


def test_limit_and_time_limit_are_checked(src):
    for bad in (0, -1, True, 1.5, "5", None):
        with pytest.raises(SourceError) as e:
            src.execute_readonly("SELECT 1", bad, 2.0)
        assert e.value.code == "bad_request"
    for bad in (True, "2", None):
        with pytest.raises(SourceError) as e:
            src.execute_readonly("SELECT 1", 10, bad)
        assert e.value.code == "bad_request"


def test_size_guard_stops_reading_huge_text(src):
    sql = ("WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c WHERE n < 200) "
           "SELECT n, printf('%.*c', 1000000, 'x') FROM c")
    p = run(src, sql, limit=500)
    assert p.truncated and 1 <= len(p.rows) < 200
    size = sum(query.row_bytes(r) for r in p.rows)
    assert query.MAX_RESULT_BYTES < size <= query.MAX_RESULT_BYTES + 1_100_000  # stops at the row that passes the line
    # one more row would pass the line, but there is none: not truncated
    one = run(src, "SELECT printf('%.*c', 19999000, 'x') UNION ALL SELECT printf('%.*c', 5000, 'y')")
    assert len(one.rows) == 2 and not one.truncated


def test_one_value_over_the_length_limit_is_refused(src):
    assert refusal(src, f"SELECT zeroblob({query.MAX_VALUE_BYTES + 1})", "bad_request")
    assert refusal(src, "SELECT replace(printf('%.*c', 10000000, 'x'), 'x', 'yyy')", "bad_request")
    assert run(src, f"SELECT printf('%.*c', {query.MAX_VALUE_BYTES + 1}, 'x')").rows == [(None,)]  # printf gives up: NULL
    assert len(run(src, "SELECT zeroblob(1000000)").rows[0][0]) == 1_000_000


def test_rows_are_read_one_at_a_time_so_the_size_guard_bounds_python_memory(src):
    """64 rows of 5 MB zeroblobs: a batch of 64 copied ~320 MB into Python before the guard looked; now 4 rows."""
    sql = "WITH RECURSIVE c(k) AS (SELECT 1 UNION ALL SELECT k + 1 FROM c LIMIT 64) SELECT zeroblob(5000000) FROM c"
    tracemalloc.start()
    try:
        p = run(src, sql)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert p.truncated and len(p.rows) == 4  # 4 x (5 MB + 16) passes the 20 MB line
    assert peak < 45_000_000, peak


def test_the_recipe_caps_sqlite_memory_for_the_whole_process(src):
    from isaya_db.adapters import sqlite_access as access
    run(src, "SELECT 1")
    with closing(sqlite3.connect(":memory:")) as con:
        assert 0 < con.execute("PRAGMA hard_heap_limit").fetchone()[0] <= access.HEAP_LIMIT_BYTES


# Runs in a child process: the cap is process-wide and can only be lowered, so the test process keeps its own.
# The child lowers it to 64 MB, a scaled stand-in for the 512 MB of the recipe.
_CAPPED = r"""
import json, sqlite3, sys, time
sqlite3.connect(":memory:").execute("PRAGMA hard_heap_limit=64000000")
from isaya_db.adapters.sqlite import SqliteSource
from isaya_db.source import SourceError
from isaya_db.adapters import sqlite_access as access
assert access.HEAP_LIMIT_BYTES > 64000000
out = {}
def wide(fn, n):
    return "SELECT " + ", ".join(f"{fn}(5000000)" for _ in range(n))
cases = {
    "zeroblob": wide("zeroblob", 40), "randomblob": wide("randomblob", 40), "zeroblob_2000": wide("zeroblob", 2000),
    "text": "SELECT " + ", ".join("printf('%.*c', 5000000, 'a') || char(128512)" for _ in range(20)),
    "fits": wide("zeroblob", 4),
    "lookahead": "WITH c(k) AS (VALUES (1), (3)) SELECT " + ", ".join("zeroblob(k * 5000000)" for _ in range(5)) + " FROM c",
    "lookahead_step": "WITH c(k) AS (VALUES (1), (3)) SELECT " + ", ".join("randomblob(k * 5000000)" for _ in range(5)) + " FROM c",
}
with SqliteSource(sys.argv[1]) as s:
    for name, sql in cases.items():
        t = time.perf_counter()
        try:
            p = s.execute_readonly(sql, 500, 2.0)
            res = ["ok", len(p.rows), p.truncated]
        except SourceError as e:
            res = [e.code, e.message]
        out[name] = res + [time.perf_counter() - t, s.execute_readonly("SELECT count(*) FROM genres", 5, 2.0).rows[0][0]]
    view = next(t for t in s.list_tables("main") if t.id.name == "wide_view")
    try:
        s.page(view.id, (), (), None, 10, None)
        out["page"] = ["ok"]
    except SourceError as e:
        out["page"] = [e.code, e.message]
print(json.dumps(out))
"""


@pytest.fixture(scope="module")
def capped(demo, tmp_path_factory):
    path = tmp_path_factory.mktemp("capped") / "capped.db"
    shutil.copyfile(demo, path)
    with closing(sqlite3.connect(path)) as con:  # a view whose one row needs 80 MB once fetched
        con.execute("CREATE VIEW wide_view AS SELECT zeroblob(40000000) AS a, zeroblob(40000000) AS b")
        con.commit()
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, "-c", _CAPPED, str(path)], capture_output=True, text=True, cwd=root, timeout=120,
                       env={**os.environ, "PYTHONPATH": str(root)})
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


@pytest.mark.parametrize("case", ["zeroblob", "randomblob", "zeroblob_2000", "text"])
def test_a_row_past_the_heap_cap_is_too_large_fast_and_the_next_query_is_fine(capped, case):
    code, message, took, genres = capped[case]
    assert code == "bad_request" and message.startswith("This result is too large")
    assert took < 1.0, took
    assert genres > 0  # the same source answers the next query


def test_under_the_cap_a_wide_row_still_comes_back(capped):
    assert capped["fits"][:3] == ["ok", 1, False]


def test_a_look_ahead_row_past_the_cap_still_answers_the_rows_read(capped):
    """A zeroblob grows when it is fetched: the look-ahead fetch fails, the rows read stay."""
    assert capped["lookahead"][:3] == ["ok", 1, True]


def test_a_next_row_past_the_cap_while_it_is_computed_is_too_large(capped):
    """Python 3.11 steps to the next row inside the fetch of the current one, so a next row whose values are made while
    stepping (randomblob) fails that fetch: the whole answer is too large, not a partial one."""
    code, message = capped["lookahead_step"][:2]
    assert code == "bad_request" and message.startswith("This result is too large")


def test_browsing_past_the_heap_cap_is_an_answer_not_a_crash(capped):
    assert capped["page"] == ["bad_request", "This read needs more memory than the viewer allows, so it was stopped."]


def test_endless_recursive_cte_stops_with_timeout(src):
    started = time.perf_counter()
    message = refusal(src, ENDLESS, "timeout")
    took = time.perf_counter() - started
    assert 1.9 < took < 2.25 and "2 seconds" in message
    started = time.perf_counter()
    with pytest.raises(SourceError) as e:
        src.execute_readonly(ENDLESS, 10, 0.3)  # a shorter limit wins
    assert e.value.code == "timeout" and time.perf_counter() - started < 0.6


def test_endless_streaming_cte_is_truncated_not_timed_out(src):
    p = run(src, "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT n FROM c", limit=50)
    assert len(p.rows) == 50 and p.truncated


# --- what is refused -----------------------------------------------------------------------------

@pytest.mark.parametrize("sql,words", REFUSED)
def test_refused(src, sql, words):
    message = refusal(src, sql)
    assert message.startswith("Only reading queries are allowed: ")
    if words:
        assert words in message
    assert sql not in message and ":\\" not in message


def test_two_statements_are_refused(src):
    message = refusal(src, "SELECT 1; SELECT 2", "bad_request")
    assert "one statement" in message
    assert refusal(src, "SELECT 1; DELETE FROM genres", "bad_request")
    assert run(src, "SELECT 1;  -- trailing note").rows == [(1,)]


def test_shape_errors(src):
    assert refusal(src, "", "bad_request")
    assert refusal(src, "  -- only a note", "bad_request")
    assert refusal(src, "/* unterminated", "bad_request")
    assert refusal(src, "SELECT 1\x00; DELETE FROM genres", "bad_request")
    assert refusal(src, "SELECT 1 " + " " * query.MAX_SQL_CHARS, "bad_request")
    assert refusal(src, "EXPLAIN SELECT 1") and refusal(src, "SELECTx 1") and refusal(src, "(SELECT 1)")
    assert refusal(src, ";SELECT 1")


def test_syntax_and_unknown_names_are_bad_request(src):
    assert "syntax error" in refusal(src, "SELECT FROM WHERE", "bad_request")
    assert "no such table" in refusal(src, "SELECT * FROM nosuch", "bad_request")
    assert refusal(src, "SELECT nosuch_function(1)", "bad_request")
    assert refusal(src, "SELECT ?", "bad_request")


def test_clean_message_drops_paths():
    assert "C:\\" not in query.clean_message("unable to open C:\\Users\\x\\a.db now")
    assert "share" not in query.clean_message("cannot open \\\\host\\share\\x.db")
    assert "/home" not in query.clean_message("cannot open /home/x/a.db")
    assert query.clean_message('near "FROM": syntax error') == 'near "FROM": syntax error'


def test_closed_source_is_gone(demo):
    s = SqliteSource(str(demo))
    s.close()
    with pytest.raises(SourceError) as e:
        s.execute_readonly("SELECT 1", 10, 1.0)
    assert e.value.code == "gone"


def test_nothing_changes_on_disk(src, demo):
    before = disk(demo.parent)
    mode = plain(demo, "PRAGMA journal_mode")
    for sql, _ in REFUSED:
        with pytest.raises(SourceError):
            run(src, sql)
    for sql in ("SELECT 1; SELECT 2", ENDLESS, "SELECT * FROM plays", "SELECT count(*) FROM pragma_table_info('plays')"):
        try:
            run(src, sql)
        except SourceError:
            pass
    assert disk(demo.parent) == before
    assert plain(demo, "PRAGMA journal_mode") == mode
    assert plain(demo, "SELECT count(*) FROM genres") == plain(demo, "SELECT count(*) FROM genres WHERE id <> 99")
    assert not (demo.parent / "x.db").exists() and not os.path.exists("x.db")


# --- each layer on its own -----------------------------------------------------------------------

@pytest.fixture
def rw(tmp_path):
    """A plain read-write connection with none of the recipe: no mode=ro, no query_only, no ATTACH limit."""
    path = tmp_path / "rw.db"
    con = sqlite3.connect(path, isolation_level=None)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (a)")
    con.execute("CREATE INDEX t_a ON t (a)")  # REINDEX with no index asks the authorizer nothing (a no-op)
    con.execute("INSERT INTO t VALUES (1)")
    yield con, tmp_path
    con.close()


def guarded(con):
    guard = query.Authorizer()
    con.set_authorizer(guard)
    return guard


def test_shape_check_alone():
    for ok in ("SELECT 1", "select 1", "WITH x AS (SELECT 1) SELECT * FROM x", "VALUES (1)", "\t\n-- x\n/* y */Values(1)"):
        query.check_shape(ok)
    for sql in ("INSERT INTO t VALUES (1)", "ATTACH 'x' AS y", "VACUUM", "PRAGMA x", "BEGIN", "SAVEPOINT a", "ANALYZE",
                "REINDEX", "DETACH x", "RELEASE a", "COMMIT", "SELECTé 1", "with_x"):
        with pytest.raises(SourceError) as e:
            query.check_shape(sql)
        assert e.value.code == "refused", sql
    for sql in (None, 5, b"SELECT 1", "", "   ", "-- x", "/* x", "SELECT \x00", "SELECT " + "1" * query.MAX_SQL_CHARS):
        with pytest.raises(SourceError) as e:
            query.check_shape(sql)
        assert e.value.code == "bad_request", repr(sql)[:40]


def test_authorizer_alone_denies_attach_before_any_open(rw):
    con, folder = rw
    guard = guarded(con)
    for target in (folder / "made.db", UNC):
        started = time.perf_counter()
        with pytest.raises(sqlite3.DatabaseError):
            con.execute(f"ATTACH '{target}' AS x")
        assert time.perf_counter() - started < 0.5  # no network wait: compile time
        assert guard.denied == ["attach"]
    assert not (folder / "made.db").exists()
    with pytest.raises(sqlite3.DatabaseError):
        con.execute(f"VACUUM INTO '{folder / 'copy.db'}'")
    assert not (folder / "copy.db").exists()


def test_without_the_authorizer_attach_would_create_a_file(rw):
    """The control for the test above: on this connection ATTACH does create the file."""
    con, folder = rw
    con.execute(f"ATTACH '{folder / 'made.db'}' AS x")
    con.execute("DETACH x")
    assert (folder / "made.db").exists()


def test_authorizer_alone_denies_writes_pragmas_and_transactions(rw):
    con, _folder = rw
    guard = guarded(con)
    for sql, word in [("INSERT INTO t VALUES (2)", "insert"), ("UPDATE t SET a = 3", "update"),
                      ("DELETE FROM t", "delete"), ("WITH x AS (SELECT 1) DELETE FROM t", "delete"),
                      # a schema change asks first for a write to sqlite_master, so its first word varies
                      ("CREATE TABLE u (a)", None), ("CREATE TEMP TABLE u (a)", None),
                      ("CREATE INDEX i ON t (a)", None), ("DROP TABLE t", None), ("ALTER TABLE t ADD COLUMN b", None),
                      ("CREATE VIEW v AS SELECT 1", None), ("CREATE TRIGGER g AFTER INSERT ON t BEGIN SELECT 1; END", None), ("PRAGMA journal_mode=DELETE", "pragma journal_mode"),
                      ("PRAGMA user_version=5", "pragma user_version"),
                      ("SELECT * FROM pragma_journal_mode('delete')", "pragma journal_mode"),
                      ("BEGIN", "transaction"), ("SAVEPOINT a", "savepoint"), ("ANALYZE", "analyze"),
                      ("REINDEX", "reindex"), ("DETACH main", "detach"),
                      ("SELECT load_extension('x')", "function load_extension"),
                      ("SELECT fts3_tokenizer('simple')", "function fts3_tokenizer")]:
        guard.denied.clear()
        with pytest.raises(sqlite3.DatabaseError):
            con.execute(sql)
        assert guard.denied and (word is None or word in guard.denied), (sql, guard.denied)
    con.set_authorizer(None)
    assert con.execute("SELECT a FROM t").fetchall() == [(1,)]
    assert con.execute("SELECT name FROM sqlite_schema").fetchall() == [("t",), ("t_a",)]
    assert con.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert con.execute("PRAGMA user_version").fetchone() == (0,)
    assert not con.in_transaction


def test_authorizer_alone_allows_reads(rw):
    con, _folder = rw
    guard = guarded(con)
    assert con.execute("SELECT a, abs(a), json_array(a) FROM t").fetchall() == [(1, 1, "[1]")]
    assert con.execute("SELECT name FROM pragma_table_info('t')").fetchall() == [("a",)]
    assert guard.denied == []


def test_function_allow_list_covers_only_known_builtins():
    with closing(sqlite3.connect(":memory:")) as con:
        builtin = {r[0].lower() for r in con.execute("SELECT name FROM pragma_function_list")}
    for name in ("load_extension", "fts3_tokenizer", "sqlite_log", "optimize", "readfile", "writefile", "edit"):
        assert name not in query.FUNCTIONS
    assert "database_list" not in query.PRAGMAS and "journal_mode" not in query.PRAGMAS
    unknown = query.FUNCTIONS - builtin
    # names this SQLite build lacks are harmless (no such function), but say which
    assert unknown <= {"unistr", "unistr_quote", "json_array_insert", "jsonb_array_insert", "if", "string_agg",
                       "timediff", "json_pretty", "octet_length", "concat", "concat_ws", "unhex", "match", "bm25",
                       "highlight", "snippet", "matchinfo", "offsets"}, unknown
