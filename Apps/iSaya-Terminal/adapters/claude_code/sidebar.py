"""Claude desktop app, sidebar groups (read-only): which group the user filed each Claude Code session under.

Two files in the app's folder (%APPDATA%\\Claude) are read, never written:
  claude_desktop_config.json                  preferences.epitaxyPrefs["dframe-group-scopes"]: per account/org scope,
                                              `groups` [{id, name}] and `assignments` {"code:local_<uuid>": group id}
  claude-code-sessions/<account>/<org>/local_<uuid>.json   its `cliSessionId` is the Claude Code session id
The key path can change with any app update, so every step is fail-soft: anything unexpected gives {} (or skips that one file).
"""
import json
from pathlib import Path


def _load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _sessions(root):
    """local_<uuid> (file stem) -> cliSessionId, from every account/org folder."""
    out = {}
    try:
        files = list(Path(root).glob("*/*/local_*.json"))
    except Exception:
        return out
    for f in files:
        d = _load(f)
        sid = d.get("cliSessionId") if isinstance(d, dict) else None
        if isinstance(sid, str) and sid:
            out[f.stem] = sid
    return out


def listed(claude_app_dir):
    """{Claude Code session id: archived?} of every session the app lists, the earlier ids of one included; None when the app keeps no
    list here (not installed). A session made in the app and missing here was deleted there. Never raises."""
    root = Path(claude_app_dir or "") / "claude-code-sessions"
    if not claude_app_dir or not root.is_dir():
        return None
    out = {}
    for f in root.glob("*/*/local_*.json"):
        d = _load(f)
        if isinstance(d, dict):
            for sid in (d.get("cliSessionId"), *(d.get("priorCliSessionIds") or ())):
                if isinstance(sid, str) and sid:
                    out[sid] = bool(d.get("isArchived"))
    return out


def read_groups(claude_app_dir):
    """{Claude Code session id: sidebar group name}. Never raises."""
    try:
        if not claude_app_dir:
            return {}
        app = Path(claude_app_dir)
        cfg = _load(app / "claude_desktop_config.json")
        scopes = cfg["preferences"]["epitaxyPrefs"]["dframe-group-scopes"]
        if not isinstance(scopes, dict):
            return {}
        local, out = None, {}
        for scope in scopes.values():
            if not isinstance(scope, dict):
                continue
            groups = {g["id"]: g["name"] for g in scope.get("groups") or [] if isinstance(g, dict) and isinstance(g.get("name"), str) and "id" in g}
            assigns = scope.get("assignments")
            for key, gid in (assigns.items() if isinstance(assigns, dict) else []):
                if not (isinstance(key, str) and key.startswith("code:local_")) or not isinstance(gid, str) or gid not in groups:
                    continue
                local = _sessions(app / "claude-code-sessions") if local is None else local  # indexed once, only if needed
                sid = local.get(key[len("code:"):])
                if sid:
                    out[sid] = groups[gid]
        return out
    except Exception:
        return {}
