"""The /core/ route: isaya-core's web folder (tokens.css, fonts/) and nothing else, behind the usual guards."""
import http.client
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402

import isaya_core  # noqa: E402


class Web:
    def __init__(self, port):
        self.port = port

    def get(self, target, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", target, headers=headers or {})
            response = conn.getresponse()
            return response, response.read()
        finally:
            conn.close()


@pytest.fixture(scope="module")
def web():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield Web(httpd.server_address[1])
    httpd.shutdown()
    httpd.server_close()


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
    assert response.status == 200 and body == b""
    assert raw(web.port, "HEAD", "/")[0].status == 405
    assert raw(web.port, "HEAD", "/core/../server.py")[0].status == 404
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        assert raw(web.port, method, "/core/tokens.css")[0].status in (403, 404, 405, 501), method


def test_the_guards_apply(web):
    assert raw(web.port, "GET", "/core/tokens.css", {"Host": "evil.example:80"})[0].status == 403
    assert raw(web.port, "GET", "/core/tokens.css", {"Sec-Fetch-Site": "cross-site"})[0].status == 403
    response, _ = web.get("/core/tokens.css")
    assert response.getheader("Cache-Control") == "no-store" and response.getheader("Access-Control-Allow-Origin") is None


def test_the_route_uses_the_loaded_core_and_page_links_it_first(web):
    assert paths.CORE is isaya_core
    html = (Path(server.__file__).parent / "index.html").read_text(encoding="utf-8")
    assert html.index('href="/core/tokens.css"') < html.index('href="/static/isaya.css"')
    assert "googleapis" not in html and "gstatic" not in html
    assert (Path(server.__file__).parent / "static" / "isaya.css").read_text(encoding="utf-8").count("@font-face") == 0
