"""Checks that no personal data reaches the public repo.

The user's own words are set in the ISAYA_LEAK_WORDS environment variable (comma separated),
so no personal word is ever written in the repo.
"""
import os
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# Built from parts so this file does not match its own patterns.
USER_PATH = re.compile(r"[A-Za-z]:[\/]+Users[\/]")
SLASH_USERS = re.compile("/" + "Users" + "/")
SKIP_PARTS = {".git", "node_modules", ".venv", "__pycache__"}


def _files():
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-co", "--exclude-standard"],
        capture_output=True, text=True, check=True,
    ).stdout
    for name in out.splitlines():
        if any(part in SKIP_PARTS for part in Path(name).parts):
            continue
        if (REPO / name).is_file():
            yield name


def _lines(name):
    try:
        return (REPO / name).read_text(encoding="utf-8").splitlines()
    except (UnicodeDecodeError, OSError):
        return None


def _leak_words():
    raw = os.environ.get("ISAYA_LEAK_WORDS", "")
    return [w.strip().lower() for w in raw.split(",") if w.strip()]


def test_no_user_paths():
    failures = []
    for name in _files():
        lines = _lines(name)
        if lines is None:
            continue
        for number, line in enumerate(lines, 1):
            if USER_PATH.search(line) or SLASH_USERS.search(line):
                failures.append(f"{name}:{number}")
    assert not failures, "user path found: " + ", ".join(failures)


def test_no_words_from_leak_env():
    terms = _leak_words()
    if not terms:
        return
    failures = []
    for name in _files():
        lines = _lines(name)
        if lines is None:
            continue
        for number, line in enumerate(lines, 1):
            lowered = line.lower()
            if any(term in lowered for term in terms):
                failures.append(f"{name}:{number}")
    assert not failures, "personal word found: " + ", ".join(failures)
