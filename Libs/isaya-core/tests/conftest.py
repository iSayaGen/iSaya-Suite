"""Test isolation for the core: the data folder, the device folder and the Terminal's data folder (the Later
notes' old place) point into one temp root before any test imports the package, so no test can reach the real ones."""
import atexit
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="isaya-core-test-")).resolve()
os.environ["ISAYA_DATA"] = str(ROOT / "data")
os.environ["ISAYA_CORE_HOME"] = str(ROOT / "core-home")
os.environ["ISAYA_HOME"] = str(ROOT / "terminal-data")
os.environ["ISAYA_MD_HOME"] = str(ROOT / "md-home")  # iSaya-md's own folder (an old comments place): never the real one


def _cleanup():
    shutil.rmtree(ROOT, ignore_errors=True)


atexit.register(_cleanup)


def pytest_sessionfinish(session, exitstatus):
    _cleanup()
