"""webfiles: the /core/ gate serves the core's web folder and nothing else."""
import os
import subprocess
from pathlib import Path

import pytest

import isaya_core
from isaya_core import webfiles

WEB = Path(isaya_core.__file__).resolve().parent / "web"
FONTS = ["jetbrains-mono-latin-400-normal.woff2", "jetbrains-mono-latin-600-normal.woff2",
         "space-grotesk-latin-400-normal.woff2", "space-grotesk-latin-700-normal.woff2"]
BAD = [
    "../static/index.html", "%2e%2e/static/index.html", "%2E%2E/x.css", "fonts/../../design.py", "fonts/%2e%2e/%2e%2e/design.py",
    "fonts%5c..%5c..%5cdesign.py", "..%5ctokens.css", "%252e%252e/x.css", "/tokens.css", "C:/Windows/win.ini", "C%3A/x.css",
    "c:tokens.css", "%2fetc/passwd", "fonts", "fonts/", "", "nothing.css", "tokens.css.", "tokens.css::$DATA", "tokens.css%00.txt",
    "../../isaya_core/design.py", "__init__.py", "fonts/x.woff2", "%E0%A4%A.css", "tokens.css/", "a\\b.css",
]


def test_the_folder_is_the_web_folder_next_to_the_module():
    assert webfiles.FOLDER == WEB


def test_tokens_and_fonts_are_served_with_their_content_types():
    assert webfiles.read("tokens.css") == ((WEB / "tokens.css").read_bytes(), "text/css; charset=utf-8")
    assert webfiles.read("isaya-blocks.js") == ((WEB / "isaya-blocks.js").read_bytes(), "text/javascript; charset=utf-8")
    assert webfiles.read("isaya-blocks.js.") is None and webfiles.read("isaya-blocks.mjs") is None and webfiles.read("../package.json") is None
    for name in FONTS:
        assert webfiles.read(f"fonts/{name}") == ((WEB / "fonts" / name).read_bytes(), "font/woff2")


def test_the_core_has_exactly_the_four_fonts():
    assert sorted(p.name for p in (WEB / "fonts").iterdir()) == FONTS


@pytest.mark.parametrize("name", BAD)
def test_nothing_outside_the_web_folder_is_reachable(name):
    assert webfiles.read(name) is None


def test_only_known_file_kinds_are_served(tmp_path):
    (tmp_path / "secret.txt").write_text("hi")
    (tmp_path / "a.css").write_text("a{}")
    assert webfiles.read("secret.txt", root=tmp_path) is None
    assert webfiles.read("a.css", root=tmp_path) == (b"a{}", "text/css; charset=utf-8")


def make_link(link, target):
    """A symbolic link, else (no right to make one on Windows) a directory junction; False when neither works."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        return subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True).returncode == 0
    return False


def test_a_link_pointing_out_of_the_folder_is_refused(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    out = tmp_path / "outside"
    out.mkdir()
    (out / "x.css").write_text("secret{}")
    if not make_link(web / "out", out):
        pytest.skip("this computer allows neither symbolic links nor junctions")
    assert webfiles.read("out/x.css", root=web) is None


def test_a_missing_root_gives_none(tmp_path):
    assert webfiles.read("tokens.css", root=tmp_path / "nope") is None
