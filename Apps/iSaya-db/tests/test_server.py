"""The real server on a free port: who gets in, what each route answers, which headers go out, and that no path ever leaves."""
import http.client
import json
import re
import socket
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from isaya_db import server
from isaya_db.app import App
from isaya_db.settings import Settings
from isaya_db.source import SourceRef

CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
SAFE = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No test here may reach the real data folder."""
    for name in ("ISAYA_DB_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))


class Client:
    """Talks to a server exactly as told: every header is sent as given, none is added."""

    def __init__(self, port, token):
        self.port = port
        self.token = token

    def request(self, method, target, body=None, headers=None, token=True, length=True):
        conn = http.client.HTTPConnection(server.HOST, self.port, timeout=5)
        try:
            conn.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
            sent = {"Host": f"{server.HOST}:{self.port}", **({server.TOKEN_HEADER: self.token} if token else {}), **(headers or {})}
            if body is not None:
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                sent = {"Content-Type": "application/json", **({"Content-Length": str(len(body))} if length else {}), **sent}
            for name, value in sent.items():
                if value is not None:
                    conn.putheader(name, value)
            conn.endheaders(body)
            response = conn.getresponse()
            return response, response.read()
        finally:
            conn.close()

    def get(self, target, **kw):
        return self.request("GET", target, **kw)

    def post(self, target, body, **kw):
        return self.request("POST", target, body=body, **kw)

    def get_json(self, target, **kw):
        response, data = self.get(target, **kw)
        assert response.status == 200, data
        return json.loads(data)

    def post_json(self, target, body, **kw):
        response, data = self.post(target, body, **kw)
        return response.status, json.loads(data)


def start(app):
    made = server.Server(app, 0)
    threading.Thread(target=made.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    client = Client(made.server_address[1], app.token)
    client.app, client.server = app, made
    return client


@pytest.fixture
def client(tmp_path):
    made = start(App(Settings(home=tmp_path / "home")))
    yield made
    made.server.shutdown()
    made.server.server_close()


@pytest.fixture
def db(tmp_path):
    """A small file to open: a regular local file (the gate) with an SQLite header (the adapter)."""
    folder = tmp_path / "data folder #1"
    folder.mkdir()
    file = folder / "demo %20 n\u00e4me.db"
    con = sqlite3.connect(file)
    try:
        con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        con.commit()
    finally:
        con.close()
    return file


def status(answer):
    return answer[0].status


def test_listens_on_loopback_only(client):
    assert server.HOST == "127.0.0.1"
    assert client.server.server_address[0] == "127.0.0.1"
    with pytest.raises(OSError):
        socket.create_connection((socket.gethostbyname(socket.gethostname()), client.port), timeout=1).close()


@pytest.mark.parametrize("route", ["/api/status", "/api/sources", "/api/tick", "/api/nothing"])
def test_every_api_get_needs_the_token(client, route):
    assert status(client.get(route, token=False)) == 403
    assert status(client.get(route, token=False, headers={server.TOKEN_HEADER: "wrong"})) == 403
    assert status(client.get(route, token=False, headers={server.TOKEN_HEADER: client.token[:-1]})) == 403


@pytest.mark.parametrize("route", ["/api/open", "/api/bye", "/api/nothing"])
def test_every_api_post_needs_the_token(client, route, db):
    assert status(client.post(route, {"path": str(db)}, token=False)) == 403
    assert status(client.post(route, {"path": str(db)}, token=False, headers={server.TOKEN_HEADER: "wrong"})) == 403
    assert client.app.sources() == []


def test_a_non_ascii_token_is_refused_not_a_crash(client):
    assert status(client.get("/api/status", token=False, headers={server.TOKEN_HEADER: "caf\u00e9".encode("latin-1")})) == 403


def test_the_token_is_only_in_the_page(client):
    response, data = client.get("/api/status")
    assert client.token.encode() not in data and response.getheader("Set-Cookie") is None
    response, page = client.get("/")
    assert f'<meta name="isaya-db-token" content="{client.token}">'.encode() in page
    assert response.getheader("Set-Cookie") is None


def test_each_run_has_its_own_token(tmp_path):
    assert App(Settings(home=tmp_path)).token != App(Settings(home=tmp_path)).token


@pytest.mark.parametrize("host", ["evil.example", "evil.example:80", "127.0.0.1", "127.0.0.1:1", "localhost", "", None])
def test_wrong_host_is_refused_everywhere(client, host):
    for route in ("/", "/ping", "/api/status", "/static/js/api.js"):
        assert status(client.get(route, headers={"Host": host})) == 403
    assert status(client.post("/api/bye", {}, headers={"Host": host})) == 403


def test_localhost_is_this_server_too(client):
    assert status(client.get("/api/status", headers={"Host": f"localhost:{client.port}"})) == 200


def test_cross_site_is_refused_everywhere(client, db):
    for route in ("/", "/ping", "/api/status", "/static/js/api.js"):
        assert status(client.get(route, headers={"Sec-Fetch-Site": "cross-site"})) == 403
    assert status(client.post("/api/open", {"path": str(db)}, headers={"Sec-Fetch-Site": "cross-site"})) == 403
    assert client.app.sources() == []


@pytest.mark.parametrize("site", ["same-origin", "none", None])
def test_own_and_typed_requests_pass(client, site):
    assert status(client.get("/api/status", headers={"Sec-Fetch-Site": site})) == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://127.0.0.1:1", "https://127.0.0.1"])
def test_a_post_from_another_origin_is_refused(client, origin, db):
    assert status(client.post("/api/open", {"path": str(db)}, headers={"Origin": origin})) == 403
    assert client.app.sources() == []


def test_a_post_from_its_own_origin_passes(client, db):
    for origin in (f"http://127.0.0.1:{client.port}", f"http://localhost:{client.port}"):
        assert status(client.post("/api/open", {"path": str(db)}, headers={"Origin": origin})) == 200


def test_post_needs_json(client, db):
    assert status(client.post("/api/open", {"path": str(db)}, headers={"Content-Type": "text/plain"})) == 415
    assert status(client.post("/api/open", {"path": str(db)}, headers={"Content-Type": "application/x-www-form-urlencoded"})) == 415
    assert status(client.post("/api/open", b"path=x", headers={"Content-Type": None})) == 415


def test_post_needs_a_length(client, db):
    assert status(client.post("/api/open", {"path": str(db)}, length=False)) == 411


def test_post_refuses_a_huge_body(client):
    response, data = client.post("/api/open", b"{" + b" " * server.MAX_BODY + b"}")
    assert response.status == 413 and json.loads(data)["error"] == "too_large"


@pytest.mark.parametrize("body", [b"{not json", b"[1, 2]", b'"text"', b"\xff\xfe", b"null"])
def test_post_refuses_what_is_not_a_json_object(client, body):
    assert status(client.post("/api/open", body)) == 400


@pytest.mark.parametrize("path", [None, 1, ["C:\\x.db"], {"p": 1}, True])
def test_open_needs_a_text_path(client, path):
    assert status(client.post("/api/open", {"path": path})) == 400


def test_headers_on_every_answer_errors_too(client):
    answers = [client.get("/"), client.get("/ping"), client.get("/static/js/api.js"), client.get("/api/status"),
               client.get("/nothing"), client.get("/api/status", token=False), client.get("/", headers={"Host": "evil.example"}),
               client.post("/api/open", b"{bad"), client.post("/api/open", {"path": "x.db"}),
               client.request("PUT", "/api/status"), client.request("DELETE", "/")]
    for response, _ in answers:
        for name, value in SAFE.items():
            assert response.getheader(name) == value, (response.status, name)
        assert response.getheader("Access-Control-Allow-Origin") is None
    for response, data in answers[4:]:
        assert response.getheader("Content-Type") == "application/json"
        assert json.loads(data)["error"]


def test_the_page_has_its_policy_and_no_inline_script(client):
    response, page = client.get("/")
    assert response.getheader("Content-Type") == "text/html; charset=utf-8"
    assert response.getheader("Content-Security-Policy") == CSP
    for tag in re.findall(rb"<script[^>]*>", page):
        assert b" src=" in tag
    assert b"<title>iSaya db</title>" in page


def test_static_types_are_written_in_code(client):
    response, _ = client.get("/static/js/api.js")
    assert response.status == 200 and response.getheader("Content-Type") == "text/javascript; charset=utf-8"


@pytest.mark.parametrize("target", ["/static/../run.py", "/static/%2e%2e/run.py", "/static/js/api.js.", "/static/js/api.js::$DATA",
                                    "/static/js/../../run.py", "/static/js/%5c..%5c..%5crun.py", "/static/index", "/static/",
                                    "/static/js/nothing.js"])
def test_nothing_outside_static_is_served(client, target):
    response, data = client.get(target)
    assert response.status == 404 and b"import" not in data


def test_ping_needs_no_token_and_says_only_whose_server_this_is(client):
    assert client.get_json("/ping", token=False) == {"app": "isaya-db", "since_poll": None, "code": client.app.fingerprint}
    assert re.fullmatch(r"[0-9a-f]{16}", client.app.fingerprint)


# ---- /api/quit

def refused_connection(port):
    try:
        socket.create_connection((server.HOST, port), timeout=1).close()
    except OSError:
        return True
    return False


def test_quit_answers_then_stops_and_frees_the_port(client):
    assert client.post_json("/api/quit", {}) == (200, {"ok": True})
    for _ in range(100):
        if refused_connection(client.port):
            break
        threading.Event().wait(0.05)
    assert refused_connection(client.port)


@pytest.mark.parametrize("headers, token", [
    ({}, False), ({server.TOKEN_HEADER: "wrong"}, False), ({"Sec-Fetch-Site": "cross-site"}, True),
    ({"Origin": "http://evil.example"}, True), ({"Host": "evil.example"}, True),
])
def test_quit_is_guarded_like_every_post(client, headers, token):
    assert status(client.post("/api/quit", {}, headers=headers, token=token)) == 403
    assert client.get_json("/api/status")["app"] == "isaya-db"  # still serving


def test_quit_is_a_post_only(client):
    assert status(client.get("/api/quit")) == 404
    assert client.get_json("/api/status")["app"] == "isaya-db"


# ---- recent files

def test_an_opened_file_becomes_recent_by_name_and_folder_only(client, db):
    assert client.get_json("/api/recent") == []
    source_id = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    (entry,) = client.get_json("/api/recent")
    assert entry["id"] == source_id and entry["name"] == db.name and entry["folder"] == db.parent.name
    assert entry["missing"] is False and isinstance(entry["opened"], (int, float))
    assert set(entry) == {"id", "name", "folder", "opened", "missing"}


def test_a_refused_file_is_not_recent(client, tmp_path):
    (tmp_path / "plain.db").write_bytes(b"not a database at all, just text")
    client.post("/api/open", {"path": str(tmp_path / "plain.db")})
    client.post("/api/open", {"path": str(tmp_path / "missing.db")})
    assert client.get_json("/api/recent") == []


def test_a_recent_file_opens_by_its_id_through_the_gate_again(client, db, monkeypatch):
    source_id = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    client.get_json("/api/tick")
    checked = []
    real = server.pathgate.check
    monkeypatch.setattr("isaya_db.app.pathgate.check", lambda raw: checked.append(raw) or real(raw))
    assert client.post_json("/api/recent/open", {"id": source_id}) == (200, {"id": source_id})
    assert checked and client.get_json("/api/tick") == {"open": source_id}


def test_a_recent_file_that_is_gone_says_so(client, db):
    source_id = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    db.unlink()
    assert client.get_json("/api/recent")[0]["missing"] is True
    code, answer = client.post_json("/api/recent/open", {"id": source_id})
    assert code == 404 and answer["error"] == "gone" and str(db) not in json.dumps(answer)


def test_remove_drops_one_recent_file(client, db, tmp_path):
    other = tmp_path / "other.db"
    sqlite3.connect(other).close()
    other.write_bytes(db.read_bytes())
    first = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    second = client.post_json("/api/open", {"path": str(other)})[1]["id"]
    assert [e["id"] for e in client.get_json("/api/recent")] == [second, first]
    assert client.post_json("/api/recent/remove", {"id": second}) == (200, {"ok": True})
    assert [e["id"] for e in client.get_json("/api/recent")] == [first]
    assert client.post_json("/api/recent/remove", {"id": second}) == (200, {"ok": True})  # twice is fine


@pytest.mark.parametrize("body", [{}, {"id": 1}, {"id": "abc"}, {"id": "0" * 16, "path": "C:\\x.db"}, {"path": "C:\\x.db"},
                                  {"id": "G" * 16}])
@pytest.mark.parametrize("route", ["/api/recent/open", "/api/recent/remove"])
def test_recent_bodies_are_exact(client, route, body):
    assert status(client.post(route, body)) == 400


def test_an_unknown_recent_id_is_404(client):
    code, answer = client.post_json("/api/recent/open", {"id": "0" * 16})
    assert code == 404 and answer["error"] == "unknown_recent"


@pytest.mark.parametrize("route", ["/api/recent/open", "/api/recent/remove"])
def test_recent_routes_need_the_token(client, route, db):
    source_id = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    assert status(client.post(route, {"id": source_id}, token=False)) == 403
    assert status(client.post(route, {"id": source_id}, headers={"Sec-Fetch-Site": "cross-site"})) == 403
    assert status(client.get("/api/recent", token=False)) == 403
    assert len(client.get_json("/api/recent")) == 1


def test_no_recent_answer_holds_a_path(client, db, tmp_path):
    source_id = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    answers = [client.get("/api/recent")[1], client.post("/api/recent/open", {"id": source_id})[1]]
    db.unlink()
    answers += [client.get("/api/recent")[1], client.post("/api/recent/open", {"id": source_id})[1]]
    secrets = {str(db), str(db.parent), str(tmp_path), db.as_posix()}
    for data in answers:
        text = data.decode("utf-8").lower()
        assert not any(s.lower() in text or json.dumps(s).lower().strip('"') in text for s in secrets), text[:200]


def test_tick_marks_the_window_alive_and_bye_marks_it_closed(client):
    assert client.get_json("/api/tick") == {"open": None}
    answer = client.get_json("/ping")
    assert isinstance(answer["since_poll"], float) and answer["since_poll"] < 2 and "closed" not in answer
    assert client.post_json("/api/bye", {}) == (200, {"ok": True})
    assert client.get_json("/ping")["closed"] is True
    client.get_json("/api/tick")
    assert "closed" not in client.get_json("/ping")


def test_the_goodbye_of_one_window_does_not_count_for_another(client):
    client.get_json("/api/tick?page=one")
    client.get_json("/api/tick?page=two")
    client.post_json("/api/bye", {"page": "one"})
    assert "closed" not in client.get_json("/ping")
    client.post_json("/api/bye", {"page": "two"})
    assert client.get_json("/ping")["closed"] is True


def test_only_a_window_that_opens_the_page_counts_as_loading(client):
    client.get("/", token=False)  # the launcher, or a page that takes its new token
    assert client.app.life._loads == []
    client.get("/", token=False, headers={"Sec-Fetch-Dest": "document"})
    assert len(client.app.life._loads) == 1


def test_hold_is_refused_once_the_server_is_stopping(client):
    assert client.post("/api/hold", {})[0].status == 200
    client.app.life.stopping = True
    assert client.post("/api/hold", {})[0].status == 409


def test_quit_waits_for_a_save(client):
    with client.app.work():
        assert client.post_json("/api/quit", {}) == (200, {"ok": True})
        assert client.get_json("/ping")["stopping"] is True  # still there
    end = time.monotonic() + 5
    while time.monotonic() < end:
        try:
            client.get("/ping")
        except OSError:
            return
        time.sleep(0.02)
    raise AssertionError("the server still answers")


def test_without_the_core_the_server_still_answers(client):
    client.app.life, client.app.fingerprint = None, ""
    assert client.get_json("/ping") == {"app": "isaya-db", "code": "", "since_poll": None}
    client.get_json("/api/tick?page=one")
    assert client.post("/api/bye", {"page": "one"})[0].status == client.post("/api/hold", {})[0].status == 200


def test_open_gives_an_opaque_id_and_the_next_tick_hands_it_out_once(client, db):
    code, answer = client.post_json("/api/open", {"path": str(db)})
    assert code == 200 and answer == {"id": SourceRef("sqlite", str(db.resolve())).id}
    assert re.fullmatch(r"[0-9a-f]{16}", answer["id"])
    assert client.get_json("/api/tick") == {"open": answer["id"]}
    assert client.get_json("/api/tick") == {"open": None}
    assert client.get_json("/api/sources") == {"sources": [{"id": answer["id"], "name": db.name, "folder": db.parent.name}]}
    assert client.get_json("/api/status")["sources"] == 1


def test_the_same_file_twice_is_one_source(client, db):
    first = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    again = client.post_json("/api/open", {"path": str(db).replace("\\", "/")})[1]["id"]
    assert first == again and len(client.get_json("/api/sources")["sources"]) == 1


@pytest.mark.parametrize("path, code, error", [
    ("\\\\server\\share\\x.db", 422, "network"), ("x.db", 422, "not_full"), ("file:///C:/x.db", 422, "url"),
    ("C:\\x.db:stream", 422, "stream"), ("C:\\NUL", 422, "device"), ("C:\\x.db.", 422, "trailing"), ("", 422, "empty"),
])
def test_open_runs_the_path_gate(client, path, code, error):
    response, data = client.post("/api/open", {"path": path})
    answer = json.loads(data)
    assert response.status == code and answer["error"] == error and answer["reason"]
    assert client.app.sources() == [] and client.get_json("/api/tick") == {"open": None}


def test_a_missing_file_is_gone(client, tmp_path):
    response, data = client.post("/api/open", {"path": str(tmp_path / "missing.db")})
    assert response.status == 404 and json.loads(data)["error"] == "gone"


def test_a_folder_is_refused(client, tmp_path):
    response, data = client.post("/api/open", {"path": str(tmp_path)})
    assert response.status == 422 and json.loads(data)["error"] == "not_file"


def test_no_answer_ever_holds_a_path(client, db, tmp_path):
    source_id = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    answers = [client.get(f"/?open={source_id}")[1], client.get("/ping")[1], client.get("/api/status")[1],
               client.get("/api/sources")[1], client.post("/api/open", {"path": str(db)})[1],
               client.post("/api/open", {"path": str(tmp_path / "missing.db")})[1], client.post("/api/open", {"path": str(tmp_path)})[1],
               client.post("/api/open", {"path": str(db) + "."})[1], client.get("/api/tick")[1]]
    secrets = {str(db), str(db.parent), str(tmp_path), str(tmp_path.parent), db.as_posix(), tmp_path.as_posix()}
    for data in answers:
        text = data.decode("utf-8").lower()
        assert not any(s.lower() in text or json.dumps(s).lower().strip('"') in text for s in secrets), text[:200]


def test_an_error_inside_answers_500_without_details(client, monkeypatch):
    def broken():
        raise RuntimeError("C:\\private\\secret.db")
    monkeypatch.setattr(client.app, "status", broken)
    response, data = client.get("/api/status")
    assert response.status == 500 and json.loads(data) == {"error": "internal"}


def test_a_taken_port_is_an_error(client):
    with pytest.raises(OSError):
        server.Server(client.app, client.port)


def test_an_old_source_id_is_found_again_among_the_recent_files(tmp_path, db):
    home = tmp_path / "home"
    old_id = App(Settings(home=home)).open(str(db))  # the id a window kept from the server that was swapped out
    fresh = App(Settings(home=home))  # the new server: the same data folder, nothing opened yet
    assert fresh.adapter(old_id) is not None and fresh._known(old_id)[0].id == old_id
    assert fresh.tick() == {"open": None}  # not handed to the page again: it has it open
    assert [s["id"] for s in fresh.sources()] == [old_id]


def test_an_old_source_id_with_no_recent_entry_stays_unknown(tmp_path, db):
    home = tmp_path / "home"
    first = App(Settings(home=home))
    old_id = first.open(str(db))
    first.recent.remove(old_id)
    fresh = App(Settings(home=home))
    assert fresh.adapter(old_id) is None and fresh._known(old_id)[0] is None
    assert fresh.adapter("0" * 16) is None


def test_a_recent_entry_whose_file_is_gone_stays_unknown(tmp_path, db):
    home = tmp_path / "home"
    old_id = App(Settings(home=home)).open(str(db))
    db.unlink()
    assert App(Settings(home=home)).adapter(old_id) is None


def test_a_busy_server_lets_a_whole_page_wait():
    """A page asks for dozens of files at once. While the server is busy they have to wait, not be turned away: one missing script
    and the page stays dead."""
    made = server.Server(None, 0)
    waiting = []
    try:
        for _ in range(60):  # nobody accepts them yet
            waiting.append(socket.create_connection(("127.0.0.1", made.server_address[1]), timeout=5))
    finally:
        for s in waiting:
            s.close()
        made.server_close()


def test_the_page_loads_the_retry_script_first():
    html = (Path(server.__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")
    first = re.search(r'<script src=|<script type="module"|<link rel="stylesheet"', html)
    assert html[first.start():].startswith('<script src="/core/retry.js"></script>')


def test_the_window_leaves_its_place_with_its_bye(client):
    from isaya_core import windowplace
    where = {"x": -600, "y": -1400, "w": 1200, "h": 900, "screen": {"w": 2560, "h": 1440}}
    assert status(client.post("/api/bye", {"page": "one", "place": where})) == 200
    assert windowplace.load(client.app.settings.home) == where
    assert status(client.post("/api/bye", {"page": "two", "place": {"x": "far away"}})) == 200
    assert windowplace.load(client.app.settings.home) == where  # nonsense never replaces a good place


def test_the_page_carries_the_display_name_escaped(client, tmp_path, monkeypatch):
    from isaya_core import displayname
    monkeypatch.setenv("ISAYA_DATA", str(tmp_path / "data"))
    displayname.save("Nova & <Co>")
    page = client.get("/")[1]
    assert b"<title>Nova &amp; &lt;Co&gt; db</title>" in page and b"__ISAYA_NAME__" not in page


def test_without_the_core_the_page_keeps_the_brand(client, monkeypatch):
    monkeypatch.setattr(client.app, "core", None)
    assert b"<title>iSaya db</title>" in client.get("/")[1]
