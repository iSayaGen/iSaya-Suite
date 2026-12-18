r"""Vault core (harness-independent): the Forget list (tombstones) and forgetting one session (decision 0004).

  read_tombstones(vault) -> frozenset of (harness, id)      raises when tombstones.json is unreadable
  forget_plan(vault, harness, id) -> what forget would remove (writes nothing)
  forget(vault, harness, id) -> report                      isaya.py vault forget ID --yes

Forget touches only store\: the session's raw copies, its harness.json, user.json and their .bak files.
The tombstone is written first, so a crash can never leave a session that the next sweep copies back.
"""
import json
import os
import shutil
import time

from . import grouping
from . import vaultlib
from .vaultlib import lp

SAFE_ID = grouping.SAFE_ID
EMPTY_TOMBSTONES = {"version": 1, "forgotten": []}
BAD_ID = "invalid session id (letters, digits, - and _ only, at most 128)"


# ---------- tombstones: the user's Forget list (store\meta\tombstones.json) ----------
def tombstones_path(vault):
    """The Forget list file, kept in the store next to the sessions it hides."""
    return os.path.join(os.fspath(vault), "store", "meta", "tombstones.json")


def read_tombstones_data(vault):
    """The whole file ({"version": 1, "forgotten": [{harness, id, ts}]}). Raises when unreadable or malformed."""
    data = vaultlib.read_json_strict(tombstones_path(vault), json.loads(json.dumps(EMPTY_TOMBSTONES)))
    if not isinstance(data, dict) or not isinstance(data.get("forgotten"), list):
        raise ValueError("tombstones.json has an unexpected shape")
    for e in data["forgotten"]:
        if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not isinstance(e.get("harness"), str):
            raise ValueError("tombstones.json has an unexpected entry")
    return data


def read_tombstones(vault):
    """frozenset of forgotten (harness, id). Raises when tombstones.json is unreadable (never treat it as empty)."""
    return frozenset((e["harness"], e["id"]) for e in read_tombstones_data(vault)["forgotten"])


# ---------- forget: an explicit, user-run command ----------
def _store_items(vault, harness, sid):
    """[(path relative to the vault, full path, is a folder)] of this session's files in store\\ that exist."""
    v = os.fspath(vault)
    raw = os.path.join("store", "raw", harness, sid)
    meta = os.path.join("store", "meta", "sessions", harness)
    out = [(raw + os.sep, os.path.join(v, raw), True)]
    for name in (f"{sid}.harness.json", f"{sid}.harness.json.bak", f"{sid}.user.json", f"{sid}.user.json.bak"):
        out.append((os.path.join(meta, name), os.path.join(v, meta, name), False))
    return [x for x in out if os.path.exists(lp(x[1]))]


def _count_files(folder):
    return sum(len(names) for _, _, names in os.walk(lp(folder)))


def _ok_id(harness, sid):
    return bool(SAFE_ID.fullmatch(str(sid)) and SAFE_ID.fullmatch(str(harness)))


def still_in_harness(vault, harness, sid):
    """True when harness.json names a source file that still exists (the harness keeps its own copy)."""
    p = os.path.join(os.fspath(vault), "store", "meta", "sessions", harness, sid + ".harness.json")
    try:
        m = grouping.read_meta(p)
        return any(isinstance(s, dict) and isinstance(s.get("path"), str) and os.path.exists(lp(s["path"]))
                   for s in m.get("sources") or [])
    except Exception:
        return False


def forget_plan(vault, harness, sid):
    """What forget() would remove: {"store": [(rel, files)], "errors": [], "in_harness": bool}. Writes nothing."""
    plan = {"store": [], "errors": [], "in_harness": False}
    if not _ok_id(harness, sid):
        plan["errors"].append(BAD_ID)
        return plan
    for rel, full, folder in _store_items(vault, harness, sid):
        plan["store"].append((rel, _count_files(full) if folder else 1))
    plan["in_harness"] = still_in_harness(vault, harness, sid)
    return plan


def forget(vault, harness, sid, now=None):
    """Forget one session, under the copier lock (no sweep at the same time):
      1. add the tombstone (first: a crash later can never bring the session back; an unreadable file stops here)
      2. remove store\\raw\\<harness>\\<id>\\, its harness.json, user.json and their .bak files
    Running it again finishes a forget that stopped half-way.
    Returns {"locked", "tombstone", "removed": [rel], "errors"}."""
    now = time.time() if now is None else now
    rep = {"locked": False, "tombstone": False, "removed": [], "errors": []}
    if not _ok_id(harness, sid):
        rep["errors"].append(BAD_ID + "; nothing removed")
        return rep
    with vaultlib.lock(vault, "copier") as held:
        if not held:
            rep["locked"] = True
            return rep
        try:
            data = read_tombstones_data(vault)
        except Exception as e:
            rep["errors"].append(f"tombstones.json unreadable ({e.__class__.__name__}: {e}); nothing removed")
            return rep
        if not any(e["harness"] == harness and e["id"] == sid for e in data["forgotten"]):
            data["forgotten"].append({"harness": harness, "id": sid, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))})
            data["version"] = 1
            vaultlib.write_atomic(tombstones_path(vault), json.dumps(data, indent=1, sort_keys=True) + "\n")
            rep["tombstone"] = True
        for rel, full, folder in _store_items(vault, harness, sid):
            try:
                if folder:
                    shutil.rmtree(lp(full))
                else:
                    os.remove(lp(full))
                rep["removed"].append(rel)
            except OSError as e:
                rep["errors"].append(f"{rel}: {e.__class__.__name__}")
    return rep
