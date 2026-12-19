r"""Checks for the project registry (projects_registry.py), the server's grouping order (/groups, POST /session/group)
and `isaya.py vault projects`. All synthetic: a tmp vault via ISAYA_VAULT, made-up ids and paths like C:\work\demo."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
import isaya  # noqa: E402
from isaya_terminal import projects_registry as pr  # noqa: E402
import server  # noqa: E402
import vault_copy  # noqa: E402
from isaya_core import places  # noqa: E402

S1 = "11111111-aaaa-4bbb-8ccc-000000000001"
S2 = "22222222-aaaa-4bbb-8ccc-000000000002"
S3 = "33333333-aaaa-4bbb-8ccc-000000000003"


def home():
    """This test's shared data folder."""
    return places.data_folder()


def write_projects(folder, projects):
    f = Path(folder) / "projects.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"version": 1, "projects": projects}), encoding="utf-8")
    return f


def proj(name, *paths_, commit=None):
    return {"name": name, "paths": list(paths_), "git_root_commit": commit}


# ---------- the registry ----------
def test_two_paths_of_one_project_give_one_id(tmp_path):
    write_projects(tmp_path, {"demo": proj("Demo", r"C:\work\demo", r"D:\copies\demo-old")})
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\demo") == reg.resolve(r"d:\COPIES\demo-old") == "demo"
    assert reg.resolve(r"C:\work\demo\frontend\src") == "demo"  # a subfolder counts as its project


def test_longest_registered_path_wins(tmp_path):
    write_projects(tmp_path, {"work": proj("Work", r"C:\work"), "demo": proj("Demo", r"C:\work\demo")})
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\demo\x") == "demo" and reg.resolve(r"C:\work\other") == "work"


def test_worktree_maps_to_its_parent(tmp_path):
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\demo\.claude\worktrees\feat-x") == "demo"  # registers the parent repo, not the worktree
    assert reg.resolve(r"C:\work\demo") == "demo"
    assert reg.data()["projects"]["demo"]["paths"] == [r"C:\work\demo"]


def test_scratch_and_temp_folders_have_no_project(tmp_path):
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\scratch-abc123") is None
    assert reg.resolve(os.path.join(tempfile.gettempdir(), "some-run")) is None
    assert reg.resolve(r"C:\work\Scratch-x\.claude\worktrees\w") is None
    assert not (tmp_path / "projects.json").exists()  # nothing registered


def test_shared_scratch_and_workspaces_folders_have_no_project(tmp_path):
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\Workspaces\scratch") is None  # the shared throwaway folder
    assert reg.resolve(r"C:\work\Workspaces") is None  # a session started there by mistake registers nothing
    assert reg.resolve(r"C:\work\Workspaces\demo-dev") == "demo-dev"  # each workspace is its own project
    assert reg.resolve(r"C:\work\Workspaces\other") == "other"
    assert sorted(reg.data()["projects"]) == ["demo-dev", "other"]


def test_home_folder_and_its_parents_have_no_project(tmp_path, monkeypatch):
    monkeypatch.setattr(places, "home_dir", lambda: r"C:\Users\demo")
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\Users\demo") is None and reg.resolve(r"C:\Users") is None and reg.resolve("C:\\") is None
    assert reg.resolve(r"C:\Users\demo\proj") == "proj"
    assert list(reg.data()["projects"]) == ["proj"]  # the home folder never swallows the folders below it


def test_auto_register_makes_unique_ids(tmp_path):
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\a\My Demo") == "my-demo"
    assert reg.resolve(r"C:\b\my_demo") == "my-demo-2"
    assert reg.resolve(r"C:\c\my demo") == "my-demo-3"
    data = json.loads((tmp_path / "projects.json").read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert data["projects"]["my-demo-2"] == {"name": "my_demo", "paths": [r"C:\b\my_demo"], "git_root_commit": None}


@pytest.mark.skipif(not shutil.which("git"), reason="git is not installed")
def test_git_root_commit_is_recorded_once(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("x", encoding="utf-8")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "a.txt"], ["commit", "-q", "-m", "one"]):
        subprocess.run(git + args, check=True, capture_output=True, timeout=30)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    monkeypatch.setattr(places, "temp_roots", lambda: ())  # the test repo lives in temp
    calls = []
    real = pr.git_root_commit
    monkeypatch.setattr(pr, "git_root_commit", lambda p: calls.append(p) or real(p))
    reg = pr.Registry(home())
    assert reg.resolve(str(repo)) == "repo"
    assert reg.data()["projects"]["repo"]["git_root_commit"] == head
    reg2 = pr.Registry(home())  # a fresh reader (no memo): the path is known, git is not asked again
    assert reg2.resolve(str(repo / "sub")) == "repo" and len(calls) == 1


def test_suggestions_merge_and_rename(tmp_path):
    write_projects(tmp_path, {"a": proj("A", r"C:\work\a", commit="abc1234"), "b": proj("B", r"C:\old\a", r"C:\work\A", commit="abc1234"),
                              "c": proj("C", r"C:\work\c", commit="fff0000")})
    reg = pr.Registry(tmp_path)
    assert reg.suggestions() == [["a", "b"]]  # only a hint: nothing merged yet
    assert set(reg.data()["projects"]) == {"a", "b", "c"}
    reg.merge("a", "b")
    data = reg.data()["projects"]
    assert set(data) == {"a", "c"} and data["a"]["paths"] == [r"C:\work\a", r"C:\old\a"]  # union, same folder once
    assert reg.resolve(r"C:\old\a\x") == "a"
    reg.rename("a", "  Alpha  ")
    assert reg.data()["projects"]["a"]["name"] == "Alpha"
    with pytest.raises(ValueError):
        reg.merge("a", "nope")
    with pytest.raises(ValueError):
        reg.rename("nope", "x")
    with pytest.raises(ValueError):
        reg.rename("a", "bad\nname")
    assert (tmp_path / "projects.json.bak").exists()  # every write keeps the previous version


def test_unreadable_projects_json_is_never_overwritten(tmp_path):
    f = tmp_path / "projects.json"
    f.write_bytes(b"{broken")
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\new") is None and "unreadable" in reg.error
    for bad in (lambda: reg.merge("a", "b"), lambda: reg.rename("a", "x")):
        with pytest.raises(ValueError):
            bad()
    assert f.read_bytes() == b"{broken"
    f.write_text(json.dumps({"version": 1, "projects": {"x": {"name": 3, "paths": []}}}), encoding="utf-8")
    assert pr.Registry(tmp_path).resolve(r"C:\work\new") is None  # a wrong shape counts as unreadable too
    assert "x" in json.loads(f.read_text(encoding="utf-8"))["projects"]


# ---------- the server: /groups and POST /session/group ----------
class FakeProvider:
    name, capabilities = "fake", frozenset({"groups"})

    def __init__(self, groups=None):
        self.g = groups or {}

    def groups(self):
        return dict(self.g)


def ev(sid, cwd, harness="claude-code"):
    return {"v": 0, "harness": harness, "ts": 1.0, "session": sid, "cwd": cwd, "kind": "prompt", "summary": "x", "id": 0}


def reset():
    server._home["asked"] = False
    server._sess.update(next=0, map={})
    server._reg.update(data=None, reg=None)
    server._users.clear()
    server._reported.clear()
    server._oldg.update(key=None, t=0.0, out={})


@pytest.fixture
def srv(monkeypatch):
    """A real server on a free port; events and provider are set per test."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state = {"events": []}
    monkeypatch.setattr(server, "read_events", lambda since: (list(state["events"]), len(state["events"])))
    monkeypatch.setattr(server, "all_sessions", lambda wait=False: state.get("old", {}))  # the all-time index
    monkeypatch.setattr(server, "PROVIDER", FakeProvider())
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    reset()
    state["base"] = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield state
    httpd.shutdown()
    reset()


@pytest.fixture
def vault(tmp_path, monkeypatch):
    v = tmp_path / "vault"
    monkeypatch.setenv("ISAYA_VAULT", str(v))
    reset()
    return v


def groups(base):
    with urllib.request.urlopen(base + "/groups", timeout=10) as r:
        return json.loads(r.read())


def post(base, body, token=True, headers=None):
    h = {"Content-Type": "application/json", **({"X-Isaya-Token": server.TOKEN} if token else {}), **(headers or {})}
    req = urllib.request.Request(base + "/session/group", data=json.dumps(body).encode(), method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw


def test_groups_without_a_vault_fall_back_to_folders(srv):
    srv["events"] = [ev(S1, r"C:\work\demo-app"), ev(S2, r"C:\work\demo-app\frontend"), ev(S3, r"C:\work\scratch-12ab")]
    g = groups(srv["base"])
    assert g[S1] == g[S2] == {"group": "demo-app", "source": "project", "auto": {"group": "demo-app", "source": "project"}}
    assert g[S3] == {"group": "General", "source": "general", "auto": {"group": "General", "source": "general"}}


def test_groups_use_the_registry_with_the_vault_on(srv, vault):
    write_projects(home(), {"demo": proj("Demo Project", r"C:\work\demo", r"D:\other\demo-copy")})
    srv["events"] = [ev(S1, r"C:\work\demo"), ev(S2, r"D:\other\demo-copy\sub"), ev(S3, r"C:\work\demo\.claude\worktrees\w1")]
    g = groups(srv["base"])
    assert {g[s]["group"] for s in (S1, S2, S3)} == {"Demo Project"} and g[S1]["source"] == "project"


def test_sessions_in_home_do_not_capture_projects_below(srv, vault, monkeypatch):
    monkeypatch.setattr(places, "home_dir", lambda: r"C:\Users\demo")
    srv["events"] = [ev(S1, r"C:\Users\demo"), ev(S2, r"C:\Users\demo\proj"), ev(S3, r"C:\Users\demo\proj\sub")]
    g = groups(srv["base"])
    assert g[S1]["group"] == "General" and g[S2]["group"] == g[S3]["group"] == "proj"
    data = json.loads((home() / "projects.json").read_text(encoding="utf-8"))["projects"]
    assert data == {"proj": proj("proj", r"C:\Users\demo\proj")}


def test_latest_event_gives_the_cwd(srv):
    srv["events"] = [ev(S1, r"C:\work\first"), ev(S1, r"C:\work\second")]
    assert groups(srv["base"])[S1]["group"] == "second"


def test_similar_names_are_one_group(srv, vault, monkeypatch):
    monkeypatch.setattr(server, "PROVIDER", FakeProvider({S1: "iSaya Terminal"}))
    srv["events"] = [ev(S1, r"C:\work\scratch-1"), ev(S2, r"C:\work\isaya-terminal"), ev(S3, r"C:\x\ISAYA_TERMINAL")]
    g = groups(srv["base"])
    assert [g[s]["group"] for s in (S1, S2, S3)] == ["iSaya Terminal"] * 3  # the sidebar's spelling wins over the folders'
    assert [g[s]["source"] for s in (S1, S2, S3)] == ["sidebar", "project", "project"]


def test_post_sets_and_null_clears_the_group(srv, vault):
    srv["events"] = [ev(S1, r"C:\work\demo")]
    code, d = post(srv["base"], {"id": S1, "group": "  Research  "})
    assert code == 200 and d == {"group": "Research", "source": "you", "auto": {"group": "demo", "source": "project"}}
    f = home() / "harness" / "claude-code" / "groups.json"
    whole = json.loads(f.read_text(encoding="utf-8"))
    saved = whole["groups"][S1]
    assert saved["group"] == "Research" and saved["updated"].endswith("Z")
    assert groups(srv["base"])[S1]["source"] == "you"
    saved["title"] = "a later override"  # keys the group picker does not own stay
    f.write_text(json.dumps(whole), encoding="utf-8")
    code, d = post(srv["base"], {"id": S1, "group": None})
    assert code == 200 and d["group"] == d["auto"]["group"] == "demo" and d["source"] == "project"
    saved = json.loads(f.read_text(encoding="utf-8"))["groups"][S1]
    assert saved["group"] is None and saved["title"] == "a later override"


def test_post_validation(srv, vault):
    base = srv["base"]
    for body in ({"id": "../x", "group": "a"}, {"id": "a b", "group": "a"}, {"id": "x" * 129, "group": "a"}, {"id": 5, "group": "a"},
                 {"id": S1, "group": "x" * 61}, {"id": S1, "group": "a\x07b"}, {"id": S1, "group": "line\nbreak"},
                 {"id": S1, "group": "   "}, {"id": S1, "group": " - _ "}, {"id": S1, "group": 5}, {"id": S1}):
        assert post(base, body)[0] == 400, body
    assert post(base, {"id": S1, "group": "x" * 60})[0] == 200
    assert post(base, {"id": S1, "group": "a"}, token=False)[0] == 403
    assert post(base, {"id": S1, "group": "a"}, headers={"Origin": "http://evil.example"})[0] == 403
    assert list(json.loads((home() / "harness" / "claude-code" / "groups.json").read_text(encoding="utf-8"))["groups"]) == [S1]


def test_projects_and_groups_need_no_vault(srv):
    srv["events"] = [ev(S1, r"C:\work\demo")]
    assert groups(srv["base"])[S1]["group"] == "demo" and read_projects() == {"demo": proj("demo", r"C:\work\demo")}
    assert post(srv["base"], {"id": S1, "group": "a"})[1]["source"] == "you"


def test_post_without_a_data_folder_is_409(srv, monkeypatch):
    monkeypatch.setattr(places, "data_folder", lambda: (_ for _ in ()).throw(places.PlacesError("not set: run setup")))
    code, d = post(srv["base"], {"id": S1, "group": "a"})
    assert code == 409 and d == {"error": "no data folder", "reason": "not set: run setup"}


# ---------- what an older version kept in the vault ----------
def old_vault(vault, projects, **groups_):
    meta = vault / "store" / "meta"
    (meta / "sessions" / "claude-code").mkdir(parents=True)
    (meta / "projects.json").write_text(projects if isinstance(projects, str) else json.dumps({"version": 1, "projects": projects}), encoding="utf-8")
    for sid, text in groups_.items():
        (meta / "sessions" / "claude-code" / f"{sid}.user.json").write_text(text, encoding="utf-8")
    return meta


def test_the_vaults_list_and_groups_are_taken_over_once(srv, vault):
    meta = old_vault(vault, {"x": proj("Old Name", r"C:\work\demo")}, s1='{"group": "Mine", "title": "t"}', s2="{nope")
    srv["events"] = [ev("s1", r"C:\work\demo"), ev("s3", r"C:\work\demo")]
    g = groups(srv["base"])
    assert g["s1"]["group"] == "Mine" and g["s3"]["group"] == "Old Name"
    assert json.loads((meta / "projects.json").read_text(encoding="utf-8"))["projects"] == read_projects()  # the old one stays
    assert post(srv["base"], {"id": "s1", "group": None})[0] == 200
    pr.Registry(home()).rename("x", "New Name")
    g = groups(srv["base"])
    assert g["s1"]["group"] == "New Name"  # not taken over again


def test_an_unreadable_old_list_is_never_hidden_by_a_new_one(srv, vault):
    old_vault(vault, "[1, 2")
    srv["events"] = [ev(S1, r"C:\work\demo")]
    assert groups(srv["base"])[S1]["group"] == "demo" and not (home() / "projects.json").exists()
    server.HEALTH.clear()


def test_a_vault_on_an_unplugged_drive_is_waited_for(tmp_path):
    with pytest.raises(ValueError, match="cannot be reached"):
        pr.open_home(None, tmp_path / "gone")
    (tmp_path / "refused").mkdir()
    assert pr.open_home(None, tmp_path / "refused") == home() == pr.open_home()


def test_unreadable_groups_are_ignored_and_never_overwritten(srv):
    srv["events"] = [ev(S1, r"C:\work\demo")]
    f = home() / "harness" / "claude-code" / "groups.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"{nope")
    server.HEALTH.clear()
    for _ in range(3):
        assert groups(srv["base"])[S1]["source"] == "project"
    assert sum("unreadable" in h["msg"] for h in server.HEALTH) == 1  # reported once, not on every poll
    code, d = post(srv["base"], {"id": S1, "group": "Mine"})
    assert code == 409 and d["error"] == "unreadable groups.json"
    assert f.read_bytes() == b"{nope"
    server.HEALTH.clear()


def test_unreadable_projects_json_falls_back_to_folders(srv, vault):
    f = write_projects(home(), {})
    f.write_bytes(b"[1, 2")
    srv["events"] = [ev(S1, r"C:\work\demo")]
    server.HEALTH.clear()
    assert groups(srv["base"])[S1]["group"] == "demo"
    assert groups(srv["base"])[S1]["group"] == "demo"
    assert f.read_bytes() == b"[1, 2" and sum("projects.json" in h["msg"] for h in server.HEALTH) == 1
    server.HEALTH.clear()


def test_user_override_beats_the_harness_after_a_recopy(srv, vault, tmp_path, monkeypatch):
    claude, app = tmp_path / "claude", tmp_path / "app"
    tr = claude / "projects" / "C--work-demo" / f"{S1}.jsonl"
    tr.parent.mkdir(parents=True)
    tr.write_bytes((json.dumps({"type": "user", "sessionId": S1, "cwd": r"C:\work\demo", "timestamp": "2026-10-20T10:00:00Z"}) + "\n").encode())
    scopes = {"acc/org": {"groups": [{"id": "g1", "name": "Sidebar group"}], "assignments": {"code:local_one": "g1"}}}
    (app / "claude-code-sessions" / "acc" / "org").mkdir(parents=True)
    (app / "claude_desktop_config.json").write_text(json.dumps({"preferences": {"epitaxyPrefs": {"dframe-group-scopes": scopes}}}), encoding="utf-8")
    (app / "claude-code-sessions" / "acc" / "org" / "local_one.json").write_text(json.dumps({"cliSessionId": S1, "title": "T"}), encoding="utf-8")
    monkeypatch.setattr(server, "PROVIDER", FakeProvider({S1: "Sidebar group"}))
    srv["events"] = [ev(S1, r"C:\work\demo")]
    assert groups(srv["base"])[S1]["source"] == "sidebar"
    assert post(srv["base"], {"id": S1, "group": "Mine"})[0] == 200
    meta = vault / "store" / "meta" / "sessions" / "claude-code"
    for extra in (b"", (json.dumps({"type": "user", "timestamp": "2026-10-20T11:00:00Z"}) + "\n").encode()):
        if extra:
            tr.write_bytes(tr.read_bytes() + extra)  # the transcript grew: the next sweep rewrites harness.json
        rep = vault_copy.sweep(claude, app, vault)
        assert not rep["errors"] and rep["copied"] == 1
        assert json.loads((meta / f"{S1}.harness.json").read_text(encoding="utf-8"))["harness_group"] == "Sidebar group"
        g = groups(srv["base"])[S1]
        assert g == {"group": "Mine", "source": "you", "auto": {"group": "Sidebar group", "source": "sidebar"}}


def test_override_is_saved_under_the_sessions_harness(srv, vault):
    srv["events"] = [ev(S1, r"C:\work\demo", harness="other-harness")]
    assert post(srv["base"], {"id": S1, "group": "Mine"})[0] == 200
    assert (home() / "harness" / "other-harness" / "groups.json").exists()
    assert groups(srv["base"])[S1]["group"] == "Mine"

def old_row(sid, cwd, harness="claude-code"):
    return {"id": sid, "cwd": cwd, "harness": harness, "first": 1.0, "last": 1.0, "kind": "stop", "count": 1, "now": "", "recap": None}


def test_old_sessions_get_a_group_and_register_nothing(srv, vault):
    f = write_projects(home(), {"demo": proj("Demo Project", r"C:\work\demo")})
    srv["events"] = [ev(S1, r"C:\work\demo")]
    srv["old"] = {S2: old_row(S2, r"C:\work\brand-new"), S3: old_row(S3, r"C:\x\DEMO_PROJECT")}
    before = f.read_bytes()
    g = groups(srv["base"])
    assert f.read_bytes() == before  # an old folder never becomes a new project
    assert g[S2]["group"] == "brand-new" and g[S2]["source"] == "project"
    assert g[S3]["group"] == "Demo Project"  # same group as the live sessions, in their spelling


def test_old_sessions_without_a_vault_group_by_folder(srv):
    srv["events"] = [ev(S1, r"C:\work\demo-app")]
    srv["old"] = {S2: old_row(S2, r"C:\work\demo-app\frontend")}
    g = groups(srv["base"])
    assert g[S2]["group"] == "demo-app"


def test_an_old_sessions_group_is_saved_under_its_own_harness(srv, vault):
    srv["old"] = {S2: old_row(S2, r"C:\work\demo", harness="other-agent")}
    code, d = post(srv["base"], {"id": S2, "group": "Research"})
    assert code == 200 and d["group"] == "Research" and d["source"] == "you"
    assert (home() / "harness" / "other-agent" / "groups.json").exists()


def test_old_sessions_are_grouped_once_while_nothing_changes(srv, monkeypatch):
    srv["events"] = [ev(S1, r"C:\work\demo-app")]
    srv["old"] = {S2: old_row(S2, r"C:\work\old-one")}
    real, calls = server.grouping.compute, []
    monkeypatch.setattr(server.grouping, "compute", lambda *a, **k: calls.append(k.get("register", True)) or real(*a, **k))
    assert groups(srv["base"])[S2]["group"] == groups(srv["base"])[S2]["group"] == "old-one"
    assert calls.count(False) == 1  # the second poll reused the old sessions' groups
    srv["old"] = {**srv["old"], S3: old_row(S3, r"C:\work\older")}
    assert groups(srv["base"])[S3]["group"] == "older" and calls.count(False) == 2  # a new old session: grouped again



# ---------- isaya.py vault projects ----------
def test_cli_list_merge_rename(vault, capsys):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a", commit="abc1234"), "b": proj("Beta", r"C:\old\a", commit="abc1234")})
    assert isaya.main(["vault", "projects"]) == 0
    out = capsys.readouterr().out
    assert "a  Alpha" in out and r"C:\old\a" in out and "a, b" in out
    assert isaya.main(["vault", "projects", "--rename", "a", "Alpha 2"]) == 0
    assert isaya.main(["vault", "projects", "--merge", "a", "b"]) == 0
    data = json.loads((home() / "projects.json").read_text(encoding="utf-8"))["projects"]
    assert data == {"a": proj("Alpha 2", r"C:\work\a", r"C:\old\a", commit="abc1234")}
    capsys.readouterr()
    assert isaya.main(["vault", "projects", "--merge", "a", "zzz"]) == 1  # unknown id: stopped, nothing written
    assert "Stopped" in capsys.readouterr().out


def test_cli_add_path(vault, capsys):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a"), "b": proj("Beta", r"C:\work\b")})
    assert isaya.main(["vault", "projects", "--add-path", "a", r"C:\moved\a"]) == 0
    assert isaya.main(["vault", "projects", "--add-path", "a", r"C:\work\b"]) == 1  # Beta's folder: merge instead
    assert "merge instead" in capsys.readouterr().out
    data = json.loads((home() / "projects.json").read_text(encoding="utf-8"))["projects"]
    assert data["a"]["paths"] == [r"C:\work\a", r"C:\moved\a"] and data["b"]["paths"] == [r"C:\work\b"]


def write_meta(vault, sid, cwd, harness="claude-code"):
    d = vault / "store" / "meta" / "sessions" / harness
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sid}.harness.json").write_text(json.dumps({"cwd": cwd}), encoding="utf-8")


def read_projects():
    return json.loads((home() / "projects.json").read_text(encoding="utf-8"))["projects"]


def test_cli_remove_path(vault, capsys):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a", r"C:\old\a"), "b": proj("Beta", r"C:\work\b")})
    assert isaya.main(["vault", "projects", "--remove-path", "a", "c:\\OLD\\a\\"]) == 0  # any case, trailing separator
    assert r"Removed C:\old\a from a." in capsys.readouterr().out
    assert read_projects()["a"]["paths"] == [r"C:\work\a"]


def test_cli_remove_path_refusals(vault, capsys):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a", r"C:\old\a"), "b": proj("Beta", r"C:\work\b")})
    before = read_projects()
    assert isaya.main(["vault", "projects", "--remove-path", "b", r"C:\work\b"]) == 1
    assert "last folder" in capsys.readouterr().out
    assert isaya.main(["vault", "projects", "--remove-path", "a", r"C:\work\b"]) == 1
    assert "belongs to 'b'" in capsys.readouterr().out
    assert isaya.main(["vault", "projects", "--remove-path", "zzz", r"C:\work\a"]) == 1
    assert "unknown project id" in capsys.readouterr().out
    assert isaya.main(["vault", "projects", "--remove-path", "a", r"C:\nowhere"]) == 1
    assert read_projects() == before


def test_cli_remove_path_with_stored_sessions_needs_yes(vault, capsys):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a", r"C:\old\a")})
    write_meta(vault, S1, r"C:\old\a")
    write_meta(vault, S2, r"C:\Old\A\.claude\worktrees\x", harness="other-agent")  # inside, any harness
    write_meta(vault, S3, r"C:\old\ab")  # a sibling with a longer name is not inside
    assert isaya.main(["vault", "projects", "--remove-path", "a", r"C:\old\a"]) == 1
    assert "2 sessions ran inside" in capsys.readouterr().out
    assert read_projects()["a"]["paths"] == [r"C:\work\a", r"C:\old\a"]
    assert isaya.main(["vault", "projects", "--remove-path", "a", r"C:\old\a", "--yes"]) == 0
    assert read_projects()["a"]["paths"] == [r"C:\work\a"]


@pytest.fixture
def event_log(tmp_path, monkeypatch):
    """The server's event-log readers pointed at an empty tmp log and archive (fresh caches)."""
    log = tmp_path / "data" / "events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(server, "LOG", log)
    monkeypatch.setattr(server, "ARCHIVE", tmp_path / "data" / "events-archive")
    monkeypatch.setattr(server, "META", tmp_path / "data" / "events-archive" / "meta.json")
    monkeypatch.setattr(server, "_live", {"pos": 0, "lines": 0, "recs": [], "ids": []})
    monkeypatch.setattr(server, "_archive", {"recs": None, "sig": None})
    monkeypatch.setattr(server, "_recent", {"got": None})
    monkeypatch.setattr(server, "_index", {"got": None, "t": 0.0})
    return log


def test_cli_remove_path_counts_sessions_only_the_event_log_knows(vault, event_log, capsys):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a", r"C:\old\a")})
    event_log.write_text(json.dumps(ev(S1, r"C:\old\a\sub")) + "\n", encoding="utf-8")  # no harness.json for S1
    assert isaya.main(["vault", "projects", "--remove-path", "a", r"C:\old\a"]) == 1
    assert "1 session ran inside" in capsys.readouterr().out
    assert read_projects()["a"]["paths"] == [r"C:\work\a", r"C:\old\a"]


def test_cli_remove_path_the_event_logs_cwd_wins(vault, event_log):
    write_projects(home(), {"a": proj("Alpha", r"C:\work\a", r"C:\old\a")})
    write_meta(vault, S1, r"C:\old\a")  # harness.json still names the old folder ...
    event_log.write_text(json.dumps(ev(S1, r"C:\work\a")) + "\n", encoding="utf-8")  # ... but the log moved it on
    assert isaya.main(["vault", "projects", "--remove-path", "a", r"C:\old\a"]) == 0
    assert read_projects()["a"]["paths"] == [r"C:\work\a"]


def test_cli_list_marks_missing_folders(vault, tmp_path, capsys):
    here = tmp_path / "here"
    here.mkdir()
    write_projects(home(), {"a": proj("Alpha", str(here), r"C:\gone\a")})
    assert isaya.main(["vault", "projects"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert f"    {here}" in lines and r"    C:\gone\a  (missing)" in lines


def test_cli_without_a_data_folder(monkeypatch, capsys):
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    monkeypatch.setattr(isaya.paths, "DATA", ROOT / "no-such-data")
    assert isaya.main(["vault", "projects"]) == 0  # no vault needed
    monkeypatch.setattr(places, "data_folder", lambda: (_ for _ in ()).throw(places.PlacesError("not set: run setup")))
    assert isaya.main(["vault", "projects"]) == 1
    assert "not set: run setup" in capsys.readouterr().out
