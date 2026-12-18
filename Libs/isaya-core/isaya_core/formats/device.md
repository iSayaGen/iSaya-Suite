# device.json, format 0

Per-device settings of isaya-core: where the shared data folder, the apps and the workspaces are on this computer. Never synced:
each device has its own.

- **Where:** the core's home folder (`isaya_core.places.core_home()`): `$ISAYA_CORE_HOME`, else
  `%APPDATA%\isaya-core`. The file is optional.
- **Format number:** none in the file. Format 0 is the object below.
- **Who writes:** the person (by hand) or setup (`tools\setup.py` adds a missing `home`, `data` and `code_root`). The core itself writes only through `isaya_core.settings.adopt`,
  which adds a missing `workspaces_root` or `apps.<name>` copied from an app's old settings (once, marked in `copied`) and never
  overwrites a key that is present. It creates the file and the folder on that first write.
- **Who reads:** `places.data_folder()` (`"data"`), `settings.home_root()` (`"home"`, for `keys.home()`), `places.app_folder(name)` (`"apps"`), `settings.workspaces_root()`
  (`"workspaces_root"`), `settings.code_root()` (`"code_root"`, API 1.2) and `settings.roots()` (`"roots"`, for `keys.py`), at call time.
- **Next to it:** `backups\<YYYYmmdd-HHMMSS>\`, made by `python -m isaya_core migrate` and `python -m isaya_core.notes migrate`
  (see `later.md`, `comments.md`). Never deleted by the core.

## Fields

A JSON object (UTF-8, a BOM is accepted).

| Field | Type | Meaning |
|---|---|---|
| `data` | string | The shared data folder, an absolute path (a folder your sync tool covers, outside any repo). It must exist and hold the marker `isaya-data.json` (below). Empty or absent: `data_folder()` raises with a message that says to run setup; there is no default (decision 0011). |
| `home` | string | The private iSaya folder, an absolute path: the root that `home:` keys are relative to (`keys.md`). Written by setup. Empty or absent: no `home` root (unless `$ISAYA_ROOT` is set). |
| `apps` | object | App name (`iSaya-Terminal`, `iSaya-md`, `iSaya-db`) to its code folder, an absolute path. Absent: `<repo>\Apps\<name>` when the core sits in `<repo>\Libs` (the iSaya-Suite repo). |
| `workspaces_root` | string | The folder that holds the workspaces, an absolute path. Absent or empty: unset (None); there is no default. |
| `code_root` | string | The Code folder: the folder that holds the code repos (for example a suite folder with the iSaya-Suite repo, and other repos beside it), an absolute path. Written by setup (`--code`, else the folder above the iSaya-Suite repo). Absent or empty: unset (None); never guessed from where the core or an app lives. Apps that show code walk the folders inside it. |
| `roots` | object | Label to an absolute folder: the folders neutral keys are made relative to (`keys.md`), besides `home` (the field above, or `$ISAYA_ROOT`). A label is two or more letters, digits, `-` or `_`, starting with a letter; `home` and `local` (any case) are taken; a label is the same in any case, so two that differ only in case are refused. Give the same folder the same label on every device. |
| `copied` | object | Which keys `adopt` filled in: `"workspaces_root"` or `"apps.<name>"` to `{"from": "<where it came from>", "on": "YYYY-mm-dd"}`. For the person to read; no reader depends on it. |

## Rules

- An environment variable wins over the file: `$ISAYA_DATA` over `"data"`, `$ISAYA_ROOT` over `"home"`, the app's variable (`ISAYA_TERMINAL`,
  `ISAYA_MD_REPO`, `ISAYA_DB_REPO`) over `"apps"`.
- A relative path is refused (`"data"`, `"home"`, `"workspaces_root"`, `"code_root"` and `"roots"`: PlacesError; `"apps"`: ignored). A folder that depends on the current
  directory is never right.
- `adopt` writes a key only when it is missing (absent, null or blank), never changes a key that is present, and never writes
  an app's own settings file. A file that is broken (or has `apps` or `copied` that is not an object) is refused and left as it is
  (never renamed aside, never rewritten). Writes take the lock `device.lock` next to the file.
- `roots()` refuses a label that is not usable or taken, and a value that is not an absolute path (PlacesError).
- `data_folder()` refuses a file that is not JSON (an empty file too) or not an object, and a `"data"` that is not a
  string, with a message that says what to fix. `app_folder()` treats a broken file as absent.
- The data folder named in `"data"` is refused when it does not exist, has no `isaya-data.json` or lies inside a git
  repo (a folder holding `.git`, or below one). The marker is `{"format": 1, "what": "iSaya data folder"}`, written by
  `places.mark_data_folder()` (setup); `data_folder()` only checks it is there. `$ISAYA_DATA` is taken as it is.
- Readers ignore unknown fields. Adding a field keeps format 0; removing or changing one starts format 1.
