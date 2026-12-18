"""The page's JavaScript: every module parses, and the logic tests in tests/js pass. Skips without node, except under
isaya-core's gate (ISAYA_NEED_NODE set), where a missing node fails. The core's bundle comes from the core the tests loaded."""
import os
import re
import shutil
import subprocess

import pytest

from conftest import REPO, node_args

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None and not os.environ.get("ISAYA_NEED_NODE"), reason="node is not installed")
MODULES = sorted((REPO / "static" / "js").glob("*.js"))
STYLES = sorted((REPO / "static" / "css").glob("*.css"))


@needs_node
@pytest.mark.parametrize("module", MODULES, ids=lambda p: p.name)
def test_module_parses(module):
    subprocess.run([NODE, "--check", str(module)], check=True, capture_output=True, timeout=30)


@needs_node
def test_the_logic_tests_pass():
    assert NODE is not None, "node is not installed"
    args, env = node_args()  # the core's bundle from the core the Python tests run on
    tests = [str(p) for p in sorted((REPO / "tests" / "js").glob("*.test.mjs"))]
    done = subprocess.run([NODE, *args, "--test", *tests], capture_output=True, text=True, encoding="utf-8",
                          timeout=120, cwd=str(REPO), env=env)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_popout_holds_the_window_still_only_when_wide():
    """At 1100 px or narrower the window scrolls, not the panel (page.js counts on it, and page.css lets #pageBody overflow there).
    A pop-out that keeps body overflow:hidden at that width cannot scroll at all, and it opens 960 px wide."""
    text = re.sub(r"/\*.*?\*/", "", (REPO / "static" / "css" / "shell.css").read_text(encoding="utf-8"), flags=re.S)
    start = text.index("@media (min-width:1101px){")
    end = text.index("\n}", start)
    wide, rest = text[start:end], text[:start] + text[end:]
    for rule in ("body.popout{overflow:hidden}", "body.popout .app{height:100vh"):
        assert rule in wide and rule not in rest


@pytest.mark.parametrize("style", STYLES, ids=lambda p: p.name)
def test_every_colour_goes_through_a_token(style):
    text = re.sub(r"/\*.*?\*/", "", style.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r":root\{.*?\n\}", "", text, flags=re.S)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b(?=[;,) }])", text)
