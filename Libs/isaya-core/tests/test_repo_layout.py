"""The iSaya-Suite repo around the core (decisions 0010, 0011): Apps\\ and Libs\\ side by side, one licence whose copies in
each part folder are identical, and no data folder inside the repo. Skipped when the core is not inside the repo."""
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parent.parent
REPO = CORE.parent.parent
IN_REPO = CORE.parent.name == "Libs" and (REPO / "Apps").is_dir() and (REPO / "LICENSE.md").is_file()

pytestmark = pytest.mark.skipif(not IN_REPO, reason="the core is not inside a checkout of the iSaya-Suite repo")


def test_apps_and_libs_are_side_by_side():
    # The core lookup (core_boot.default_folder) and places.app_folder depend on it.
    assert (REPO / "Libs" / "isaya-core").is_dir()
    for app in ("iSaya-Terminal", "iSaya-md", "iSaya-db"):
        assert (REPO / "Apps" / app).is_dir(), app


def test_every_licence_copy_matches_the_repo_root():
    root = (REPO / "LICENSE.md").read_bytes()
    copies = [CORE / "LICENSE.md", *(p / "LICENSE.md" for p in (REPO / "Apps").iterdir() if p.is_dir())]
    for copy in copies:
        assert copy.is_file(), f"{copy} is missing (each part's pyproject.toml points to its own copy)"
        assert copy.read_bytes() == root, f"{copy} differs from the repo's LICENSE.md"


def test_the_repo_ignores_data_and_vaults_at_its_root():
    lines = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/Data/" in lines and "/Vaults/" in lines
