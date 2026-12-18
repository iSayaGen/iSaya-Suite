"""The app icon (decision 0008 of the iSaya ecosystem): /icon.svg sends the repo's icon.svg, the page uses it as favicon."""
from conftest import REPO

BROWSER = {"Sec-Fetch-Site": "same-origin"}  # a favicon request: same origin, no token


def test_icon_is_the_repo_file(world, serve):
    client = serve(world.app())
    response, data = client.get("/icon.svg", token=False, headers=BROWSER)
    assert response.status == 200 and response.getheader("Content-Type") == "image/svg+xml"
    assert data == (REPO / "icon.svg").read_bytes() and data.startswith(b'<svg xmlns="http://www.w3.org/2000/svg"')
    assert b"<text" not in data  # text never stays text in a shipped icon


def test_page_uses_it_as_favicon(world, serve):
    client = serve(world.app())
    page = client.get("/", token=False, headers={"Sec-Fetch-Site": "none"})[1]
    assert b'<link rel="icon" href="/icon.svg" type="image/svg+xml">' in page and b'href="data:,"' not in page
