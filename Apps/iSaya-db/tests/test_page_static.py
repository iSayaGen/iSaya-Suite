"""The page's files: no markup-parsing calls, no colour literals outside the theme tokens, every reference resolves, and the server
sends css, fonts and scripts with the right content types."""
import re
from pathlib import Path

import pytest

import isaya_core

from isaya_db import server
from isaya_db.app import App
from isaya_db.settings import Settings
from tests.test_server import start

STATIC = Path(server.STATIC)
CORE_WEB = Path(isaya_core.__file__).resolve().parent / "web"
FORBIDDEN_JS = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function")
HEX = re.compile(r"#[0-9a-fA-F]{3,8}(?![\w-])")


def files(folder, suffix):
    return sorted((STATIC / folder).rglob(f"*{suffix}"))


def strip_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


@pytest.mark.parametrize("path", files("js", ".js"), ids=lambda p: p.name)
def test_js_never_parses_markup(path):
    code = re.sub(r"//.*", "", strip_comments(path.read_text(encoding="utf-8")))
    assert not FORBIDDEN_JS.search(code)


def test_placeholder_is_gone():
    assert not (STATIC / "js" / "placeholder.js").exists()


def test_no_hex_colour_outside_root_of_theme():
    for path in files("css", ".css"):
        text = strip_comments(path.read_text(encoding="utf-8"))
        if path.name == "theme.css":
            text = re.sub(r":root\s*\{.*?\}", "", text, count=1, flags=re.S)
        assert not HEX.search(text), path.name
        assert not re.search(r"\brgba?\(|\bhsla?\(", text), path.name


def test_index_references_exist():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:href|src)="([^"]+)"', html)
    assert refs
    for ref in refs:
        if ref.startswith("data:"):
            continue
        if ref.startswith("/core/"):  # isaya-core's web folder, served by the /core/ route
            assert (CORE_WEB / ref[len("/core/"):]).is_file(), ref
            continue
        if ref == "/icon.svg":  # the app icon in the repo root, served by the /icon.svg route
            assert (STATIC.parent / "icon.svg").is_file(), ref
            continue
        assert ref.startswith("/static/"), ref
        assert (STATIC / ref[len("/static/"):]).is_file(), ref


def test_files_referenced_by_css_and_js_exist():
    for path in files("css", ".css"):
        for ref in re.findall(r'url\("([^"]+)"\)', path.read_text(encoding="utf-8")):
            assert (path.parent / ref).resolve().is_file(), ref
    for path in files("js", ".js"):
        for ref in re.findall(r'from "(\./[^"]+)"', path.read_text(encoding="utf-8")):
            assert (path.parent / ref).is_file(), ref


def test_no_external_urls_in_static():
    for path in STATIC.rglob("*"):
        if path.is_file() and path.suffix in {".html", ".css", ".js"}:
            assert not re.search(r"(?:https?:)?//[a-z0-9.-]+\.[a-z]{2,}", strip_comments(path.read_text(encoding="utf-8")), re.I), path.name


@pytest.fixture
def client(tmp_path):
    made = start(App(Settings(home=tmp_path / "home")))
    yield made
    made.server.shutdown()
    made.server.server_close()


def served(kind, suffix):
    return [p.relative_to(STATIC).as_posix() for p in files(kind, suffix)]


@pytest.mark.parametrize("name,ctype", [(n, "text/css; charset=utf-8") for n in served("css", ".css")]
                         + [(n, "font/woff2") for n in served("fonts", ".woff2")]
                         + [(n, "text/javascript; charset=utf-8") for n in served("js", ".js")])
def test_server_serves_static_with_content_type(client, name, ctype):
    response, body = client.get(f"/static/{name}")
    assert response.status == 200
    assert response.getheader("Content-Type") == ctype
    assert body


def test_the_page_links_the_core_tokens_first():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)
    assert links[0] == "/core/tokens.css" and links[1] == "/static/css/theme.css"


def test_the_app_holds_no_font_files_or_font_faces():
    assert not (STATIC / "fonts").exists()
    for path in files("css", ".css"):
        assert "@font-face" not in path.read_text(encoding="utf-8")


def test_someone_without_recent_files_is_told_what_the_app_does():
    main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
    assert "if (count === 0 && line.isConnected) line.replaceWith(firstLook())" in main
    for word in ("Diagram", "Rows", "Query", "only reads"):
        assert word in main.split("function firstLook()", 1)[1].split("\n}", 1)[0]
