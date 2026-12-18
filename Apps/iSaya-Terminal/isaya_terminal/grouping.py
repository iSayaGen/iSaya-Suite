r"""Vault core (harness-independent): which group a session belongs to. One implementation for the server's
/groups, the Projects panel and vault search, so they always agree.

  Priority: you (<id>.user.json) > the harness's sidebar > project (projects.json, via projects_registry) > General.
  Names that differ only in case, spaces, "-" or "_" are one group (gkey); the shown spelling is the best-ranked one.

  compute(events, live_side, metas, reg, users, extra=(), hints=None, register=True)
      -> {sid: {group, source, auto: {group, source}, project, pid}}
    events    {sid: (cwd, harness)} from the live event log (the latest cwd)
    live_side {sid: group} the harness's sidebar right now (may be empty)
    metas     {(harness, sid): harness.json} the vault's sessions: their cwd when the log has none, and their
              recorded sidebar group (harness_group) when the live sidebar has none
    reg       projects_registry.Registry, or None with the vault off (then the folder name decides)
    users     {(harness, sid): group} from user_groups()
    hints     harness_hints(): what the harness's own folders add (a cwd for sessions nobody else knows, and the
              project of the folder a session is stored in, used when its cwd has none: started in scratch, moved later)
    register  False = only look projects up, never add one (the Projects panel is a read-only view)

  session_cwds(events, metas, hints)   compute()'s own {sid: (cwd, harness)} lookup (also isaya.py vault projects --remove-path)
  project_list(folders, allg, reg, hints)   the Projects panel, rolled up from compute()'s own decision, so the panel,
              the session groups and vault search always agree. Sessions without a project add up in one "scratch" row.
Pure apart from the registry, which may register a new project folder (that is its job). No server import.
"""
import os
import re
from pathlib import Path

from . import projects_registry
from . import vaultlib
from .events import SAFE_ID  # noqa: F401  the one definition; others use grouping.SAFE_ID

SOURCES = ("you", "sidebar", "project", "general")  # priority order, also for the shown spelling of a merged name


def project_name(cwd):
    """The project name of a working folder: its last part."""
    return Path(cwd).name


def project_root(cwd, roots):
    """A sub-folder counts as its project: demo-app/frontend -> demo-app (shortest known project path that contains it)."""
    low = cwd.lower().rstrip("\\/")
    best = cwd
    for r in roots:
        rl = r.lower().rstrip("\\/")
        if low.startswith(rl + "\\") and len(r) < len(best):
            best = r
    return best


def folder_group(cwd, roots):
    """The page's old rule (projGroup): the project folder's name; Claude's scratch-... folders are General."""
    root = project_root(cwd, roots) if cwd else ""
    return "General" if not root or projects_registry.no_project(root) else project_name(root)


def gkey(name):
    """Names that differ only in case, spaces, "-" or "_" are one group."""
    return re.sub(r"[\s_-]+", "", name).lower()


# ---------- the vault's per-session files ----------
def sessions_dir(vp):
    r"""<vault>\store\meta\sessions, where each session's harness.json and user.json live."""
    return os.path.join(os.fspath(vp), "store", "meta", "sessions")


def user_path(vp, harness, sid):
    """Where the user's own group choice for one session is stored."""
    return os.path.join(sessions_dir(vp), harness, sid + ".user.json")


def read_user(path):
    """A session's user.json (None if missing). Raises when it is unreadable or has an unexpected shape."""
    d = vaultlib.read_json_strict(path, None)
    if d is not None and not (isinstance(d, dict) and (d.get("group") is None or isinstance(d["group"], str))):
        raise ValueError("unexpected shape")
    return d


def read_meta(path):
    """A session's harness.json. Raises when it is unreadable or not an object."""
    d = vaultlib.read_json_strict(path, None)
    if not isinstance(d, dict):
        raise ValueError("unexpected shape")
    return d


def _scan(vp, suffix, reader, cache, report):
    """{(harness, sid): parsed} for every store\\meta\\sessions\\<harness>\\<sid><suffix>. Files are re-read only
    when their mtime or size changed (cache: path -> (signature, parsed or None)). Unreadable ones are skipped
    and reported once per version of the file."""
    cache = {} if cache is None else cache
    out, seen = {}, set()
    try:
        harnesses = [e for e in os.scandir(sessions_dir(vp)) if e.is_dir() and SAFE_ID.fullmatch(e.name)]
    except OSError:
        harnesses = []
    for h in sorted(harnesses, key=lambda e: e.name):
        try:
            entries = sorted(os.scandir(h.path), key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            sid = e.name[:-len(suffix)]
            if not e.name.endswith(suffix) or not SAFE_ID.fullmatch(sid):
                continue  # .bak and .tmp files too
            try:
                st = e.stat()
            except OSError:
                continue
            sig, c = (st.st_mtime_ns, st.st_size), cache.get(e.path)
            if not c or c[0] != sig:  # read only what changed since the last call
                try:
                    c = (sig, reader(e.path))
                except Exception as ex:
                    c = (sig, None)
                    if report:
                        report((suffix, e.path, sig), f"vault: {h.name}/{e.name} unreadable ({ex.__class__.__name__}); "
                                                      f"{'its group is ignored' if suffix == '.user.json' else 'the session is skipped'}, the file is left as it is")
                cache[e.path] = c
            seen.add(e.path)
            if c[1] is not None:
                out[(h.name, sid)] = c[1]
    for k in [k for k in cache if k not in seen]:
        del cache[k]
    return out


def user_groups(vp, cache=None, report=None):
    """{(harness, session id): group} from every readable *.user.json."""
    out = {}
    for key, d in _scan(vp, ".user.json", read_user, cache, report).items():
        g = d.get("group")
        if isinstance(g, str) and g.strip():
            out[key] = g.strip()
    return out


def harness_metas(vp, cache=None, report=None, forgotten=frozenset()):
    """{(harness, session id): harness.json} for every readable *.harness.json, minus forgotten (harness, id) pairs."""
    return {k: v for k, v in _scan(vp, ".harness.json", read_meta, cache, report).items() if k not in forgotten}


# ---------- the decision ----------
def _text(v):
    return v.strip() if isinstance(v, str) and v.strip() else None


def harness_hints(folders, reg, key_of, harness="claude-code"):
    """What the harness's own folders add to compute(): {"cwds": {sid: (cwd, harness)}, "homes": {sid: project id},
    "folders": {folder key: project id}}. A folder's project is the registered path whose key_of(path) is the folder's
    name (case-insensitive). The name is lossy, so a name that two projects share decides nothing."""
    if not folders:
        return {"cwds": {}, "homes": {}, "folders": {}}
    cwds = {s["id"]: (s["cwd"], harness) for f in folders for s in f["sessions"] if _text(s.get("cwd"))}
    keys = {}
    for pid, p in (((reg.data() if reg else None) or {}).get("projects") or {}).items():
        for path in p["paths"]:
            k = key_of(path)
            if k:
                keys.setdefault(k.lower(), set()).add(pid)
    fold = {f["key"]: min(keys[f["key"].lower()]) for f in folders if len(keys.get(f["key"].lower(), ())) == 1}
    homes = {s["id"]: fold[f["key"]] for f in folders if f["key"] in fold for s in f["sessions"]}
    return {"cwds": cwds, "homes": homes, "folders": fold}


def session_cwds(events, metas, hints=None):
    """{sid: (cwd, harness)}: the folder each session counts in, as compute() decides it. The event log's latest cwd
    wins, then the vault's harness.json, then the harness's own transcripts (hints["cwds"])."""
    index = dict((hints or {}).get("cwds") or {})  # lowest: the harness's own transcripts
    for (harness, sid), m in sorted(metas.items()):  # vault sessions: cwd from harness.json
        index[sid] = (_text(m.get("cwd")) or index.get(sid, (None,))[0], harness)
    for sid, (cwd, harness) in events.items():  # the event log's latest cwd wins
        index[sid] = (cwd or index.get(sid, (None,))[0], harness or "claude-code")
    return index


def compute(events, live_side, metas, reg, users, extra=(), hints=None, register=True):
    """{sid: {group, source, auto: {group, source}, project, pid}} for every session in events, metas, live_side,
    extra and hints. auto = the group without the user's own choice; project = the registry's project name (or the
    folder's), or None; pid = the registry id (None with the vault off or for an unregistered folder)."""
    hints = hints or {}
    index = session_cwds(events, metas, hints)
    side = {sid: _text(m.get("harness_group")) for (_, sid), m in metas.items() if _text(m.get("harness_group"))}
    side.update({sid: g.strip() for sid, g in (live_side or {}).items() if _text(g)})  # the live sidebar wins
    data = reg.data() if reg else None
    roots = sorted({c for c, _ in index.values() if c})
    if data is not None:  # never roll a project up into the home folder or a scratch folder (they have no project)
        roots = [r for r in roots if reg.base_path(r)]
    raw = {}
    homes = hints.get("homes") or {}
    for sid in set(index) | set(side) | set(extra):
        cwd, harness = index.get(sid, (None, "claude-code"))
        project = pid = None
        if data is not None:  # vault on: the project registry decides
            root = project_root(cwd, roots) if cwd else None
            own = reg.base_path(root) if root else None  # None: scratch, temp, Workspaces, home (or no cwd)
            if own is None:
                pid = homes.get(sid)  # no project of its own: the project of the folder it is stored in
            elif register:
                pid = reg.resolve(root)
            else:  # look up only: an unregistered folder shows under its folder name
                pid = reg.find(own)
                project = None if pid else reg.namer(own)
            p = (data["projects"].get(pid) or ((reg.data() or {}).get("projects") or {}).get(pid)) if pid else None  # new: just registered
            project = (p["name"].strip() if p and p["name"].strip() else None) or project
            proj = (project, "project") if project else ("General", "general")
        else:  # vault off (or registry unreadable): the folder decides, as before
            g = folder_group(cwd, roots)
            proj = (g, "general" if g == "General" else "project")
            project = None if g == "General" else g
        auto = (side[sid], "sidebar") if sid in side else proj
        mine = users.get((harness, sid))
        raw[sid] = ((mine, "you") if mine else auto, auto, project, pid)
    rank, best = {s: i for i, s in enumerate(SOURCES)}, {}
    for eff, auto, _, _ in raw.values():  # one shown spelling per merged name: you > sidebar > project
        for name, src in (eff, auto):
            k, cand = gkey(name), (rank[src], name)
            if k not in best or cand < best[k]:
                best[k] = cand
    show = lambda n: best[gkey(n)][1]  # noqa: E731
    return {sid: {"group": show(e[0]), "source": e[1], "auto": {"group": show(a[0]), "source": a[1]}, "project": p, "pid": i}
            for sid, (e, a, p, i) in raw.items()}


# ---------- the Projects panel ----------
def project_list(folders, allg, reg, hints, events_last=None):
    """{"projects": [...], "scratch": {sessions, memories, last}, "memories": [...], "skills": [...]}.
    folders      the harness's folder rows (provider.folders()): {key, sessions: [{id, cwd, last}], memories, skills}
    allg         compute() for every session in them (and in events_last)
    events_last  {sid: (last ts, cwd)} for sessions only the event log knows (a harness without folder rows)
    A session counts once, under the project compute() gave it. A folder's memories and skills belong to the project most
    of its sessions have; a folder without sessions is matched by its name (hints["folders"]). No project: Scratch."""
    data = (reg.data() if reg else None) or {}
    rows, scratch = {}, {"sessions": 0, "memories": 0, "last": 0}

    def row(pid, name):
        k = pid or "folder:" + gkey(name)
        if k not in rows:
            p = data.get("projects", {}).get(pid) if pid else None
            rows[k] = {"id": k, "name": name, "paths": list(p["paths"]) if p else [], "sessions": 0, "memories": 0, "last": 0, "_cwds": set()}
        return rows[k]

    def project_of(sid):
        g = allg.get(sid) or {}
        return (g.get("pid"), g["project"]) if g.get("project") else None

    seen = set()
    sessions = [(s["id"], s.get("last") or 0, s.get("cwd")) for f in folders for s in f["sessions"]]
    sessions += [(sid, ts, cwd) for sid, (ts, cwd) in (events_last or {}).items()]
    for sid, last, cwd in sessions:
        if sid in seen:  # one session stored in two folders counts once
            continue
        seen.add(sid)
        pr = project_of(sid)
        r = row(*pr) if pr else scratch
        r["sessions"] += 1
        r["last"] = max(r["last"], last)
        if pr and cwd:
            r["_cwds"].add(cwd)

    memories, skills, seen_skill = [], [], set()
    for f in folders:
        votes = {}
        for s in f["sessions"]:
            pr = project_of(s["id"])
            if pr:
                votes[pr] = votes.get(pr, 0) + 1
        pid = f.get("key") and (hints or {}).get("folders", {}).get(f["key"])
        pr = max(votes, key=votes.get) if votes else ((pid, data["projects"][pid]["name"]) if pid in data.get("projects", {}) else None)
        r = row(*pr) if pr else scratch
        r["memories"] += len(f.get("memories") or ())
        name = pr[1] if pr else "Scratch"
        memories += [{**m, "project": name} for m in f.get("memories") or ()]
        for sk in f.get("skills") or ():
            if sk.get("path") not in seen_skill:
                seen_skill.add(sk.get("path"))
                skills.append({**sk, "source": name})
        if pr and not votes:
            r["last"] = max(r["last"], f.get("last") or 0)
    out = []
    for r in rows.values():
        cw = r.pop("_cwds")
        if not r["paths"]:  # vault off or not registered yet: the shortest folder its sessions worked in
            r["paths"] = sorted(cw, key=lambda c: (len(c), c))[:1]
        r["path"] = r["paths"][0] if r["paths"] else ""
        out.append(r)
    return {"projects": sorted(out, key=lambda r: -r["last"]), "scratch": scratch, "memories": memories, "skills": skills}
