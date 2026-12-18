"""ids and labels: ported from md's pathkey and classify.where tests."""
import hashlib
import os

from isaya_core import ids, labels


def test_path_key_folds_case_and_slashes_only():
    assert ids.path_key("C:/Example\\Notes/Readme.md") == os.path.normcase("C:/Example\\Notes/Readme.md")
    assert ids.path_key(r"C:\A\..\b.") == os.path.normcase(r"C:\A\..\b.")  # `..` and trailing dot stay


def test_file_id_is_sha256_of_the_key_16_hex_and_does_not_resolve():
    p = r"C:\Example\Notes\Sub\..\Readme.md"
    assert ids.file_id(p) == hashlib.sha256(ids.path_key(p).encode()).hexdigest()[:16]
    assert ids.file_id(p) != ids.file_id(r"C:\Example\Notes\Readme.md")
    assert len(ids.file_id(p)) == 16


def test_file_id_accepts_a_path_object_and_lone_surrogates(tmp_path):
    assert ids.file_id(tmp_path) == ids.file_id(str(tmp_path))
    assert len(ids.file_id("a\udc80b")) == 16


def test_where_workspace_repo_folder(tmp_path):
    ws = tmp_path / "Workspaces"
    (ws / "w").mkdir(parents=True)
    (ws / "w" / ".git").mkdir()  # a repo nested in a workspace: workspace wins
    repo, plain, wt = tmp_path / "repo", tmp_path / "plain", tmp_path / "wt"
    for d in (repo, plain, wt):
        d.mkdir()
    (repo / ".git").mkdir()
    (wt / ".git").write_text("gitdir: x", encoding="utf-8")  # a worktree: .git is a file
    assert labels.where(ws / "w", ws) == "workspace"
    assert labels.where(repo, ws) == "repo" and labels.where(wt, ws) == "repo"
    assert labels.where(plain, ws) == "folder" and labels.where(plain, None) == "folder"
    assert labels.where(ws, ws) == "workspace"


def test_where_a_folder_inside_a_monorepo_is_a_repo(tmp_path):
    mono = tmp_path / "mono"
    app = mono / "Apps" / "one"
    app.mkdir(parents=True)
    (mono / ".git").mkdir()
    assert labels.where(app, tmp_path / "Workspaces") == "repo"
    assert labels.where(mono, None) == "repo"
    assert labels.where(tmp_path, None) == "folder"  # only above, never below


def test_where_a_name_prefix_is_not_inside(tmp_path):
    (tmp_path / "ws").mkdir()
    (tmp_path / "wsx").mkdir()
    assert labels.where(tmp_path / "wsx", tmp_path / "ws") == "folder"


def test_root_of_takes_the_deepest_root_and_none_outside(tmp_path):
    outer, inner, other = tmp_path / "a", tmp_path / "a" / "repo", tmp_path / "ab"
    for d in (inner, other):
        d.mkdir(parents=True)
    f = inner / "x.md"
    assert labels.root_of(f, [str(outer), str(inner)]) == str(inner)
    assert labels.root_of(f, [str(inner), str(outer)]) == str(inner)
    assert labels.root_of(other / "y.md", [str(outer)]) is None  # a vs ab: not a prefix match
    assert labels.root_of(other / "y.md", [str(outer), str(other)]) == str(other)
    assert labels.root_of(tmp_path / "zzz.md", [str(outer), str(inner)]) is None
    assert labels.root_of(f, []) is None
    assert labels.root_of(inner, [str(inner)]) == str(inner)
