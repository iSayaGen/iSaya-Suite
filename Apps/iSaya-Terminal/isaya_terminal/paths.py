"""Where iSaya Terminal keeps things. Every module asks here instead of building paths from its own location.

The rules live in isaya-core, the shared iSaya library (places.terminal_folders, isaya_core.vault); this module
loads the core with core_boot.py (in the app folder, next to the scripts) and keeps the Terminal's names, so the other modules do not change.

APP:    the app folder (the one above this package): server, page, scripts, adapters. Safe to replace or copy to another computer.
DATA:   your own files: event log + archive, Later notes, pins, local.json, previews/ inbox.
        $ISAYA_HOME if set, else %APPDATA%\\iSaya (even before it exists). None if APPDATA is unset.
CACHE:  things that are rebuilt if deleted: Chrome profiles of the app windows, thumbnail maker, thumbnails.
        $ISAYA_CACHE if set, else %LOCALAPPDATA%\\iSaya (even before it exists). None if LOCALAPPDATA is unset.
CLAUDE: the harness iSaya watches (Claude Code): settings.json, skills, plugins, transcripts.
        $CLAUDE_CONFIG_DIR if set (Claude Code's own variable), else ~/.claude.
CLAUDE_APP: the Claude desktop app's folder (%APPDATA%\\Claude, read-only: its sidebar groups). None if APPDATA is unset.
FOLDERS: all of the above as the core's places.Folders value (what isaya_core.walk takes).
VAULT:  your history of every session (store\\ = raw copies + metadata). Not a constant:
        ask vault_setting() / open_vault(). $ISAYA_VAULT, else "vault" in DATA\\local.json. No fallback: unset or
        refused (inside the app, a git working tree, OneDrive or the harness's folders) = the vault feature is off.

Never raises: hook.py imports this on every Claude event. Nothing here makes folders at import: ensure_folders()
makes DATA and CACHE when isaya.py install, server.py or launch.py runs. Data never goes next to the code: the core
never points DATA or CACHE at the app folder. While DATA is None, events.append() writes nothing.
Without a usable core (missing, wrong API, loaded from another folder): CORE is None, CORE_ERROR holds the message,
and DATA, CACHE, CLAUDE, CLAUDE_APP and FOLDERS are None. hook.py and launch.py then do nothing, server.py refuses
to start, and isaya.py asks again with load_core(quiet=False), which shows the full message.
"""
import os
from pathlib import Path

import core_boot

APP = Path(__file__).resolve().parent.parent  # the app folder, not this package
NAME = "iSaya Terminal"
NEED = (1, 10)  # the isaya-core API this code needs (1.10: isaya_core.projects; 1.9: isaya_core.adapters.claude_code.session; 1.8: isaya_core.displayname; 1.6: the design journey in design.json)

CORE = None  # the isaya_core package once loaded
CORE_ERROR = None  # why it could not be used (the full message), or None
FOLDERS = DATA = CACHE = CLAUDE = CLAUDE_APP = None
VAULT_UNSET = None
_places = _vault = None


def local_json_files(env=None):
    """Where local.json may be, for the core's "core" setting; the first that exists is read.

    The Terminal's data folder rule moved into the core, which is not loaded yet at this point. So this short list
    is the one accepted copy of it: $ISAYA_HOME, else %APPDATA%\\iSaya, else the old place next to the code."""
    env = os.environ if env is None else env
    files = []
    if env.get("ISAYA_HOME"):
        files.append(Path(env["ISAYA_HOME"]) / "local.json")
    if env.get("APPDATA"):
        files.append(Path(env["APPDATA"]) / "iSaya" / "local.json")
    files.append(APP / "local.json")
    return files


def _use(core):
    """Take the folders and vault rules from a loaded core."""
    global CORE, CORE_ERROR, FOLDERS, DATA, CACHE, CLAUDE, CLAUDE_APP, VAULT_UNSET, _places, _vault
    from isaya_core import places, vault
    folders = places.terminal_folders(app=APP)
    _places, _vault, VAULT_UNSET = places, vault, vault.VAULT_UNSET
    FOLDERS, DATA, CACHE, CLAUDE, CLAUDE_APP = folders, folders.data, folders.cache, folders.claude, folders.claude_app
    CORE, CORE_ERROR = core, None


def load_core(quiet=True):
    """Load isaya-core and take its rules. quiet=True: never raises; on failure CORE stays None and CORE_ERROR says why.
    quiet=False (isaya.py, run by you in a terminal): raises core_boot.CoreError on failure (its message says what to do)."""
    global CORE_ERROR
    try:
        core = core_boot.load(NAME, NEED, APP, local_json=local_json_files(), quiet=quiet)
    except core_boot.CoreError as e:
        CORE_ERROR = e.message
        raise
    if core is None:
        err = core_boot.last_error
        CORE_ERROR = getattr(err, "message", None) or f"{NAME} cannot start: isaya-core could not be loaded."
        return None
    try:
        _use(core)
    except Exception as e:
        CORE_ERROR = f"{NAME} cannot start: isaya-core's folder rules failed ({e.__class__.__name__}: {e})."
        if not quiet:
            raise core_boot.CoreMismatch(CORE_ERROR) from None
        return None
    return core


try:
    load_core()
except Exception as e:  # load_core(quiet=True) does not raise; this only keeps the import safe
    CORE_ERROR = f"{NAME} cannot start: isaya-core could not be loaded ({e.__class__.__name__}: {e})."


# ---------- first start: make the data folders, so data never lands next to the code (decision 0016) ----------
FOLDER_RULES = (("data", "ISAYA_HOME", "APPDATA"), ("cache", "ISAYA_CACHE", "LOCALAPPDATA"))


def ensure_folders(env=None, app=None, dry=False):
    """Create the data and cache folders if missing (the same rule as the core's: the override, else
    %APPDATA%\\iSaya / %LOCALAPPDATA%\\iSaya). Called by isaya.py install, server.py and launch.py; never at import
    and never by hook.py. Nothing is moved, deleted or written inside a folder. Never raises.

    Returns [(what, path, action, note)], what = "data" | "cache", action =
      "exists"        the folder is there already
      "created"       made now (dry: "would create")
      "refused"       an override that is not an absolute path (a folder would depend on the current directory)
      "skipped"       APPDATA / LOCALAPPDATA is not set
      "failed"        the folder could not be made (note says why)
    When a folder was made in the real environment, DATA, CACHE and FOLDERS are worked out again."""
    real = env is None
    env = os.environ if env is None else env
    app = APP if app is None else Path(app)
    out, made = [], False
    for what, override, base in FOLDER_RULES:
        if env.get(override):  # the core takes any non-empty override as it is
            target = Path(env[override])
            if not target.is_absolute():
                out.append((what, target, "refused", f"{override} must be an absolute path"))
                continue
        elif env.get(base):
            target = Path(env[base]) / "iSaya"
        else:
            out.append((what, app, "skipped", f"{base} is not set"))
            continue
        if target.is_dir():
            out.append((what, target, "exists", ""))
        elif dry:
            out.append((what, target, "would create", ""))
        else:
            try:
                target.mkdir(parents=True, exist_ok=True)
                out.append((what, target, "created", ""))
                made = True
            except OSError as e:
                out.append((what, target, "failed", e.strerror or str(e)))
    if made and real and app == APP and CORE is not None:
        try:
            _use(CORE)  # work the folders out again
        except Exception:
            pass
    return out


def resolve(env=None, app=APP):
    """(DATA, CACHE, CLAUDE) for these environment variables (tests pass their own)."""
    f = _places.terminal_folders(app=app, env=env)
    return f.data, f.cache, f.claude


def claude_app(env=None):
    return _places.claude_app_folder(env)


# ---------- the vault: only functions, so importing this module stays cheap ----------
VAULT_README = """# iSaya vault

Your history of every AI session, kept by iSaya Terminal.

- `store\\` is the truth: raw copies of each session exactly as the harness wrote them, plus metadata.
  Never edit anything in it.
- Search it with: `python isaya.py vault search "some words"` (read-only; prompts and replies, never tool output).

Keep this folder out of git and out of OneDrive.
Back it up once with: `python isaya.py vault backup --target E:\\iSaya-backup` (ideally another drive).
After that the dashboard backs `store\\` up to that folder by itself once a day; robocopy only adds and
updates, so nothing is ever deleted in the backup.
"""


def is_inside(p, root):
    """True if p is root or lies under it (resolved, case-insensitive). Never raises (False without a core)."""
    return _places is not None and _places.is_inside(p, root)


def vault_setting(env=None, data=None):
    """The configured vault folder ($ISAYA_VAULT, else "vault" in local.json), or None. Absolute paths only.
    Never raises (None without a core)."""
    if _vault is None:
        return None
    return _vault.vault_setting(env, DATA if data is None else data)


def check_vault(p, app=APP, env=None):
    """Why this vault folder is refused (one sentence), or None if it is fine. Never raises."""
    if _vault is None:
        return "the vault folder could not be checked (isaya-core is not loaded)"
    try:
        return _vault.check_vault(p, app, _places.claude_folder(env), _places.claude_app_folder(env), env)
    except Exception as e:
        return f"the vault folder could not be checked ({e})"


def open_vault(env=None, data=None):
    """(vault folder, "") once store\\ exists, or (None, the reason the vault is off)."""
    if _vault is None:
        return None, "Vault off: isaya-core is not loaded"
    p = vault_setting(env, data)
    if p is None:
        return None, "Vault off: " + VAULT_UNSET
    why = check_vault(p, env=env)
    if why:
        return None, "Vault off: " + why
    try:
        for sub in ("store/raw", "store/meta"):  # no library\ any more (decision 0010); an old one is left alone
            (p / sub).mkdir(parents=True, exist_ok=True)
        readme = p / "README.md"
        if not readme.exists():  # written once; the user may edit it
            tmp = p / f"README.md.{os.getpid()}.tmp"
            tmp.write_text(VAULT_README, encoding="utf-8")
            os.replace(tmp, readme)
        return p, ""
    except Exception as e:
        return None, f"Vault off: could not create the vault folders in {p} ({e})"
