"""Settings and the Terminal bridge: every failure gives a reason, none raises."""
import json
import sys
from pathlib import Path

from conftest import write
from isaya_md import settings, terminal


def env(home, **extra):
    return {"ISAYA_MD_HOME": str(home), **extra}


def test_data_folder(tmp_path):
    assert settings.data_home(env(tmp_path)) == tmp_path
    assert settings.data_home({"ISAYA_MD_HOME": "", "APPDATA": str(tmp_path)}) == tmp_path / "iSaya-md"


def test_missing_file_gives_defaults_and_a_reason(tmp_path):
    s = settings.load(env(tmp_path))
    assert s.port == 8767 and s.workbench is None and s.terminal is None and s.local_terminal is None
    assert "local.json" in s.reasons[0]


def test_broken_file_gives_defaults_and_a_reason(tmp_path):
    for text in ("{not json", "[1, 2]", b"\xff\xfe\x00"):
        write(tmp_path / "local.json", text)
        s = settings.load(env(tmp_path))
        assert s.port == 8767 and s.reasons


def test_values_are_read(tmp_path):
    workbench = tmp_path / "workbench"
    write(tmp_path / "local.json", json.dumps({"terminal": str(tmp_path / "t"), "workbench": str(workbench), "library": "", "port": 9000, "leak_terms": ["x"]}))
    s = settings.load(env(tmp_path))
    assert (s.local_terminal, s.terminal, s.workbench, s.library, s.port, s.reasons) == (tmp_path / "t", None, workbench, None, 9000, ())


def test_bom_in_the_file_is_fine(tmp_path):
    write(tmp_path / "local.json", b'\xef\xbb\xbf{"port": 9001}')
    assert settings.load(env(tmp_path)).port == 9001


def test_the_terminal_folder_is_not_worked_out_without_the_core(tmp_path):
    write(tmp_path / "local.json", json.dumps({"terminal": str(tmp_path / "a")}))
    s = settings.load(env(tmp_path, ISAYA_TERMINAL=str(tmp_path / "b")))
    assert s.terminal is None and s.local_terminal == tmp_path / "a"
    assert settings.load(env(tmp_path, ISAYA_TERMINAL="relative")).reasons[-1].startswith("$ISAYA_TERMINAL")


def test_old_names_are_still_read_with_a_note_and_the_file_is_left(tmp_path):
    raw = json.dumps({"lab": str(tmp_path / "l"), "knowledge": str(tmp_path / "k")})
    write(tmp_path / "local.json", raw)
    s = settings.load({"ISAYA_MD_HOME": str(tmp_path)})
    assert (s.workbench, s.library) == (tmp_path / "l", tmp_path / "k")
    assert len(s.reasons) == 2 and all("old name" in r for r in s.reasons)
    assert (tmp_path / "local.json").read_text(encoding="utf-8") == raw


def test_new_names_win_over_old_ones_when_both_are_set(tmp_path):
    write(tmp_path / "local.json", json.dumps({"workbench": str(tmp_path / "new"), "lab": str(tmp_path / "old")}))
    s = settings.load({"ISAYA_MD_HOME": str(tmp_path)})
    assert s.workbench == tmp_path / "new" and len(s.reasons) == 1 and "ignored" in s.reasons[0]


def test_an_empty_new_name_does_not_fall_back_to_the_old_one(tmp_path):
    write(tmp_path / "local.json", json.dumps({"library": "", "knowledge": str(tmp_path / "old")}))
    s = settings.load({"ISAYA_MD_HOME": str(tmp_path)})
    assert s.library is None


def test_bad_values_are_ignored_with_a_reason(tmp_path):
    write(tmp_path / "local.json", json.dumps({"workbench": 5, "library": "relative\\folder", "port": True}))
    s = settings.load(env(tmp_path))
    assert s.workbench is None and s.library is None and s.port == 8767 and len(s.reasons) == 3
    write(tmp_path / "local.json", json.dumps({"port": 70000}))
    assert settings.load(env(tmp_path)).port == 8767


def test_terminal_missing_never_raises(tmp_path, core):
    before = list(sys.path)
    t = terminal.load(tmp_path / "nothing", core)
    assert not t.found and "ISAYA_TERMINAL" in t.reason
    v = t.projects()
    assert v.state == "none" and v.reason == terminal.NOT_INSTALLED
    assert t.events_log() is None and isinstance(t.later_open(), list)  # the Later notes need only the core
    assert sys.path == before


def test_a_folder_with_launch_py_is_the_terminal(tmp_path, core):
    write(tmp_path / "launch.py", "")
    t = terminal.load(tmp_path, core)
    assert t.found and t.reason == ""
    assert t.projects().state == "none" and t.projects().reason == terminal.OPEN_ONCE


def test_the_later_notes_never_import_terminal_code(tmp_path, monkeypatch, core):
    """The Terminal's own package is never imported: the Later notes come from isaya_core.notes."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "isaya_terminal", raising=False)
    write(tmp_path / "launch.py", "")
    for name in ("__init__.py", "notes.py"):
        write(tmp_path / "isaya_terminal" / name, "this is not python" + chr(10))
    t = terminal.load(tmp_path, core)
    assert t.found and isinstance(t.later_open(), list) and "isaya_terminal" not in sys.modules
    assert str(tmp_path) not in sys.path and str(tmp_path.resolve()) not in sys.path


# ---------- resolve: the two settings that moved to isaya-core's device.json ----------
import os  # noqa: E402


WS_LOCAL, WS_SHARED = str(Path("C:/ws-local")) if os.name == "nt" else "/ws-local", str(Path("C:/ws-shared")) if os.name == "nt" else "/ws-shared"


def device_file():
    return Path(os.environ["ISAYA_CORE_HOME"]) / "device.json"


def device():
    return json.loads(device_file().read_text(encoding="utf-8"))


def put_device(**data):
    device_file().parent.mkdir(parents=True, exist_ok=True)
    device_file().write_text(json.dumps(data), encoding="utf-8")


def settle(tmp_path, core, local=None, **extra):
    """load() and resolve() for this local.json; the core reads os.environ, so ISAYA_TERMINAL goes there (monkeypatch undoes it)."""
    write(tmp_path / "local.json", json.dumps(local or {}))
    return settings.resolve(settings.load(env(tmp_path)), core)


def test_workspaces_root_only_in_local_json_is_copied_once_and_local_json_is_left(tmp_path, core):
    s = settle(tmp_path, core, {"workspaces_root": WS_LOCAL})
    assert str(s.workspaces_root) == WS_LOCAL and not any("differs" in r for r in s.reasons)
    got = device()
    assert got["workspaces_root"] == WS_LOCAL and got["copied"]["workspaces_root"]["from"] == "iSaya-md local.json"
    assert json.loads((tmp_path / "local.json").read_text()) == {"workspaces_root": WS_LOCAL}


def test_workspaces_root_only_in_device_json(tmp_path, core):
    put_device(workspaces_root=WS_SHARED)
    before = device_file().read_text()
    s = settle(tmp_path, core)
    assert str(s.workspaces_root) == WS_SHARED and device_file().read_text() == before


def test_workspaces_root_equal_in_both_says_nothing(tmp_path, core):
    put_device(workspaces_root=WS_SHARED)
    s = settle(tmp_path, core, {"workspaces_root": WS_SHARED.upper() if os.name == "nt" else WS_SHARED})
    assert str(s.workspaces_root) == WS_SHARED and not any("workspaces_root" in r for r in s.reasons)


def test_workspaces_root_spelled_another_way_is_the_same_folder(tmp_path, core):
    """Compared resolved (isaya_core.places.is_inside both ways), so `..` or a trailing slash is not a difference."""
    put_device(workspaces_root=WS_SHARED)
    other = os.path.join(WS_SHARED, "sub", "..") + os.sep
    s = settle(tmp_path, core, {"workspaces_root": other})
    assert str(s.workspaces_root) == WS_SHARED and not any("workspaces_root" in r for r in s.reasons)


def test_workspaces_root_different_in_both_uses_the_shared_one_and_says_so(tmp_path, core):
    put_device(workspaces_root=WS_SHARED)
    s = settle(tmp_path, core, {"workspaces_root": WS_LOCAL})
    assert str(s.workspaces_root) == WS_SHARED
    assert '"workspaces_root" in local.json differs from the shared setting (device.json); the shared one is used.' in s.reasons
    assert device()["workspaces_root"] == WS_SHARED and "copied" not in device()


def test_workspaces_root_in_neither(tmp_path, core):
    s = settle(tmp_path, core)
    assert s.workspaces_root is None and not device_file().exists()


def test_a_broken_device_json_is_not_touched_and_local_json_still_serves(tmp_path, core):
    device_file().parent.mkdir(parents=True, exist_ok=True)
    device_file().write_text("{broken", encoding="utf-8")
    s = settle(tmp_path, core, {"workspaces_root": WS_LOCAL, "terminal": str(tmp_path)})
    assert str(s.workspaces_root) == WS_LOCAL and any("device.json" in r for r in s.reasons)
    assert device_file().read_text() == "{broken" and [p.name for p in device_file().parent.iterdir() if p.suffix == ".json"] == ["device.json"]


def test_the_terminal_in_local_json_is_copied_once_into_device_json_and_found(tmp_path, core, monkeypatch):
    monkeypatch.setenv("ISAYA_TERMINAL", "")
    folder = tmp_path / "T"
    folder.mkdir()
    s = settle(tmp_path, core, {"terminal": str(folder)})
    assert s.terminal == folder and device()["apps"] == {"iSaya-Terminal": str(folder)}
    assert device()["copied"]["apps.iSaya-Terminal"]["from"] == "iSaya-md local.json"
    other = tmp_path / "U"
    other.mkdir()
    write(tmp_path / "local.json", json.dumps({"terminal": str(other)}))  # changed later: device.json keeps the first one
    assert settings.resolve(settings.load(env(tmp_path)), core).terminal == folder


def test_the_terminal_lookup_order(tmp_path, core, monkeypatch):
    shared, from_env = tmp_path / "S", tmp_path / "E"
    shared.mkdir()
    from_env.mkdir()
    put_device(apps={"iSaya-Terminal": str(shared)})
    monkeypatch.setenv("ISAYA_TERMINAL", str(from_env))
    assert settle(tmp_path, core).terminal == from_env  # the variable wins
    monkeypatch.setenv("ISAYA_TERMINAL", "")
    assert settle(tmp_path, core).terminal == shared  # then device.json


def test_no_terminal_anywhere_gives_none(tmp_path, core, monkeypatch):
    monkeypatch.setenv("ISAYA_TERMINAL", "")
    monkeypatch.setattr(core.places, "CORE_DIR", tmp_path / "nolibs" / "isaya-core")  # not in a Libs layout
    assert settle(tmp_path, core).terminal is None
