"""Checks that no personal data reaches the public repo."""
import json
import re
import subprocess
from pathlib import Path

from conftest import REAL_LOCAL

REPO = Path(__file__).resolve().parent.parent
REAL_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]")
SKIP_DIRS = ("static/vendor/", "static/fonts/")


def _files():
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout
    for name in out.splitlines():
        if name.startswith(SKIP_DIRS):
            continue
        yield name


def _lines(name):
    try:
        return (REPO / name).read_text(encoding="utf-8").splitlines()
    except (UnicodeDecodeError, OSError):
        return None


def test_no_real_windows_paths():
    failures = []
    for name in _files():
        lines = _lines(name)
        if lines is None:
            continue
        for number, line in enumerate(lines, 1):
            if REAL_PATH.search(line):
                failures.append(f"{name}:{number}")
    assert not failures, "real Windows path found: " + ", ".join(failures)


def test_no_personal_terms_from_local_settings():
    if not REAL_LOCAL.exists():
        return
    terms = [t.lower() for t in json.loads(REAL_LOCAL.read_text(encoding="utf-8")).get("leak_terms", []) if t]
    if not terms:
        return
    failures = []
    for name in _files():
        lines = _lines(name)
        if lines is None:
            continue
        for number, line in enumerate(lines, 1):
            lowered = line.lower()
            for term in terms:
                if term in lowered:
                    failures.append(f"{name}:{number}")
    assert not failures, "personal term found: " + ", ".join(failures)


def test_commit_email_is_public_noreply():
    email = subprocess.run(
        ["git", "-C", str(REPO), "config", "user.email"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert email.endswith("users.noreply.github.com"), email
