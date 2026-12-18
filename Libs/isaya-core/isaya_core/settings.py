r"""Shared per-device settings that more than one app used to keep: `workspaces_root` (and the app code folders, `apps`).

The one owner is `device.json` in `places.core_home()` (format: formats/device.md).

- `workspaces_root()`: the folder that holds the workspaces, or None when unset. A relative path is refused (PlacesError).
- `code_root()`: the folder that holds the code repos (written by setup), or None when unset. Never guessed from the
  core's own place: the repo may sit in a suite folder below it. A relative path is refused (PlacesError).
- `home_root()`: the private iSaya folder (`"home"`, written by setup) that "home:" keys are relative to, or None.
- `roots()`: the "roots" table {label: folder} that neutral keys are relative to (keys.py); {} when unset.
- `adopt(key_path, value, source)`: copies an app's old setting into `device.json` ONCE. `key_path` is
  `"workspaces_root"` or `"apps.<name>"`. It writes only when the key is missing (absent, null or an empty string),
  records it as `copied[key_path] = {"from": source, "on": "YYYY-mm-dd"}`, and returns True. A key that is present is never
  changed (even when the value differs): False. It never touches any app's own settings file.
- A `device.json` that is not valid JSON (an empty file too) or has the wrong shape is refused with PlacesError and left
  exactly as it is; it is never renamed or rewritten. A lock held too long gives store.StoreError.
- The core's home folder is created when missing, on the first write only. Reads never create anything.
"""
import re
import time

from . import places, store
from .places import PlacesError

LOCK_FILE = "device.lock"


def _object(device_file):
    """The whole of device.json as a dict; {} when the file is missing. PlacesError when it cannot be trusted: the core's
    one reader (places._device_settings), plus the shape of the objects this module reads and writes."""
    try:
        settings = places._device_settings(device_file)
    except PlacesError as e:
        raise PlacesError(f"{e}. Nothing was changed.") from None
    for name in ("apps", "copied", "roots"):
        if settings.get(name) is not None and not isinstance(settings[name], dict):
            raise PlacesError(f'"{name}" in {device_file} must be an object. Nothing was changed.')
    return settings


def _missing(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _folder_setting(name):
    """An absolute Path from device.json's `name`, or None when unset. PlacesError for a non-string or relative value."""
    device_file = places.core_home() / places.DEVICE_FILE
    value = _object(device_file).get(name)
    if _missing(value):
        return None
    if not isinstance(value, str):
        raise PlacesError(f'"{name}" in {device_file} must be a string (a folder path)')
    return places._absolute(value, f'"{name}" in {device_file}')


def workspaces_root():
    """The workspaces folder from device.json (an absolute Path), or None when unset."""
    return _folder_setting("workspaces_root")


def code_root():
    """The Code folder from device.json (an absolute Path): the folder that holds the code repos. None when unset.
    Written by setup; never derived from where the core or an app lives."""
    return _folder_setting("code_root")


def home_root():
    """The "home" folder from device.json (an absolute Path): the private iSaya folder that "home:" keys are relative to.
    None when unset. Written by setup; read only by keys.home()."""
    device_file = places.core_home() / places.DEVICE_FILE
    value = _object(device_file).get("home")
    if _missing(value):
        return None
    if not isinstance(value, str):
        raise PlacesError(f'"home" in {device_file} must be a string (a folder path)')
    return places._absolute(value, f'"home" in {device_file}')


ROOT_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9_-]+", re.ASCII)
RESERVED = ("home", "local")  # keys.py's own labels


def roots():
    """{label: Path} from device.json's "roots": the folders neutral keys are made relative to (keys.py). {} when unset.
    A label that is not a name of two or more letters, digits, - or _ (starting with a letter), a reserved label (home,
    local, any case), a value that is not an absolute path: PlacesError, nothing is guessed."""
    device_file = places.core_home() / places.DEVICE_FILE
    table = _object(device_file).get("roots")
    if table is None:
        return {}
    found = {}
    for label, value in table.items():
        if not ROOT_LABEL.fullmatch(label) or label.lower() in RESERVED:
            raise PlacesError(f'"roots" in {device_file}: {label!r} is not a usable label (two or more letters, digits, '
                              f'- or _, starting with a letter; not {" or ".join(RESERVED)})')
        if any(other.lower() == label.lower() for other in found):
            raise PlacesError(f'"roots" in {device_file}: {label!r} is there twice (labels are the same in any case)')
        if not isinstance(value, str) or not value.strip():
            raise PlacesError(f'"roots" -> {label!r} in {device_file} must be a folder path')
        found[label] = places._absolute(value, f'"roots" -> {label!r} in {device_file}')
    return found


def _split(key_path):
    if key_path == "workspaces_root":
        return None, key_path
    head, _, name = str(key_path).partition(".")
    if head == "apps" and name and "." not in name:
        return head, name
    raise ValueError(f'adopt: key_path must be "workspaces_root" or "apps.<name>", got {key_path!r}')


def adopt(key_path, value, source):
    """Write `value` into device.json under `key_path` if that key is missing. True if written, False if left alone."""
    parent, name = _split(key_path)
    if not isinstance(value, str) or not value.strip():
        raise PlacesError(f"adopt {key_path}: the value must be a folder path")
    places._absolute(value, f"adopt {key_path}")
    home = places.core_home()
    device_file = home / places.DEVICE_FILE
    _object(device_file)  # refuse a broken file before anything is created
    home.mkdir(parents=True, exist_ok=True)
    with store.locked(home / LOCK_FILE, "settings"):
        _object(device_file)  # again under the lock: it may have changed since
        settings = store.read_strict(device_file, {})
        holder = settings.setdefault(parent, {}) if parent else settings
        if holder is None:
            holder = settings[parent] = {}
        if not _missing(holder.get(name)):
            return False
        holder[name] = value
        copied = settings.get("copied")
        if copied is None:
            copied = settings["copied"] = {}
        copied[key_path] = {"from": str(source), "on": time.strftime("%Y-%m-%d")}
        store.write_whole(device_file, settings)
        return True
