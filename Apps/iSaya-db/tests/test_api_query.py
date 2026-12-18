"""POST /api/s/<id>/query on a real server and a generated demo database: the body checks, the answer's shape and encoder,
refusals with their codes, the timeout, the larger body limit of this route only, and no path or SQL in any answer."""
import json
import time

import pytest

from isaya_db import api, server
from isaya_db.adapters.fake import FakeSource
from tests.test_api import client, demo, isolated, ok, open_file, post, sid  # noqa: F401  (fixtures)


def q(client, sid, body, **kw):
    return post(client, sid, "query", body, **kw)


def test_select_answer_shape(client, sid):
    answer = ok(q(client, sid, {"sql": "SELECT id, name, name FROM genres ORDER BY id LIMIT 3"}))
    assert set(answer) == {"columns", "rows", "truncated", "ms"}
    assert answer["columns"] == ["id", "name", "name"] and len(answer["rows"]) == 3 and answer["truncated"] is False
    assert isinstance(answer["ms"], int) and answer["ms"] >= 0
    assert all(r[1] == r[2] for r in answer["rows"])


def test_values_go_through_the_encoder(client, sid):  # except long text, below
    row = ok(q(client, sid, {"sql": "SELECT 9007199254740993, 1e999, -1e999, x'0102', printf('%.*c', 5000, 'a'), NULL"}))["rows"][0]
    assert row[0] == {"$int": "9007199254740993"} and row[1] == {"$float": "inf"} and row[2] == {"$float": "-inf"}
    assert row[3] == {"$blob": 2, "hex": "0102"} and row[4] == "a" * 5000 and row[5] is None  # long text whole (row panel)


def test_long_text_whole_until_the_budget(monkeypatch, client, sid):
    monkeypatch.setattr(api, "QUERY_TEXT_BUDGET", 12_000)
    sql = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c LIMIT 3) SELECT printf('%.*c', 5000, 'b'), 'short' FROM c"
    rows = ok(q(client, sid, {"sql": sql}))["rows"]
    assert rows[0][0] == rows[1][0] == "b" * 5000 and all(r[1] == "short" for r in rows)
    assert rows[2][0] == {"$text": "b" * api.TEXT_HEAD, "len": 5000}  # 10 000 of 12 000 used: the third is shortened


def test_default_limit_and_truncation(client, sid):
    endless = "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT n FROM c"
    answer = ok(q(client, sid, {"sql": endless}))
    assert len(answer["rows"]) == api.QUERY_DEFAULT_LIMIT == 500 and answer["truncated"] is True
    answer = ok(q(client, sid, {"sql": endless, "limit": 5000}))
    assert len(answer["rows"]) == 5000 and answer["truncated"] is True
    answer = ok(q(client, sid, {"sql": "SELECT id FROM genres", "limit": 1}))
    assert len(answer["rows"]) == 1 and answer["truncated"] is True


@pytest.mark.parametrize("body", [
    {}, {"sql": 1}, {"sql": None}, {"sql": ""}, {"sql": "   "}, {"sql": "SELECT 1", "limit": 0},
    {"sql": "SELECT 1", "limit": 5001}, {"sql": "SELECT 1", "limit": True}, {"sql": "SELECT 1", "limit": 1.5},
    {"sql": "SELECT 1", "limit": "5"}, {"sql": "SELECT 1", "extra": 1}, {"sql": "SELECT 1" + " " * 100_000},
    {"sql": ["SELECT 1"]},
])
def test_bad_bodies(client, sid, body):
    status, answer = q(client, sid, body)
    assert status == 400 and answer["error"] == "bad_request", body


def test_query_string_is_refused(client, sid):
    status, answer = client.call("POST", f"/api/s/{sid}/query?x=1", {"sql": "SELECT 1"})
    assert status == 400 and answer["error"] == "bad_request"


@pytest.mark.parametrize("sql", [
    "DELETE FROM genres", "WITH x AS (SELECT 1) DELETE FROM genres", "ATTACH 'x.db' AS x", "VACUUM INTO 'x.db'",
    "PRAGMA journal_mode=delete", "SELECT * FROM pragma_journal_mode('delete')", "SELECT load_extension('x')",
    "BEGIN", "SAVEPOINT a", "SELECT * FROM pragma_database_list",
])
def test_refused_is_422_without_sql_or_path(client, sid, demo, sql):
    status, answer = q(client, sid, {"sql": sql})
    assert status == 422 and answer["error"] == "refused"
    assert answer["reason"].startswith("Only reading queries are allowed: ")
    assert sql not in answer["reason"] and str(demo) not in json.dumps(answer) and str(demo.parent) not in answer["reason"]


def test_syntax_error_and_two_statements_are_400(client, sid):
    status, answer = q(client, sid, {"sql": "SELECT FROM"})
    assert status == 400 and answer["error"] == "bad_request" and "syntax" in answer["reason"]
    status, answer = q(client, sid, {"sql": "SELECT 1; SELECT 2"})
    assert status == 400 and answer["error"] == "bad_request"
    status, answer = q(client, sid, {"sql": "SELECT 1\x00"})
    assert status == 400 and answer["error"] == "bad_request"


def test_timeout_is_504(client, sid):
    started = time.perf_counter()
    status, answer = q(client, sid, {"sql": "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT count(*) FROM c"})
    assert status == 504 and answer["error"] == "timeout" and time.perf_counter() - started < 2.6


def test_a_100k_character_query_fits_this_route_only(client, sid):
    sql = "SELECT 1 /*" + "é" * (100_000 - 15) + "*/"
    assert len(sql) <= 100_000
    body = json.dumps({"sql": sql}).encode()  # ensure_ascii: each é is a 6-byte escape
    assert server.MAX_BODY < len(body) <= api.ROUTE_MAX_BODY["query"]
    response, payload = client.request("POST", f"/api/s/{sid}/query", raw=body)
    assert response.status == 200 and json.loads(payload)["rows"] == [[1]]
    # the same size is still too large for every other route
    response, payload = client.request("POST", f"/api/s/{sid}/page", raw=body)
    assert response.status == 413 and json.loads(payload)["error"] == "too_large"
    big = b'{"sql": "' + b" " * api.ROUTE_MAX_BODY["query"] + b'"}'
    response, payload = client.request("POST", f"/api/s/{sid}/query", raw=big)
    assert response.status == 413


def test_needs_the_token(client, sid):
    status, _answer = q(client, sid, {"sql": "SELECT 1"}, token=False)
    assert status == 403


def test_get_is_not_a_route(client, sid):
    status, answer = client.call("GET", f"/api/s/{sid}/query")
    assert status == 404


def test_fake_source_refuses():
    with pytest.raises(Exception) as e:
        api.query(FakeSource(), {}, {"sql": "SELECT 1"})
    assert getattr(e.value, "code", None) == "refused"


def test_nothing_changes_on_disk(client, sid, demo):
    before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in demo.parent.iterdir()}
    for sql in ("DELETE FROM genres", "ATTACH 'x.db' AS x", "VACUUM INTO 'x.db'", "SELECT * FROM pragma_journal_mode('delete')",
                "SELECT count(*) FROM plays"):
        q(client, sid, {"sql": sql})
    assert {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in demo.parent.iterdir()} == before
