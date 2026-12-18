"""The /core/ route: isaya-core's web folder (tokens.css, fonts/) and nothing else, behind the usual guards."""
import http.client
from pathlib import Path

import isaya_core
import pytest



@pytest.fixture
def web(world, serve):
    return serve(world.app())


WEB = Path(isaya_core.__file__).resolve().parent / "web"
FONTS = ["jetbrains-mono-latin-400-normal.woff2", "jetbrains-mono-latin-600-normal.woff2",
         "space-grotesk-latin-400-normal.woff2", "space-grotesk-latin-700-normal.woff2"]
BAD = [
    "/core/../static/index.html", "/core/%2e%2e/static/index.html", "/core/%2E%2E/x.css", "/core/fonts/../../design.py",
    "/core/fonts/%2e%2e/%2e%2e/design.py", "/core/fonts%5c..%5c..%5cdesign.py", "/core/..%5ctokens.css", "/core/%252e%252e/x.css",
    "/core//tokens.css", "/core/C:/Windows/win.ini", "/core/C%3A/x.css", "/core/c:tokens.css", "/core/%2fetc/passwd",
    "/core/fonts", "/core/fonts/", "/core/", "/core/nothing.css", "/core/tokens.css.", "/core/tokens.css::$DATA", "/core/tokens.css%00.txt",
    "/core/../../isaya_core/design.py", "/core/__init__.py", "/core/fonts/x.woff2", "/core/%E0%A4%A.css",
]


def raw(port, method, target, headers=None):
    """One request exactly as given (no normalising of `..`)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, target, headers=headers or {})
        response = conn.getresponse()
        return response, response.read()
    finally:
        conn.close()


def test_tokens_and_fonts_are_served_with_their_content_types(web):
    response, body = web.get("/core/tokens.css")
    assert response.status == 200 and response.getheader("Content-Type") == "text/css; charset=utf-8"
    assert body == (WEB / "tokens.css").read_bytes()
    for name in FONTS:
        response, body = web.get(f"/core/fonts/{name}")
        assert response.status == 200 and response.getheader("Content-Type") == "font/woff2" and body == (WEB / "fonts" / name).read_bytes()


def test_the_core_has_exactly_the_four_fonts():
    assert sorted(p.name for p in (WEB / "fonts").iterdir()) == FONTS


def test_a_query_string_is_ignored(web):
    assert web.get("/core/tokens.css?v=1&x=../../x")[0].status == 200


@pytest.mark.parametrize("target", BAD)
def test_nothing_outside_the_web_folder_is_reachable(web, target):
    response, body = web.get(target)
    assert response.status == 404, target
    assert b"import " not in body


def test_the_route_serves_what_the_cores_web_gate_gives(web):
    """The gate itself (traversal, file kinds, links) is tested in isaya-core (tests/test_webfiles.py); here only that the route uses it."""
    from isaya_core import webfiles
    for name in ("tokens.css", f"fonts/{FONTS[0]}"):
        body, content_type = webfiles.read(name)
        response, got = web.get(f"/core/{name}")
        assert response.status == 200 and got == body and response.getheader("Content-Type") == content_type


def test_head_has_no_body_and_other_methods_are_refused(web):
    response, body = raw(web.port, "HEAD", "/core/tokens.css")
    assert response.status == 200 and body == b"" and int(response.getheader("Content-Length")) == (WEB / "tokens.css").stat().st_size
    assert raw(web.port, "HEAD", "/")[0].status == 405
    assert raw(web.port, "HEAD", "/core/../server.py")[0].status == 404
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        assert raw(web.port, method, "/core/tokens.css")[0].status in (403, 404, 405, 501), method


def test_the_guards_apply(web):
    assert raw(web.port, "GET", "/core/tokens.css", {"Host": "evil.example:80"})[0].status == 403
    assert raw(web.port, "GET", "/core/tokens.css", {"Sec-Fetch-Site": "cross-site"})[0].status == 403
    response, _ = web.get("/core/tokens.css")
    assert response.getheader("Cache-Control") == "no-store" and response.getheader("Access-Control-Allow-Origin") is None


# --- the page's own file gate stays alike with the core's (release review #10) ----------------------------------------
HOSTILE = ["ok.css", "sub/ok.js", "café.css", "ｏｋ.css", "٣.css", "..", "../ok.css", "sub/../ok.css", "a/../../x.css",
           "%2e%2e/ok.css", "sub%2Fok.js", "sub%5Cok.js", "sub\\ok.js", "/ok.css", "ok.css.", "ok.css ", "ok.css::$DATA",
           "c:ok.css", "con.css", "nul", ".hidden.css", "-dash.css", "x" * 300 + ".css", "ok.txt", "ok", "sub", "",
           "ok%00.css", "ok.css%20", "sub//ok.js", "sub/./ok.js"]


@pytest.fixture
def web_root(tmp_path):
    root = tmp_path / "web"
    (root / "sub").mkdir(parents=True)
    for rel in ("ok.css", "sub/ok.js", ".hidden.css", "-dash.css", "ok.txt", "café.css", "ｏｋ.css", "٣.css"):
        (root / rel).write_bytes(b"x")
    (tmp_path / "x.css").write_bytes(b"outside")
    return root


@pytest.mark.parametrize("name", HOSTILE)
def test_the_static_gate_answers_like_the_core_gate(web_root, name):
    """The app keeps its own copy (the core's gate serves only the core's kinds of file); for the kinds both serve it
    accepts and refuses exactly what isaya_core.webfiles.read does."""
    from isaya_core import webfiles

    from isaya_md.server import static_file
    assert (static_file(name, web_root) is None) == (webfiles.read(name, web_root) is None)


def test_the_static_gate_has_the_core_pattern():
    from isaya_core import webfiles

    from isaya_md.server import STATIC_NAME
    assert (STATIC_NAME.pattern, STATIC_NAME.flags) == (webfiles.NAME.pattern, webfiles.NAME.flags)


def test_every_page_file_passes_the_static_gate():
    from isaya_md.server import STATIC, STATIC_TYPES, static_file
    files = [p for p in STATIC.rglob("*") if p.is_file() and p.suffix in STATIC_TYPES]
    assert files and all(static_file(p.relative_to(STATIC).as_posix()) is not None for p in files)
