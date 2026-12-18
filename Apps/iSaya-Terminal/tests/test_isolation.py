"""The suite must run on synthetic folders only (see conftest.py), never on the real user's data."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402
from conftest import ROOT  # noqa: E402


def _inside(p):
    return ROOT in Path(p).resolve().parents or Path(p).resolve() == ROOT


def test_folders_live_under_the_temp_root():
    for p in (paths.CLAUDE, paths.DATA, paths.CACHE, server.PROVIDER.claude):
        assert _inside(p), p


def test_no_real_user_name_in_test_files():
    needle = Path.home().name.lower()
    for f in Path(__file__).parent.rglob("*"):
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary file
        assert needle not in text.lower(), f
