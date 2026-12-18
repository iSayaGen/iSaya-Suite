"""Token usage read from Claude Code's transcripts: the live ones (~/.claude/projects) and the vault's copies.

Two things for the dashboard, both free (no tokens, no API calls):
- cache(): per session, how full its context is and whether the prompt cache is still warm (live transcripts only).
  A cold cache means the next message re-reads the whole context at full price.
- board(days, vault): how many tokens each session and skill has used, ever or in the last `days` days.

Counting rules (docs/decisions/0012):
- A reply is counted once, by its message id. Claude Code writes one reply as several lines that repeat its usage, and
  copies of it exist in forked sessions, the vault and older versions. Context that is sent again is part of the NEW
  reply's own numbers, so it counts every time it is sent.
- "All tokens" = new input + cache writes + cached re-reads + output, also of the advisor calls a reply made (they are
  listed apart in its usage and are not part of its main numbers).
- Helper agents count for their parent session, and for the skill the parent had running when they started.
- A skill runs until the next typed prompt; a build skill (a list the user sets) until another build skill starts.

Files are read incrementally, and what was found is kept in a cache file, so an unchanged file is not read again,
also after a restart. The cache is disposable: delete it and it is rebuilt. Claude's folders and the vault are only read.
"""
import calendar
import json
import os
import threading
import time
from pathlib import Path

from isaya_terminal import paths
import vault_copy
from isaya_terminal.vaultlib import lp

PROJECTS = paths.CLAUDE / "projects"
CACHE_FILE = paths.CACHE / "usage-cache.json"
# Raise when what is stored per file changes, or any rule applied while reading (_is_prompt, _skills_in, BUILTIN, the
# reply key or the advisor sums in _line): unchanged files are never read again, so only a new version rebuilds the cache.
CACHE_VERSION = 2
TTL = {"1h": 3600, "5m": 300}
REMAP = {}  # session id -> real project folder (server.py fills it from local.json "session_cwd")
BUILTIN = {"add-dir", "advisor", "agents", "clear", "compact", "config", "context", "cost", "effort", "exit", "export",
           "fast", "help", "hooks", "login", "logout", "mcp", "memory", "model", "permissions", "plugin", "reload-plugins",
           "reload-skills", "rename", "resume", "rewind", "status", "tasks", "theme", "usage"}  # commands, not skills
_lock = threading.Lock()  # guards _files (held briefly, never while a transcript is read)
_scan = threading.Lock()  # one full scan at a time
_files = {}  # path -> what was found in that transcript
_state = {"loaded": False, "built": False, "dirty": False, "saved": 0.0, "forgotten": set()}


def _ts(s):
    """ISO time from a transcript line (UTC, '2026-10-27T10:00:00.123Z') -> unix seconds."""
    try:
        frac = float(s[19:23]) if s[19:20] == "." else 0.0
        return calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) + frac
    except Exception:
        return 0.0


def _command(content):
    """The /command a user line starts ("" if it is not one)."""
    if not isinstance(content, str) or "<command-name>" not in content:
        return ""
    name = content.split("<command-name>", 1)[1].split("</command-name>", 1)[0].strip().lstrip("/")
    return name.split(":")[-1]


def _is_prompt(rec):
    """A prompt the user typed: it ends the previous turn. Tool results, background notices, compaction summaries,
    built-in commands and the app's own messages do not."""
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isCompactSummary"):
        return False
    kind = (rec.get("origin") or {}).get("kind")
    if kind not in (None, "human"):
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        if _command(content) in BUILTIN:
            return False
        return not (kind is None and content.startswith(("<local-command-", "<system-reminder>")))
    return isinstance(content, list) and not any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content)


def _skills_in(rec):
    """Skills a line starts: the Skill tool, or a /command the user typed."""
    content = (rec.get("message") or {}).get("content")
    out = []
    if isinstance(content, list):
        for c in content:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill":
                out.append(str((c.get("input") or {}).get("skill", "")).split(":")[-1])
    elif _is_prompt(rec):
        out.append(_command(content))
    return [s for s in out if s and s not in BUILTIN]


# ---------- reading one transcript ----------
def _new(sid, helper):
    return {"sid": sid, "helper": helper, "size": 0, "mtime": 0, "pos": 0, "cwd": {}, "start": 0,
            "recs": {},    # message id -> [time, session id, new input, cache write, cache read, output]
            "events": [],  # [time, session id, "" (a typed prompt) or the skill that starts]
            "ttl": "5m", "last": 0, "ctx": 0, "model": ""}


def _read(path, st):
    """The new complete lines of `path`, added to a copy of its state (so readers never see a half-updated one)."""
    st = {**st, "cwd": dict(st["cwd"]), "recs": dict(st["recs"]), "events": list(st["events"])}
    with open(lp(path), "rb") as f:
        f.seek(st["pos"])
        data = f.read()
    cut = data.rfind(b"\n") + 1  # complete lines only
    st["pos"] += cut
    for raw in data[:cut].split(b"\n"):
        if b'"usage"' not in raw and b'"user"' not in raw and b'"Skill"' not in raw:
            continue
        try:
            _line(json.loads(raw), st)
        except Exception:
            continue  # one odd line never stops the count
    return st


TOKENS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def _line(rec, st):
    sid = rec.get("sessionId") or st["sid"]  # copied history keeps the id of the session it happened in
    ts = _ts(rec.get("timestamp") or "")
    if ts and not st["start"]:
        st["start"] = ts
    if rec.get("cwd") and sid not in st["cwd"]:
        st["cwd"][sid] = rec["cwd"]
    if not st["helper"] and _is_prompt(rec):
        st["events"].append([ts, sid, ""])
    st["events"] += [[ts, sid, s] for s in _skills_in(rec)]
    msg = rec.get("message") or {}
    u = msg.get("usage")
    if rec.get("type") != "assistant" or not u:
        return
    row = [int(u.get(k) or 0) for k in TOKENS]
    context = sum(row[:3])  # this reply's own prompt: how full the session is
    for call in u.get("iterations") or []:
        if call.get("type") == "advisor_message":  # a second model read the conversation: billed, but not in the numbers above
            row = [a + int(call.get(k) or 0) for a, k in zip(row, TOKENS)]
    if not any(row):
        return  # the harness's own "synthetic" messages
    key = str(msg.get("id") or rec.get("requestId") or rec.get("uuid") or f"{sid}:{ts}")
    old = st["recs"].get(key)
    if old:  # another line of the same reply
        ts, row = max(ts, old[0]), [max(a, b) for a, b in zip(row, old[2:])]
    st["recs"][key] = [ts, sid, *row]
    cc = u.get("cache_creation") or {}
    if cc.get("ephemeral_1h_input_tokens"):
        st["ttl"] = "1h"
    elif cc.get("ephemeral_5m_input_tokens"):
        st["ttl"] = "5m"
    st.update(last=ts, ctx=context, model=msg.get("model", st["model"]))


def _update(path, sid, helper):
    """Read what is new in one file. An unchanged file (same size and time) is not opened."""
    try:
        info = os.stat(lp(path))
    except OSError:
        return
    key = str(path)
    st = _files.get(key)
    if st and st["size"] == info.st_size and st["mtime"] == info.st_mtime_ns:
        return
    if st is None or info.st_size < st["pos"]:  # new, or rewritten: from the start
        st = _new(sid, helper)
    try:
        st = _read(path, st)
    except OSError:
        return
    st.update(size=info.st_size, mtime=info.st_mtime_ns)
    with _lock:
        _files[key] = st
        _state["dirty"] = True


# ---------- finding the files ----------
def _jsonl(folder):
    """(path, parts below `folder`) of every transcript under it."""
    base = lp(folder)
    for dirpath, _, names in os.walk(base):
        rel = Path(dirpath[len(base):].strip("\\/"))
        for n in names:
            if n.endswith(".jsonl"):
                yield os.path.join(str(folder), str(rel / n)), (rel / n).parts


def _scan_live(helpers):
    """Claude's own transcripts: <project>\\<session>.jsonl, and <project>\\<session>\\...\\*.jsonl for helpers."""
    for path in PROJECTS.glob("*/*.jsonl"):
        _update(path, path.stem, False)
    if helpers:
        for folder in PROJECTS.glob("*/*"):
            if folder.name != "memory" and folder.is_dir():
                for path, _ in _jsonl(folder):
                    _update(path, folder.name, True)


def _scan_vault(vault):
    """The vault's copies: they keep what Claude has deleted. A copy whose live file already gave at least as many
    bytes is skipped (it is the start of that file), so the same history is not stored twice."""
    store = os.path.join(os.fspath(vault), "store")
    try:
        _state["forgotten"] = vault_copy.read_tombstones(os.path.join(store, "meta"))
    except Exception:
        return  # the Forget list cannot be read: never count what the user may have removed
    live = {}  # (session id, parts below it) -> bytes read from a live file
    for key, st in list(_files.items()):
        p = Path(key)
        if p.is_relative_to(PROJECTS):
            parts = p.relative_to(PROJECTS).parts[1:]
            live[(st["sid"], parts[1:] if st["helper"] else parts)] = st["pos"]
    for path, parts in _jsonl(os.path.join(store, "raw", vault_copy.HARNESS)):
        if len(parts) < 2 or parts[0] in vault_copy.RESERVED or parts[0] in _state["forgotten"]:
            continue
        sid, rest = parts[0], parts[1:]
        try:
            if os.path.getsize(lp(path)) <= live.get((sid, rest), -1):
                continue
        except OSError:
            continue
        _update(path, sid, len(rest) > 1)


# ---------- the cache file ----------
def _load():
    if _state["loaded"]:
        return
    with _lock:
        if _state["loaded"]:
            return
        try:
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            if data["version"] == CACHE_VERSION:
                for key, st in data["files"].items():
                    if set(st) == set(_new("", False)):
                        _files.setdefault(key, st)
        except Exception:
            pass  # no cache, or one that makes no sense: everything is read again
        _state["loaded"] = True


def _save():
    with _lock:
        if not _state["dirty"]:
            return
        keep = {k: v for k, v in _files.items() if v["sid"] not in _state["forgotten"]}
        _state.update(dirty=False, saved=time.time())
        try:
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = CACHE_FILE.with_name(f"{CACHE_FILE.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"version": CACHE_VERSION, "files": keep}, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, CACHE_FILE)
        except OSError:
            _state["dirty"] = True  # tried again after the next change


def refresh(vault=None):
    """Read everything new: live transcripts with their helpers, and the vault's copies when there is a vault."""
    _load()
    with _scan:
        _scan_live(helpers=True)
        if vault:
            _scan_vault(vault)
        _state["built"] = True
    _save()


def cache():
    """session id -> context size, cache lifetime and how long until it goes cold (seconds, <= 0 = cold)."""
    _load()
    _scan_live(helpers=False)  # polled often: only the main transcripts, and it never waits for a full scan
    if time.time() - _state["saved"] > 300:
        _save()
    now = time.time()
    return {st["sid"]: {"ctx": st["ctx"], "ttl": st["ttl"], "model": st["model"], "last": st["last"],
                        "left": TTL[st["ttl"]] - (now - st["last"])}
            for key, st in list(_files.items()) if not st["helper"] and st["last"] and Path(key).is_relative_to(PROJECTS)}


# ---------- adding up ----------
def _timelines(files):
    """session id -> its typed prompts and skill starts in time order (copies of the same line count once)."""
    seen = {}
    for st in files:
        if not st["helper"]:
            for ts, sid, name in st["events"]:
                seen.setdefault(sid, set()).add((ts, name))
    return {sid: sorted(events, key=lambda e: (e[0], e[1] != "")) for sid, events in seen.items()}  # prompt before skill


def _running(events, at, build_skills):
    """The skills running at time `at`: those started since the last typed prompt, plus the build skill last started."""
    turn, build = set(), None
    for ts, name in events:
        if ts > at:
            break
        if not name:
            turn = set()
        else:
            turn.add(name)
            if name in build_skills:
                build = name
    return turn | ({build} if build else set())


def _add(table, key, row, share=1.0):
    acc = table.setdefault(key, [0.0] * 6)  # new input, cache write, cache read, output, replies, by helpers
    for i, v in enumerate(row):
        acc[i] += v * share


def _rows(table, extra=lambda key: {}):
    out = []
    for key, r in table.items():
        new, write, read, output, calls, helpers = (round(v) for v in r)
        out.append({"key": key, "new": new, "write": write, "read": read, "out": output, "calls": calls,
                    "total": new + write + read + output, "helpers": helpers, **extra(key)})
    return sorted(out, key=lambda x: -x["total"])


def board(days=7, vault=None, build_skills=()):
    """Tokens per session and skill over the last `days` days (today counts as day 1); 0 = all time.
    `first` is the oldest day there is any usage for. ready=False while the first full read runs (ask again)."""
    if not _state["built"] and _scan.locked():
        return {"days": days, "ready": False, "first": "", "sessions": [], "skills": []}
    refresh(vault)
    with _lock:
        files = list(_files.values())
    forgotten, build_skills = _state["forgotten"], set(build_skills)
    replies, cwd, ended = {}, {}, {}  # message id -> (time, session, tokens, the helper file it is from or None)
    for st in files:
        if not st["helper"]:
            ended[st["sid"]] = max(ended.get(st["sid"], 0), st["last"])
    # A resumed or forked session can repeat a reply under its own id: it belongs to the session that stopped first.
    rank = lambda sid, row: (-sum(row), ended.get(sid, 0), sid)  # noqa: E731
    for st in files:
        for sid, folder in st["cwd"].items():
            cwd.setdefault(sid, folder)
        for key, (ts, sid, *row) in st["recs"].items():
            old = replies.get(key)
            if old is None or rank(sid, row) < rank(old[1], old[2]):
                replies[key] = (ts, sid, row, st if st["helper"] else None)
    lines = _timelines(files)
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - (days - 1) * 86400)) if days else ""
    sessions, skills, first, helper_skills = {}, {}, "", {}
    for ts, sid, row, helper in replies.values():
        if sid in forgotten:
            continue
        day = time.strftime("%Y-%m-%d", time.localtime(ts))
        first = min(first or day, day)
        if day < since:
            continue
        full = [*row, 1, sum(row) if helper else 0]
        _add(sessions, sid, full)
        if helper is None:
            used = _running(lines.get(sid, []), ts, build_skills)
        else:  # what the parent was running when this helper started, plus the helper's own skills
            used = helper_skills.get(id(helper))
            if used is None:
                used = helper_skills[id(helper)] = (_running(lines.get(sid, []), helper["start"], build_skills)
                                                    | {name for _, _, name in helper["events"] if name})
        for name in used:  # several skills at once split the tokens, so the skills never add up to more than was used
            _add(skills, name, full, 1 / len(used))
    return {"days": days, "ready": True, "first": first,
            "sessions": _rows(sessions, lambda sid: {"cwd": REMAP.get(sid) or cwd.get(sid, "")}), "skills": _rows(skills)}
