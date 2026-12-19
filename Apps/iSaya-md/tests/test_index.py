"""The file list: sources, classification, links between files, the cache and rev."""
import json
import os
import shutil
import threading
from pathlib import Path

from conftest import write
from isaya_md import classify, index, links, markdown
from isaya_core.ids import file_id, path_key as key


def by_rel(snapshot, source=None):
    return {f["rel"]: f for f in snapshot.files if source in (None, f["source"])}


def test_row_fields(world):
    write(world.alpha / "docs" / "note.md", "---\nkind: note\n---\n# Note title\n## Part\n[[other]]\n")
    write(world.alpha / "docs" / "other.md", "x\n")
    write(world.alpha / "keep.txt", "not markdown\n")
    snap = world.app().index.current()
    assert snap.rev == 1 and snap.vault.state == "on"
    row = by_rel(snap)["docs/note.md"]
    path = str(world.alpha / "docs" / "note.md")
    assert set(row) == {"id", "path", "name", "rel", "source", "project", "root", "where", "repo", "section", "dir", "group", "mtime", "size",
                        "title", "props", "headings", "links", "mentions", "backlinks", "mentioned_by", "hidden"}
    assert (row["section"], row["dir"]) == ("workspaces", None)
    assert (row["id"], row["path"], row["name"], row["source"], row["project"]) == (file_id(path), path, "note.md", "project", "alpha")
    assert (row["root"], row["title"], row["props"], row["hidden"]) == (str(world.alpha), "Note title", {"kind": "note"}, False)
    assert row["size"] == os.path.getsize(path) and row["mtime"] == os.path.getmtime(path)
    assert len(snap.files) == 2


def test_id_is_stable_and_follows_the_normalised_path():
    assert file_id(r"C:\Work\Demo\README.md") == file_id("c:/work/demo/readme.md")
    assert file_id(r"C:\Work\demo\a.md") != file_id(r"C:\Work\demo\b.md")
    assert len(file_id(r"C:\Work\demo\a.md")) == 16


def test_where_comes_from_the_place_never_a_name(world):
    write(world.alpha / "a.md")
    write(world.beta / "b.md")
    write(world.workbench / "c.md")
    (world.alpha / ".git").mkdir()  # a repo inside the workspaces root is still a workspace
    snap = world.app().index.current()
    assert {f["name"]: f["where"] for f in snap.files} == {"a.md": "workspace", "b.md": "repo", "c.md": "folder"}


def test_an_app_folder_in_a_monorepo_is_a_repo_named_after_the_shared_repo(world):
    shutil.rmtree(world.beta / ".git")
    (world.beta.parent / ".git").mkdir()  # the repo sits above the project folder, as in <repo>\beta
    write(world.beta / "b.md")
    write(world.alpha / "a.md")
    files = {f["name"]: f for f in world.app().index.current().files}
    assert (files["b.md"]["where"], files["b.md"]["repo"]) == ("repo", world.beta.parent.name)
    assert (files["a.md"]["where"], files["a.md"]["repo"]) == ("workspace", None)


def test_where_without_a_workspaces_root(world):
    write(world.alpha / "a.md")
    world.configure(workspaces_root="")
    assert world.app().index.current().files[0]["where"] == "folder"


def test_a_folder_called_workspaces_elsewhere_means_nothing(core):
    assert core.labels.where(r"C:\Work\Workspaces\demo", r"C:\Other") == "folder"


def test_groups():
    cases = {"README.md": "Core", "agents.md": "Core", "CLAUDE.md": "Core", "STATUS.md": "Core", "ARCHITECTURE.md": "Core",
             "sub/README.md": "Other", "docs/decisions/0001-x.md": "Decisions", "docs/decisions/old/x.md": "Decisions",
             "DESIGN.md": "Design", "docs/design.md": "Design", "design/note.md": "Design", "docs/design/x.md": "Design",
             "drafts/a.md": "Drafts", "notes.md": "Other", "docs/x.md": "Other", "decisions/x.md": "Other",
             "versions/README.md": "Versions", "Versions/v1/a.md": "Versions", "versions/v1/DESIGN.md": "Versions",
             "versions/v1/docs/decisions/x.md": "Versions", "versions.md": "Other"}
    assert {rel: classify.group(rel) for rel in cases} == cases


def test_pointer_only_files_stay_listed_with_the_flag(world):
    write(world.alpha / "CLAUDE.md", "@AGENTS.md\n")
    write(world.beta / "CLAUDE.md", "@AGENTS.md\nReal content too.\n")
    snap = world.app().index.current()
    assert {f["project"]: f["hidden"] for f in snap.files} == {"alpha": True, "beta": False}


def test_lab_and_knowledge_are_sources_of_their_own(world):
    write(world.workbench / "plan.md")
    write(world.library / "note.md")
    snap = world.app().index.current()
    assert {f["name"]: (f["source"], f["project"]) for f in snap.files} == {"plan.md": ("workbench", None), "note.md": ("library", None)}
    assert {s["source"]: s["count"] for s in snap.sources if s["source"] != "project"} == {"workbench": 1, "library": 1}


def test_the_terminals_cheat_sheets_are_a_place_of_their_own(world, monkeypatch):
    data = world.workbench.parent / "shared data"
    monkeypatch.setenv("ISAYA_DATA", str(data))
    write(data / "comments.md", "not listed\n")
    assert "Cheat sheets" not in [s["name"] for s in world.app().index.current().sources]  # none yet: no empty place
    write(data / "harness" / "claude-code" / "cheatsheet.md", "# Cheat sheet\n")
    snap = world.app().index.current()
    row = next(f for f in snap.files if f["name"] == "cheatsheet.md")
    assert (row["project"], row["source"], row["rel"]) == ("Cheat sheets", "project", "claude-code/cheatsheet.md")
    assert "comments.md" not in [f["name"] for f in snap.files]  # only that folder, never the rest of the data folder


def test_knowledge_missing_is_a_source_with_missing_true(world):
    world.configure(library=str(world.base / "gone"))
    write(world.workbench / "plan.md")
    snap = world.app().index.current()
    entry = next(s for s in snap.sources if s["source"] == "library")
    assert entry["missing"] is True and entry["count"] == 0
    assert [f["name"] for f in snap.files] == ["plan.md"]


def test_unset_knowledge_is_no_source(world):
    world.configure(library="")
    assert all(s["source"] != "library" for s in world.app().index.current().sources)


def test_a_lab_the_walk_refuses_is_not_listed(world):
    hidden = world.base / ".workbench"
    write(hidden / "plan.md")
    world.configure(workbench=str(hidden))
    snap = world.app().index.current()
    assert next(s for s in snap.sources if s["source"] == "workbench")["refused"] is True and snap.files == ()


def test_a_file_listed_by_a_project_stays_with_the_project(world):
    world.projects["workbench-project"] = {"name": "workbench-project", "paths": [str(world.workbench / "tools")], "git_root_commit": None}
    world.write_registry()
    write(world.workbench / "tools" / "x.md")
    write(world.workbench / "y.md")
    snap = world.app().index.current()
    assert {f["name"]: f["source"] for f in snap.files} == {"x.md": "project", "y.md": "workbench"}
    assert len(snap.files) == 2


def test_nested_projects_list_a_file_once_with_the_deepest_root(world):
    inner = world.alpha / "inner"
    world.projects["inner"] = {"name": "inner", "paths": [str(inner)], "git_root_commit": None}
    world.write_registry()
    write(inner / "x.md")
    snap = world.app().index.current()
    assert [(f["project"], f["rel"]) for f in snap.files] == [("inner", "x.md")]


def test_vault_off_keeps_lab_and_knowledge(world, monkeypatch):
    monkeypatch.setenv("ISAYA_VAULT", "")
    write(world.alpha / "a.md")
    write(world.workbench / "plan.md")
    app = world.app()
    snap = app.index.current()
    assert snap.vault.state == "off" and [f["name"] for f in snap.files] == ["plan.md"]
    assert "Vault off" in app.status()["vault"]["reason"]


def test_unreadable_registry_keeps_lab_and_a_reason(world):
    write(world.vault / "store" / "meta" / "projects.json", "{broken")
    write(world.workbench / "plan.md")
    snap = world.app().index.current()
    assert snap.vault.state == "unreadable" and "projects.json" in snap.vault.reason
    assert [f["name"] for f in snap.files] == ["plan.md"]


def test_a_refused_vault_is_still_never_listed(world, monkeypatch):
    vault = world.workbench / "vault-in-a-repo"
    (world.workbench / ".git").mkdir()
    write(vault / "library" / "secret.md")
    write(world.workbench / "plan.md")
    monkeypatch.setenv("ISAYA_VAULT", str(vault))
    snap = world.app().index.current()
    assert snap.vault.state == "refused"
    assert [f["name"] for f in snap.files] == ["plan.md"]


def test_the_registry_is_never_written(world):
    file = world.vault / "store" / "meta" / "projects.json"
    before = file.read_bytes(), file.stat().st_mtime_ns
    names = sorted(p.name for p in world.vault.rglob("*"))
    write(world.alpha / "a.md")
    world.app().index.current()
    assert (file.read_bytes(), file.stat().st_mtime_ns) == before
    assert sorted(p.name for p in world.vault.rglob("*")) == names


def test_a_vault_error_still_keeps_the_vault_out_of_the_list(world, terminal, monkeypatch):
    vault = world.workbench / "history"
    write(vault / "secret.md")
    write(world.workbench / "plan.md")
    monkeypatch.setenv("ISAYA_VAULT", str(vault))

    def boom(p):
        raise RuntimeError("boom")

    monkeypatch.setattr(terminal.core.vault, "check_vault", boom)
    snap = world.app().index.current()
    assert snap.vault.state == "unreadable" and "boom" in snap.vault.reason
    assert [f["name"] for f in snap.files] == ["plan.md"]


def test_terminal_missing_lists_lab_and_knowledge_but_no_projects_and_says_why(world):
    write(world.alpha / "a.md", "# A\n")
    write(world.workbench / "l.md", "# L\n")
    write(world.library / "k.md", "# K\n")
    world.configure(terminal=str(world.base / "nothing"))
    world.monkeypatch.delenv("ISAYA_TERMINAL")
    app = world.app()
    files = app.index.current().files
    assert sorted(f["name"] for f in files) == ["k.md", "l.md"] and {f["source"] for f in files} == {"workbench", "library"}
    status = app.status()
    assert status["terminal"]["found"] is False and "device.json" in status["terminal"]["reason"]
    assert status["vault"]["state"] == "unknown"
    assert status["vault"]["reason"] == "Projects come from iSaya Terminal, which is not installed."
    assert [s["source"] for s in status["sources"]] == ["workbench", "library"]


def test_with_the_terminal_the_same_files_show_the_projects_too(world):
    write(world.alpha / "a.md", "# A\n")
    write(world.workbench / "l.md", "# L\n")
    names = {f["name"]: f["source"] for f in world.app().index.current().files}
    assert names == {"a.md": "project", "l.md": "workbench"}


def test_the_terminal_present_but_the_vault_off_lists_lab_and_knowledge(world):
    write(world.alpha / "a.md", "# A\n")
    write(world.workbench / "l.md", "# L\n")
    world.monkeypatch.delenv("ISAYA_VAULT")
    app = world.app()
    assert app.terminal.found and app.index.current().vault.state == "off"
    assert [f["name"] for f in app.index.current().files] == ["l.md"]


def test_resolving_with_the_same_name_in_two_projects(world):
    write(world.alpha / "README.md", "# A\n")
    write(world.beta / "README.md", "# B\n")
    write(world.alpha / "docs" / "note.md", "[[README]] [[readme.md]]\n")
    write(world.beta / "docs" / "note.md", "[[README]]\n")
    write(world.workbench / "plan.md", "[[README]]\n")
    files = {(f["project"], f["rel"]): f for f in world.app().index.current().files}
    alpha, beta = files[("alpha", "README.md")], files[("beta", "README.md")]
    note = files[("alpha", "docs/note.md")]
    assert [x["to"] for x in note["links"]] == [alpha["id"], alpha["id"]]
    assert files[("beta", "docs/note.md")]["links"][0]["to"] == beta["id"]
    workbench = files[(None, "plan.md")]["links"][0]
    assert workbench["status"] == "ambiguous" and workbench["to"] is None and sorted(workbench["candidates"]) == sorted([alpha["id"], beta["id"]])
    assert alpha["backlinks"] == [note["id"]] and beta["backlinks"] == [files[("beta", "docs/note.md")]["id"]]


def test_same_folder_wins_over_same_project(world):
    write(world.alpha / "note.md", "root\n")
    write(world.alpha / "docs" / "note.md", "docs\n")
    write(world.alpha / "docs" / "a.md", "[[note]]\n")
    write(world.alpha / "other" / "b.md", "[[note]]\n")
    files = by_rel(world.app().index.current())
    assert files["docs/a.md"]["links"][0]["to"] == files["docs/note.md"]["id"]
    two = files["other/b.md"]["links"][0]
    assert two["status"] == "ambiguous" and len(two["candidates"]) == 2


def test_unique_name_anywhere_and_missing(world):
    write(world.beta / "deep" / "only-here.md")
    write(world.alpha / "a.md", "[[Only-Here]] [[nowhere]]\n")
    files = by_rel(world.app().index.current())
    found, gone = files["a.md"]["links"]
    assert found["status"] == "ok" and found["to"] == files["deep/only-here.md"]["id"]
    assert (gone["status"], gone["to"], gone["candidates"]) == ("missing", None, [])
    assert files["deep/only-here.md"]["backlinks"] == [files["a.md"]["id"]]


def test_name_with_a_folder(world):
    write(world.alpha / "one" / "note.md")
    write(world.alpha / "two" / "note.md")
    write(world.alpha / "a.md", "[[two/note]]\n")
    files = by_rel(world.app().index.current())
    assert files["a.md"]["links"][0]["to"] == files["two/note.md"]["id"]


def test_relative_links_resolve_by_path(world):
    write(world.alpha / "docs" / "a.md", "[up](../root.md) [same](b.md#part) [case](B.MD) [gone](nope.md)\n")
    write(world.alpha / "docs" / "b.md")
    write(world.alpha / "root.md")
    files = by_rel(world.app().index.current())
    up, same, case, gone = files["docs/a.md"]["links"]
    assert up["to"] == files["root.md"]["id"] and same["to"] == case["to"] == files["docs/b.md"]["id"] and same["heading"] == "part"
    assert gone["status"] == "missing"


def test_backlinks_come_from_resolved_links_only_and_not_from_itself(world):
    write(world.alpha / "a.md", "[[a]] [[b]] [[b]]\n")
    write(world.alpha / "b.md")
    files = by_rel(world.app().index.current())
    assert files["a.md"]["backlinks"] == [] and files["b.md"]["backlinks"] == [files["a.md"]["id"]]


def test_resolving_leaves_the_cached_links_alone():
    file = {"id": "a", "name": "a.md", "path": r"C:\Work\demo\a.md", "_key": key(r"C:\Work\demo\a.md"), "source": "project", "project": "p",
            **markdown.parse("[[b]]\n", "a")}
    raw = file["links"]
    links.resolve_all([file])
    assert "status" not in raw[0] and file["links"][0]["status"] == "missing"


def test_rev_moves_only_when_something_changed(world):
    file = write(world.alpha / "a.md", "one\n")
    idx = world.app().index
    first = idx.current().rev
    assert idx.current().rev == first
    write(file, "two two\n")
    assert idx.current().rev == first + 1
    write(world.alpha / "b.md")
    assert idx.current().rev == first + 2
    (world.alpha / "b.md").unlink()
    assert idx.current().rev == first + 3
    assert idx.current().rev == first + 3


def test_cache_reads_a_file_again_only_when_it_changed(world, monkeypatch):
    file = write(world.alpha / "a.md", "# One\n")
    calls = []
    parse = markdown.parse
    monkeypatch.setattr(markdown, "parse", lambda *a: calls.append(a) or parse(*a))
    idx = world.app().index
    idx.current()
    idx.current()
    assert len(calls) == 1
    write(file, "# Two!\n")
    assert idx.current().files[0]["title"] == "Two!"
    assert len(calls) == 2


def test_cache_forgets_deleted_files(world):
    file = write(world.alpha / "a.md")
    idx = world.app().index
    idx.current()
    file.unlink()
    idx.current()
    assert idx._cache == {}


def test_rewalk_happens_at_most_every_few_seconds(world, monkeypatch):
    monkeypatch.setattr(index, "REWALK_SECONDS", 3.0)
    now = [100.0]
    app = world.app()
    idx = index.Index(app.settings, app.terminal, clock=lambda: now[0])
    write(world.alpha / "a.md")
    assert len(idx.current().files) == 1
    write(world.alpha / "b.md")
    now[0] += 2.9
    assert len(idx.current().files) == 1
    now[0] += 0.1
    assert len(idx.current().files) == 2


def test_a_file_that_cannot_be_decoded_is_still_listed(world):
    write(world.alpha / "a.md", b"# Caf\xe9\n")
    row = world.app().index.current().files[0]
    assert row["title"] == "Caf\ufffd"


def test_a_failed_walk_keeps_the_last_list(world, monkeypatch):
    write(world.alpha / "a.md")
    app = world.app()
    first = app.index.current()
    monkeypatch.setattr(app.terminal.core.walk, "list_files", lambda *a, **k: 1 / 0)
    snap = app.index.current()
    assert len(snap.files) == 1 and snap.rev == first.rev and "ZeroDivisionError" in snap.reasons[0]


def test_the_walk_limit_is_reported(world, monkeypatch):
    write(world.alpha / "a.md")
    write(world.alpha / "b.md")
    monkeypatch.setattr(world.app().terminal.core.walk, "MAX_FILES", 1)
    app = world.app()
    assert app.status()["truncated"] is True and any("limit" in r for r in app.status()["reasons"])


def test_threads_share_one_index(world):
    for n in range(20):
        write(world.alpha / f"{n}.md", f"[[{n + 1}]]\n")
    idx = world.app().index
    seen, errors = [], []

    def worker():
        try:
            for _ in range(10):
                seen.append(len(idx.current().files))
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and set(seen) == {20}


def test_rows_are_valid_json(world):
    write(world.alpha / "a.md", "---\na: [1, 2]\n---\n[[b]]\n")
    assert json.dumps(world.app().index.current().files)


def test_terminal_missing_still_refuses_the_vault_and_the_data_folder(world, monkeypatch):
    data = world.base / "isaya-data"
    write(data / "events.jsonl", "{}\n")
    write(data / "design.md")
    write(world.vault / "library" / "secret.md")
    monkeypatch.setenv("ISAYA_HOME", str(data))
    world.configure(terminal=str(world.base / "nothing"), workbench=str(world.vault / "library"), library=str(data))
    monkeypatch.delenv("ISAYA_TERMINAL")
    snap = world.app().index.current()
    assert {s["source"]: s.get("refused") for s in snap.sources} == {"workbench": True, "library": True}
    assert snap.files == ()
    assert snap.vault.state == "unknown" and snap.vault.hist is not None and snap.vault_keys
    assert set(world.app().status()["vault"]) == {"state", "reason"}  # no vault path in the status


def test_terminal_missing_a_folder_that_contains_the_vault_never_lists_it(world, monkeypatch):
    vault = world.workbench / "history"
    write(vault / "secret.md")
    write(world.workbench / "plan.md")
    monkeypatch.setenv("ISAYA_VAULT", str(vault))
    world.configure(terminal=str(world.base / "nothing"))
    monkeypatch.delenv("ISAYA_TERMINAL")
    snap = world.app().index.current()
    assert snap.vault.state == "unknown" and [f["name"] for f in snap.files] == ["plan.md"]


# ---------- the Code folder (code_root in device.json) ----------
def set_code_root(folder):
    device = Path(os.environ["ISAYA_CORE_HOME"]) / "device.json"
    data = json.loads(device.read_text(encoding="utf-8")) if device.exists() else {}
    write(device, json.dumps({**data, "code_root": str(folder)}))


def code_world(world):
    """Code\\Suite\\mono (a repo holding the registered project gamma), Code\\lone (a repo), Code\\plain (no repo)."""
    code = world.base / "Code"
    mono = code / "Suite" / "mono"
    (mono / ".git").mkdir(parents=True)
    write(mono / "README.md", "# mono\n")
    write(mono / "Apps" / "gamma" / "STATUS.md", "x\n")
    (code / "lone" / ".git").mkdir(parents=True)
    write(code / "lone" / "README.md", "# lone\n")
    write(code / "lone" / "docs" / "decisions" / "0001-x.md", "x\n")
    write(code / "plain" / "notes.md", "x\n")
    write(code / ".hidden" / "h.md", "x\n")
    world.projects["gamma"] = {"name": "gamma", "paths": [str(mono / "Apps" / "gamma")], "git_root_commit": None}
    world.write_registry()
    set_code_root(code)
    return code


def test_without_code_root_there_is_no_code_source(world):
    write(world.alpha / "a.md")
    snap = world.app().index.current()
    assert not [s for s in snap.sources if s["source"] == "code"]
    assert {(f["section"], f["dir"]) for f in snap.files} == {("workspaces", None)}


def test_code_root_lists_every_repo_registered_or_not_once(world):
    from pathlib import PurePath
    code = code_world(world)
    write(world.alpha / "a.md")
    write(world.workbench / "w.md")
    snap = world.app().index.current()
    rows = {PurePath(f["path"]).relative_to(world.base).as_posix(): f for f in snap.files}
    assert "Code/.hidden/h.md" not in rows
    gamma = rows["Code/Suite/mono/Apps/gamma/STATUS.md"]
    assert (gamma["source"], gamma["project"], gamma["section"], gamma["dir"]) == ("project", "gamma", "code", ["Suite", "mono", "Apps", "gamma"])
    assert (gamma["where"], gamma["repo"], gamma["group"]) == ("repo", "mono", "Core")
    readme = rows["Code/Suite/mono/README.md"]
    assert (readme["source"], readme["project"], readme["section"], readme["dir"], readme["group"]) == ("code", None, "code", ["Suite", "mono"], "Core")
    assert (readme["root"], readme["repo"]) == (str(code / "Suite" / "mono"), "mono")
    assert rows["Code/lone/docs/decisions/0001-x.md"]["group"] == "Decisions"
    plain = rows["Code/plain/notes.md"]
    assert (plain["dir"], plain["where"], plain["repo"]) == (["plain"], "folder", None)
    assert (rows["Workspaces/alpha-dev/a.md"]["section"], rows["Workbench/w.md"]["section"]) == ("workspaces", None)
    assert sum(1 for f in snap.files if f["name"] == "STATUS.md") == 1  # the registered folder is listed once, in Code
    entry = next(s for s in snap.sources if s["source"] == "code")
    assert entry["count"] == 4 and not entry.get("missing")


def test_the_parts_of_a_repo_have_their_own_place_and_groups(world):
    """A suite nobody registered (a new user's PC): each app and library stands alone, the repo's own files stay at its top."""
    code = world.base / "Code"
    suite = code / "suite"
    (suite / ".git").mkdir(parents=True)
    for rel in ("README.md", "INSTALL.md", "Apps/README.md", "Apps/one/README.md", "Apps/one/docs/decisions/0001-x.md", "Apps/two/README.md",
                "Libs/core/README.md", "Libs/core/tests/golden/README.md", "docs/README.md"):
        write(suite / rel, "x\n")
    set_code_root(code)
    rows = {f["rel"]: (f["dir"], f["group"]) for f in world.app().index.current().files}
    assert rows["Apps/one/README.md"] == (["suite", "Apps", "one"], "Core")
    assert rows["Apps/one/docs/decisions/0001-x.md"] == (["suite", "Apps", "one"], "Decisions")
    assert rows["Apps/two/README.md"] == (["suite", "Apps", "two"], "Core")
    assert rows["Libs/core/tests/golden/README.md"] == (["suite", "Libs", "core"], "Other")
    assert rows["README.md"] == (["suite"], "Core") and rows["docs/README.md"] == (["suite"], "Other")
    assert rows["Apps/README.md"][0] == rows["INSTALL.md"][0] == ["suite"]


def test_repo_parts_need_two_readmes_below_the_top():
    from isaya_md.classify import repo_parts
    assert repo_parts(["README.md", "src/README.md"]) == set()
    assert repo_parts(["a/README.md", "b/readme.md", "b/c/README.md", "a/x/y/z/README.md"]) == {"a", "b"}
    assert repo_parts(["docs/README.md", "tests/a/README.md", "plugins/README.md", "plugins/p/README.md"]) == set()


def test_code_files_can_be_read_through_the_gate(world):
    from isaya_md import access
    code_world(world)
    app = world.app()
    row = next(f for f in app.index.current().files if f["name"] == "README.md" and "lone" in f["path"])
    assert access.check(app.index, row["path"])[0]["id"] == row["id"]


def test_a_missing_code_folder_is_a_source_with_missing_true(world):
    set_code_root(world.base / "NoCode")
    snap = world.app().index.current()
    entry = next(s for s in snap.sources if s["source"] == "code")
    assert entry["missing"] is True and entry["count"] == 0


def test_code_roots_stop_at_a_repo_and_skip_hidden_and_dependency_folders(tmp_path):
    (tmp_path / "suite" / "a" / ".git").mkdir(parents=True)
    (tmp_path / "suite" / "a" / "inner" / ".git").mkdir(parents=True)  # never looked into below a repo
    (tmp_path / "suite" / "b" / "x" / "y" / ".git").mkdir(parents=True)  # too deep: level 4
    (tmp_path / "node_modules" / "p" / ".git").mkdir(parents=True)
    (tmp_path / "loose").mkdir()
    (tmp_path / "file.md").write_text("x", encoding="utf-8")
    got = [p.relative_to(tmp_path).as_posix() for p in index.code_roots(tmp_path, {"node_modules"})]
    assert got == ["loose", "suite/a"]


def test_ignored_files_are_marked_and_git_is_asked_once_per_change():
    from isaya_md.ignored import Ignored
    calls = []

    class Done:
        def __init__(self, out, code=0):
            self.stdout, self.returncode = out, code

    def run(cmd, input, **kw):
        calls.append((cmd, input, kw.get("creationflags")))
        return Done(b"C:\\R\\drafts\\a.md\0")
    ig = Ignored(run)
    paths = {"C:\\R": ["C:\\R\\drafts\\a.md", "C:\\R\\b.md"]}
    assert ig.keys(paths) == {key("C:\\R\\drafts\\a.md")}
    assert ig.keys(paths) == {key("C:\\R\\drafts\\a.md")} and len(calls) == 1  # same files: no second call
    assert calls[0][0][-3:] == ["check-ignore", "--stdin", "-z"] and calls[0][1] == b"C:\\R\\b.md\0C:\\R\\drafts\\a.md"
    ig.keys({"C:\\R": ["C:\\R\\b.md"]})
    assert len(calls) == 2


def test_no_git_or_an_error_marks_nothing():
    from isaya_md.ignored import check

    def missing(*a, **kw):
        raise FileNotFoundError("git")

    class Failed:
        stdout, returncode = b"C:\\x.md\0", 128
    assert check("C:\\R", ["C:\\x.md"], missing) == frozenset()
    assert check("C:\\R", ["C:\\x.md"], lambda *a, **kw: Failed()) == frozenset()


def test_real_git_marks_ignored_files_in_code(world):
    import subprocess
    if shutil.which("git") is None:
        import pytest
        pytest.skip("no git")
    code = code_world(world)
    lone = code / "lone"
    shutil.rmtree(lone / ".git")
    subprocess.run(["git", "init", "-q", str(lone)], check=True)
    write(lone / ".gitignore", "drafts/\n")
    write(lone / "drafts" / "d.md", "x\n")
    snap = world.app().index.current()
    marks = {f["name"]: f.get("ignored", False) for f in snap.files if "lone" in f["path"]}
    assert marks == {"README.md": False, "0001-x.md": False, "d.md": True}
