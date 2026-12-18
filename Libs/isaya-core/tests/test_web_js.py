"""The core's browser bundle (isaya_core/web/isaya-blocks.js): its node tests pass, and it is exactly what web-src builds.

Without node (or without node_modules for the rebuild) these skip, except under the gate (ISAYA_NEED_NODE set by
tools/check-apps.ps1), where anything missing fails."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
NEED = bool(os.environ.get("ISAYA_NEED_NODE"))
BUNDLE = REPO / "isaya_core" / "web" / "isaya-blocks.js"
ESBUILD = REPO / "node_modules" / ".bin" / ("esbuild.cmd" if os.name == "nt" else "esbuild")


def _need(ok, why):
    if not ok:
        if NEED:
            pytest.fail(why)
        pytest.skip(why)


def test_the_bundle_tests_pass():
    _need(NODE is not None, "node is not installed")
    tests = [str(p) for p in sorted((REPO / "tests" / "js").glob("*.test.mjs"))]
    done = subprocess.run([NODE, "--test", *tests], capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=str(REPO))
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_bundle_is_what_web_src_builds(tmp_path):
    _need(NODE is not None and ESBUILD.exists(), "node or node_modules is missing (npm ci in the core)")
    out = tmp_path / "isaya-blocks.js"
    script = __import__("json").loads((REPO / "package.json").read_text(encoding="utf-8"))["scripts"]["build"]
    args = script.split()[1:]
    args = [f"--outfile={out}" if a.startswith("--outfile=") else a for a in args]
    done = subprocess.run([str(ESBUILD), *args], capture_output=True, text=True, timeout=120, cwd=str(REPO), shell=os.name == "nt")
    assert done.returncode == 0, done.stderr
    assert out.read_bytes() == BUNDLE.read_bytes(), "isaya-blocks.js is not what web-src builds: run npm run build in the core"


def test_the_two_lezer_versions_are_pinned_exactly():
    pkg = __import__("json").loads((REPO / "package.json").read_text(encoding="utf-8"))["devDependencies"]
    for name in ("@lezer/common", "@lezer/markdown", "@lezer/highlight", "esbuild"):
        assert pkg[name][0].isdigit(), f"{name} must be pinned to one version (a bump can move block borders)"
