"""The design to show: iSaya Terminal's live state, else the last good state from memory, else the default.

The state comes from isaya_core.design.read(): the running Terminal, else its saved design.json in the Terminal's data
folder (found with isaya_core.places.terminal_folders). The values reach CSS, so they are checked again with the core's
validate() here. Only reads; no code of the Terminal is imported.
"""
import copy
import math
import re
import sys
import threading
from pathlib import Path

# The default look: the tokens of isaya-core's web/tokens.css (the same file the page links first), read when the app starts.
# `default: true` tells the page to keep its own look and background.
TOKEN_NAMES = ("bg", "panel", "panel2", "line", "line2", "accent", "accent2")
TOKENS_ERROR = "The shared look file of isaya-core (web/tokens.css) is missing or unreadable: the page keeps its own colours."
_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_ROOT = re.compile(r":root\s*\{(.*?)\}", re.S)
_PROPERTY = re.compile(r"\s*--([A-Za-z0-9_-]+)\s*:\s*((?:\"[^\"]*\"|'[^']*'|[^;\"'])*?)\s*(?:;|$)", re.S)


def parse_tokens(text):
    """The custom properties of every `:root { ... }` block in a CSS text, as {name without --: value}. Raises ValueError when
    there is no :root block, or it holds no custom property. Comments are dropped first; a value may hold commas and quoted
    text (a `;` inside quotes is part of the value); a later block or line wins."""
    out = {}
    blocks = _ROOT.findall(_COMMENT.sub("", text))
    for body in blocks:
        for found in _PROPERTY.finditer(body):
            out[found.group(1)] = found.group(2)
    if not out:
        raise ValueError("no :root custom properties")
    return out


def tokens_file(core):
    """Where tokens.css is: the web folder next to the loaded core's code."""
    return Path(core.__file__).resolve().parent / "web" / "tokens.css"


def default_record(core):
    """(DEFAULT-shaped record, "") from the core's tokens.css, or (None, reason) when the file is missing or broken. Never raises."""
    try:
        values = parse_tokens(tokens_file(core).read_text(encoding="utf-8"))
        tokens = {n: values[n] for n in TOKEN_NAMES}
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return None, TOKENS_ERROR
    return {
        "v": 1,
        "design": {"id": "sphere", "name": "Vault Sphere", "group": "orb"},
        "scheme": None,
        "tokens": tokens,
        "background": tokens["bg"],
        "morph": None,
        "live": False,
        "default": True,
    }, ""


def __getattr__(name):
    """`design.DEFAULT`: the default record from the loaded core's tokens.css (read at each access, so never a stale copy).
    AttributeError when no core is loaded or its file is broken; the app itself uses Design.default and never relies on this."""
    if name == "DEFAULT":
        core = sys.modules.get("isaya_core")
        record = default_record(core)[0] if core is not None else None
        if record is not None:
            return record
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# What the page gets when there is no default look (no core, or its tokens.css is broken): no tokens, so it keeps its own.
NO_LOOK = {"v": 1, "design": None, "scheme": None, "tokens": None, "background": None, "morph": None, "live": False, "default": True}


def _progress(value):
    """A morph's progress from 0 to 1. validate() drops this field, so it is checked here; bad input counts as 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0
    return min(1, max(0, value))


LIVE_URL = None  # tests point this at a closed port, so a running Terminal never answers; None: the core's address


class Design:
    def __init__(self, core, terminal=None):
        """core: the isaya_core module, or None (then the default look). terminal: the Terminal's folder as the settings name it,
        or None; it only decides where the Terminal's data folder is when no environment variable says."""
        self.core = core
        self.terminal = terminal
        self.default, self.default_error = default_record(core) if core is not None else (None, "")
        self._last = None
        self._lock = threading.Lock()

    def _clean(self):
        """The Terminal's state now, as a clean record; None if there is none or it does not pass."""
        try:
            core = self.core
            folders = core.places.terminal_folders(app=self.terminal)
            path = None if folders.data is None else folders.data / "design.json"
            state = core.design.read(LIVE_URL or core.design.URL, path=path)
            if state is None:
                return None
            record = core.design.validate(state)
            record["live"] = state.get("live") is True
            record.pop("default", None)  # only the built-in design says default
            if record["morph"]:
                record["morph"]["progress"] = _progress(state["morph"].get("progress"))
            return record
        except Exception:  # not only ValueError: a body that is not an object raises other errors
            return None

    def now(self):
        """The record for the page: live, else the last good one with live false, else the default from tokens.css. Never raises."""
        record = self._clean() if self.core is not None else None
        with self._lock:
            if record:
                self._last = record
                return copy.deepcopy(record)
            if self._last:
                return {**copy.deepcopy(self._last), "live": False}
        return copy.deepcopy(self.default or NO_LOOK)
