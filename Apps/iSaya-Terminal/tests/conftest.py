r"""Test isolation: the suite never touches the real ~/.claude, %APPDATA%\iSaya, %LOCALAPPDATA%\iSaya or a vault.

This runs before any test module imports server/paths, so they resolve every folder inside one temp root.
isaya-core, the shared library, must be findable: $ISAYA_CORE if set, else the default lookup (<repo>\Libs\isaya-core).
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

ROOT = Path(tempfile.mkdtemp(prefix="isaya-test-")).resolve()
CLAUDE, DATA, CACHE = ROOT / "claude", ROOT / "data", ROOT / "cache"
ROAMING, LOCAL = ROOT / "roaming", ROOT / "local"

DEMO_SKILL = """---
name: demo-skill
description: A small synthetic skill for the tests.
---
Intro text is not a stage.

## Prepare
1. Open the **project**
2. Check `config`

## Run
- first step
- second step
"""

for d in (CLAUDE / "skills" / "demo-skill", CLAUDE / "projects", DATA, CACHE, ROAMING, LOCAL):
    d.mkdir(parents=True, exist_ok=True)
(CLAUDE / "skills" / "demo-skill" / "SKILL.md").write_text(DEMO_SKILL, encoding="utf-8")
(CLAUDE / "settings.json").write_text("{}", encoding="utf-8")

os.environ.update({
    "CLAUDE_CONFIG_DIR": str(CLAUDE), "ISAYA_HOME": str(DATA), "ISAYA_CACHE": str(CACHE),
    "APPDATA": str(ROAMING), "LOCALAPPDATA": str(LOCAL), "ISAYA_HARNESS": "claude-code",
    # isaya-core: its data folder and device folder (device.json) stay inside this run's temp root
    "ISAYA_DATA": str(ROOT / "isaya-data"), "ISAYA_CORE_HOME": str(ROOT / "isaya-core-home"),
})
os.environ.pop("ISAYA_VAULT", None)  # unset unless a test sets it itself


def _cleanup():
    shutil.rmtree(ROOT, ignore_errors=True)


atexit.register(_cleanup)


def pytest_sessionstart(session):
    sys.path.insert(0, str(REPO))
    import core_boot
    if core_boot.load("iSaya Terminal", (1, 1), REPO, quiet=True) is None:
        pytest.exit("set ISAYA_CORE to the isaya-core folder", returncode=4)


def pytest_sessionfinish(session, exitstatus):
    _cleanup()


@pytest.fixture(autouse=True)
def own_core_home(tmp_path, monkeypatch):
    """Each test gets its own device.json folder (inside the run's temp root): a setting copied into it by
    isaya_core.settings.adopt never leaks to another test."""
    monkeypatch.setenv("ISAYA_CORE_HOME", str(ROOT / "core-homes" / tmp_path.name))
    monkeypatch.setenv("ISAYA_DATA", str(ROOT / "data-homes" / tmp_path.name))  # projects.json and the picked groups too
