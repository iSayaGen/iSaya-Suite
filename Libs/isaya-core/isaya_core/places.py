r"""Where things live. This first part holds only the core's own folders.

- `core_home()`: the folder of `device.json` (per device): `$ISAYA_CORE_HOME`, else `%APPDATA%\isaya-core`.
- `data_folder()`: the shared content folder: `$ISAYA_DATA`, else `"data"` in `device.json`, else `PlacesError`
  (no default from the core's own place: the core lives in a repo, and data never does). A folder named in
  `device.json` must exist, hold the marker file `isaya-data.json` and lie outside any git tree; setup makes it so.
  `$ISAYA_DATA` is an explicit override (tests use it) and is taken as it is.

Rules:
- An override set to an empty string counts as unset. A relative path (in an override or in
  `device.json`) is refused: a folder that depends on the current directory is never right.
- Test guard: while pytest runs a test (`PYTEST_CURRENT_TEST` is set), a function whose override
  is not set raises instead of returning a real default. Tests set `ISAYA_DATA` and `ISAYA_CORE_HOME`.
- This module only reads `device.json`. It writes only through `mark_data_folder()`, which setup calls.
"""
import json
import os
import stat
import tempfile
from pathlib import Path
from typing import NamedTuple, Optional

CORE_DIR = Path(__file__).resolve().parent.parent  # the core's folder, e.g. <repo>\Libs\isaya-core
DEVICE_FILE = "device.json"


def _key(p):
    """A path for comparing: resolved, case-insensitive (same recipe as the Terminal's paths._key)."""
    return os.path.normcase(str(Path(p).resolve())).lower().rstrip("\\/")


def _under(a, b):
    """True if key a is key b or lies under it (both from _key; strings only)."""
    return a == b or a.startswith(b + os.sep) or a.startswith(b + "/")


def is_inside(p, root):
    """True if p is root or lies under it (resolved, case-insensitive). Never raises."""
    try:
        return _under(_key(p), _key(root))
    except Exception:
        return False


class RealPaths:
    """Path(p).resolve() for many files of the same folders, for one pass over the disk: each folder is looked up once, and an
    entry that is no link lies in its folder's real place. Only for names as the disk lists them (os.walk, os.scandir): a short
    name (8.3) or other spelling of the last part is not corrected. Make a new one for each pass, because it remembers."""
    def __init__(self):
        self._known = {}

    def __call__(self, path):
        path = str(path)
        if path not in self._known:
            self._known[path] = self._look(path)
        return self._known[path]

    def _look(self, path):
        folder, name = os.path.split(path)
        try:
            st = os.lstat(path)
        except OSError:
            return Path(path).resolve()
        if not name or stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return Path(path).resolve()  # a drive, a link or a junction
        if folder not in self._known:
            self._known[folder] = Path(folder).resolve()
        return self._known[folder] / name


def inside(root, real=None):
    """is_inside for many paths and one root: a function path -> bool that looks the root up on disk only once.
    `real` (a RealPaths) also saves the look-ups of the paths, when they come from a walk."""
    try:
        b = _key(root)
    except Exception:
        return lambda p: False

    def test(p):
        try:
            return _under(os.path.normcase(str(real(p))).lower().rstrip("\\/") if real else _key(p), b)
        except Exception:
            return False
    return test


class PlacesError(Exception):
    """A folder cannot be worked out. The message says what to set."""


def _env(name, env=None):
    value = (os.environ if env is None else env).get(name, "")
    return value if value.strip() else None


def _absolute(raw, source):
    path = Path(raw)
    if not path.is_absolute():
        raise PlacesError(f"{source} must be an absolute path, got a relative one: {raw!r}")
    return Path(os.path.normpath(path))


def _under_pytest():
    return _env("PYTEST_CURRENT_TEST") is not None


def _guard(override):
    if _under_pytest():
        raise PlacesError(f"refused under pytest: set {override} to a temp folder in the test setup "
                          "(the real default is never used by tests)")


def _default_core_home(env=None):
    appdata = _env("APPDATA", env)
    if appdata is None:
        raise PlacesError("APPDATA is not set, so the core's folder is unknown: set ISAYA_CORE_HOME")
    return _absolute(appdata, "APPDATA") / "isaya-core"


def core_home():
    r"""The folder of device.json: $ISAYA_CORE_HOME, else %APPDATA%\isaya-core. Not created here."""
    return _core_home()


def _core_home(env=None):
    """core_home() with its two variables read from `env` (None: the real environment). The pytest guard always reads the
    real environment, so a test that hands in its own env still never reaches the real default."""
    override = _env("ISAYA_CORE_HOME", env)
    if override is not None:
        return _absolute(override, "ISAYA_CORE_HOME")
    _guard("ISAYA_CORE_HOME")
    return _default_core_home(env)


def _device_settings(device_file):
    """The whole of device.json as a dict; {} when the file is missing. PlacesError when it cannot be read, is not JSON
    (an empty file too) or is not an object. The core's one reader of device.json: settings.py and tools/setup.py use it."""
    try:
        text = Path(device_file).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise PlacesError(f"cannot read {device_file}: {e.strerror or e}") from None
    try:
        settings = json.loads(text)
    except ValueError:
        raise PlacesError(f"{device_file} is not valid JSON (an empty file counts as broken): "
                          "fix it or move it aside") from None
    if not isinstance(settings, dict):
        raise PlacesError(f"{device_file} must hold a JSON object")
    return settings


def _device_data(device_file):
    """The "data" entry of device.json, or None when the file or the entry is absent. Raises when broken."""
    data = _device_settings(device_file).get("data")
    if data is None:
        return None
    if not isinstance(data, str):
        raise PlacesError(f'"data" in {device_file} must be a string (a folder path)')
    if not data.strip():
        return None
    return _absolute(data, f'"data" in {device_file}')


MARKER = "isaya-data.json"  # marks a folder as the iSaya data folder (format: formats/device.md)
MARKER_FORMAT = 1


def _not_set(device_file):
    return PlacesError(f'the iSaya data folder is not set: run setup (Libs\\isaya-core\\tools\\setup.py), or set "data" '
                       f"in {device_file} (or ISAYA_DATA) to a folder your sync tool covers, outside any repo")


def git_tree(folder):
    """The folder holding `.git` that `folder` lies in (folder itself or a parent), or None."""
    for p in (Path(folder), *Path(folder).parents):
        if (p / ".git").exists():
            return p
    return None


def _check_marked(folder, device_file):
    """PlacesError unless the data folder named in device.json exists, holds the marker and lies outside any git tree."""
    repo = git_tree(folder)
    if repo is not None:
        raise PlacesError(f'"data" in {device_file} is {folder}, inside the git repo {repo}: the data folder never '
                          "lives in a repo. Set it to a folder outside (setup asks for one)")
    if not folder.is_dir():
        raise PlacesError(f'"data" in {device_file} is {folder}, which does not exist. Run setup to make it, '
                          "or fix the setting")
    if not (folder / MARKER).is_file():
        raise PlacesError(f'"data" in {device_file} is {folder}, but that folder has no {MARKER}, so it is not known '
                          "as the iSaya data folder. Run setup to mark it, or fix the setting")


def mark_data_folder(folder):
    """Make `folder` the data folder: create it if needed and write the marker (kept when present). For setup only."""
    folder = _absolute(str(folder), "the data folder")
    repo = git_tree(folder)
    if repo is not None:
        raise PlacesError(f"{folder} lies inside the git repo {repo}: the data folder never lives in a repo")
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / MARKER
    if not marker.is_file():
        marker.write_text(json.dumps({"format": MARKER_FORMAT, "what": "iSaya data folder"}, indent=1) + "\n",
                          encoding="utf-8")
    return folder


def data_folder():
    r"""The shared content folder: $ISAYA_DATA, else device.json "data" (checked), else PlacesError."""
    override = _env("ISAYA_DATA")
    if override is not None:
        return _absolute(override, "ISAYA_DATA")
    _guard("ISAYA_DATA")
    device_file = core_home() / DEVICE_FILE
    from_device = _device_data(device_file)
    if from_device is None:
        raise _not_set(device_file)
    _check_marked(from_device, device_file)
    return from_device


def _real_paths_for_check_apps():
    r"""ONLY for tools\check-apps.ps1, which hashes the real files before and after a test run.

    Never call this from app code: it ignores the test guard and every override on purpose, so it
    always names the real per-device folders. It returns plain strings; "data" is None (with
    "data_reason") when the real data folder cannot be worked out.
    """
    device_file = _default_core_home() / DEVICE_FILE
    result = {"core_home": str(device_file.parent), "device_json": str(device_file),
              "data": None, "data_reason": None}
    try:
        data = _device_data(device_file)
        if data is None:
            raise _not_set(device_file)
        result["data"] = str(data)
    except PlacesError as e:
        result["data_reason"] = str(e)
    return result


# ---------- the Terminal's folder rules, shared with the other apps ----------
# Functions, not constants: nothing here reads files or env at import, and nothing raises at import.

APP_ENV = {"iSaya-Terminal": "ISAYA_TERMINAL", "iSaya-md": "ISAYA_MD_REPO", "iSaya-db": "ISAYA_DB_REPO"}


class Folders(NamedTuple):
    """The folders the "All files" walk and the vault rules need. data, cache, app, claude_app may be None."""
    data: Optional[Path]
    cache: Optional[Path]
    app: Optional[Path]
    claude: Path
    claude_app: Optional[Path]
    temp_roots: tuple


def temp_roots():
    """System temp folders, as strings."""
    return (tempfile.gettempdir(),)


def home_dir():
    """The user's home folder: it and its parents are never a project."""
    return os.path.expanduser("~")


def _pick(override, base_var, env):
    r"""The override, else <base>\iSaya (whether or not it exists yet), else None. Never the app folder."""
    if env.get(override):
        return Path(env[override])
    base = env.get(base_var)
    return Path(base) / "iSaya" if base else None


def claude_folder(env=None):
    """$CLAUDE_CONFIG_DIR (Claude Code's own variable), else ~\\.claude."""
    env = os.environ if env is None else env
    return Path(env["CLAUDE_CONFIG_DIR"]) if env.get("CLAUDE_CONFIG_DIR") else Path.home() / ".claude"


def claude_app_folder(env=None):
    r"""The Claude desktop app's folder (%APPDATA%\Claude, read-only), or None if APPDATA is unset."""
    env = os.environ if env is None else env
    return Path(env["APPDATA"]) / "Claude" if env.get("APPDATA") else None


def _device_apps(device_file):
    """The "apps" dict of device.json, or {} when the file or the entry is absent, broken or not a dict. Lenient on
    purpose: app_folder() never raises (a broken device.json is reported by data_folder() and settings)."""
    try:
        apps = _device_settings(device_file).get("apps")
    except PlacesError:
        return {}
    return apps if isinstance(apps, dict) else {}


def app_folder(name, env=None):
    r"""The code folder of an app, or None when it does not exist.

    The first source that is set wins: the app's env var (see APP_ENV), else "apps" -> name in
    device.json, else <repo>\Apps\<name> when the core sits in <repo>\Libs (the iSaya-Suite repo keeps Apps and Libs
    side by side). A relative path is ignored.
    A source that names a folder that does not exist gives None.
    """
    env = os.environ if env is None else env
    candidates = []
    var = APP_ENV.get(name)
    if var and env.get(var, "").strip():
        candidates.append(env[var])
    else:
        try:
            raw = _device_apps(_core_home(env) / DEVICE_FILE).get(name)
        except PlacesError:
            raw = None
        if isinstance(raw, str) and raw.strip():
            candidates.append(raw)
        elif CORE_DIR.parent.name.lower() == "libs":
            candidates.append(str(CORE_DIR.parent.parent / "Apps" / name))
    for raw in candidates:
        path = Path(raw)
        if path.is_absolute():
            path = Path(os.path.normpath(path))
            return path if path.is_dir() else None
    return None


def terminal_folders(app=None, env=None):
    r"""The Terminal's folders for this environment (tests pass their own env).

    data:  $ISAYA_HOME, else %APPDATA%\iSaya (whether or not it exists yet), else None.
    cache: $ISAYA_CACHE, else %LOCALAPPDATA%\iSaya (whether or not it exists yet), else None.
    Data and cache never fall back to the app folder. app defaults to app_folder("iSaya-Terminal").
    """
    env = os.environ if env is None else env
    if app is None:
        app = app_folder("iSaya-Terminal", env)
    else:
        app = Path(app)
    return Folders(_pick("ISAYA_HOME", "APPDATA", env), _pick("ISAYA_CACHE", "LOCALAPPDATA", env),
                   app, claude_folder(env), claude_app_folder(env), tuple(temp_roots()))
