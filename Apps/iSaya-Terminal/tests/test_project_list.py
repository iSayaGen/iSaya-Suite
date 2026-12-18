r"""Checks for the Projects panel (grouping.project_list, grouping.harness_hints), the Claude Code provider's folder
rows (folders(), folder_key()) and the folders "All files" may walk (isaya_core.walk.walkable with paths.FOLDERS).

The panel is rolled up from the same decision as the session groups (grouping.compute), so both always agree.
Fixtures are synthetic folder rows and registries; no real harness folder is read."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
from isaya_terminal import grouping  # noqa: E402
from isaya_terminal import paths  # noqa: E402
from isaya_terminal import projects_registry as pr  # noqa: E402
import provider as claude_provider  # noqa: E402
import server  # noqa: E402
from isaya_core import walk  # noqa: E402

KEY = claude_provider.ClaudeCodeProvider(ROOT / "no-such-claude", str).folder_key
SCRATCH = r"C:\app\scratch-workspaces\u1\scratch-2026-01-02-abc123"


def folder(key, *sessions, memories=()):
    """One provider folder row: sessions are (id, cwd, last)."""
    return {"key": key, "sessions": [{"id": i, "cwd": c, "last": t} for i, c, t in sessions],
            "memories": [{"name": m, "desc": ""} for m in memories], "skills": [], "last": 1}


def registry(tmp_path, projects):
    f = tmp_path / "store" / "meta" / "projects.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"version": 1, "projects": projects}), encoding="utf-8")
    return pr.Registry(tmp_path)


def proj(name, *paths_):
    return {"name": name, "paths": list(paths_), "git_root_commit": None}


def roll(folders, reg):
    """What the server does: one read-only decision for every session, then the roll-up."""
    hints = grouping.harness_hints(folders, reg, KEY)
    allg = grouping.compute({}, {}, {}, reg, {}, (), hints, register=False)
    return grouping.project_list(folders, allg, reg, hints)


# ---------- the roll-up ----------
def test_old_and_new_folders_of_one_project_add_up(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\new\demo", r"C:\old\demo")})
    out = roll([folder("C--old-demo", ("s1", r"C:\old\demo", 5), memories=["m1"]),
                folder("C--new-demo", ("s2", r"C:\new\demo", 9), ("s3", r"C:\new\demo\sub", 7), memories=["m2", "m3"])], reg)
    assert out["projects"] == [{"id": "demo", "name": "Demo", "path": r"C:\new\demo", "paths": [r"C:\new\demo", r"C:\old\demo"],
                                "sessions": 3, "memories": 3, "last": 9}]
    assert out["scratch"]["sessions"] == 0
    assert {m["project"] for m in out["memories"]} == {"Demo"}


def test_scratch_sessions_are_one_bucket_and_workspaces_is_never_a_project(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\work\demo")})
    out = roll([folder("C--app-a", ("s1", SCRATCH, 3)),
                folder("C--app-b", ("s2", SCRATCH.replace("abc123", "def456"), 4)),
                folder("C--work-Workspaces-scratch", ("s3", r"C:\work\Workspaces\scratch", 6), memories=["note"]),
                folder("C--work-Workspaces", ("s4", r"C:\work\Workspaces", 2)),
                folder("C--work-demo", ("s5", r"C:\work\demo", 1))], reg)
    assert [p["name"] for p in out["projects"]] == ["Demo"]
    assert out["scratch"] == {"sessions": 4, "memories": 1, "last": 6}
    assert [m["project"] for m in out["memories"]] == ["Scratch"]
    assert json.loads((tmp_path / "store" / "meta" / "projects.json").read_text(encoding="utf-8"))["projects"] == {
        "demo": proj("Demo", r"C:\work\demo")}  # nothing registered for scratch or Workspaces


def test_a_folder_with_only_memories_is_matched_by_its_name(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\new\demo", r"C:\gone\demo")})
    out = roll([folder("C--gone-demo", memories=["old-fact"])], reg)
    assert out["projects"][0]["name"] == "Demo" and out["projects"][0]["memories"] == 1
    assert out["memories"] == [{"name": "old-fact", "desc": "", "project": "Demo"}]


def test_a_folder_name_two_projects_share_decides_nothing(tmp_path):
    reg = registry(tmp_path, {"a": proj("A", r"C:\x\a-b"), "b": proj("B", r"C:\x\a\b")})  # both are "C--x-a-b"
    out = roll([folder("C--x-a-b", memories=["m"])], reg)
    assert out["projects"] == [] and out["scratch"]["memories"] == 1


def test_a_session_started_in_scratch_counts_where_it_is_stored(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\work\demo")})
    rows = [folder("C--work-demo", ("s1", SCRATCH, 3))]
    hints = grouping.harness_hints(rows, reg, KEY)
    assert grouping.compute({}, {}, {}, reg, {}, ())  == {}  # no hints: the session is unknown
    g = grouping.compute({}, {}, {}, reg, {}, (), hints)["s1"]
    assert g["group"] == "Demo" and g["project"] == "Demo" and g["pid"] == "demo"  # the session groups agree
    assert roll(rows, reg)["projects"][0]["sessions"] == 1


def test_a_real_cwd_beats_the_folder_name(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\work\demo"), "other": proj("Other", r"C:\work\other")})
    out = roll([folder("C--work-demo", ("s1", r"C:\work\other", 3))], reg)
    assert [(p["name"], p["sessions"]) for p in out["projects"]] == [("Other", 1)]


def test_a_new_real_folder_is_not_overruled_by_the_folder_name(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\work\demo")})
    rows = [folder("C--work-demo", ("s1", r"C:\work\fresh", 3))]  # stored with Demo, but worked in a new real folder
    hints = grouping.harness_hints(rows, reg, KEY)
    assert grouping.compute({}, {}, {}, reg, {}, (), hints, register=False)["s1"]["project"] == "fresh"
    assert grouping.compute({}, {}, {}, reg, {}, (), hints)["s1"]["project"] == "fresh"  # registers it, same answer


def test_one_session_in_two_folders_counts_once(tmp_path):
    reg = registry(tmp_path, {"demo": proj("Demo", r"C:\work\demo")})
    out = roll([folder("C--work-demo", ("s1", r"C:\work\demo", 3)), folder("C--work-demo-2", ("s1", r"C:\work\demo", 3))], reg)
    assert out["projects"][0]["sessions"] == 1


def test_the_panel_never_registers_a_project(tmp_path):
    reg = registry(tmp_path, {})
    f = tmp_path / "store" / "meta" / "projects.json"
    before = f.read_bytes()
    out = roll([folder("C--work-newproj", ("s1", r"C:\work\newproj", 3))], reg)
    assert out["projects"] == [{"id": "folder:newproj", "name": "newproj", "path": r"C:\work\newproj",
                                "paths": [r"C:\work\newproj"], "sessions": 1, "memories": 0, "last": 3}]
    assert f.read_bytes() == before


def test_vault_off_uses_folder_names_with_the_same_scratch_rule():
    out = roll([folder("C--work-demo-app", ("s1", r"C:\work\demo-app", 5), ("s2", r"C:\work\demo-app\frontend", 6)),
                folder("C--work-scratch", ("s3", r"C:\work\scratch", 1)),
                folder("C--work-Workspaces", ("s4", r"C:\work\Workspaces", 1)),
                folder("C--app-a", ("s5", SCRATCH, 1))], None)
    assert [(p["name"], p["sessions"], p["path"]) for p in out["projects"]] == [("demo-app", 2, r"C:\work\demo-app")]
    assert out["scratch"]["sessions"] == 3


# ---------- the Claude Code provider's folder rows ----------
def test_folder_key_is_claudes_folder_name():
    assert KEY(r"C:\Users\me\.claude\live-desk") == "C--Users-me--claude-live-desk"
    assert KEY(r"C:\Users\me\iSaya\Terminal") == KEY(r"C:\Users\me\iSaya-Terminal")  # lossy: why a shared name decides nothing
    assert KEY("C:\\" + "x" * 250) is None  # Claude shortens long names with a hash: never matched by name


def test_first_cwds_are_read_once(tmp_path, monkeypatch):
    c = tmp_path / ".claude"
    pf = c / "projects" / "C--work-demo"
    pf.mkdir(parents=True)
    (pf / "s1.jsonl").write_text(json.dumps({"cwd": r"C:\work\demo"}) + "\n", encoding="utf-8")
    (pf / "s2.jsonl").write_text(json.dumps({"type": "summary"}) + "\n", encoding="utf-8")  # no cwd (yet)
    reads = []
    real = claude_provider.first_cwd
    monkeypatch.setattr(claude_provider, "first_cwd", lambda p: reads.append(Path(p).name) or real(p))
    prov = claude_provider.ClaudeCodeProvider(c, str)
    rows = prov.folders()
    assert [(s["id"], s["cwd"]) for s in rows[0]["sessions"]] == [("s1", r"C:\work\demo"), ("s2", None)]
    prov.folders()
    assert sorted(reads) == ["s1.jsonl", "s2.jsonl"]  # nothing read twice
    with open(pf / "s2.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"cwd": r"C:\work\demo"}) + "\n")
    assert prov.folders()[0]["sessions"][1]["cwd"] == r"C:\work\demo"  # it grew: read again


# ---------- "All files": which project folders may be walked ----------
def walkable(r, hist):
    return walk.walkable(r, hist, paths.FOLDERS)  # what the server passes


def test_walkable_refuses_harness_app_vault_and_home_level_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(temp_roots=()))  # tmp_path itself lies in temp
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    hist = tmp_path / "work" / "history"
    for d in (paths.CLAUDE / "proj", paths.DATA / "proj", hist / "inner", tmp_path / "Documents" / "proj",
              tmp_path / "work" / ".hidden", tmp_path / "work" / "demo"):
        d.mkdir(parents=True, exist_ok=True)
    assert not walkable(paths.CLAUDE / "proj", hist)  # inside Claude's folder
    assert not walkable(paths.DATA / "proj", hist)  # inside iSaya's own data
    assert not walkable(hist / "inner", hist)  # inside the vault
    assert not walkable(tmp_path / "Documents", hist)  # right inside home
    assert not walkable(tmp_path / "work" / ".hidden", hist)
    assert not walkable(tmp_path / "work" / "missing", hist)
    assert walkable(tmp_path / "Documents" / "proj", hist) and walkable(tmp_path / "work" / "demo", hist)


def test_every_path_of_a_project_is_listed_under_its_name(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(temp_roots=()))
    new, old = tmp_path / "work" / "new-demo", tmp_path / "work" / "old-demo"
    for d, n in ((new, "a.md"), (old, "b.md")):
        d.mkdir(parents=True)
        (d / n).write_text("# x", encoding="utf-8")
    monkeypatch.setattr(server, "vault", lambda: {"projects": [{"name": "Demo", "path": str(new), "paths": [str(new), str(old)]}]})
    server._pf_cache.update(t=0, data=None)
    try:
        listed = {Path(f["preview"]).name: f["project"] for f in server.project_files()}
        assert listed == {"a.md": "Demo", "b.md": "Demo"}
    finally:
        server._pf_cache.update(t=0, data=None)


def test_add_path_rules(tmp_path):
    reg = registry(tmp_path, {"a": proj("Alpha", r"C:\work\a"), "b": proj("Beta", r"C:\work\b")})
    reg.add_path("a", "C:\\new\\a\\")
    assert reg.data()["projects"]["a"]["paths"] == [r"C:\work\a", r"C:\new\a"]
    for bad in (r"C:\work\b", r"C:\work\a", r"C:\work\scratch", r"C:\work\Workspaces", "relative\\a", r"C:\new\a\.claude\worktrees\w"):
        with pytest.raises(ValueError):
            reg.add_path("a", bad)
    with pytest.raises(ValueError):
        reg.add_path("zzz", r"C:\other\z")
    assert reg.data()["projects"]["a"]["paths"] == [r"C:\work\a", r"C:\new\a"]  # nothing changed by the refusals
