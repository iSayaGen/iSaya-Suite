"""Test setup: puts the repo root on sys.path so tests import the package, and points
isaya-core's data folder and device folder inside one temp root for this run."""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

ROOT = Path(tempfile.mkdtemp(prefix="isaya-db-test-")).resolve()
os.environ["ISAYA_DATA"] = str(ROOT / "isaya-data")
os.environ["ISAYA_CORE_HOME"] = str(ROOT / "isaya-core-home")
os.environ["ISAYA_HOME"] = str(ROOT / "terminal-data")  # the Terminal's data folder (design.json) as the core finds it
os.environ["ISAYA_CACHE"] = str(ROOT / "terminal-cache")
os.environ["APPDATA"] = str(ROOT / "appdata")
os.environ["LOCALAPPDATA"] = str(ROOT / "localappdata")


def _need_core():
    """The tests need isaya-core: $ISAYA_CORE, else the default lookup. If neither finds it, stop with one clear line."""
    from isaya_db import core_boot
    if core_boot.load("iSaya-db", (1, 3), REPO, quiet=True) is None:
        import pytest
        pytest.exit(f"{core_boot.last_error.message.splitlines()[0]} Set ISAYA_CORE to the isaya-core folder.", returncode=2)


_need_core()


def _cleanup():
    shutil.rmtree(ROOT, ignore_errors=True)


atexit.register(_cleanup)


def pytest_sessionfinish(session, exitstatus):
    _cleanup()


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def no_live_terminal(monkeypatch):
    """The live design is asked from a closed port, so a Terminal that runs on this computer never answers a test."""
    from isaya_db import design
    monkeypatch.setattr(design, "LIVE_URL", "http://127.0.0.1:9")


@pytest.fixture(autouse=True)
def own_core_home(tmp_path, monkeypatch):
    """Each test gets its own device.json folder (inside the run's temp root): an app that copies a setting into it (isaya_core.settings.adopt) never leaks to another test."""
    monkeypatch.setenv("ISAYA_CORE_HOME", str(ROOT / "core-homes" / tmp_path.name))


@pytest.fixture
def core():
    from isaya_db import corelink
    from isaya_db.settings import Settings
    return corelink.load(Settings(home=Path("unused")))[0]
