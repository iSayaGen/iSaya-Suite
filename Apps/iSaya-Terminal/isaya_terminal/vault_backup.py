r"""Vault core: back up the vault's store with robocopy (decisions 0006, 0010) and say how old the last backup is.

  backup(vault, target=None) -> (exit code, [lines to print])     isaya.py vault backup [--target PATH]
    One robocopy per source folder, each: robocopy "<vault>\<sub>" "<target>\<sub>" /E /COPY:DAT /DCOPY:T /R:1 /W:1 /NP /NJH /NFL /NDL /XF *.lock *.tmp
    Sources (SOURCES): store\ (the truth: raw copies + metadata). Nothing else in the vault is backed up.
    Only adds and updates: never /MIR, /PURGE or /MOV(E), so a file deleted from the vault stays in the backup.
    robocopy exit codes 0-7 mean success (1 = files copied, 2/4 = extra or mismatched files seen); 8 and up = failure.
    The backup is OK only if every run succeeded; last_exit is the worst (highest) code, last_ok is set only then.
  State: <vault>\store\meta\backup.json = {"version": 1, "target", "last_ok", "last_exit", "last_run"} (read strictly).
  due(vault)   the server runs backup() by itself when this is true: once a day to the remembered target (decision 0011).
  days_since(vault), note(vault)   for /status and the Disk window (never raise).
"""
import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import grouping
from . import paths
from . import vaultlib

# /XF: lock files (held by this very backup) and half-written temp files are not history; a restored lock would block sweeps
FLAGS = ("/E", "/COPY:DAT", "/DCOPY:T", "/R:1", "/W:1", "/NP", "/NJH", "/NFL", "/NDL", "/XF", "*.lock", "*.tmp")
FORBIDDEN = ("/MIR", "/PURGE", "/MOV", "/MOVE")  # these delete or move files: never used
HOW = "python isaya.py vault backup --target <drive>"
SOURCES = (("store",),)  # vault sub-folders; same place in the target
EVERY_HOURS, RETRY_HOURS = 24, 6  # the server's own backup: once a day; after a failed try, again 6 hours later


def state_path(vault):
    """Where the backup state file is kept (inside the store, so a backup carries it along)."""
    return os.path.join(os.fspath(vault), "store", "meta", "backup.json")


def read_state(vault):
    """backup.json, or None if there is none. Raises when it is unreadable or has an unexpected shape."""
    d = vaultlib.read_json_strict(state_path(vault), None)
    if d is None:
        return None
    if not (isinstance(d, dict) and isinstance(d.get("target"), str)
            and all(d.get(k) is None or isinstance(d[k], str) for k in ("last_ok", "last_run"))
            and (d.get("last_exit") is None or type(d["last_exit"]) is int)):
        raise ValueError("backup.json has an unexpected shape")
    return d


def write_state(vault, st):
    """Write backup.json whole and atomically; only the five known keys are kept."""
    st = {"version": 1, "target": st["target"], "last_ok": st.get("last_ok"), "last_exit": st.get("last_exit"),
          "last_run": st.get("last_run")}
    vaultlib.write_atomic(state_path(vault), json.dumps(st, indent=1, sort_keys=True) + "\n")


def check_target(target, vault, app=paths.APP, env=None):
    """Why this backup folder is refused (one sentence), or None if it is fine."""
    try:
        env = os.environ if env is None else env
        t = Path(target)
        if not t.is_absolute():
            return f"the backup target must be a full path such as E:\\iSaya-backup (got {target})"
        r = t.resolve()
        if paths.is_inside(r, vault) or paths.is_inside(vault, r):
            return f"the backup target may not be inside the vault or contain it ({Path(vault).resolve()})"
        if paths.is_inside(r, app):
            return f"the backup target may not be inside the app folder ({Path(app).resolve()})"
        for name, home in (("Claude Code's folder", paths.resolve(env, app)[2]), ("the Claude app's folder", paths.claude_app(env))):
            if home and paths.is_inside(r, home):  # harness data is never written
                return f"the backup target may not be inside {name} ({Path(home).resolve()})"
        for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            if env.get(var) and paths.is_inside(r, env[var]):
                return f"the backup target may not be under OneDrive ({env[var]})"
        if any(part.lower().startswith("onedrive") for part in r.parts):
            return f"the backup target may not be under OneDrive ({r})"
        return None
    except Exception as e:
        return f"the backup target could not be checked ({e})"


def command(robocopy, vault, target, sub=("store",)):
    """The robocopy command line (a list: Python quotes the paths) for one vault sub-folder, e.g. ("store",)."""
    src = os.path.join(os.fspath(Path(vault).resolve()), *sub)
    dst = os.path.join(os.fspath(Path(target).resolve()), *sub)
    return [robocopy, src, dst, *FLAGS]


def succeeded(code):
    """robocopy: 0-7 = success (bit 1 copied, 2 extra, 4 mismatched); 8 and up = some copies failed."""
    return isinstance(code, int) and 0 <= code <= 7


def _iso(now):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))


def _decode(raw):
    for enc in ("oem", "utf-8"):  # robocopy writes in the console's OEM code page
        try:
            return raw.decode(enc, "replace")
        except LookupError:
            continue
    return raw.decode("latin-1")


def _keep_alive(vault, names, stop):
    """Touch our lock files while robocopy runs, so a long backup never looks stale to a sweep."""
    while not stop.wait(60):
        for n in names:
            vaultlib.touch(vaultlib.lock_path(vault, n))


def backup(vault, target=None, now=None, run=subprocess.run, which=shutil.which):
    """Copy store\\ to the same place in <target>. Returns (exit code for the CLI, lines to print). Never deletes anything."""
    now = time.time() if now is None else now
    try:
        st = read_state(vault)
    except Exception as e:
        return 1, [f"Stopped, nothing written: backup.json unreadable ({e.__class__.__name__}: {e}); fix or remove {state_path(vault)}"]
    target = target or (st or {}).get("target")
    if not target:
        return 1, ["No backup target yet. Pick a folder on another drive (ideally an encrypted external one), for example:",
                   "  python isaya.py vault backup --target E:\\iSaya-backup",
                   "It is remembered, so later a plain `python isaya.py vault backup` is enough."]
    why = check_target(target, vault)
    if why:
        return 1, [f"Refused: {why}. Nothing copied."]
    robocopy = which("robocopy")
    if not robocopy:
        return 1, ["robocopy was not found (it comes with Windows). Nothing copied."]
    cmds = [command(robocopy, vault, target, sub) for sub in SOURCES]
    for cmd in cmds:
        assert not set(cmd) & set(FORBIDDEN)
    procs = []
    with vaultlib.lock(vault, "copier") as c:
        if not c:
            return 1, ["A vault sweep is running right now; try again in a minute. Nothing copied."]
        stop = threading.Event()
        threading.Thread(target=_keep_alive, args=(vault, ("copier",), stop), daemon=True).start()
        try:
            for cmd in cmds:  # every folder is tried, even after a failure
                procs.append(run(cmd, capture_output=True, stdin=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        finally:
            stop.set()
    codes = [p.returncode for p in procs]
    ok = all(succeeded(c) for c in codes)
    worst = max(codes, key=lambda c: c if isinstance(c, int) else 99)
    st = {**(st or {}), "target": str(Path(target).resolve()), "last_run": _iso(now), "last_exit": worst}
    if ok:
        st["last_ok"] = _iso(now)
    write_state(vault, st)
    out = []
    for cmd, proc in zip(cmds, procs):
        code = proc.returncode
        if succeeded(code):
            out.append(f"Backup OK (robocopy exit {code}): {cmd[1]} -> {cmd[2]}. Files deleted from the vault stay in the backup.")
        else:
            out.append(f"Backup FAILED (robocopy exit {code}): some files were not copied to {cmd[2]}. The last good backup stays as it was.")
            tail = [ln.rstrip() for ln in _decode(proc.stdout or b"").splitlines() + _decode(proc.stderr or b"").splitlines() if ln.strip()]
            out += [f"  {ln}" for ln in tail[-8:]]
    return (0 if ok else 1), out


def _ts(s):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def due(vault, now=None, every=EVERY_HOURS, retry=RETRY_HOURS):
    """True when the server should run a backup by itself (decision 0011): a target was chosen before, the last good
    backup is older than `every` hours (or there is none), and no attempt ran in the last `retry` hours (so a
    failing target, such as an unplugged drive, is not hammered every round). Never raises; an unreadable
    backup.json means no (the CLI says why)."""
    try:
        st = read_state(vault)
    except Exception:
        return False
    if not st or not st.get("target"):
        return False  # the first target is always the user's choice
    now = time.time() if now is None else now
    ok, run = _ts(st.get("last_ok")), _ts(st.get("last_run"))
    if ok is not None and now - ok < every * 3600:
        return False
    return run is None or now - run >= retry * 3600


def days_since(vault, now=None):
    """Whole days since the last successful backup, or None (never, vault off or backup.json unreadable)."""
    try:
        st = read_state(vault) if vault else None
        if not st or not st.get("last_ok"):
            return None
        t = datetime.strptime(st["last_ok"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        return max(0, int(((time.time() if now is None else now) - t) // 86400))
    except Exception:
        return None


def gone_count(vault):
    """Sessions the vault keeps although the harness deleted them (gone_from_harness set)."""
    try:
        return sum(1 for m in grouping.harness_metas(vault).values() if m.get("gone_from_harness"))
    except Exception:
        return 0


def note(vault, now=None):
    """The Disk window's note for the vault row."""
    d = days_since(vault, now)
    parts = ["Your session history (store\\ = raw copies + metadata)."]
    try:
        read_state(vault)
        parts.append(f"Never backed up ({HOW})." if d is None else f"Last backup {d} day{'' if d == 1 else 's'} ago.")
    except Exception:
        parts.append("Backup state unreadable (store\\meta\\backup.json); run the backup again after fixing or removing it.")
    n = gone_count(vault)
    if n:
        parts.append(f"{n} session{'' if n == 1 else 's'} kept after the harness deleted them.")
    return " ".join(parts)
