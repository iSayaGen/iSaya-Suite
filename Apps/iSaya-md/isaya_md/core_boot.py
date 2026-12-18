"""Finds the shared library isaya-core, loads it and checks its API, before an app imports anything else.

This file is copied byte for byte into every iSaya app (the master is isaya-core's tools/boot.py; the copies are
named core_boot.py). It cannot live in the core: the core may be missing when it runs. So it uses only the
standard library and holds no app-specific text. Never edit a copy: change the master and copy it again.

    import core_boot
    core = core_boot.load("Some App", (1, 0), REPO, local_json=[DATA / "local.json"])

load(app, need, repo, local_json=(), quiet=False)
    app         the app's name, used in messages.
    need        the API the app needs, (major, minor).
    repo        the app's repo folder.
    local_json  candidate local.json paths (or one path); the first that exists is read, only its "core" key.

Where the core is looked for (the first step that is set wins; later steps are not tried):
    1. $ISAYA_CORE (an empty value counts as unset; ~ and %VAR% are expanded, as in step 2; a relative path is ignored).
    2. "core" in local.json (a missing or broken file, or a relative path, is noted and the next step is used).
    3. Libs/isaya-core two levels above the app's folder: <repo>/Libs/isaya-core (the iSaya-Suite repo keeps Apps/ and Libs/
       side by side, so a clone of the repo always has it).
The folder is added with sys.path.append (never insert, never twice), and isaya_core must really load from it:
an isaya_core already imported from somewhere else is a failure. Then API: same major, minor >= the one needed.
On a failure after that point the folder this call added is taken off sys.path again, and isaya_core (with its
submodules) is dropped from sys.modules when this call imported it, so a later import cannot pick up the bad core.

Results:
    found              the isaya_core module; last_error is None.
    quiet=False        raises CoreMissing (no core where it was looked for) or CoreMismatch (found, but the
                       wrong API, the wrong copy loaded, or it failed to import). Both are CoreError, whose
                       .message is the full text to show and whose .tried lists each lookup step.
                       A bad `need` raises ValueError.
    quiet=True         never raises (any Exception is turned into a CoreError), never prints; returns None and sets
                       the module attribute last_error.

A missing core is never downloaded: it ships in the iSaya-Suite repo, so the message says to clone the whole repo.

report(app, text, window=False)
    Says why an app did not start: on stderr, or (window=True, a start from a shortcut, which has no console) in a small
    Windows message. It lives here because it must also work when the core is what is missing.
"""
import importlib
import json
import os
import sys
from pathlib import Path

REPO_URL = "https://github.com/iSayaGen/iSaya-Suite"  # the repo that holds the apps and the core
PACKAGE = "isaya_core"

last_error = None  # the CoreError of the last load(), or None when it succeeded


class CoreError(Exception):
    """The shared core could not be found or loaded; `tried` lists the places looked at."""
    def __init__(self, message, tried=()):
        super().__init__(message)
        self.message = message
        self.tried = tuple(tried)


class CoreMissing(CoreError):
    """No isaya-core where it was looked for."""


class CoreMismatch(CoreError):
    """isaya-core was found but cannot be used: wrong API, another copy already loaded, or it failed to import."""


def default_folder(repo):
    """<repo>/Libs/isaya-core, where repo is two levels above the app's folder (<repo>/Apps/<app>)."""
    return Path(repo).resolve().parent.parent / "Libs" / "isaya-core"


def _candidates(local_json):
    if local_json is None:
        return []
    if isinstance(local_json, (str, os.PathLike)):
        return [Path(local_json)]
    return [Path(p) for p in local_json]


def _from_local_json(local_json):
    """(folder or None, the line for the lookup list)."""
    files = _candidates(local_json)
    file = next((f for f in files if f.is_file()), None)
    if file is None:
        where = ", ".join(str(f) for f in files) or "no path given"
        return None, f'"core" in local.json: no local.json found ({where})'
    head = f'"core" in local.json ({file})'
    try:
        raw = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return None, f"{head}: the file could not be read ({e.__class__.__name__}), skipped"
    if not isinstance(raw, dict):
        return None, f"{head}: the file is not a JSON object, skipped"
    value = raw.get("core")
    if value is None or value == "":
        return None, f"{head}: not set"
    if not isinstance(value, str):
        return None, f"{head}: not text, ignored"
    folder = _expand(value)
    if not folder.is_absolute():
        return None, f"{head}: {value!r} is not a full path, ignored"
    return folder, f"{head}: {folder}"


def _expand(value):
    """A folder setting as a Path, with ~ and %VAR% (or $VAR) expanded: the same for $ISAYA_CORE and local.json."""
    return Path(os.path.expandvars(os.path.expanduser(value.strip())))


def _find(repo, local_json):
    """(folder, lookup lines, True when it is the default folder next to the app)."""
    tried = []
    raw = os.environ.get("ISAYA_CORE", "").strip()
    if raw:
        folder = _expand(raw)
        if folder.is_absolute():
            tried.append(f"$ISAYA_CORE: {folder}")
            return folder, tried, False
        tried.append(f"$ISAYA_CORE: {raw!r} is not a full path, ignored")
    else:
        tried.append("$ISAYA_CORE: not set")
    folder, line = _from_local_json(local_json)
    tried.append(line)
    if folder is not None:
        return folder, tried, False
    folder = default_folder(repo)
    tried.append(f"next to the app: {folder}")
    return folder, tried, True


def _has_package(folder):
    return (folder / PACKAGE / "__init__.py").is_file()


def _loaded_from(module):
    file = getattr(module, "__file__", None)
    return Path(file).resolve().parent.parent if file else None


def _check_need(need):
    ok = (isinstance(need, tuple) and len(need) == 2
          and all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in need))
    if not ok:
        raise ValueError(f"need must be (major, minor), got {need!r}")


def _lines(tried):
    return "\n".join(f"  - {t}" for t in tried)


def _missing(app, folder, tried, is_default, default):
    if is_default and folder.exists():
        tried = tried[:-1] + [tried[-1] + " (the folder exists but holds no isaya_core package)"]
    elif is_default:
        tried = tried[:-1] + [tried[-1] + " (not there)"]
    else:
        tried = tried[:-1] + [tried[-1] + " (no isaya_core package there)"]
    text = (f"{app} cannot start: isaya-core, the shared iSaya library, was not found.\n"
            f"Looked for it here:\n{_lines(tried)}\n"
            f"isaya-core ships in the iSaya-Suite repo, in Libs\\isaya-core next to Apps\\. Clone the whole repo:\n"
            f"  git clone {REPO_URL}")
    if not is_default:
        text += "\nThe setting above wins over the folder next to the app: fix it or clear it."
    return CoreMissing(text, tried)


def _mismatch(app, why, hint, tried):
    text = f"{app} cannot start: {why}\nLooked for it here:\n{_lines(tried)}"
    if hint:
        text += "\n" + hint
    return CoreMismatch(text, tried)


def _undo(added, imported):
    """After a failed check: forget what this load added, so a later import cannot pick up the unusable core."""
    if imported:
        for name in [n for n in sys.modules if n == PACKAGE or n.startswith(PACKAGE + ".")]:
            del sys.modules[name]
    if added is not None:
        try:
            sys.path.remove(added)
        except ValueError:
            pass


def _import(app, need, folder, tried):
    real = folder.resolve()
    have = sys.modules.get(PACKAGE)
    if have is not None and _loaded_from(have) != real:
        raise _mismatch(app, f"another isaya_core is already loaded (from {_loaded_from(have)}), "
                             f"not the one in {real}.", "", tried)
    added = None
    if str(real) not in sys.path:
        added = str(real)
        sys.path.append(added)
    try:
        return _check(app, need, real, tried)
    except Exception:
        _undo(added, have is None)  # an isaya_core loaded before this call (from this folder) is left alone
        raise


def _check(app, need, real, tried):
    try:
        module = importlib.import_module(PACKAGE)
    except Exception as e:
        raise _mismatch(app, f"isaya-core in {real} could not be loaded ({e.__class__.__name__}: {e}).",
                        "", tried) from None
    if _loaded_from(module) != real:
        raise _mismatch(app, f"isaya_core was loaded from {_loaded_from(module)} (earlier on the import path), "
                             f"not from {real}.", "", tried)
    api = getattr(module, "API", None)
    if not (isinstance(api, tuple) and len(api) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) for n in api)):
        raise _mismatch(app, f"isaya-core in {real} states no valid API (got {api!r}).",
                        f'Update it with:\n  git -C "{real}" pull', tried)
    if api[0] != need[0] or api[1] < need[1]:
        why = (f"it needs isaya-core API {need[0]}.{need[1]} (or a newer {need[0]}.x), "
               f"but the core in {real} has API {api[0]}.{api[1]}.")
        if api[0] > need[0]:
            hint = f"Update {app}, or use an isaya-core with API {need[0]}.x."
        else:
            hint = f'Update the core with:\n  git -C "{real}" pull'
        raise _mismatch(app, why, hint, tried)
    return module


def _load(app, need, repo, local_json, quiet):
    _check_need(need)
    folder, tried, is_default = _find(repo, local_json)
    default = default_folder(repo)
    if not _has_package(folder):
        raise _missing(app, folder, tried, is_default, default)
    return _import(app, need, folder, tried)


def load(app, need, repo, local_json=(), quiet=False):
    """The isaya_core module. See the module docstring for what happens when it cannot be used."""
    global last_error
    last_error = None
    if not quiet:
        try:
            return _load(app, need, repo, local_json, False)
        except CoreError as e:
            last_error = e
            raise
    try:
        return _load(app, need, repo, local_json, True)
    except CoreError as e:
        last_error = e
    except Exception as e:
        last_error = CoreError(f"{app} cannot start: the isaya-core check failed ({e.__class__.__name__}: {e}).")
    return None


def _message(title, text):
    """A small Windows message in front of everything, until it is clicked away. Never shown by a test."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("core_boot shows no real message under pytest: replace _message")
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x30 | 0x10000 | 0x40000)  # warning, to the front, on top


def report(app, text, window=False):
    """See the module docstring. Never raises because of the way it is shown: without a message window it falls back to stderr."""
    if window:
        try:
            return _message(app, text)
        except (ImportError, AttributeError, OSError):
            pass
    if sys.stderr is not None:
        print(text, file=sys.stderr, flush=True)
