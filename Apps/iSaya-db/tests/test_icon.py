"""The app icon (decision 0008 of the iSaya ecosystem): /icon.svg sends the repo's icon.svg, the page uses it as favicon."""
from test_server import client  # noqa: F401  (the fixture: a real server on a free port)

from isaya_db import settings


def test_icon_is_the_repo_file(client):  # noqa: F811
    response, data = client.get("/icon.svg", token=False)
    assert response.status == 200 and response.getheader("Content-Type") == "image/svg+xml"
    assert data == (settings.REPO / "icon.svg").read_bytes() and data.startswith(b'<svg xmlns="http://www.w3.org/2000/svg"')
    assert b"<text" not in data  # text never stays text in a shipped icon


def test_page_uses_it_as_favicon(client):  # noqa: F811
    page = client.get("/")[1]
    assert b'<link rel="icon" href="/icon.svg" type="image/svg+xml">' in page and b'href="data:,"' not in page
