"""Loads the shared library isaya-core for this app, with the app's own `core_boot.py`.

Run from a terminal (stdin is a console) the load is in normal mode: a missing or wrong core raises `core_boot.CoreError`
with the full message, and run.py prints it. Started detached (pythonw, or by the Terminal) it is in quiet mode: nothing
is asked or printed and `load` gives (None, reason): run.py prints that one line and stops (the app never runs without the
core). The reason is one short line without a path.
"""
import importlib
import sys

from . import core_boot
from .settings import REPO

NEED = (1, 12)  # 1.12: isaya_core.places.RealPaths; 1.11: isaya_core.adapters.claude_code.setupfiles; 1.10: isaya_core.projects; 1.9: isaya_core.adapters.claude_code.session; 1.8: isaya_core.displayname; 1.7: isaya_core.windowplace; 1.6: the design journey in design.json; 1.2: settings.code_root; 1.3: isaya_core.launchkit; 1.4: isaya_core.windowid; 1.5: isaya_core.lifetime
MODULES = ("places", "walk", "vault", "design", "notes", "settings", "ids", "labels", "webfiles", "keys", "comments", "launchkit", "windowid", "lifetime", "windowplace", "displayname", "projects")  # the parts of isaya-core this app uses; the package itself imports none of them
APP = "iSaya-md"


def interactive():
    """True when a person can answer a question here: stdin is a console."""
    stdin = sys.stdin
    try:
        return stdin is not None and stdin.isatty()
    except (OSError, ValueError):
        return False


def load(settings, quiet=None):
    """(isaya_core module, "") or, in quiet mode, (None, one line saying why). Normal mode raises core_boot.CoreError."""
    quiet = (not interactive()) if quiet is None else quiet
    core = core_boot.load(APP, NEED, REPO, local_json=[settings.home / "local.json"], quiet=quiet)
    if core is not None:
        try:
            for name in MODULES:
                importlib.import_module(f"isaya_core.{name}")
            return core, ""
        except ImportError as e:
            if not quiet:
                raise core_boot.CoreMismatch(f"{APP} cannot start: isaya-core has no module {e.name or '?'}. Update isaya-core.") from e
            return None, f"{APP} cannot start: this isaya-core lacks a module the app needs."
    error = core_boot.last_error
    first = error.message.splitlines()[0] if error is not None and error.message else "isaya-core could not be loaded."
    return None, first
