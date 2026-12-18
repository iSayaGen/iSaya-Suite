"""Settings: the data folder, the port, and that every failure gives a reason without a path, never an error."""
import json
from pathlib import Path

import pytest

from isaya_db import settings


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No test here may read the real data folder."""
    for name in ("ISAYA_DB_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))


def env(home, **extra):
    return {"ISAYA_DB_HOME": str(home), **extra}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def test_data_folder(tmp_path):
    assert settings.data_home(env(tmp_path)) == tmp_path
    assert settings.data_home({"ISAYA_DB_HOME": "", "APPDATA": str(tmp_path)}) == tmp_path / "iSaya-db"


def test_the_environment_is_read_when_none_is_given(tmp_path):
    assert settings.data_home() == tmp_path / "isaya_db_home"


def test_missing_file_gives_defaults_and_a_reason(tmp_path):
    s = settings.load(env(tmp_path))
    assert s.home == tmp_path and s.port == 8768 == settings.DEFAULT_PORT
    assert "local.json" in s.reasons[0]


@pytest.mark.parametrize("data", ["{not json", "[1, 2]", b"\xff\xfe\x00"])
def test_broken_file_gives_defaults_and_a_reason(tmp_path, data):
    write(tmp_path / "local.json", data)
    s = settings.load(env(tmp_path))
    assert s.port == 8768 and s.reasons


def test_port_is_read(tmp_path):
    write(tmp_path / "local.json", json.dumps({"port": 9000}))
    assert settings.load(env(tmp_path)) == settings.Settings(home=tmp_path, port=9000, reasons=())


def test_bom_in_the_file_is_fine(tmp_path):
    write(tmp_path / "local.json", b'\xef\xbb\xbf{"port": 9001}')
    assert settings.load(env(tmp_path)).port == 9001


@pytest.mark.parametrize("port", [0, 65536, -1, "8000", True, 1.5, None])
def test_a_bad_port_is_ignored_with_a_reason(tmp_path, port):
    write(tmp_path / "local.json", json.dumps({"port": port}))
    s = settings.load(env(tmp_path))
    assert s.port == 8768
    assert bool(s.reasons) == (port is not None)


def test_reasons_never_name_a_path(tmp_path):
    """/api/status sends the reasons to the page."""
    for data in (None, "{not json", "[]", '{"port": "x"}'):
        if data is not None:
            write(tmp_path / "local.json", data)
        for reason in settings.load(env(tmp_path)).reasons:
            assert str(tmp_path) not in reason and tmp_path.name not in reason and "\\" not in reason


def test_example_file_is_valid(tmp_path):
    example = settings.REPO / "local.example.json"
    write(tmp_path / "local.json", example.read_bytes())
    assert settings.load(env(tmp_path)).reasons == ()


def test_load_does_not_work_out_the_terminal_folder(tmp_path):
    """That needs the core (resolve): load() only keeps what local.json says."""
    assert settings.load(env(tmp_path)).terminal is None and settings.load(env(tmp_path)).local_terminal is None


def test_terminal_from_local_json_is_only_kept_for_the_copy(tmp_path):
    write(tmp_path / "local.json", json.dumps({"terminal": str(tmp_path / "T")}))
    s = settings.load(env(tmp_path))
    assert s.terminal is None and s.local_terminal == tmp_path / "T" and s.reasons == ()


@pytest.mark.parametrize("value", ["relativeolder", 5, ["x"]])
def test_a_bad_terminal_is_ignored_with_a_reason_without_a_path(tmp_path, value):
    write(tmp_path / "local.json", json.dumps({"terminal": value}))
    s = settings.load(env(tmp_path))
    assert s.local_terminal is None
    assert len(s.reasons) == 1 and "terminal" in s.reasons[0] and "relative" not in s.reasons[0]


def test_a_relative_terminal_variable_is_ignored_with_a_reason(tmp_path):
    s = settings.load(env(tmp_path, ISAYA_TERMINAL="relative"))
    assert any("ISAYA_TERMINAL" in r for r in s.reasons)


# ---------- resolve: the Terminal's folder comes from isaya-core ----------
import os  # noqa: E402


def device():
    return json.loads((Path(os.environ["ISAYA_CORE_HOME"]) / "device.json").read_text(encoding="utf-8"))


def settle(tmp_path, core, local=None):
    write(tmp_path / "local.json", json.dumps(local or {}))
    return settings.resolve(settings.load(env(tmp_path)), core)


def test_local_json_terminal_is_copied_once_into_device_json_and_used(tmp_path, core, monkeypatch):
    monkeypatch.setenv("ISAYA_TERMINAL", "")
    folder = tmp_path / "T"
    folder.mkdir()
    s = settle(tmp_path, core, {"terminal": str(folder)})
    assert s.terminal == folder and device()["apps"] == {"iSaya-Terminal": str(folder)}
    assert device()["copied"]["apps.iSaya-Terminal"]["from"] == "iSaya-db local.json"
    other = tmp_path / "U"
    other.mkdir()
    assert settle(tmp_path, core, {"terminal": str(other)}).terminal == folder  # device.json keeps the first one
    assert json.loads((tmp_path / "local.json").read_text()) == {"terminal": str(other)}  # local.json is never written


def test_the_variable_wins_over_device_json_and_nothing_found_gives_none(tmp_path, core, monkeypatch):
    shared, from_env = tmp_path / "S", tmp_path / "E"
    shared.mkdir()
    from_env.mkdir()
    (Path(os.environ["ISAYA_CORE_HOME"])).mkdir(parents=True)
    (Path(os.environ["ISAYA_CORE_HOME"]) / "device.json").write_text(json.dumps({"apps": {"iSaya-Terminal": str(shared)}}), encoding="utf-8")
    monkeypatch.setenv("ISAYA_TERMINAL", str(from_env))
    assert settle(tmp_path, core).terminal == from_env
    monkeypatch.setenv("ISAYA_TERMINAL", "")
    assert settle(tmp_path, core).terminal == shared
    (Path(os.environ["ISAYA_CORE_HOME"]) / "device.json").unlink()
    monkeypatch.setattr(core.places, "CORE_DIR", tmp_path / "nolibs" / "isaya-core")
    assert settle(tmp_path, core).terminal is None


def test_a_broken_device_json_keeps_local_json_unread_and_says_so_without_a_path(tmp_path, core, monkeypatch):
    monkeypatch.setenv("ISAYA_TERMINAL", "")
    home = Path(os.environ["ISAYA_CORE_HOME"])
    home.mkdir(parents=True)
    (home / "device.json").write_text("{broken", encoding="utf-8")
    s = settle(tmp_path, core, {"terminal": str(tmp_path)})
    assert (home / "device.json").read_text() == "{broken" and any("device.json" in r for r in s.reasons)
    assert all(str(tmp_path) not in r and tmp_path.name not in r for r in s.reasons)


def test_a_fresh_device_with_no_terminal_and_no_data_folder_still_works(tmp_path, monkeypatch, core):
    """terminal None and no ISAYA_HOME or %APPDATA% iSaya folder: the design falls back to the default look, nothing raises."""
    from isaya_db.app import App
    for name in ("ISAYA_HOME", "ISAYA_CACHE", "ISAYA_TERMINAL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(core.places, "CORE_DIR", tmp_path / "nolibs" / "isaya-core")
    app = App(settings.Settings(home=tmp_path / "home", terminal=None))
    status = app.status()
    assert status["terminal"]["found"] is False and "device.json" in status["terminal"]["reason"]
    assert app.design.now()["default"] is True
