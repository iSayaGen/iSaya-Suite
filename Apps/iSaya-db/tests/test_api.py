"""The data routes under /api/s/<id>/ on a real server and a generated demo database: every route, every check, every
error code, the value encoder, and that no answer holds a path."""
import csv
import http.client
import io
import json
import shutil
import sqlite3
import threading
from urllib.parse import urlencode

import pytest

from isaya_db import api, server
from isaya_db.app import App
from isaya_db.settings import Settings
from isaya_db.source import ERROR_CODES, SourceError
from tools.make_demo_db import _fts5_available, make_demo

ROWS = 20_000
FTS = _fts5_available()


def T(name):
    return {"schema": "main", "name": name}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No test here may reach the real data folder."""
    for name in ("ISAYA_DB_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make_demo(tmp_path_factory.mktemp("api-demo-folder") / "demo.db", rows=ROWS)


class Client:
    def __init__(self, made):
        self.server, self.app = made, made.app
        self.port = made.server_address[1]
        self.bodies = []  # every answer, for the path check

    def request(self, method, target, body=None, token=True, raw=None):
        conn = http.client.HTTPConnection(server.HOST, self.port, timeout=60)
        try:
            headers = {"Host": f"{server.HOST}:{self.port}"}
            if token:
                headers[server.TOKEN_HEADER] = self.app.token
            data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
            if data is not None:
                headers["Content-Type"] = "application/json"
            conn.request(method, target, body=data, headers=headers)
            response = conn.getresponse()
            payload = response.read()
            self.bodies.append(payload)
            return response, payload
        finally:
            conn.close()

    def call(self, method, target, body=None, **kw):
        response, payload = self.request(method, target, body, **kw)
        return response.status, json.loads(payload)


@pytest.fixture
def client(tmp_path):
    made = server.Server(App(Settings(home=tmp_path / "home")), 0)
    threading.Thread(target=made.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield Client(made)
    made.shutdown()
    made.server_close()


def open_file(client, path):
    status, answer = client.call("POST", "/api/open", {"path": str(path)})
    assert status == 200, answer
    return answer["id"]


@pytest.fixture
def sid(client, demo):
    return open_file(client, demo)


def get(client, sid, route, **params):
    query = ("?" + urlencode(params)) if params else ""
    return client.call("GET", f"/api/s/{sid}/{route}{query}")


def post(client, sid, name, body, **kw):
    return client.call("POST", f"/api/s/{sid}/{name}", body, **kw)


def ok(answer):
    status, body = answer
    assert status == 200, body
    return body


def walk(client, sid, body, limit=1000):
    rows, cursor = [], None
    while True:
        page = ok(post(client, sid, "page", {**body, "limit": limit, "cursor": cursor}))
        rows += page["rows"]
        cursor = page["next_cursor"]
        if cursor is None:
            return rows


def small_db(tmp_path, sql):
    path = tmp_path / "small.db"
    con = sqlite3.connect(path)
    try:
        con.executescript(sql)
        con.commit()
    finally:
        con.close()
    return path


# --- opening -------------------------------------------------------------------------------------

def test_open_makes_one_adapter_per_source(client, demo):
    first = open_file(client, demo)
    again = open_file(client, str(demo).replace("\\", "/"))
    assert first == again and client.app.adapter(first) is not None
    assert client.app._adapters.keys() == {first} and len(ok(client.call("GET", "/api/sources"))["sources"]) == 1
    assert ok(client.call("GET", "/api/sources"))["sources"][0].keys() == {"id", "name", "folder"}


def test_open_refuses_a_file_that_is_not_sqlite(client, tmp_path):
    bad = tmp_path / "notes.db"
    bad.write_bytes(b"just some text, no database")
    status, answer = client.call("POST", "/api/open", {"path": str(bad)})
    assert status == 422 and answer["error"] == "not_sqlite" and answer["reason"]
    assert client.app.sources() == [] and ok(client.call("GET", "/api/tick")) == {"open": None}


# --- who gets in -----------------------------------------------------------------------------------

@pytest.mark.parametrize("method, name", list(api.ROUTES))
def test_every_data_route_needs_the_token(client, sid, method, name):
    body = {"table": T("genres")} if method == "POST" else None
    response, _ = client.request(method, f"/api/s/{sid}/{name}", body, token=False)
    assert response.status == 403


@pytest.mark.parametrize("method, name", list(api.ROUTES))
def test_an_unknown_source_is_404(client, sid, method, name):
    body = {"table": T("genres")} if method == "POST" else None
    for other in ("0" * 16, "nothing", ""):
        status, answer = client.call(method, f"/api/s/{other}/{name}", body)
        assert status == 404 and answer["error"] == "unknown_source"


@pytest.mark.parametrize("method, target", [("GET", "nothing"), ("GET", "page"), ("POST", "schema"), ("GET", "schema/x"),
                                            ("POST", "nothing")])
def test_an_unknown_data_route_is_404(client, sid, method, target):
    status, answer = client.call(method, f"/api/s/{sid}/{target}", {} if method == "POST" else None)
    assert status == 404 and answer["error"] == "not_found"


# --- schema and table ----------------------------------------------------------------------------

def test_schema_lists_every_table_with_its_kind(client, sid):
    answer = ok(get(client, sid, "schema"))
    assert answer["schemas"] == ["main"] and answer["capabilities"] == ["change_token", "fk_introspection", "query"]
    kinds = {t["name"]: t["kind"] for t in answer["tables"]}
    assert all(t.keys() == {"schema", "name", "kind"} and t["schema"] == "main" for t in answer["tables"])
    assert kinds["order"] == kinds['artist "alias"'] == kinds["countries"] == kinds["import_log"] == "table"
    assert kinds["album_summary"] == "view"
    if FTS:
        assert kinds["track_fts"] == "virtual" and kinds["track_fts_data"] == "shadow"


def test_schema_takes_no_parameters(client, sid):
    assert get(client, sid, "schema", x="1")[0] == 400


def test_table_tells_keys_links_and_indexes(client, sid):
    tracks = ok(get(client, sid, "table", schema="main", name="tracks"))
    assert set(tracks) == {"columns", "primary_key", "row_key", "foreign_keys", "referenced_by", "indexes"}
    assert tracks["primary_key"] == tracks["row_key"] == ["id"]
    assert [c["name"] for c in tracks["columns"]][:2] == ["id", "album_id"]
    discs = next(f for f in tracks["foreign_keys"] if f["ref_table"]["name"] == "discs")
    assert discs["table"] == {"schema": "main", "name": "tracks"} and discs["columns"] == ["album_id", "disc_no"]
    assert {f["table"]["name"] for f in tracks["referenced_by"]} == {"playlist_tracks", "plays"}
    log = ok(get(client, sid, "table", schema="main", name="import_log"))
    assert log["primary_key"] == [] and log["row_key"] == ["rowid"]
    assert ok(get(client, sid, "table", schema="main", name="countries"))["row_key"] == ["code"]
    alias = ok(get(client, sid, "table", schema="main", name='artist "alias"'))
    assert alias["foreign_keys"][0]["ref_table"] == {"schema": "main", "name": "artists"}


@pytest.mark.parametrize("params", [{}, {"schema": "main"}, {"name": "tracks"}, {"schema": "main", "name": "tracks", "x": "1"},
                                    {"schema": "main", "name": "nothing"}, {"schema": "other", "name": "tracks"},
                                    {"schema": "main", "name": "TRACKS"}, {"schema": "main", "name": "tracks "}])
def test_table_needs_one_listed_table(client, sid, params):
    status, answer = get(client, sid, "table", **params)
    assert status == 400 and answer["error"] == "bad_request"


def test_table_refuses_a_repeated_parameter(client, sid):
    status, _ = client.call("GET", f"/api/s/{sid}/table?schema=main&name=tracks&name=plays")
    assert status == 400


# --- count ---------------------------------------------------------------------------------------

def test_count(client, sid):
    assert ok(post(client, sid, "count", {"table": T("plays")})) == {"n": ROWS, "exact": True}
    assert ok(post(client, sid, "count", {"table": T("import_log")})) == {"n": 40, "exact": True}
    assert ok(post(client, sid, "count", {"table": T("album_summary")}))["exact"] is True


def test_count_with_filters_equals_a_walk(client, sid):
    """What "referenced by" counts use: the referencing table filtered on its FK columns."""
    query = {"table": T("plays"), "filters": [{"column": "track_id", "op": "eq", "value": 1}]}
    n = ok(post(client, sid, "count", query))["n"]
    assert n == len(walk(client, sid, query)) and n > 0
    query = {"table": T("tracks"), "filters": [{"column": "album_id", "op": "eq", "value": 1},
                                               {"column": "disc_no", "op": "eq", "value": 1}], "search": "a"}
    assert ok(post(client, sid, "count", query))["n"] == len(walk(client, sid, query))


@pytest.mark.parametrize("body", [{}, {"table": T("plays"), "sort": []}, {"table": T("plays"), "limit": 5},
                                  {"table": T("plays"), "filters": {}}, {"table": T("plays"), "search": 5},
                                  {"table": T("nothing")}])
def test_count_checks_its_body(client, sid, body):
    assert post(client, sid, "count", body)[0] == 400


# --- page ----------------------------------------------------------------------------------------

def test_page_of_tracks_with_a_big_blob(client, sid):
    page = ok(post(client, sid, "page", {"table": T("tracks"), "limit": 3}))
    assert page["key_columns"] == ["id"] and page["columns"][0] == "id" and len(page["rows"]) == 3
    sample = page["rows"][0][page["columns"].index("sample")]
    assert sample["$blob"] == 200 * 1024 and len(sample["hex"]) == 2 * api.PAGE_BLOB_HEX
    assert page["rows"][1][page["columns"].index("sample")] is None
    assert isinstance(page["next_cursor"], str)


def test_page_shortens_long_text(client, sid):
    page = ok(post(client, sid, "page", {"table": T("albums"), "limit": 4}))
    notes = page["rows"][0][page["columns"].index("liner_notes")]
    assert notes["len"] > api.PAGE_TEXT and len(notes["$text"]) == api.TEXT_HEAD and set(notes) == {"$text", "len"}


def test_page_of_a_table_without_a_key_starts_with_rowid(client, sid):
    page = ok(post(client, sid, "page", {"table": T("import_log"), "limit": 100}))
    assert page["columns"][0] == "rowid" and page["key_columns"] == ["rowid"] and len(page["rows"]) == 40
    assert page["next_cursor"] is None


@pytest.mark.parametrize("name", ["countries", "order", 'artist "alias"', "album_summary", "legacy_ids", "_isaya_demo"]
                         + (["track_fts"] if FTS else []))
def test_page_of_odd_tables_walks_every_row_once(client, sid, name):
    rows = walk(client, sid, {"table": T(name)}, limit=7)
    assert len(rows) == ok(post(client, sid, "count", {"table": T(name)}))["n"] > 0
    assert len({json.dumps(r) for r in rows}) == len(rows)


def test_page_walk_with_sort_filter_and_search(client, sid):
    query = {"table": T("plays"), "sort": [{"column": "ms", "direction": "desc"}],
             "filters": [{"column": "played_at", "op": "starts", "value": "2024-03"}]}
    rows = walk(client, sid, query, limit=500)
    count = {"table": query["table"], "filters": query["filters"]}
    assert len(rows) == ok(post(client, sid, "count", count))["n"] and len({r[0] for r in rows}) == len(rows)
    ms = [r[3] for r in rows]
    assert ms == sorted(ms, reverse=True)


def test_a_walk_over_plays_sees_every_row(client, sid):
    rows = walk(client, sid, {"table": T("plays")})
    assert [r[0] for r in rows] == list(range(1, ROWS + 1))


def test_a_cursor_of_another_query_is_refused(client, sid):
    cursor = ok(post(client, sid, "page", {"table": T("plays"), "limit": 5}))["next_cursor"]
    for body in ({"table": T("plays"), "sort": [{"column": "ms", "direction": "asc"}]}, {"table": T("tracks")},
                 {"table": T("plays"), "search": "x"}):
        status, answer = post(client, sid, "page", {**body, "limit": 5, "cursor": cursor})
        assert status == 400 and answer["error"] == "bad_request"
    assert post(client, sid, "page", {"table": T("plays"), "cursor": "garbage"})[0] == 400


def F(op="eq", value=1, column="id", **extra):
    return {"column": column, "op": op, "value": value, **extra}


PLAYS = T("plays")
BAD_PAGES = [
    [], "x", 5,
    {"table": PLAYS, "limit": 0}, {"table": PLAYS, "limit": 1001}, {"table": PLAYS, "limit": "50"}, {"table": PLAYS, "limit": True},
    {"table": PLAYS, "limit": 1.5}, {"table": PLAYS, "limit": None},
    {"table": PLAYS, "cursor": 5}, {"table": PLAYS, "cursor": "a" * (api.MAX_CURSOR + 1)},
    {"table": PLAYS, "sort": [{"column": "id", "direction": "asc"}] * 5}, {"table": PLAYS, "sort": [{"column": "id"}]},
    {"table": PLAYS, "sort": [{"column": "id", "direction": "up"}]}, {"table": PLAYS, "sort": [{"column": "id", "direction": "asc", "x": 1}]},
    {"table": PLAYS, "sort": [{"column": "nothing", "direction": "asc"}]}, {"table": PLAYS, "sort": ["id"]}, {"table": PLAYS, "sort": {}},
    {"table": PLAYS, "sort": [{"column": "rowid", "direction": "asc"}]}, {"table": PLAYS, "sort": None},
    {"table": PLAYS, "sort": [{"column": "id", "direction": ["asc"]}]}, {"table": PLAYS, "sort": [{"column": "id", "direction": {}}]},
    {"table": PLAYS, "filters": [F()] * 21}, {"table": PLAYS, "filters": [F(op="like")]}, {"table": PLAYS, "filters": [F(op="EQ")]},
    {"table": PLAYS, "filters": [F(op=None)]}, {"table": PLAYS, "filters": [F(value=[1])]}, {"table": PLAYS, "filters": [F(value={"a": 1})]},
    {"table": PLAYS, "filters": [F(value="x" * 1001)]}, {"table": PLAYS, "filters": [F(value=2**63)]},
    {"table": PLAYS, "filters": [F(value=-2**63 - 1)]}, {"table": PLAYS, "filters": [F(value=None)]},
    {"table": PLAYS, "filters": [F(x=1)]}, {"table": PLAYS, "filters": [F(column="nothing")]}, {"table": PLAYS, "filters": [F(column=1)]},
    {"table": PLAYS, "filters": [{"column": "id"}]}, {"table": PLAYS, "filters": ["id"]},
    {"table": PLAYS, "search": "x" * 201}, {"table": PLAYS, "search": 5}, {"table": PLAYS, "search": ["x"]},
    {"table": PLAYS, "nothing": 1}, {"table": PLAYS, "key": {"id": 1}},
    {}, {"table": "plays"}, {"table": {"name": "plays"}}, {"table": {"schema": "main", "name": "plays", "x": 1}},
    {"table": {"schema": "main", "name": 5}}, {"table": T("nothing")}, {"table": {"schema": "sales", "name": "plays"}},
    {"table": T("Plays")},
]


@pytest.mark.parametrize("body", BAD_PAGES)
def test_page_refuses_a_bad_request_with_400_never_500(client, sid, body):
    status, answer = post(client, sid, "page", body)
    assert status == 400 and answer["error"] == "bad_request", answer
    assert "reason" in answer or not isinstance(body, dict)


@pytest.mark.parametrize("raw", [b'{"table": {"schema": "main", "name": "plays"}, "filters": [{"column": "ms", "op": "eq", "value": NaN}]}',
                                 b'{"table": {"schema": "main", "name": "plays"}, "filters": [{"column": "ms", "op": "gt", "value": Infinity}]}',
                                 b'{"table": {"schema": "main", "name": "plays"}, "limit": 1e400}'])
def test_page_refuses_numbers_json_should_not_have(client, sid, raw):
    response, data = client.request("POST", f"/api/s/{sid}/page", raw=raw)
    assert response.status == 400 and json.loads(data)["error"] == "bad_request"


def test_a_filtered_count_out_of_time_is_a_lower_bound(client, sid, monkeypatch):
    monkeypatch.setattr(api, "COUNT_SECONDS", 1e-6)
    answer = ok(post(client, sid, "count", {"table": PLAYS, "filters": [{"column": "ms", "op": "gt", "value": 0}]}))
    assert answer["exact"] is False and 0 <= answer["n"] <= ROWS


def test_a_data_request_opens_one_connection(client, sid, monkeypatch):
    """The API does not read the listing first: the adapter's own call checks the names (release review #9)."""
    from isaya_db.adapters import sqlite_access
    opened, real = [], sqlite_access.reading
    monkeypatch.setattr(sqlite_access, "reading", lambda *a, **k: opened.append(1) or real(*a, **k))
    sort = [{"column": "id", "direction": "asc"}]
    for name, body in (("page", {"table": PLAYS, "sort": sort, "filters": [F()], "limit": 5}), ("count", {"table": PLAYS}),
                       ("colstats", {"table": PLAYS, "column": "ms"})):
        opened.clear()
        ok(post(client, sid, name, body))
        assert len(opened) == 1, name


@pytest.mark.parametrize("body, reason", [({"table": T("no_such_<b>")}, "There is no such table."),
                                          ({"table": PLAYS, "sort": [{"column": "no_such_<b>", "direction": "asc"}]}, "There is no such column."),
                                          ({"table": PLAYS, "filters": [F(column="no_such_<b>")]}, "There is no such column.")])
def test_an_unknown_name_is_not_repeated_in_the_answer(client, sid, body, reason):
    status, answer = post(client, sid, "page", body)
    assert status == 400 and answer["reason"] == reason


def test_page_filters_by_every_operator(client, sid):
    for op, value in (("eq", 5), ("ne", 5), ("lt", 5), ("gt", 19_990), ("contains", "-03-"), ("starts", "2024-1"),
                      ("is_null", None), ("not_null", None), ("eq", 5.0), ("eq", True)):
        body = {"table": PLAYS, "filters": [F(op=op, value=value, column="played_at" if op in ("contains", "starts") else "id")]}
        assert ok(post(client, sid, "count", body))["n"] == len(walk(client, sid, body)), op
    is_null = {"table": PLAYS, "filters": [{"column": "id", "op": "is_null"}]}
    assert ok(post(client, sid, "page", is_null))["rows"] == []


def test_page_defaults(client, sid):
    page = ok(post(client, sid, "page", {"table": PLAYS}))
    assert len(page["rows"]) == api.DEFAULT_LIMIT
    assert len(ok(post(client, sid, "page", {"table": PLAYS, "limit": 1000}))["rows"]) == 1000


# --- row -----------------------------------------------------------------------------------------

def test_row_shows_more_of_blobs_and_all_of_long_text(client, sid):
    row = ok(post(client, sid, "row", {"table": T("tracks"), "key": {"id": 1}}))["row"]
    assert row["id"] == 1 and row["sample"]["$blob"] == 200 * 1024 and len(row["sample"]["hex"]) == 2 * api.ROW_BLOB_HEX
    page = ok(post(client, sid, "page", {"table": T("albums"), "limit": 1}))
    notes = ok(post(client, sid, "row", {"table": T("albums"), "key": {"id": 1}}))["row"]["liner_notes"]
    assert isinstance(notes, str) and len(notes) == page["rows"][0][page["columns"].index("liner_notes")]["len"]


def test_row_by_the_keys_a_page_carries(client, sid):
    for name in ("import_log", "countries", "order", 'artist "alias"', "discs"):
        page = ok(post(client, sid, "page", {"table": T(name), "limit": 3}))
        for r in page["rows"]:
            key = {k: r[page["columns"].index(k)] for k in page["key_columns"]}
            row = ok(post(client, sid, "row", {"table": T(name), "key": key}))["row"]
            assert all(row[c] == r[page["columns"].index(c)] for c in row), name
    log = ok(post(client, sid, "row", {"table": T("import_log"), "key": {"rowid": 2}}))["row"]
    assert "rowid" not in log and set(log) == {"logged_at", "source", "message", "status"}


def test_a_missing_row_is_404(client, sid):
    assert post(client, sid, "row", {"table": T("tracks"), "key": {"id": 10**9}}) == (404, {"error": "missing"})
    assert post(client, sid, "row", {"table": T("countries"), "key": {"code": "nowhere"}}) == (404, {"error": "missing"})


@pytest.mark.parametrize("body", [
    {"table": T("tracks")}, {"table": T("tracks"), "key": {}}, {"table": T("tracks"), "key": {"title": "x"}},
    {"table": T("tracks"), "key": {"id": 1, "title": "x"}}, {"table": T("tracks"), "key": [1]}, {"table": T("tracks"), "key": 1},
    {"table": T("tracks"), "key": {"id": [1]}}, {"table": T("tracks"), "key": {"id": {"$text": "x", "len": 5000}}},
    {"table": T("tracks"), "key": {"id": {"$blob": 5, "hex": "00"}}}, {"table": T("tracks"), "key": {"id": {"$int": "--5"}}},
    {"table": T("tracks"), "key": {"id": {"$int": "1e5"}}}, {"table": T("tracks"), "key": {"id": {"$int": "99999999999999999999"}}},
    {"table": T("tracks"), "key": {"id": {"$int": 5}}}, {"table": T("tracks"), "key": {"id": {"$float": "1.5"}}},
    {"table": T("tracks"), "key": {"id": 2**64}}, {"table": T("tracks"), "key": {"id": 1}, "x": 1},
    {"table": T("tracks"), "key": {"id": {"$float": "nan"}}},
    {"table": T("import_log"), "key": {"logged_at": 1}}, {"key": {"id": 1}},
])
def test_row_checks_its_key(client, sid, body):
    status, answer = post(client, sid, "row", body)
    assert status == 400 and answer["error"] == "bad_request"


# --- values --------------------------------------------------------------------------------------

@pytest.mark.parametrize("value, page, row", [
    (None, None, None), (True, True, True), (0, 0, 0), (2**53 - 1, 2**53 - 1, 2**53 - 1), (-(2**53 - 1), -(2**53 - 1), -(2**53 - 1)),
    (2**53, {"$int": str(2**53)}, {"$int": str(2**53)}), (-(2**63), {"$int": str(-(2**63))}, {"$int": str(-(2**63))}),
    (1.5, 1.5, 1.5), (float("nan"), {"$float": "nan"}, {"$float": "nan"}), (float("inf"), {"$float": "inf"}, {"$float": "inf"}),
    (float("-inf"), {"$float": "-inf"}, {"$float": "-inf"}), (b"", {"$blob": 0, "hex": ""}, {"$blob": 0, "hex": ""}),
    (b"\x00\xff" * 50, {"$blob": 100, "hex": ("00ff" * 32)}, {"$blob": 100, "hex": "00ff" * 50}),
    ("<b>&amp;</b>", "<b>&amp;</b>", "<b>&amp;</b>"), ("x" * 2000, "x" * 2000, "x" * 2000),
    ("y" * 2001, {"$text": "y" * 200, "len": 2001}, "y" * 2001),
    ("z" * 1_000_001, {"$text": "z" * 200, "len": 1_000_001}, {"$text": "z" * 200, "len": 1_000_001}),
])
def test_the_encoder(value, page, row):
    assert api.encode(value) == page and api.encode(value, row=True) == row
    json.dumps(api.encode(value), allow_nan=False)


def test_csv_cells():
    assert [api.csv_cell(v) for v in (None, b"abc", 1, 1.5, "a,b", "")] == ["", "<blob 3 bytes>", "1", "1.5", "a,b", ""]


def test_csv_cells_guard_formulas():
    cells = ["=1+1", "+x", "-x", "@SUM(A1)", "\tx", "\rx"]
    assert [api.csv_cell(v) for v in cells] == ["'" + c for c in cells]
    assert api.csv_cell(-5) == "-5"  # numbers stay numbers


def test_big_numbers_travel_safely_and_back(client, tmp_path):
    path = small_db(tmp_path, f"""
        CREATE TABLE n (id INTEGER PRIMARY KEY, big INTEGER, r REAL, t TEXT);
        INSERT INTO n VALUES ({2**62}, {2**53 + 1}, 1e999, '<script>x</script>');
        INSERT INTO n VALUES (-{2**62}, -{2**53 + 1}, -1e999, NULL);
        INSERT INTO n VALUES (7, 7, 0.5, 'plain');""")
    sid = open_file(client, path)
    response, data = client.request("POST", f"/api/s/{sid}/page", {"table": T("n"), "limit": 10})
    assert b"NaN" not in data and b"Infinity" not in data
    page = json.loads(data)
    assert page["rows"] == [[{"$int": str(-2**62)}, {"$int": str(-(2**53 + 1))}, {"$float": "-inf"}, None],
                            [7, 7, 0.5, "plain"],
                            [{"$int": str(2**62)}, {"$int": str(2**53 + 1)}, {"$float": "inf"}, "<script>x</script>"]]
    row = ok(post(client, sid, "row", {"table": T("n"), "key": {"id": {"$int": str(2**62)}}}))["row"]
    assert row["t"] == "<script>x</script>" and row["r"] == {"$float": "inf"}
    assert ok(post(client, sid, "row", {"table": T("n"), "key": {"id": 7}}))["row"]["t"] == "plain"


# --- export --------------------------------------------------------------------------------------

def test_export_of_plays_is_capped(client, sid):
    response, data = client.request("POST", f"/api/s/{sid}/export", {"table": PLAYS})
    assert response.status == 200 and response.getheader("Content-Type") == "text/csv; charset=utf-8"
    assert response.getheader("X-Isaya-Truncated") == "1" and response.getheader("X-Content-Type-Options") == "nosniff"
    lines = data.decode("utf-8").split("\r\n")
    assert lines[0] == "id,track_id,played_at,ms" and lines[-1] == "" and len(lines) == api.EXPORT_ROWS + 2
    assert lines[1].startswith("1,") and lines[-2].startswith(f"{api.EXPORT_ROWS},")


def test_export_of_exactly_the_cap_is_not_truncated(client, sid):
    body = {"table": PLAYS, "filters": [{"column": "id", "op": "lt", "value": api.EXPORT_ROWS + 1}],
            "sort": [{"column": "id", "direction": "desc"}]}
    response, data = client.request("POST", f"/api/s/{sid}/export", body)
    lines = data.decode("utf-8").split("\r\n")
    assert response.getheader("X-Isaya-Truncated") is None and len(lines) == api.EXPORT_ROWS + 2
    assert lines[1].startswith(f"{api.EXPORT_ROWS},")


def test_export_writes_null_blob_and_text(client, sid):
    body = {"table": T("tracks"), "filters": [{"column": "id", "op": "lt", "value": 4}]}
    response, data = client.request("POST", f"/api/s/{sid}/export", body)
    assert response.status == 200 and response.getheader("X-Isaya-Truncated") is None
    rows = list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))
    head, first, second, third = rows
    assert head[0] == "id" and len(rows) == 4
    assert first[head.index("sample")] == f"<blob {200 * 1024} bytes>" and second[head.index("sample")] == ""
    assert third[head.index("sample")].startswith("<blob ") and second[head.index("lyrics")]


def test_export_of_a_table_without_a_key_and_odd_names(client, sid):
    _, data = client.request("POST", f"/api/s/{sid}/export", {"table": T("import_log")})
    assert data.decode("utf-8").split("\r\n")[0] == "rowid,logged_at,source,message,status"
    _, data = client.request("POST", f"/api/s/{sid}/export", {"table": T("order")})
    assert data.decode("utf-8").startswith('id,album_id,qty,unit price,note\r\n')


@pytest.mark.parametrize("body", [{"table": PLAYS, "limit": 5}, {"table": PLAYS, "cursor": None}, {"table": T("nothing")}, {}])
def test_export_checks_its_body(client, sid, body):
    status, answer = post(client, sid, "export", body)
    assert status == 400 and answer["error"] == "bad_request"


# --- token ---------------------------------------------------------------------------------------

def test_token(client, sid):
    first = ok(get(client, sid, "token"))
    assert set(first) == {"token"} and isinstance(first["token"], str) and ok(get(client, sid, "token")) == first
    assert get(client, sid, "token", x="1")[0] == 400


# --- errors --------------------------------------------------------------------------------------

STATUS = {"bad_request": 400, "gone": 404, "needs_recovery": 409, "not_sqlite": 422, "cantopen": 422, "corrupt": 422,
          "refused": 422, "locked": 423, "timeout": 504}


def test_every_error_code_has_its_status():
    assert api.STATUS == STATUS and set(STATUS) == ERROR_CODES


@pytest.mark.parametrize("code", sorted(ERROR_CODES))
def test_adapter_errors_answer_their_code_and_sentence(client, sid, monkeypatch, code):
    def fail(*args, **kw):
        raise SourceError(code, "A sentence for the page.")
    source = client.app.adapter(sid)
    monkeypatch.setattr(source, "page", fail)
    monkeypatch.setattr(source, "list_schemas", fail)
    assert post(client, sid, "page", {"table": PLAYS}) == (STATUS[code], {"error": code, "reason": "A sentence for the page."})
    assert get(client, sid, "schema") == (STATUS[code], {"error": code, "reason": "A sentence for the page."})


def test_any_other_error_is_500_internal_without_details(client, sid, monkeypatch, tmp_path):
    secret = str(tmp_path / "private" / "secret.db")

    def broken(*args, **kw):
        raise RuntimeError(secret)
    logged = []

    class Log:
        def error(self, where, kind, tb):
            logged.append((where, kind, tb))
    client.app.runlog = Log()
    monkeypatch.setattr(client.app.adapter(sid), "row_count", broken)
    response, data = client.request("POST", f"/api/s/{sid}/count", {"table": PLAYS})
    assert response.status == 500 and json.loads(data) == {"error": "internal"}
    assert logged and logged[0][:2] == ("api", RuntimeError)


def test_a_failing_run_log_changes_nothing(client, sid, monkeypatch):
    class Log:
        def error(self, *args):
            raise OSError("disk full")
    client.app.runlog = Log()
    monkeypatch.setattr(client.app.adapter(sid), "change_token", lambda: 1 / 0)
    assert get(client, sid, "token") == (500, {"error": "internal"})


def test_a_file_deleted_after_open_is_gone(client, demo, tmp_path):
    copy = tmp_path / "copy folder" / "copy.db"
    copy.parent.mkdir()
    shutil.copy(demo, copy)
    sid = open_file(client, copy)
    assert ok(get(client, sid, "schema"))
    copy.unlink()
    for answer in (get(client, sid, "schema"), post(client, sid, "page", {"table": PLAYS}),
                   post(client, sid, "count", {"table": PLAYS}), get(client, sid, "token")):
        assert answer[0] == 404 and answer[1]["error"] == "gone" and answer[1]["reason"], answer


# --- many at once, and no paths -------------------------------------------------------------------

def test_concurrent_requests_on_one_source(client, sid):
    results, errors = [], []

    def work(i):
        try:
            if i % 3 == 0:
                results.append(post(client, sid, "count", {"table": PLAYS})[0])
            elif i % 3 == 1:
                results.append(post(client, sid, "page", {"table": T("tracks"), "limit": 200})[0])
            else:
                results.append(post(client, sid, "row", {"table": T("tracks"), "key": {"id": i}})[0])
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)
    threads = [threading.Thread(target=work, args=(i,)) for i in range(1, 25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors and results == [200] * 24


def test_no_answer_holds_a_path(client, demo, tmp_path):
    copy = tmp_path / "secret-folder-name" / "gone soon.db"
    copy.parent.mkdir()
    shutil.copy(demo, copy)
    sid = open_file(client, demo)
    gone = open_file(client, copy)
    client.bodies.clear()
    get(client, sid, "schema")
    for name in ("tracks", "import_log", "nothing"):
        get(client, sid, "table", schema="main", name=name)
    get(client, sid, "token")
    post(client, sid, "count", {"table": PLAYS})
    post(client, sid, "page", {"table": T("tracks"), "limit": 5})
    post(client, sid, "page", {"table": PLAYS, "cursor": "garbage"})
    post(client, sid, "row", {"table": T("albums"), "key": {"id": 1}})
    post(client, sid, "row", {"table": T("albums"), "key": {"id": -1}})
    client.request("POST", f"/api/s/{sid}/export", {"table": T("albums")})
    post(client, sid, "page", {"table": T("nothing")})
    post(client, "0" * 16, "page", {"table": PLAYS})
    copy.unlink()
    get(client, gone, "schema")
    post(client, gone, "page", {"table": PLAYS})
    bad = tmp_path / "secret-folder-name" / "text.db"
    bad.write_bytes(b"no database here")
    client.request("POST", "/api/open", {"path": str(bad)})
    assert len(client.bodies) == 16
    secrets = {str(demo), str(demo.parent), str(tmp_path), demo.parent.name, demo.as_posix(), copy.parent.name, str(copy)}
    for data in client.bodies:
        text = data.decode("utf-8").lower()
        assert not any(s.lower() in text or json.dumps(s).lower().strip('"') in text for s in secrets), text[:200]
