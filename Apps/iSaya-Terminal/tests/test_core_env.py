"""isaya-core's folders point inside this run's temp root (see conftest.py), never at real data."""
import os
from pathlib import Path

from conftest import ROOT


def _inside(raw):
    path = Path(raw).resolve()
    return path == ROOT or ROOT in path.parents


def test_core_folders_live_under_the_temp_root():
    for name in ("ISAYA_DATA", "ISAYA_CORE_HOME"):
        assert os.environ.get(name), name
        assert _inside(os.environ[name]), name
