"""The app icon (decision 0008): /icon.svg sends the repo's icon.svg, the page uses it as favicon and header logo."""
import http.client
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

ICON = Path(server.HERE) / "icon.svg"


@pytest.fixture(scope="module")
def port():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def get(port, target):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", target)
        response = conn.getresponse()
        return response, response.read()
    finally:
        conn.close()


def test_icon_is_the_repo_file(port):
    response, data = get(port, "/icon.svg")
    assert response.status == 200 and response.getheader("Content-Type") == "image/svg+xml"
    assert data == ICON.read_bytes() and data.startswith(b'<svg xmlns="http://www.w3.org/2000/svg"')
    assert b"<text" not in data  # text never stays text in a shipped icon


def test_page_uses_it_as_favicon_and_logo(port):
    page = get(port, "/")[1]
    assert b'<link rel="icon" href="/icon.svg" type="image/svg+xml">' in page
    assert b'<img class="logo" src="/icon.svg" alt="">' in page and b"for-sphere" not in page
