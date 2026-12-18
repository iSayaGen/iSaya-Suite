r"""Claude Code adapter, vault part: copy every Claude Code transcript into the vault's store\ and keep it.

The one rule: raw files are copied byte for byte; everything else (harness.json) is derived and rebuildable.
Claude's own folders are only read: opened "rb", listed and stat-ed; never renamed, touched or deleted.

  sweep(claude_dir, app_dir, vault, only_session=None, now=None) -> report
    projects\<pf>\<id>.jsonl          -> store\raw\claude-code\<id>\<id>.jsonl
    projects\<pf>\<id>\<rest>.jsonl   -> store\raw\claude-code\<id>\<rest>.jsonl   (subagents\...)
    the same <id> in a second project folder -> <id>.dup-<hash8>.jsonl and dup-<hash8>\<rest>
    projects\<pf>\memory\             -> store\raw\claude-code\_memory\<pf>\<date>\   (only when it changed)
    store\meta\sessions\claude-code\<id>.harness.json   where it came from, cwd, times, title, sidebar group, gone date
    store\meta\copier-log.jsonl       one line per run (the report)
Ids in store\meta\tombstones.json (the user's Forget list) are never copied again.
"""
import hashlib
import json
import os
import shutil
import sys
import time
import uuid
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent))
import sidebar  # noqa: E402  the desktop app's sidebar groups (read-only)
from isaya_terminal import vaultlib  # noqa: E402  core: long paths, atomic writes, lock, guarded copy
from isaya_terminal.events import SAFE_ID  # noqa: E402  core: an id from a hook payload is joined into paths
from isaya_terminal.vaultlib import lp, plain  # noqa: E402

HARNESS = "claude-code"
RESERVED = {"memory", "_memory"}  # folder names that are not sessions
STATUSES = ("copied", "skipped", "versioned")


def _iso(now):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))


def _hash8(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


# ---------- finding the sources ----------
def discover(projects, only=None, errors=None):
    """{session id: {project folder: [(rest parts or None for the main file, long path)]}}.
    Raises OSError when the projects folder itself cannot be listed (then nothing may be marked gone)."""
    root = lp(projects)
    with os.scandir(root) as it:
        pfs = sorted(e.name for e in it if e.is_dir())
    out = {}
    for pf in pfs:
        base = os.path.join(root, pf)
        if only is None:
            _walk(base, base, pf, out, errors)
            continue
        main = os.path.join(base, only + ".jsonl")
        if os.path.isfile(main):
            out.setdefault(only, {}).setdefault(pf, []).append((None, main))
        if os.path.isdir(os.path.join(base, only)):
            _walk(base, os.path.join(base, only), pf, out, errors)
    return out


def _walk(base, start, pf, out, errors):
    def onerror(e):
        if errors is not None:
            errors.append(f"{pf}: listing failed ({e.__class__.__name__})")
    for dirpath, dirs, files in os.walk(start, onerror=onerror):
        rel = dirpath[len(base):].strip("\\/")
        parts = rel.split(os.sep) if rel else []
        if not parts:
            files = [f for f in files if f.endswith(".jsonl")]
            dirs[:] = sorted(d for d in dirs if d not in RESERVED)
        else:
            dirs.sort()
        for name in sorted(files):
            if not name.endswith(".jsonl"):
                continue
            sid, rest = (name[:-6], None) if not parts else (parts[0], tuple(parts[1:]) + (name,))
            if sid and sid not in RESERVED:
                out.setdefault(sid, {}).setdefault(pf, []).append((rest, os.path.join(dirpath, name)))


def dest(sess_raw, sid, pf, primary, rest):
    """Where one source file goes inside store\\raw\\claude-code\\<id>\\."""
    if pf == primary:
        return os.path.join(sess_raw, sid + ".jsonl") if rest is None else os.path.join(sess_raw, *rest)
    h = _hash8(pf)
    return os.path.join(sess_raw, f"{sid}.dup-{h}.jsonl") if rest is None else os.path.join(sess_raw, f"dup-{h}", *rest)


# ---------- derived facts (read-only, fail-soft) ----------
def transcript_info(path):
    """cwd + first timestamp (first 50 lines), last timestamp, last custom title. Missing parts are None."""
    info = {"cwd": None, "first_ts": None, "last_ts": None, "title": None}
    tss, titles = deque(maxlen=4), deque(maxlen=4)
    try:
        with open(lp(path), "rb") as f:
            for i, line in enumerate(f):
                if i < 50 and (info["cwd"] is None or info["first_ts"] is None):
                    d = _json(line)
                    if info["cwd"] is None and isinstance(d.get("cwd"), str):
                        info["cwd"] = d["cwd"]
                    if info["first_ts"] is None and isinstance(d.get("timestamp"), str):
                        info["first_ts"] = d["timestamp"]
                if b'"timestamp"' in line:
                    tss.append(line)
                if b'"custom-title"' in line:
                    titles.append(line)
    except OSError:
        return info
    for line in reversed(tss):  # the very last line may be half-written
        ts = _json(line).get("timestamp")
        if isinstance(ts, str):
            info["last_ts"] = ts
            break
    for line in reversed(titles):
        d = _json(line)
        if d.get("type") == "custom-title" and isinstance(d.get("customTitle"), str) and d["customTitle"]:
            info["title"] = d["customTitle"]
            break
    return info


def _json(line):
    try:
        d = json.loads(line)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def desktop_index(app_dir):
    """{cliSessionId: (title, isArchived)} from the desktop app's claude-code-sessions\\*\\*\\local_*.json."""
    out = {}
    if not app_dir:
        return out
    try:
        files = sorted(Path(app_dir).glob("claude-code-sessions/*/*/local_*.json"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return out
    for f in files:  # newest last, so it wins
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        sid = d.get("cliSessionId") if isinstance(d, dict) else None
        if isinstance(sid, str) and sid:
            title = d.get("title") if isinstance(d.get("title"), str) and d.get("title") else None
            arch = d.get("isArchived")
            out[sid] = (title, arch if isinstance(arch, bool) else None)
    return out


# ---------- the sweep ----------
def sweep(claude_dir, app_dir, vault, only_session=None, now=None):
    """Copy Claude Code's transcripts into vault\\store. Returns the report (also appended to copier-log.jsonl)."""
    t0 = time.monotonic()
    now = time.time() if now is None else now
    rep = {"harness": HARNESS, "mode": "full" if only_session is None else "single", "ts": _iso(now),
           "seen": 0, "copied": 0, "skipped": 0, "versioned": 0, "gone": 0, "back": 0, "memory_snapshots": 0,
           "errors": [], "locked": False, "seconds": 0.0}
    store = os.path.join(os.fspath(vault), "store")
    if not os.path.isdir(lp(store)):
        rep["errors"].append("vault store folder missing; nothing written")
        return _finish(rep, t0, None)
    meta = os.path.join(store, "meta")
    if only_session is not None and (not SAFE_ID.fullmatch(str(only_session)) or only_session in RESERVED):
        rep["errors"].append("invalid session id; nothing copied")
        return _finish(rep, t0, meta)
    with vaultlib.lock(vault, "copier") as held:
        if held:
            try:
                _run(rep, claude_dir, app_dir, vault, store, meta, only_session, now)
            except Exception as e:  # always a report + log line, also from the detached Stop-hook run
                rep["errors"].append(f"sweep failed ({e.__class__.__name__})")
        else:
            rep["locked"] = True
    return _finish(rep, t0, meta)


def _finish(rep, t0, meta):
    rep["seconds"] = round(time.monotonic() - t0, 3)
    if meta is not None:
        try:
            os.makedirs(lp(meta), exist_ok=True)
            with open(lp(os.path.join(meta, "copier-log.jsonl")), "a", encoding="utf-8") as f:
                f.write(json.dumps(rep) + "\n")
        except OSError as e:
            rep["errors"].append(f"copier-log.jsonl: {e.__class__.__name__}")
    return rep


def read_tombstones(meta):
    """Forgotten Claude Code ids. Raises when tombstones.json is unreadable or malformed (the sweep must stop)."""
    data = vaultlib.read_json_strict(os.path.join(meta, "tombstones.json"), {"version": 1, "forgotten": []})
    if not isinstance(data, dict) or not isinstance(data.get("forgotten"), list):
        raise ValueError("tombstones.json has an unexpected shape")
    out = set()
    for e in data["forgotten"]:
        if not isinstance(e, dict) or not isinstance(e.get("id"), str):
            raise ValueError("tombstones.json has an unexpected entry")
        if e.get("harness") == HARNESS:
            out.add(e["id"])
    return out


def _run(rep, claude_dir, app_dir, vault, store, meta, only, now):
    try:
        forgotten = read_tombstones(meta)
    except Exception as e:
        rep["errors"].append(f"tombstones.json unreadable ({e.__class__.__name__}); sweep stopped")
        return
    projects = os.path.join(os.fspath(claude_dir), "projects")
    try:
        found = discover(projects, only, rep["errors"])
    except OSError as e:
        rep["errors"].append(f"projects folder unreadable ({e.__class__.__name__}); nothing copied or marked gone")
        return
    raw, smeta = os.path.join(store, "raw", HARNESS), os.path.join(meta, "sessions", HARNESS)
    groups, desk = sidebar.read_groups(app_dir), desktop_index(app_dir)
    lockfile = vaultlib.lock_path(vault, "copier")
    for sid in sorted(found):
        if sid not in forgotten:
            _session(rep, sid, found[sid], raw, smeta, groups.get(sid), desk.get(sid), now)
            vaultlib.touch(lockfile)  # a long first sweep must not look stale
    if only is None:
        _mark_gone(rep, set(found), forgotten, smeta, now)
        _memory(rep, projects, raw, now)


def _session(rep, sid, srcs, raw, smeta, group, desk, now):
    """Copy one session's files, then write its harness.json if anything in it changed."""
    mpath = os.path.join(smeta, sid + ".harness.json")
    try:
        old = vaultlib.read_json_strict(mpath, None)
        if old is not None and not isinstance(old, dict):
            raise ValueError("not an object")
    except Exception as e:
        rep["errors"].append(f"{sid}.harness.json unreadable ({e.__class__.__name__})")
        if len(srcs) > 1:  # which folder keeps the plain name is unknown: do not guess
            rep["errors"].append(f"{sid}: in several project folders; skipped")
            return
        old = False  # copy the raw files, but never overwrite the unreadable meta
    rec = old.get("primary_projfolder") if old else None
    primary = rec if isinstance(rec, str) and rec else sorted(srcs)[0]
    sess_raw = os.path.join(raw, sid)
    changed, sources, mains = False, [], []
    for pf in sorted(srcs):
        for rest, path in srcs[pf]:
            rep["seen"] += 1
            target = dest(sess_raw, sid, pf, primary, rest)
            try:
                st = os.stat(path)
                status = vaultlib.copy_guarded(path, target, now)
            except OSError as e:
                rep["errors"].append(f"{pf}/{'/'.join(rest) if rest else sid + '.jsonl'}: {e.__class__.__name__}")
                continue
            rep[status] += 1
            changed |= status != "skipped"
            sources.append({"path": plain(path), "projfolder": pf, "size": st.st_size, "mtime": round(st.st_mtime, 3)})
            if rest is None:
                mains.append((pf != primary, target))
    if old is False:
        return
    files = _files(raw, sess_raw)
    if not files:
        return
    old = old or {}
    main = sorted(mains)[0][1] if mains else None
    fresh = changed or not old
    info = transcript_info(main) if fresh and main else {k: old.get(k) for k in ("cwd", "first_ts", "last_ts")}
    if desk and desk[0]:
        title, tsrc = desk[0], "desktop"
    elif fresh or old.get("title_source") == "desktop":  # new bytes, or the desktop title went away
        title = info["title"] if "title" in info else (transcript_info(main)["title"] if main else None)
        tsrc = "transcript" if title else None
    else:
        title, tsrc = old.get("title"), old.get("title_source")
    if old.get("gone_from_harness"):
        rep["back"] += 1
    new = {"harness": HARNESS, "id": sid, "sources": sorted(sources, key=lambda s: s["path"]),
           "primary_projfolder": primary, "cwd": info.get("cwd"), "first_ts": info.get("first_ts"),
           "last_ts": info.get("last_ts"), "title": title, "title_source": tsrc, "harness_group": group,
           "desktop_archived": desk[1] if desk else None, "files": files,
           "bytes": sum(os.path.getsize(lp(os.path.join(raw, *f.split("/")[1:]))) for f in files),
           "first_copied": old.get("first_copied") or _iso(now),
           "last_copied": _iso(now) if changed or not old.get("last_copied") else old["last_copied"],
           "gone_from_harness": None}
    _write_meta(rep, mpath, old, new)


def _files(raw, sess_raw):
    r"""Every file in this session's raw folder, as "claude-code/<id>/..." (relative to store\raw, "/" separators)."""
    out = []
    if not os.path.isdir(lp(sess_raw)):
        return out
    base = lp(raw)
    for dirpath, dirs, names in os.walk(lp(sess_raw)):
        dirs.sort()
        rel = dirpath[len(base):].strip("\\/").replace(os.sep, "/")
        out += [f"{HARNESS}/{rel}/{n}" for n in sorted(names) if not n.endswith(".tmp")]
    return sorted(out)


def _write_meta(rep, mpath, old, new):
    if new == old:
        return
    try:
        vaultlib.write_atomic(mpath, json.dumps(new, indent=1, sort_keys=True) + "\n")
    except OSError as e:
        rep["errors"].append(f"{os.path.basename(mpath)}: {e.__class__.__name__}")


def _mark_gone(rep, found, forgotten, smeta, now):
    """Sessions with a harness.json whose sources all vanished: gone_from_harness = today (first date kept)."""
    try:
        names = sorted(n for n in os.listdir(lp(smeta)) if n.endswith(".harness.json"))
    except FileNotFoundError:
        return
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    for name in names:
        sid = name[:-len(".harness.json")]
        if sid in found or sid in forgotten:
            continue
        mpath = os.path.join(smeta, name)
        try:
            old = vaultlib.read_json_strict(mpath, None)
            if not isinstance(old, dict):
                raise ValueError("not an object")
        except Exception as e:
            rep["errors"].append(f"{name} unreadable ({e.__class__.__name__})")
            continue
        if old.get("gone_from_harness"):
            continue
        paths = [s["path"] for s in old.get("sources") or [] if isinstance(s, dict) and isinstance(s.get("path"), str)]
        if any(os.path.exists(lp(p)) for p in paths):
            continue  # still there, just not found this time: never guess "gone"
        _write_meta(rep, mpath, old, {**old, "gone_from_harness": today})
        rep["gone"] += 1


# ---------- memory snapshots ----------
def tree_sig(folder):
    """[(relative path, sha256)] of every file under folder, sorted: equal lists = equal contents."""
    out, base = [], lp(folder)
    for dirpath, dirs, names in os.walk(base):
        dirs.sort()
        rel = dirpath[len(base):].strip("\\/")
        for n in sorted(names):
            h = hashlib.sha256()
            with open(os.path.join(dirpath, n), "rb") as f:
                for chunk in iter(lambda: f.read(vaultlib.CHUNK), b""):
                    h.update(chunk)
            out.append(("/".join([*rel.split(os.sep), n]) if rel else n, h.hexdigest()))
    return sorted(out)


def _memory(rep, projects, raw, now):
    root = lp(projects)
    try:
        pfs = sorted(e.name for e in os.scandir(root) if e.is_dir())
    except OSError:
        return
    for pf in pfs:
        src = os.path.join(root, pf, "memory")
        if not os.path.isdir(src):
            continue
        snaps, tmp = os.path.join(raw, "_memory", pf), None
        try:
            sig = tree_sig(src)
            if not sig:
                continue
            have = sorted(n for n in os.listdir(lp(snaps)) if not n.startswith(".")) if os.path.isdir(lp(snaps)) else []
            if have and tree_sig(os.path.join(snaps, have[-1])) == sig:
                continue
            name = time.strftime("%Y-%m-%d", time.localtime(now))
            if os.path.exists(lp(os.path.join(snaps, name))):
                name = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now))
            final, n = os.path.join(snaps, name), 2
            while os.path.exists(lp(final)):
                final, n = os.path.join(snaps, f"{name}-{n}"), n + 1
            tmp = lp(os.path.join(snaps, f".{name}.{uuid.uuid4().hex[:8]}.tmp"))
            for rel, _ in sig:  # build aside, then rename: a half snapshot never counts as the newest
                target = os.path.join(tmp, *rel.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(os.path.join(src, *rel.split("/")), target)
            os.rename(tmp, lp(final))
            tmp = None
            rep["memory_snapshots"] += 1
        except OSError as e:
            rep["errors"].append(f"memory {pf}: {e.__class__.__name__}")
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)
