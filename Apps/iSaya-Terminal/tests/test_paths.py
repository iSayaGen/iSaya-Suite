"""Checks for paths.py: data and cache are the iSaya folders (never the app folder), and overrides always win."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from isaya_terminal import paths  # noqa: E402


def test_new_folders_are_used_before_they_exist_never_the_app_folder(tmp_path):
    env = {"APPDATA": str(tmp_path / "roaming"), "LOCALAPPDATA": str(tmp_path / "local")}
    data, cache, _ = paths.resolve(env, tmp_path / "app")
    assert data == tmp_path / "roaming" / "iSaya" and cache == tmp_path / "local" / "iSaya"
    assert not (tmp_path / "roaming").exists()  # worked out only, nothing made


def test_new_folders_are_used_once_they_exist(tmp_path):
    (tmp_path / "roaming" / "iSaya").mkdir(parents=True)
    (tmp_path / "local" / "iSaya").mkdir(parents=True)
    env = {"APPDATA": str(tmp_path / "roaming"), "LOCALAPPDATA": str(tmp_path / "local")}
    data, cache, _ = paths.resolve(env, tmp_path / "app")
    assert data == tmp_path / "roaming" / "iSaya" and cache == tmp_path / "local" / "iSaya"


def test_overrides_win(tmp_path):
    (tmp_path / "roaming" / "iSaya").mkdir(parents=True)
    env = {"APPDATA": str(tmp_path / "roaming"), "ISAYA_HOME": str(tmp_path / "mine"),
           "ISAYA_CACHE": str(tmp_path / "c"), "CLAUDE_CONFIG_DIR": str(tmp_path / "cc")}
    assert paths.resolve(env, tmp_path / "app") == (tmp_path / "mine", tmp_path / "c", tmp_path / "cc")


def test_claude_defaults_to_home_folder(tmp_path):
    assert paths.resolve({}, tmp_path)[2] == Path.home() / ".claude"


def test_app_is_the_code_folder():
    assert (paths.APP / "server.py").is_file() and (paths.APP / "index.html").is_file()


# ---------- the vault: no fallback, refused in unsafe places, created only by open_vault() ----------
def test_vault_unset_is_off(tmp_path):
    assert paths.vault_setting({}, tmp_path) is None
    assert paths.vault_setting({"ISAYA_VAULT": ""}, tmp_path) is None  # empty counts as unset
    assert paths.open_vault({}, tmp_path) == (None, 'Vault off: set ISAYA_VAULT or "vault" in local.json (see local.example.json)')
    assert list(tmp_path.iterdir()) == []  # nothing was created


def test_vault_env_beats_local_json(tmp_path):
    (tmp_path / "local.json").write_text(json.dumps({"vault": str(tmp_path / "from-json")}), encoding="utf-8")
    assert paths.vault_setting({}, tmp_path) == tmp_path / "from-json"
    assert paths.vault_setting({"ISAYA_VAULT": str(tmp_path / "from-env")}, tmp_path) == tmp_path / "from-env"


def test_vault_local_json_with_bom_works(tmp_path):
    (tmp_path / "local.json").write_text(json.dumps({"vault": str(tmp_path / "v")}), encoding="utf-8-sig")
    assert paths.vault_setting({}, tmp_path) == tmp_path / "v"


def test_vault_broken_or_odd_settings_are_off(tmp_path):
    (tmp_path / "local.json").write_text("{broken", encoding="utf-8")
    assert paths.vault_setting({}, tmp_path) is None
    for value in (["a"], 3, "", "relative\folder"):
        (tmp_path / "local.json").write_text(json.dumps({"vault": value}), encoding="utf-8")
        assert paths.vault_setting({}, tmp_path) is None, value
    assert paths.vault_setting({"ISAYA_VAULT": "relative"}, tmp_path) is None


def test_vault_refused_inside_or_around_the_app(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    assert "app folder" in paths.check_vault(app / "vault", app, {})
    assert "app folder" in paths.check_vault(tmp_path, app, {})  # would contain the app
    assert paths.check_vault(tmp_path / "elsewhere", app, {}) is None


def test_vault_refused_in_a_git_working_tree(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    why = paths.check_vault(repo / "sub" / "vault", tmp_path / "app", {})
    assert "git working tree" in why and "repo" in why
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: elsewhere", encoding="utf-8")  # a .git file: worktree or submodule
    assert "git working tree" in paths.check_vault(worktree / "vault", tmp_path / "app", {})


def test_vault_refused_under_onedrive(tmp_path):
    od = tmp_path / "Sync"
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        assert "OneDrive" in paths.check_vault(od / "vault", tmp_path / "app", {var: str(od)})
    assert "OneDrive" in paths.check_vault(tmp_path / "onedrive - Work" / "vault", tmp_path / "app", {})


def test_vault_refused_in_harness_folders(tmp_path):
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path / "cc"), "APPDATA": str(tmp_path / "roaming")}
    assert "Claude Code" in paths.check_vault(tmp_path / "cc" / "vault", tmp_path / "app", env)
    assert "Claude Code" in paths.check_vault(tmp_path / "cc", tmp_path / "app", env)
    assert "Claude app" in paths.check_vault(tmp_path / "roaming" / "Claude" / "v", tmp_path / "app", env)


def test_vault_refused_at_a_drive_root(tmp_path):
    root = Path(tmp_path.anchor)
    assert "drive root" in paths.check_vault(root, tmp_path / "app", {})


def test_vault_compare_ignores_case(tmp_path):
    app = tmp_path / "App"
    app.mkdir()
    assert "app folder" in paths.check_vault(Path(str(app).upper()) / "vault", app, {})


def test_open_vault_creates_folders_and_readme_once(tmp_path):
    v = tmp_path / "my-vault"
    env = {"ISAYA_VAULT": str(v)}
    assert paths.open_vault(env, tmp_path) == (v, "")
    for sub in ("store", "store/raw", "store/meta"):
        assert (v / sub).is_dir(), sub
    assert not (v / "library").exists()  # no generated library any more (decision 0010)
    readme = v / "README.md"
    text = readme.read_text(encoding="utf-8")
    assert "store" in text and "vault search" in text and "library" not in text
    readme.write_text("my own words", encoding="utf-8")
    assert paths.open_vault(env, tmp_path) == (v, "")
    assert readme.read_text(encoding="utf-8") == "my own words"  # never overwritten
    assert not list(v.glob("*.tmp"))


def test_open_vault_refused_creates_nothing(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    p, why = paths.open_vault({"ISAYA_VAULT": str(tmp_path / "repo" / "vault")}, tmp_path)
    assert p is None and why.startswith("Vault off: ") and "git" in why
    assert not (tmp_path / "repo" / "vault").exists()
