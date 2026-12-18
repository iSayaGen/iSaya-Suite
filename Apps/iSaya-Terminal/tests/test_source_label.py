r"""The source label on Markdown preview rows: <project> <chip> (ws / repo / folder), worked out on the server.
Fixtures are synthetic folders under tmp_path."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """setup(projects, workspaces=None) -> with_source; the projects are the registry, workspaces the device.json folder."""
    monkeypatch.setattr(paths, "FOLDERS", paths.FOLDERS._replace(temp_roots=()))  # tmp_path itself lies in temp
    monkeypatch.delenv("ISAYA_VAULT", raising=False)

    def run(projects, workspaces=None):
        monkeypatch.setattr(server, "vault", lambda: {"projects": projects})
        monkeypatch.setattr(server.core_settings, "workspaces_root", lambda: workspaces)
        return server.with_source

    return run


def md(folder, name="a.md"):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    f.write_text("# x\n", encoding="utf-8")
    return str(f)


def src(fn, path, **extra):
    (row,) = fn([{"preview": path, "ts": 1, **extra}])
    return row["src"]


def test_ws_repo_and_folder(tmp_path, setup):
    wsroot = tmp_path / "work" / "spaces"
    ws, repo, plain = wsroot / "alpha", tmp_path / "work" / "beta", tmp_path / "work" / "gamma"
    (repo / ".git").mkdir(parents=True)
    projects = [{"name": n, "path": str(p)} for n, p in (("Alpha", ws), ("Beta", repo), ("Gamma", plain))]
    fn = setup(projects, wsroot)
    assert src(fn, md(ws)) == {"project": "Alpha", "where": "ws"}
    assert src(fn, md(repo)) == {"project": "Beta", "where": "repo"}
    assert src(fn, md(plain)) == {"project": "Gamma", "where": "folder"}


def test_workspaces_root_unset_gives_repo_or_folder_only(tmp_path, setup):
    ws = tmp_path / "work" / "spaces" / "alpha"
    repo = tmp_path / "work" / "beta"
    repo.mkdir(parents=True)
    (repo / ".git").write_text("gitdir: elsewhere", encoding="utf-8")  # a worktree's .git is a file
    fn = setup([{"name": "Alpha", "path": str(ws)}, {"name": "Beta", "path": str(repo)}], None)
    assert src(fn, md(ws))["where"] == "folder"
    assert src(fn, md(repo))["where"] == "repo"


def test_deepest_root_wins(tmp_path, setup):
    outer, inner = tmp_path / "work" / "outer", tmp_path / "work" / "outer" / "pkg" / "inner"
    fn = setup([{"name": "Outer", "path": str(outer)}, {"name": "Inner", "path": str(inner)}])
    assert src(fn, md(inner))["project"] == "Inner"
    assert src(fn, md(outer / "docs"))["project"] == "Outer"


def test_no_root_means_no_label_and_other_rows_pass_through(tmp_path, setup):
    proj = tmp_path / "work" / "p"
    fn = setup([{"name": "P", "path": str(proj)}])
    assert src(fn, md(tmp_path / "elsewhere")) is None
    page = [{"preview": str(tmp_path / "x.html"), "ts": 1}]
    assert fn(page) == [{"preview": str(tmp_path / "x.html"), "ts": 1}]  # no "src" key on other kinds


def test_session_and_all_files_rows_agree(tmp_path, setup, monkeypatch):
    proj = tmp_path / "work" / "p"
    f = md(proj, "notes.md")
    fn = setup([{"name": "P", "path": str(proj)}])
    server._pf_cache.update(t=0, data=None)
    (listed,) = [r for r in fn(server.project_files()) if r["preview"] == f]
    assert listed["src"] == src(fn, f, cwd=str(proj), pid="x") == {"project": "P", "where": "folder"}


def test_html_characters_stay_in_the_data_for_esc(tmp_path, setup):
    proj = tmp_path / "work" / "p"
    fn = setup([{"name": "<b>&P", "path": str(proj)}])
    assert src(fn, md(proj))["project"] == "<b>&P"  # the page runs it through esc()


def test_a_root_that_is_gone_gives_no_label(tmp_path, setup):
    gone = tmp_path / "work" / "gone"
    fn = setup([{"name": "Gone", "path": str(gone)}])
    assert src(fn, str(gone / "a.md")) is None


def test_input_rows_are_not_changed(tmp_path, setup):
    proj = tmp_path / "work" / "p"
    fn = setup([{"name": "P", "path": str(proj)}])
    row = {"preview": md(proj), "ts": 1}
    fn([row])
    assert "src" not in row
