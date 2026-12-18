r"""The vault, read half: where it is, whether that place is allowed, and its project list.

  vault_setting(env, local_json_folder)   the configured folder ($ISAYA_VAULT, else "vault" in local.json), or None
  check_vault(p, app, claude, claude_app, env)   why that folder is refused (one sentence), or None
  read_projects(vault)    (<vault>\store\meta\projects.json parsed, "") or (None, why it is unreadable)
  check(data)             the shape check for projects.json; the writer uses the same one
  lp(path), read_json_strict(path, default)   long-path form, and a read that never mistakes "broken" for "missing"

Nothing here writes or creates anything; making the vault's folders and writing projects.json stay in the
Terminal. The folders a vault may not touch (the app, Claude Code's folder, the Claude app's folder) are passed
in, so this module does not depend on any app's folder rules.
"""
import json
import os
from pathlib import Path

from .places import is_inside

VAULT_UNSET = 'set ISAYA_VAULT or "vault" in local.json (see local.example.json)'
EMPTY = {"version": 1, "projects": {}}
PREFIX = "\\\\?\\"


def lp(path):
    r"""Absolute path with the \\?\ prefix on Windows (paths over 260 chars work without LongPathsEnabled)."""
    p = os.fspath(path)
    if os.name != "nt" or p.startswith(PREFIX):
        return p
    p = os.path.abspath(p)  # after the prefix, "/" and ".." are no longer understood
    if p.startswith("\\\\"):
        return PREFIX + "UNC\\" + p[2:]
    return PREFIX + p


def read_json_strict(path, default):
    """Parsed JSON; a missing file gives default; an unreadable or invalid one raises."""
    try:
        with open(lp(path), "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return default
    return json.loads(raw.decode("utf-8-sig"))


def vault_setting(env=None, local_json_folder=None):
    """The configured vault folder ($ISAYA_VAULT, else "vault" in <local_json_folder>\\local.json), or None.
    Absolute paths only. Never raises."""
    try:
        env = os.environ if env is None else env
        raw = env.get("ISAYA_VAULT")
        if not raw:  # empty counts as unset, like the other overrides
            if local_json_folder is None:
                return None
            try:
                raw = json.loads((Path(local_json_folder) / "local.json").read_text(encoding="utf-8-sig")).get("vault")
            except Exception:
                return None
        if not isinstance(raw, str) or not raw.strip():
            return None
        p = Path(os.path.expandvars(os.path.expanduser(raw.strip())))
        return p if p.is_absolute() else None  # a relative path would depend on where the app was started
    except Exception:
        return None


def check_vault(p, app, claude, claude_app=None, env=None):
    """Why this vault folder is refused (one sentence), or None if it is fine. Never raises.
    app: the app's code folder; claude: Claude Code's folder; claude_app: the Claude app's folder or None."""
    try:
        env = os.environ if env is None else env
        r = Path(p).resolve()
        if r.parent == r:
            return f"the vault may not be a drive root ({r})"
        if is_inside(r, app) or is_inside(app, r):  # before the git check: the app folder is a git repo too
            return f"the vault may not be inside the app folder or contain it ({Path(app).resolve()})"
        for name, home in (("Claude Code's folder", claude), ("the Claude app's folder", claude_app)):
            if home and is_inside(r, home):  # harness data is never written
                return f"the vault may not be inside {name} ({Path(home).resolve()})"
        for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            if env.get(var) and is_inside(r, env[var]):
                return f"the vault may not be under OneDrive ({env[var]})"
        if any(part.lower().startswith("onedrive") for part in r.parts):
            return f"the vault may not be under OneDrive ({r})"
        for d in (r, *r.parents):  # a missing folder has no .git, so walking from r itself is enough
            if (d / ".git").exists():  # a .git folder, or a .git file (worktree, submodule)
                return f"the vault may not be inside a git working tree (found .git in {d})"
        return None
    except Exception as e:
        return f"the vault folder could not be checked ({e})"


def projects_file(vault):
    r"""<vault>\store\meta\projects.json (a plain path string)."""
    return os.path.join(os.fspath(vault), "store", "meta", "projects.json")


def check(data):
    """The parsed file if it has the expected shape; raises ValueError otherwise. Unknown fields are kept."""
    if not isinstance(data, dict) or not isinstance(data.get("projects"), dict):
        raise ValueError("projects.json has an unexpected shape")
    for pid, p in data["projects"].items():
        if not (isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("paths"), list)
                and all(isinstance(x, str) for x in p["paths"]) and (p.get("git_root_commit") is None or isinstance(p.get("git_root_commit"), str))):
            raise ValueError(f"projects.json has an unexpected entry ({pid})")
    return data


def read_projects(vault):
    """(data, "") with the parsed registry (a missing file gives an empty one), or (None, why) when it is
    unreadable or has the wrong shape. Never raises, never writes."""
    try:
        return check(read_json_strict(projects_file(vault), json.loads(json.dumps(EMPTY)))), ""
    except Exception as e:
        return None, f"projects.json unreadable ({e.__class__.__name__}: {e})"[:300]
