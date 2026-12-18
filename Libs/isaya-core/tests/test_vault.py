r"""vault (read half): the setting, the refused places and projects.json. Ported from the Terminal's test_paths.py
(vault parts) and test_groups.py (registry read parts). All synthetic: tmp folders, made-up paths like C:\work\demo."""
import json
from pathlib import Path

import pytest

from isaya_core import vault
from isaya_core.vault import check_vault


def refused(p, tmp_path, env=None, claude=None, claude_app=None):
    return check_vault(p, tmp_path / "app", claude or tmp_path / "claude-code", claude_app, env or {})


# ---------- vault_setting ----------
def test_vault_unset_is_off(tmp_path):
    assert vault.vault_setting({}, tmp_path) is None
    assert vault.vault_setting({"ISAYA_VAULT": ""}, tmp_path) is None  # empty counts as unset
    assert vault.vault_setting({}, None) is None  # no local.json folder given
    assert list(tmp_path.iterdir()) == []  # nothing was created


def test_vault_env_beats_local_json(tmp_path):
    (tmp_path / "local.json").write_text(json.dumps({"vault": str(tmp_path / "from-json")}), encoding="utf-8")
    assert vault.vault_setting({}, tmp_path) == tmp_path / "from-json"
    assert vault.vault_setting({"ISAYA_VAULT": str(tmp_path / "from-env")}, tmp_path) == tmp_path / "from-env"


def test_vault_local_json_with_bom_works(tmp_path):
    (tmp_path / "local.json").write_text(json.dumps({"vault": str(tmp_path / "v")}), encoding="utf-8-sig")
    assert vault.vault_setting({}, tmp_path) == tmp_path / "v"


def test_vault_broken_or_odd_settings_are_off(tmp_path):
    (tmp_path / "local.json").write_text("{broken", encoding="utf-8")
    assert vault.vault_setting({}, tmp_path) is None
    for value in (["a"], 3, "", "   ", "relative\\folder"):
        (tmp_path / "local.json").write_text(json.dumps({"vault": value}), encoding="utf-8")
        assert vault.vault_setting({}, tmp_path) is None, value
    (tmp_path / "local.json").write_text("[]", encoding="utf-8")  # not an object
    assert vault.vault_setting({}, tmp_path) is None
    assert vault.vault_setting({"ISAYA_VAULT": "relative"}, tmp_path) is None


# ---------- check_vault ----------
def test_vault_refused_inside_or_around_the_app(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    assert "app folder" in refused(app / "vault", tmp_path)
    assert "app folder" in refused(tmp_path, tmp_path)  # would contain the app
    assert refused(tmp_path / "elsewhere", tmp_path) is None


def test_vault_refused_in_a_git_working_tree(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    why = refused(repo / "sub" / "vault", tmp_path)
    assert "git working tree" in why and "repo" in why
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: elsewhere", encoding="utf-8")  # a .git file: worktree or submodule
    assert "git working tree" in refused(worktree / "vault", tmp_path)


def test_vault_refused_under_onedrive(tmp_path):
    od = tmp_path / "Sync"
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        assert "OneDrive" in refused(od / "vault", tmp_path, env={var: str(od)})
    assert "OneDrive" in refused(tmp_path / "onedrive - Work" / "vault", tmp_path)


def test_vault_refused_in_harness_folders(tmp_path):
    cc, app_folder = tmp_path / "cc", tmp_path / "roaming" / "Claude"
    assert "Claude Code" in refused(cc / "vault", tmp_path, claude=cc, claude_app=app_folder)
    assert "Claude Code" in refused(cc, tmp_path, claude=cc, claude_app=app_folder)
    assert "Claude app" in refused(app_folder / "v", tmp_path, claude=cc, claude_app=app_folder)
    assert refused(tmp_path / "v", tmp_path, claude=cc, claude_app=None) is None  # no Claude app folder known


def test_vault_refused_at_a_drive_root(tmp_path):
    assert "drive root" in refused(Path(tmp_path.anchor), tmp_path)


def test_vault_compare_ignores_case(tmp_path):
    app = tmp_path / "App"
    app.mkdir()
    assert "app folder" in check_vault(Path(str(app).upper()) / "vault", app, tmp_path / "cc", None, {})


def test_the_messages_are_the_terminals(tmp_path):
    app = (tmp_path / "app").resolve()
    assert refused(app / "v", tmp_path) == f"the vault may not be inside the app folder or contain it ({app})"
    assert refused(tmp_path / "x", tmp_path, env={"OneDrive": str(tmp_path)}) == f"the vault may not be under OneDrive ({tmp_path})"
    assert vault.VAULT_UNSET == 'set ISAYA_VAULT or "vault" in local.json (see local.example.json)'


def test_check_never_raises(tmp_path):
    assert check_vault(None, tmp_path, tmp_path, None, {}).startswith("the vault folder could not be checked (")


def test_check_creates_nothing(tmp_path):
    refused(tmp_path / "a" / "b" / "vault", tmp_path)
    assert list(tmp_path.iterdir()) == []


# ---------- projects.json ----------
def write_projects(v, body):
    f = Path(v) / "store" / "meta" / "projects.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    return f


def proj(name, *paths_, commit=None):
    return {"name": name, "paths": list(paths_), "git_root_commit": commit}


def test_missing_projects_json_is_an_empty_registry(tmp_path):
    assert vault.read_projects(tmp_path) == ({"version": 1, "projects": {}}, "")
    assert list(tmp_path.iterdir()) == []  # nothing created
    data, _ = vault.read_projects(tmp_path)
    data["projects"]["x"] = 1
    assert vault.EMPTY == {"version": 1, "projects": {}}  # a fresh copy each time


def test_good_projects_json_is_read(tmp_path):
    body = {"version": 1, "projects": {"demo": proj("Demo", r"C:\work\demo", r"D:\copies\demo-old", commit="abc1234")}}
    write_projects(tmp_path, body)
    assert vault.read_projects(tmp_path) == (body, "")


def test_unknown_fields_are_tolerated_and_kept(tmp_path):
    body = {"version": 2, "future": [1], "projects": {"a": {**proj("A", r"C:\work\a"), "colour": "#ff0000"},
                                                      "b": {"name": "B", "paths": []}}}  # no git_root_commit at all
    write_projects(tmp_path, body)
    assert vault.read_projects(tmp_path) == (body, "")


def test_a_bom_is_fine(tmp_path):
    f = write_projects(tmp_path, "")
    f.write_text(json.dumps({"version": 1, "projects": {}}), encoding="utf-8-sig")
    assert vault.read_projects(tmp_path)[1] == ""


@pytest.mark.parametrize("body, why", [
    ("{broken", "projects.json unreadable (JSONDecodeError: "),
    ("", "projects.json unreadable (JSONDecodeError: "),
    ("[]", "projects.json unreadable (ValueError: projects.json has an unexpected shape)"),
    ({"version": 1}, "projects.json unreadable (ValueError: projects.json has an unexpected shape)"),
    ({"version": 1, "projects": []}, "projects.json unreadable (ValueError: projects.json has an unexpected shape)"),
    ({"version": 1, "projects": {"x": {"name": 3, "paths": []}}},
     "projects.json unreadable (ValueError: projects.json has an unexpected entry (x))"),
    ({"version": 1, "projects": {"x": {"name": "X", "paths": [3]}}},
     "projects.json unreadable (ValueError: projects.json has an unexpected entry (x))"),
    ({"version": 1, "projects": {"x": {"name": "X", "paths": [], "git_root_commit": 5}}},
     "projects.json unreadable (ValueError: projects.json has an unexpected entry (x))"),
])
def test_broken_or_wrong_shape_is_unreadable_and_never_written(tmp_path, body, why):
    f = write_projects(tmp_path, body)
    before = f.read_bytes()
    data, error = vault.read_projects(tmp_path)
    assert data is None and error.startswith(why) and len(error) <= 300
    assert f.read_bytes() == before
    assert sorted(p.name for p in f.parent.iterdir()) == ["projects.json"]


def test_check_is_exported_for_the_writer():
    good = {"version": 1, "projects": {"a": proj("A", r"C:\a")}}
    assert vault.check(good) is good
    with pytest.raises(ValueError):
        vault.check({"projects": {"a": "nope"}})


def test_lp_and_read_json_strict(tmp_path):
    f = tmp_path / "x.json"
    assert vault.read_json_strict(f, {"d": 1}) == {"d": 1}
    f.write_text("{bad", encoding="utf-8")
    with pytest.raises(ValueError):
        vault.read_json_strict(f, {})
    long = tmp_path / ("d" * 120) / ("e" * 120) / "f.json"
    vault.lp(long)  # no error; on Windows the long-path form
    if vault.os.name == "nt":
        assert vault.lp(r"C:\a\..\b") == "\\\\?\\C:\\b"
        assert vault.lp(r"\\server\share\x") == "\\\\?\\UNC\\server\\share\\x"
        assert vault.lp("\\\\?\\C:\\b") == "\\\\?\\C:\\b"
