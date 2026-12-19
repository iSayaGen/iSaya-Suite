"""The real server on a free port: who gets in, what each route answers, and which headers go out."""
import http.client
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from conftest import REPO, write
from isaya_md import files, server

PNG = b"\x89PNG\r\n\x1a\n"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


@pytest.fixture
def setup(world, serve):
    world.file = write(world.alpha / "a.md", "old\n")
    world.image = write(world.alpha / "a.png", PNG)
    return world, serve(world.app())


def url(route, path):
    return f"{route}?path={quote(str(path), safe='')}"


def body_for(path, text="new\n"):
    return {"path": str(path), "text": text, "base_hash": files.digest(path.read_bytes())}


def status(answer):
    return answer[0].status


def test_listens_on_loopback_only(setup):
    _, client = setup
    assert server.HOST == "127.0.0.1"
    with pytest.raises(OSError):
        socket.create_connection((socket.gethostbyname(socket.gethostname()), client.port), timeout=1)


@pytest.mark.parametrize("route", ["/api/status", "/api/files", "/api/design", "/api/tick", "/api/file?path=x", "/api/stat?path=x", "/api/nothing"])
def test_every_api_route_needs_the_token(setup, route):
    _, client = setup
    assert status(client.get(route, token=False)) == 403
    assert status(client.get(route, token=False, headers={"X-Isaya-Md-Token": "wrong"})) == 403


def test_a_non_ascii_token_is_refused_not_a_crash(setup):
    _, client = setup
    assert status(client.get("/api/status", token=False, headers={"X-Isaya-Md-Token": "café".encode("latin-1")})) == 403


def test_the_token_is_never_sent_as_a_cookie_or_in_status(setup):
    _, client = setup
    response, data = client.get("/api/status")
    assert client.token.encode() not in data and response.getheader("Set-Cookie") is None


@pytest.mark.parametrize("host", ["evil.example", "evil.example:80", "127.0.0.1", "127.0.0.1:1", ""])
def test_wrong_host(setup, host):
    _, client = setup
    assert status(client.get("/", headers={"Host": host})) == 403
    assert status(client.get("/api/status", headers={"Host": host})) == 403


def test_localhost_is_this_server_too(setup):
    _, client = setup
    assert status(client.get("/api/status", headers={"Host": f"localhost:{client.port}"})) == 200


def test_cross_site_is_refused_everywhere(setup):
    _, client = setup
    for route in ("/", "/api/status", "/static/index.html"):
        assert status(client.get(route, headers={"Sec-Fetch-Site": "cross-site"})) == 403


def test_page_has_the_token_and_the_placeholder_is_gone(setup):
    _, client = setup
    response, data = client.get("/", token=False, headers={"Sec-Fetch-Site": "none"})
    assert response.status == 200 and response.getheader("Content-Type").startswith("text/html")
    assert re.search(rb'<meta name="isaya-md-token" content="([^"]+)"', data)[1].decode() == client.token
    assert b"__ISAYA_MD_TOKEN__" not in data


def test_the_page_keeps_to_the_content_security_policy(setup):
    _, client = setup
    page = client.get("/", token=False, headers={"Sec-Fetch-Site": "none"})[1].decode()
    scripts = re.findall(r"<script\b[^>]*>", page)
    assert scripts and all(re.search(r'\bsrc="/(?:static|core)/', s) for s in scripts)  # no inline script: the policy would block it
    assert not re.search(r"<script\b[^>]*>[^<]", page)
    assert not re.search(r"\son\w+\s*=", page)  # no inline handlers
    assert not re.search(r"https?://", page)  # no remote fonts, images or scripts


def test_every_response_has_the_safety_headers(setup):
    world, client = setup
    for args, kw in ((("/",), {}), (("/api/status",), {}), (("/static/index.html",), {}), (("/nothing",), {}), (("/api/status",), {"token": False}),
                     ((url("/api/asset", world.image),), {"headers": {"Sec-Fetch-Site": "same-origin"}})):
        response, _ = client.get(*args, **kw)
        assert response.getheader("X-Content-Type-Options") == "nosniff", args
        assert response.getheader("Referrer-Policy") == "no-referrer", args
        assert response.getheader("Access-Control-Allow-Origin") is None
    response, data = client.request("OPTIONS", "/api/save")
    assert response.status == 501 and response.getheader("X-Content-Type-Options") == "nosniff"
    assert response.getheader("Content-Type") == "application/json" and json.loads(data) == {"error": "http_501"}
    assert response.getheader("Access-Control-Allow-Origin") is None


def test_api_is_not_cached_and_html_has_the_policy(setup):
    _, client = setup
    assert client.get("/api/status")[0].getheader("Cache-Control") == "no-store"
    page = client.get("/")[0]
    assert page.getheader("Content-Security-Policy") == CSP and page.getheader("Cache-Control") == "no-store"
    assert client.get("/static/index.html")[0].getheader("Content-Security-Policy") == CSP
    assert client.get("/api/status")[0].getheader("Content-Security-Policy") is None


def test_static_types_and_subfolders(setup, tmp_path, monkeypatch):
    _, client = setup
    static = tmp_path / "static"
    monkeypatch.setattr(server, "STATIC", static)
    for name, expected in {"vendor/a.js": "text/javascript", "app.css": "text/css", "fonts/f.woff2": "font/woff2", "a.png": "image/png",
                           "a.svg": "image/svg+xml", "vendor/deep/b.js": "text/javascript", "p.html": "text/html"}.items():
        write(static / name, "x")
        response, data = client.get("/static/" + name)
        assert response.status == 200 and response.getheader("Content-Type").startswith(expected) and data == b"x", name


def test_static_refusals(setup, tmp_path, monkeypatch):
    _, client = setup
    static = tmp_path / "static"
    monkeypatch.setattr(server, "STATIC", static)
    write(static / "a.js", "x")
    write(static / "secret.py", "x")
    write(static / "notes.md", "x")
    write(tmp_path / "outside.js", "x")
    for route in ("/static/secret.py", "/static/notes.md", "/static/../outside.js", "/static/%2e%2e/outside.js", "/static/..%5Coutside.js",
                  "/static/a.js%00.png", "/static/a.js::$DATA", "/static/a.js.", "/static/", "/static/nothing.js", "/static/vendor"):
        assert status(client.get(route)) == 404, route


def test_status_names_what_is_there(setup):
    world, client = setup
    code, out = client.get_json("/api/status")
    assert code == 200 and out["version"] and out["terminal"]["found"] is True
    assert out["projects"]["state"] == "on" and out["files"] == 1


def test_status_without_the_terminal(world, serve, monkeypatch):
    world.configure(terminal=str(world.base / "nothing"))
    monkeypatch.delenv("ISAYA_TERMINAL")
    client = serve(world.app())
    code, out = client.get_json("/api/status")
    assert code == 200 and out["terminal"]["found"] is False and "ISAYA_TERMINAL" in out["terminal"]["reason"]
    assert client.get_json("/api/files")[1]["files"] == []
    assert client.get_json("/api/design")[1]["default"] is True


def test_files_and_rev(setup):
    world, client = setup
    code, out = client.get_json("/api/files")
    assert code == 200 and [f["name"] for f in out["files"]] == ["a.md"]
    assert {s["source"] for s in out["sources"]} == {"project", "workbench", "library"}
    assert client.get_json(f"/api/files?rev={out['rev']}")[1] == {"rev": out["rev"], "unchanged": True}
    write(world.file, "changed!\n")
    newer = client.get_json(f"/api/files?rev={out['rev']}")[1]
    assert newer["rev"] > out["rev"] and "files" in newer
    assert "files" in client.get_json("/api/files?rev=nonsense")[1]


def test_file_and_stat(setup):
    world, client = setup
    code, out = client.get_json(url("/api/file", world.file))
    assert code == 200 and out["text"] == "old\n" and out["hash"] == files.digest(b"old\n") and out["eol"] == "lf"
    assert out["path"] == str(world.file) and out["readonly"] is False
    code, st = client.get_json(url("/api/stat", world.file))
    assert code == 200 and st == {"mtime_ns": world.file.stat().st_mtime_ns, "size": 4} == {"mtime_ns": out["mtime_ns"], "size": out["size"]}


def test_refused_paths_over_http(setup):
    world, client = setup
    secret = write(world.outside / "b.md", "secret\n")
    bad = [secret, world.alpha / ".." / "outside" / "b.md", str(world.file) + ":stream", write(world.alpha / "n.txt", "x"),
           write(world.vault / "library" / "v.md", "x"), "", str(world.file) + "\0"]
    for path in bad:
        for route in ("/api/file", "/api/stat"):
            assert status(client.get(url(route, path))) == 403, path
    assert status(client.get("/api/file")) == 403


def test_a_listed_file_that_just_vanished_is_404(setup):
    world, client = setup
    client.get_json("/api/files")
    from isaya_md import index
    world.monkeypatch.setattr(index, "REWALK_SECONDS", 3600)
    world.file.unlink()
    assert status(client.get(url("/api/file", world.file))) == 404


def test_save(setup):
    world, client = setup
    response, data = client.save(body_for(world.file))
    out = json.loads(data)
    assert response.status == 200 and world.file.read_bytes() == b"new\n"
    assert out == {"hash": files.digest(b"new\n"), "mtime_ns": world.file.stat().st_mtime_ns, "size": 4}


def test_save_mismatch(setup):
    world, client = setup
    response, data = client.save({"path": str(world.file), "text": "mine\n", "base_hash": "0" * 64})
    assert response.status == 409 and json.loads(data)["hash"] == files.digest(b"old\n")
    assert world.file.read_bytes() == b"old\n"


def test_save_locked(setup, monkeypatch):
    world, client = setup
    monkeypatch.setattr(files, "RETRY_WAIT", 0)

    def locked(a, b):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(files.os, "replace", locked)
    response, data = client.save(body_for(world.file))
    assert response.status == 423 and json.loads(data)["reason"] and world.file.read_bytes() == b"old\n"
    assert sorted(p.name for p in world.alpha.iterdir()) == ["a.md", "a.png"]


def test_save_never_creates_a_file(setup):
    world, client = setup
    new = world.alpha / "new.md"
    assert status(client.save({"path": str(new), "text": "x", "base_hash": "0" * 64})) == 403 and not new.exists()


def test_save_refused_paths(setup):
    world, client = setup
    secret = write(world.outside / "b.md", "secret\n")
    for path in (secret, str(world.file) + ":stream", str(world.alpha / ".." / "outside" / "b.md")):
        answer = client.save({"path": str(path), "text": "x", "base_hash": files.digest(b"secret\n")})
        assert status(answer) == 403
    assert secret.read_bytes() == b"secret\n"


def test_save_bad_surrogates_is_400(setup):
    world, client = setup
    raw = json.dumps(body_for(world.file, "bad \ud800")).encode()
    assert b"\\ud800" in raw
    assert status(client.request("POST", "/api/save", body=raw, headers={"Content-Type": "application/json"})) == 400
    assert world.file.read_bytes() == b"old\n"


def test_save_needs_the_token(setup):
    world, client = setup
    assert status(client.save(body_for(world.file), token=False)) == 403
    assert world.file.read_bytes() == b"old\n"


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "https://127.0.0.1", "http://127.0.0.1:1"])
def test_wrong_origin_on_post(setup, origin):
    world, client = setup
    assert status(client.save(body_for(world.file), headers={"Origin": origin})) == 403
    assert world.file.read_bytes() == b"old\n"


def test_own_origin_on_post(setup):
    world, client = setup
    assert status(client.save(body_for(world.file), headers={"Origin": f"http://127.0.0.1:{client.port}"})) == 200


def test_cross_site_post(setup):
    world, client = setup
    assert status(client.save(body_for(world.file), headers={"Sec-Fetch-Site": "cross-site"})) == 403
    assert world.file.read_bytes() == b"old\n"


@pytest.mark.parametrize("ctype", ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data", "application/jsonx", ""])
def test_non_json_post(setup, ctype):
    world, client = setup
    answer = client.request("POST", "/api/save", body=json.dumps(body_for(world.file)).encode(), headers={"Content-Type": ctype})
    assert status(answer) == 415 and world.file.read_bytes() == b"old\n"


def test_json_with_a_charset_is_fine(setup):
    world, client = setup
    assert status(client.save(body_for(world.file), headers={"Content-Type": "Application/JSON; charset=utf-8"})) == 200


@pytest.mark.parametrize("raw", [b"{broken", b"[1, 2]", b'"text"', b"\xff\xfe", b"{}", b'{"path": 1, "text": "x", "base_hash": "y"}'])
def test_bad_bodies(setup, raw):
    _, client = setup
    assert status(client.request("POST", "/api/save", body=raw, headers={"Content-Type": "application/json"})) == 400


def test_oversized_body(setup, monkeypatch):
    world, client = setup
    monkeypatch.setattr(server, "MAX_BODY", 100)
    answer = client.save(body_for(world.file, "x" * 5000))
    assert status(answer) == 413 and world.file.read_bytes() == b"old\n"


def test_a_real_save_fits_the_body_limit(terminal):
    assert server.MAX_BODY > 2 * terminal.core.walk.MAX_BYTES


def raw_request(port, lines, body=b""):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall("\r\n".join(lines).encode() + b"\r\n\r\n" + body)
        s.shutdown(socket.SHUT_WR)
        data = b""
        while chunk := s.recv(65536):
            data += chunk
    return int(data.split()[1])


def test_length_problems(setup):
    _, client = setup
    head = ["POST /api/save HTTP/1.0", f"Host: 127.0.0.1:{client.port}", f"X-Isaya-Md-Token: {client.token}", "Content-Type: application/json"]
    assert raw_request(client.port, head) == 411
    assert raw_request(client.port, [*head, "Content-Length: nonsense"]) == 411
    assert raw_request(client.port, [*head, "Content-Length: -5"]) == 400
    assert raw_request(client.port, [*head, "Content-Length: 50"], b"{}") == 400


def test_unknown_post_route(setup):
    _, client = setup
    assert status(client.request("POST", "/api/other", body=b"{}", headers={"Content-Type": "application/json"})) == 404
    assert status(client.request("POST", "/api/other", body=b"{}", headers={"Content-Type": "application/json"}, token=False)) == 403


def test_a_refused_post_is_answered_not_reset(setup):
    """Windows aborts the connection when a body is left unread, so the client would see an error instead of 403."""
    world, client = setup
    big = b"x" * 200_000
    assert status(client.request("POST", "/api/save", body=big, headers={"Content-Type": "application/json"}, token=False)) == 403


def test_a_conflict_after_the_body_was_read_does_not_hang(setup):
    world, client = setup
    conn = http.client.HTTPConnection("127.0.0.1", client.port, timeout=3)  # a second read of the body would time out here
    raw = json.dumps({"path": str(world.file), "text": "x", "base_hash": "0" * 64}).encode()
    conn.request("POST", "/api/save", body=raw, headers={"Content-Type": "application/json", "X-Isaya-Md-Token": client.token})
    assert conn.getresponse().status == 409
    conn.close()


def asset(client, path, site="same-origin"):
    headers = {"Sec-Fetch-Site": site} if site else {}
    return client.get(url("/api/asset", path), token=False, headers=headers)


def test_asset_needs_no_token_but_a_same_origin_request(setup):
    world, client = setup
    response, data = asset(client, world.image)
    assert response.status == 200 and data == PNG and response.getheader("Content-Type") == "image/png"
    assert response.getheader("Cache-Control") == "no-store"
    assert status(asset(client, world.image, "none")) == 200


@pytest.mark.parametrize("site", ["cross-site", "same-site", "", "something-else"])
def test_asset_refuses_everything_else(setup, site):
    world, client = setup
    assert status(asset(client, world.image, site)) == 403


def test_asset_wrong_host(setup):
    world, client = setup
    answer = client.get(url("/api/asset", world.image), token=False, headers={"Sec-Fetch-Site": "same-origin", "Host": "evil.example"})
    assert status(answer) == 403


def test_asset_same_answer_for_refused_and_missing(setup):
    world, client = setup
    outside = write(world.outside / "a.png", PNG)
    one, two = asset(client, outside), asset(client, world.alpha / "missing.png")
    assert one[0].status == two[0].status == 403 and one[1] == two[1]
    assert status(asset(client, write(world.alpha / "a.svgz", "<svg/>"))) == 403


SVG_TEXT = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def test_asset_svg_only_as_an_image(setup):
    """Decision 0023: an svg loads inside an <img> only, with a CSP that sandboxes it; never as a page."""
    world, client = setup
    svg = write(world.alpha / "icon.svg", SVG_TEXT)
    response, data = client.get(url("/api/asset", svg), token=False, headers={"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "image"})
    assert response.status == 200 and data == SVG_TEXT.encode() and response.getheader("Content-Type") == "image/svg+xml"
    assert response.getheader("Content-Security-Policy") == server.SVG_CSP and "sandbox" in server.SVG_CSP
    assert response.getheader("X-Content-Type-Options") == "nosniff"
    for site, dest in (("none", "document"), ("same-origin", "document"), ("same-origin", "iframe"), ("same-origin", "empty"),
                       ("same-origin", None), ("none", None), ("cross-site", "image")):
        headers = {"Sec-Fetch-Site": site} | ({"Sec-Fetch-Dest": dest} if dest else {})
        answer = client.get(url("/api/asset", svg), token=False, headers=headers)
        assert answer[0].status == 403 and answer[1] == asset(client, world.alpha / "missing.png")[1], (site, dest)


def test_asset_svg_behind_a_png_name_is_still_an_svg(setup):
    """The type comes from the real path: a link named .png that points at an svg gets the svg rules."""
    world, client = setup
    svg = write(world.alpha / "real.svg", SVG_TEXT)
    link = world.alpha / "fake.png"
    try:
        link.symlink_to(svg)
    except OSError:
        pytest.skip("symlinks need developer mode on Windows")
    assert status(asset(client, link)) == 403
    response = client.get(url("/api/asset", link), token=False, headers={"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "image"})[0]
    assert response.status == 200 and response.getheader("Content-Security-Policy") == server.SVG_CSP


def test_png_still_loads_without_dest(setup):
    world, client = setup
    response = asset(client, world.image, "none")[0]
    assert response.status == 200 and response.getheader("Content-Security-Policy") is None


def test_every_svg_gets_the_sandbox_policy(setup):
    _, client = setup
    response = client.get("/icon.svg", token=False, headers={"Sec-Fetch-Site": "same-origin"})[0]
    assert response.status == 200 and response.getheader("Content-Security-Policy") == server.SVG_CSP


def test_design_route(setup):
    _, client = setup
    code, out = client.get_json("/api/design")
    assert code == 200 and out["default"] is True and out["live"] is False


def test_a_crash_answers_500_without_details(setup, monkeypatch):
    _, client = setup
    monkeypatch.setattr(client.app, "status", lambda: 1 / 0)
    response, data = client.get("/api/status")
    assert response.status == 500 and data == b'{"error": "server_error"}'


def post_open(client, body, **kw):
    sent = {"Content-Type": "application/json", **kw.pop("headers", {})}
    return client.request("POST", "/api/open", body=json.dumps(body).encode(), headers=sent, **kw)


def test_ping_needs_no_token_and_says_nothing_private(setup):
    _, client = setup
    code, body = client.get_json("/ping", token=False)
    assert code == 200 and body == {"app": "isaya-md", "code": client.app.code, "since_poll": None}
    assert len(client.app.code) == 16  # a hash: no path, no name


def test_ping_keeps_the_other_guards(setup):
    _, client = setup
    assert status(client.get("/ping", token=False, headers={"Sec-Fetch-Site": "cross-site"})) == 403
    assert status(client.get("/ping", token=False, headers={"Host": "evil.example"})) == 403


def test_a_tick_answers_design_rev_and_open(setup):
    _, client = setup
    code, tick = client.get_json("/api/tick")
    assert code == 200 and set(tick) == {"design", "rev", "open", "changes", "pins", "later"} and tick["open"] is None
    assert tick["design"]["tokens"]["bg"].startswith("#") and tick["rev"] == client.get_json("/api/files")[1]["rev"]


def test_a_tick_marks_the_window_alive(setup):
    _, client = setup
    client.get_json("/api/tick")
    seconds = client.get_json("/ping", token=False)[1]["since_poll"]
    assert isinstance(seconds, (int, float)) and 0 <= seconds < 8


def test_a_failing_tick_still_counts_and_keeps_the_pending_open(setup, monkeypatch):
    _, client = setup
    client.app.request_open("0123456789abcdef")
    with monkeypatch.context() as patch:
        patch.setattr(client.app.design, "now", lambda: 1 / 0)
        assert status(client.get("/api/tick")) == 500
    assert client.get_json("/ping", token=False)[1]["since_poll"] is not None
    assert client.get_json("/api/tick")[1]["open"] == "0123456789abcdef"


def test_a_tick_sees_a_new_rev_when_a_file_appears(setup):
    world, client = setup
    before = client.get_json("/api/tick")[1]["rev"]
    write(world.alpha / "new.md", "new\n")
    assert client.get_json("/api/tick")[1]["rev"] != before


def test_an_open_id_is_handed_out_once(setup):
    _, client = setup
    assert status(post_open(client, {"id": "0123456789abcdef"})) == 200
    assert client.get_json("/api/tick")[1]["open"] == "0123456789abcdef"
    assert client.get_json("/api/tick")[1]["open"] is None


def test_the_latest_open_wins(setup):
    _, client = setup
    post_open(client, {"id": "0" * 16})
    post_open(client, {"id": "1" * 16})
    assert client.get_json("/api/tick")[1]["open"] == "1" * 16


@pytest.mark.parametrize("body", [{}, {"id": None}, {"id": 5}, {"id": "short"}, {"id": "0123456789ABCDEF"}, {"id": "../../etc/passwd"}, {"id": "0" * 17}, {"id": "0" * 16 + "\n"}])
def test_open_takes_only_a_file_id(setup, body):
    _, client = setup
    assert status(post_open(client, body)) == 400
    assert client.get_json("/api/tick")[1]["open"] is None


def test_open_keeps_the_post_rules(setup):
    _, client = setup
    assert status(post_open(client, {"id": "0" * 16}, token=False)) == 403
    assert status(post_open(client, {"id": "0" * 16}, headers={"Origin": "http://evil.example"})) == 403
    assert status(client.request("POST", "/api/open", body=b"{}", headers={"Content-Type": "text/plain"})) == 415
    assert client.get_json("/api/tick")[1]["open"] is None


def run_py(*args):
    return subprocess.run([sys.executable, str(REPO / "run.py"), *args], capture_output=True, text=True, timeout=30, cwd=str(REPO))


def test_port_taken_is_one_clear_line_and_a_failure(tmp_path):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        done = run_py("serve", "--port", str(taken.getsockname()[1]))
    assert done.returncode != 0
    assert len(done.stderr.strip().splitlines()) == 1 and "Port" in done.stderr and "Traceback" not in done.stderr


def test_two_servers_cannot_share_a_port(world):
    app = world.app()
    first = server.Server(app, 0)
    try:
        with pytest.raises(OSError):
            server.Server(app, first.server_address[1])
    finally:
        first.server_close()


def test_an_unknown_command_is_refused():
    assert run_py("nonsense").returncode != 0  # never run_py() alone: that is the launcher, which would open a real window


def test_all_python_lives_in_the_package():
    top = [p.name for p in REPO.glob("*.py")]
    assert top == ["run.py"]
    assert Path(server.__file__).parent.name == "isaya_md"


def post(client, target, body=None, **kw):
    return client.request("POST", target, body=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, **kw)


def bye(client, page="", **kw):
    return post(client, "/api/bye", {"page": page}, **kw)


def test_a_closing_page_says_bye_and_the_next_tick_takes_it_back(setup):
    _, client = setup
    client.get_json("/api/tick")
    assert status(bye(client)) == 200
    assert client.get_json("/ping", token=False)[1]["closed"] is True
    client.get_json("/api/tick")  # another window (the pop-out) is still there
    assert "closed" not in client.get_json("/ping", token=False)[1]


def test_the_goodbye_of_one_window_does_not_count_for_another(setup):
    _, client = setup
    client.get_json("/api/tick?page=main")
    client.get_json("/api/tick?page=second")
    bye(client, "main")
    assert "closed" not in client.get_json("/ping", token=False)[1]
    bye(client, "second")
    assert client.get_json("/ping", token=False)[1]["closed"] is True


def test_ping_says_when_only_a_popout_is_open(setup):
    _, client = setup
    client.get_json("/api/tick?page=main")
    client.get_json("/api/tick?page=popout-1")
    assert "popout_only" not in client.get_json("/ping", token=False)[1]
    bye(client, "main")
    assert client.get_json("/ping", token=False)[1]["popout_only"] is True


def test_a_goodbye_saves_the_last_visit(setup, monkeypatch):
    """The server may stop a moment later: "since your last visit" must start here, not at the last write a minute ago."""
    _, client = setup
    client.get_json("/api/tick?page=main")
    monkeypatch.setattr(client.app.visits, "_clock", lambda: 0)
    client.app.visits._last = 1234.5
    bye(client, "main")
    saved = json.loads((client.app.settings.home / "visits.json").read_text(encoding="utf-8"))
    assert saved["last_visit"] == 1234.5


def test_only_a_window_that_opens_the_page_counts_as_loading(setup):
    _, client = setup
    client.get("/", token=False)  # the launcher, or a page that takes its new token
    assert client.app.life._loads == []
    client.get("/", token=False, headers={"Sec-Fetch-Dest": "document"})
    assert len(client.app.life._loads) == 1


def test_hold_and_quit(setup):
    _, client = setup
    for target in ("/api/hold", "/api/quit"):
        assert status(post(client, target, token=False)) == 403
    assert status(post(client, "/api/hold")) == 200
    with client.app.life.work():  # a save that runs: the server ends after it
        assert status(post(client, "/api/quit")) == 200
        assert client.get_json("/ping", token=False)[1]["stopping"] is True
        assert status(post(client, "/api/hold")) == 409
    end = time.monotonic() + 5
    while time.monotonic() < end:
        try:
            client.get("/ping", token=False)
        except OSError:
            return
        time.sleep(0.02)
    raise AssertionError("the server still answers")


def test_a_save_is_work_the_server_waits_for(setup, monkeypatch):
    _, client = setup
    path = client.get_json("/api/files")[1]["files"][0]["path"]
    seen = []
    monkeypatch.setattr(files, "save", lambda *a: seen.append(client.app.life.wait_idle(0)) or {"ok": True})
    assert status(client.save({"path": path, "text": "x", "base_hash": "y"})) == 200
    assert seen == [False] and client.app.life.wait_idle(1)


def test_bye_needs_the_token(setup):
    _, client = setup
    assert status(bye(client, token=False)) == 403
    assert "closed" not in client.get_json("/ping", token=False)[1]


def test_the_main_window_leaves_its_place_with_its_bye(setup):
    from isaya_core import windowplace as place
    _, client = setup
    where = {"x": 684, "y": -1440, "w": 1258, "h": 1398, "screen": {"w": 2560, "h": 1440}}
    body = json.dumps({"place": where}).encode()
    assert status(client.request("POST", "/api/bye", body=body, headers={"Content-Type": "application/json"})) == 200
    assert place.load(client.app.settings.home) == where
    junk = json.dumps({"place": {"x": "far away"}}).encode()
    assert status(client.request("POST", "/api/bye", body=junk, headers={"Content-Type": "application/json"})) == 200
    assert place.load(client.app.settings.home) == where  # nonsense never replaces a good place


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


def test_the_page_carries_the_display_name_escaped(setup):
    from isaya_core import displayname
    _, client = setup
    page = client.get("/")[1].decode("utf-8")
    assert "<title>iSaya md</title>" in page and "<h1>iSaya <span>md</span></h1>" in page
    displayname.save("Nova & <Co>")
    page = client.get("/")[1].decode("utf-8")
    assert "<title>Nova &amp; &lt;Co&gt; md</title>" in page and "<h1>Nova &amp; &lt;Co&gt; <span>md</span></h1>" in page
    assert "__ISAYA_NAME__" not in page


def test_the_tips_stay_until_got_it_is_pressed():
    js = (Path(server.__file__).resolve().parent.parent / "static" / "js" / "pickup.js").read_text(encoding="utf-8")
    assert "...(tipsDone() ? [] : [tips()])" in js and 'localStorage.setItem(TIPS_KEY, "1")' in js
