"""places: overrides, the pytest guard, the Libs rule and device.json.

Tests of the real defaults switch the guard off (pytest sets PYTEST_CURRENT_TEST again at each test
phase, so the guard's own check is patched) and point APPDATA and CORE_DIR into tmp_path, so even
the default branches only ever look inside temp.
"""
import json
from pathlib import Path

import pytest

from conftest import ROOT
from isaya_core import places
from isaya_core.places import PlacesError


def _inside(path, root):
    path = Path(path).resolve()
    return path == root or root in path.parents


@pytest.fixture
def defaults(tmp_path, monkeypatch):
    """No overrides, no guard, APPDATA and the core folder inside tmp_path (core under <tmp>\\Libs)."""
    monkeypatch.delenv("ISAYA_DATA", raising=False)
    monkeypatch.delenv("ISAYA_CORE_HOME", raising=False)
    monkeypatch.setattr(places, "_under_pytest", lambda: False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(places, "CORE_DIR", tmp_path / "root" / "Libs" / "isaya-core")
    return tmp_path


def write_device(base, text):
    folder = base / "roaming" / "isaya-core"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "device.json").write_text(text, encoding="utf-8")
    return folder / "device.json"


# --- the test setup itself ---------------------------------------------------------------

def test_this_run_points_inside_its_temp_root():
    assert _inside(places.data_folder(), ROOT)
    assert _inside(places.core_home(), ROOT)


# --- overrides ---------------------------------------------------------------------------

def test_overrides_are_honoured(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", str(tmp_path / "d"))
    monkeypatch.setenv("ISAYA_CORE_HOME", str(tmp_path / "c"))
    assert places.data_folder() == tmp_path / "d"
    assert places.core_home() == tmp_path / "c"


def test_override_wins_over_device_json(defaults, monkeypatch):
    write_device(defaults, json.dumps({"data": str(defaults / "from-device")}))
    monkeypatch.setenv("ISAYA_DATA", str(defaults / "from-env"))
    assert places.data_folder() == defaults / "from-env"


@pytest.mark.parametrize("name", ["ISAYA_DATA", "ISAYA_CORE_HOME"])
def test_relative_override_is_refused(monkeypatch, name):
    monkeypatch.setenv(name, "relative\\folder")
    with pytest.raises(PlacesError, match=f"{name} must be an absolute path"):
        places.data_folder() if name == "ISAYA_DATA" else places.core_home()


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_override_counts_as_unset(defaults, monkeypatch, value):
    monkeypatch.setenv("ISAYA_DATA", value)
    monkeypatch.setenv("ISAYA_CORE_HOME", value)
    assert places.core_home() == defaults / "roaming" / "isaya-core"
    with pytest.raises(PlacesError, match="the iSaya data folder is not set"):
        places.data_folder()


# --- the pytest guard --------------------------------------------------------------------

def test_guard_sees_pytest():
    assert places._under_pytest()


def test_guard_refuses_data_default(monkeypatch):
    monkeypatch.delenv("ISAYA_DATA")
    with pytest.raises(PlacesError, match="refused under pytest: set ISAYA_DATA"):
        places.data_folder()


def test_guard_refuses_core_home_default(monkeypatch):
    monkeypatch.delenv("ISAYA_CORE_HOME")
    with pytest.raises(PlacesError, match="refused under pytest: set ISAYA_CORE_HOME"):
        places.core_home()


def test_guard_treats_empty_override_as_absent(monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", "")
    with pytest.raises(PlacesError, match="refused under pytest"):
        places.data_folder()


def test_data_guard_holds_even_with_core_home_set(monkeypatch, tmp_path):
    monkeypatch.delenv("ISAYA_DATA")
    monkeypatch.setenv("ISAYA_CORE_HOME", str(tmp_path))
    (tmp_path / "device.json").write_text(json.dumps({"data": str(tmp_path / "x")}), encoding="utf-8")
    with pytest.raises(PlacesError, match="refused under pytest"):
        places.data_folder()


# --- defaults ----------------------------------------------------------------------------

def test_core_home_default_is_appdata(defaults):
    assert places.core_home() == defaults / "roaming" / "isaya-core"


def test_core_home_without_appdata_is_a_clear_error(defaults, monkeypatch):
    monkeypatch.delenv("APPDATA")
    with pytest.raises(PlacesError, match="set ISAYA_CORE_HOME"):
        places.core_home()


def marked(folder):
    """A data folder with its marker, as setup leaves it."""
    return places.mark_data_folder(folder)


@pytest.mark.parametrize("parent", ["Libs", "libs", "Apps"])
def test_no_default_from_the_core_place(defaults, monkeypatch, parent):
    # Retired rule (ecosystem decision 0011): a core in <repo>\Libs no longer gives <repo>\Data.
    monkeypatch.setattr(places, "CORE_DIR", defaults / "root" / parent / "isaya-core")
    with pytest.raises(PlacesError, match="the iSaya data folder is not set: run setup"):
        places.data_folder()
    assert not (defaults / "root" / "Data").exists()


def test_device_json_data_path(defaults):
    marked(defaults / "Synced" / "Data")
    write_device(defaults, json.dumps({"data": str(defaults / "Synced" / "Data"), "other": 1}))
    assert places.data_folder() == defaults / "Synced" / "Data"


def test_device_json_with_bom(defaults):
    marked(defaults / "Bom")
    write_device(defaults, "﻿" + json.dumps({"data": str(defaults / "Bom")}))
    assert places.data_folder() == defaults / "Bom"


@pytest.mark.parametrize("content", [json.dumps({}), json.dumps({"data": None}), json.dumps({"data": ""})])
def test_device_json_without_data_is_a_clear_error(defaults, content):
    write_device(defaults, content)
    with pytest.raises(PlacesError, match='run setup .*or set "data" in .*device.json'):
        places.data_folder()


def test_device_json_folder_that_is_missing(defaults):
    write_device(defaults, json.dumps({"data": str(defaults / "Gone")}))
    with pytest.raises(PlacesError, match="does not exist"):
        places.data_folder()
    assert not (defaults / "Gone").exists()


def test_device_json_folder_without_marker(defaults):
    (defaults / "Other").mkdir()
    (defaults / "Other" / "notes.txt").write_text("x", encoding="utf-8")
    write_device(defaults, json.dumps({"data": str(defaults / "Other")}))
    with pytest.raises(PlacesError, match="has no isaya-data.json"):
        places.data_folder()


def test_device_json_folder_inside_a_git_tree(defaults):
    repo = defaults / "Code" / "iSaya"
    (repo / ".git").mkdir(parents=True)
    (repo / "Data").mkdir()
    (repo / "Data" / places.MARKER).write_text("{}", encoding="utf-8")  # even with a marker
    write_device(defaults, json.dumps({"data": str(repo / "Data")}))
    with pytest.raises(PlacesError, match="inside the git repo"):
        places.data_folder()


def test_mark_data_folder(defaults):
    folder = places.mark_data_folder(defaults / "New" / "Data")
    marker = json.loads((folder / places.MARKER).read_text(encoding="utf-8"))
    assert marker["format"] == places.MARKER_FORMAT
    (folder / places.MARKER).write_text('{"format": 1, "kept": true}', encoding="utf-8")
    places.mark_data_folder(folder)  # again: the marker is kept as it is
    assert json.loads((folder / places.MARKER).read_text(encoding="utf-8"))["kept"] is True


def test_mark_data_folder_refuses_a_git_tree(defaults):
    (defaults / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(PlacesError, match="inside the git repo"):
        places.mark_data_folder(defaults / "repo" / "Data")
    assert not (defaults / "repo" / "Data").exists()


@pytest.mark.parametrize("content, message", [
    ("", "not valid JSON"),
    ("{not json", "not valid JSON"),
    ("[1, 2]", "must hold a JSON object"),
    (json.dumps({"data": 5}), "must be a string"),
    (json.dumps({"data": ["a"]}), "must be a string"),
    (json.dumps({"data": "relative\\Data"}), "must be an absolute path"),
])
def test_broken_device_json_is_a_clear_error(defaults, content, message):
    write_device(defaults, content)
    with pytest.raises(PlacesError, match=message):
        places.data_folder()


def test_device_json_that_is_a_folder_is_a_clear_error(defaults):
    (defaults / "roaming" / "isaya-core" / "device.json").mkdir(parents=True)
    with pytest.raises(PlacesError, match="cannot read"):
        places.data_folder()


def test_nothing_is_created(defaults):
    places.core_home()
    with pytest.raises(PlacesError):
        places.data_folder()
    assert not (defaults / "roaming").exists()
    assert not (defaults / "root").exists()


# --- the check-apps helper ---------------------------------------------------------------

def test_check_helper_ignores_overrides_and_guard(tmp_path, monkeypatch):
    # PYTEST_CURRENT_TEST and both overrides stay set: the helper must ignore all three.
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    device = tmp_path / "roaming" / "isaya-core" / "device.json"
    device.parent.mkdir(parents=True)
    device.write_text(json.dumps({"data": str(tmp_path / "Synced" / "Data")}), encoding="utf-8")
    real = places._real_paths_for_check_apps()
    assert real["device_json"] == str(device)
    assert real["data"] == str(tmp_path / "Synced" / "Data")
    assert real["data_reason"] is None


def test_check_helper_reports_unknown_data_instead_of_raising(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(places, "CORE_DIR", tmp_path / "elsewhere" / "isaya-core")
    real = places._real_paths_for_check_apps()
    assert real["data"] is None
    assert "not set" in real["data_reason"]
