"""places: the Terminal's folder rules (data, cache, claude, claude app) and app_folder. Only temp folders; env is passed in."""
import json
from pathlib import Path

import pytest

from isaya_core import places


def folders(tmp_path, env, app="APP"):
    return places.terminal_folders(app=tmp_path / app, env=env)


def test_nothing_happens_at_import_and_the_functions_do_not_raise_with_an_empty_env(tmp_path):
    f = places.terminal_folders(app=tmp_path / "app", env={})
    assert f.data is None and f.cache is None and f.app == tmp_path / "app"  # never the app folder
    assert f.claude == Path.home() / ".claude" and f.claude_app is None


def test_isaya_home_wins_and_empty_counts_as_unset(tmp_path):
    (tmp_path / "roam" / "iSaya").mkdir(parents=True)
    env = {"ISAYA_HOME": str(tmp_path / "h"), "APPDATA": str(tmp_path / "roam")}
    assert folders(tmp_path, env).data == tmp_path / "h"
    env["ISAYA_HOME"] = ""
    assert folders(tmp_path, env).data == tmp_path / "roam" / "iSaya"


def test_appdata_isaya_is_used_before_it_exists_and_nothing_is_made(tmp_path):
    env = {"APPDATA": str(tmp_path / "roam")}
    assert folders(tmp_path, env).data == tmp_path / "roam" / "iSaya"  # absent: still there, never the app folder
    assert not (tmp_path / "roam").exists()
    assert folders(tmp_path, {"APPDATA": ""}).data is None


def test_cache_follows_the_same_rule_with_its_own_names(tmp_path):
    (tmp_path / "loc" / "iSaya").mkdir(parents=True)
    env = {"LOCALAPPDATA": str(tmp_path / "loc")}
    assert folders(tmp_path, env).cache == tmp_path / "loc" / "iSaya"
    assert folders(tmp_path, {**env, "ISAYA_CACHE": str(tmp_path / "c")}).cache == tmp_path / "c"
    assert folders(tmp_path, {"LOCALAPPDATA": str(tmp_path / "loc2")}).cache == tmp_path / "loc2" / "iSaya"
    assert folders(tmp_path, {"LOCALAPPDATA": ""}).cache is None


def test_claude_and_claude_app(tmp_path):
    f = folders(tmp_path, {"CLAUDE_CONFIG_DIR": str(tmp_path / "cl"), "APPDATA": str(tmp_path / "roam")})
    assert f.claude == tmp_path / "cl" and f.claude_app == tmp_path / "roam" / "Claude"
    f = folders(tmp_path, {"CLAUDE_CONFIG_DIR": "", "APPDATA": ""})
    assert f.claude == Path.home() / ".claude" and f.claude_app is None


def test_temp_roots_and_home_are_strings():
    assert all(isinstance(x, str) for x in places.temp_roots())
    assert isinstance(places.home_dir(), str)


# ---------- app_folder ----------
@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_CORE_HOME", str(tmp_path / "core-home"))
    (tmp_path / "core-home").mkdir()
    monkeypatch.setattr(places, "CORE_DIR", tmp_path / "root" / "Libs" / "isaya-core")
    return tmp_path


def own(core):
    """An env of the test's own: the core home is read from it, never from the real environment."""
    return {"ISAYA_CORE_HOME": str(core / "core-home")}


def test_app_folder_reads_the_core_home_from_the_env_it_is_given(core, tmp_path):
    (core / "dev").mkdir()
    (tmp_path / "other-home").mkdir()
    (tmp_path / "other-home" / "device.json").write_text(json.dumps({"apps": {"Other": str(core / "dev")}}), encoding="utf-8")
    assert places.app_folder("Other", {"ISAYA_CORE_HOME": str(tmp_path / "other-home")}) == core / "dev"
    (core / "core-home" / "device.json").write_text(json.dumps({"apps": {"Other": str(core / "dev")}}), encoding="utf-8")
    assert places.app_folder("Other", {}) is None  # no core home in this env: under pytest the real default is refused
    assert places.app_folder("Other", {"APPDATA": str(core)}) is None  # nor does a given APPDATA get past the guard


def test_app_folder_env_var_wins(core):
    (core / "x").mkdir()
    assert places.app_folder("iSaya-Terminal", {"ISAYA_TERMINAL": str(core / "x")}) == core / "x"
    assert places.app_folder("iSaya-md", {"ISAYA_MD_REPO": str(core / "x")}) == core / "x"
    assert places.app_folder("iSaya-db", {"ISAYA_DB_REPO": str(core / "x")}) == core / "x"


def test_app_folder_env_var_missing_folder_gives_none_even_if_the_default_exists(core):
    (core / "root" / "Apps" / "iSaya-md").mkdir(parents=True)
    assert places.app_folder("iSaya-md", {"ISAYA_MD_REPO": str(core / "nope")}) is None


def test_app_folder_empty_env_var_counts_as_unset(core):
    (core / "root" / "Apps" / "iSaya-md").mkdir(parents=True)
    assert places.app_folder("iSaya-md", {"ISAYA_MD_REPO": ""}) == core / "root" / "Apps" / "iSaya-md"


def test_app_folder_device_json_then_the_libs_rule(core):
    (core / "root" / "Apps" / "Other").mkdir(parents=True)
    (core / "dev").mkdir()
    assert places.app_folder("Other", own(core)) == core / "root" / "Apps" / "Other"
    (core / "core-home" / "device.json").write_text(json.dumps({"apps": {"Other": str(core / "dev")}}), encoding="utf-8")
    assert places.app_folder("Other", own(core)) == core / "dev"
    (core / "core-home" / "device.json").write_text(json.dumps({"apps": {"Other": str(core / "gone")}}), encoding="utf-8")
    assert places.app_folder("Other", own(core)) is None


@pytest.mark.parametrize("apps", [[], "x", None, 3, {"Other": 5}, {"Other": ""}])
def test_app_folder_ignores_a_device_json_apps_entry_that_is_not_usable(core, apps):
    (core / "root" / "Apps" / "Other").mkdir(parents=True)
    (core / "core-home" / "device.json").write_text(json.dumps({"apps": apps}), encoding="utf-8")
    assert places.app_folder("Other", own(core)) == core / "root" / "Apps" / "Other"


def test_app_folder_unknown_name_missing_folder_and_a_relative_path(core):
    assert places.app_folder("Nope", own(core)) is None
    (core / "core-home" / "device.json").write_text(json.dumps({"apps": {"Nope": "rel/dir"}}), encoding="utf-8")
    assert places.app_folder("Nope", own(core)) is None


def test_app_folder_outside_a_libs_layout_is_none(core, monkeypatch):
    monkeypatch.setattr(places, "CORE_DIR", core / "elsewhere" / "isaya-core")
    assert places.app_folder("iSaya-Terminal", {}) is None


def test_terminal_folders_default_app_is_the_terminal_folder(core):
    (core / "root" / "Apps" / "iSaya-Terminal").mkdir(parents=True)
    assert places.terminal_folders(env={}).app == core / "root" / "Apps" / "iSaya-Terminal"
    assert places.terminal_folders(env={"ISAYA_TERMINAL": str(core / "gone")}).app is None
