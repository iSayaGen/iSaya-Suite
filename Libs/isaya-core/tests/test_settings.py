"""settings: workspaces_root and adopt (write a missing key into device.json, once, marked)."""
import json
import threading

import pytest

from isaya_core import settings, store
from isaya_core.places import PlacesError

SRC = "iSaya-md local.json"
ABS = "C:\\Work\\Spaces" if __import__("os").name == "nt" else "/work/spaces"
OTHER = "C:\\Other" if __import__("os").name == "nt" else "/other"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_CORE_HOME", str(tmp_path / "ch"))
    return tmp_path / "ch"


def device(home):
    return json.loads((home / "device.json").read_text(encoding="utf-8"))


def test_workspaces_root_unset_when_no_file_and_nothing_is_created(home):
    assert settings.workspaces_root() is None
    assert not home.exists()


def test_workspaces_root_reads_device_json(home):
    home.mkdir()
    (home / "device.json").write_text(json.dumps({"workspaces_root": ABS}), encoding="utf-8")
    assert str(settings.workspaces_root()) == ABS
    (home / "device.json").write_text(json.dumps({"workspaces_root": ""}), encoding="utf-8")
    assert settings.workspaces_root() is None


def test_workspaces_root_refuses_relative_wrong_type_and_broken(home):
    home.mkdir()
    for text in (json.dumps({"workspaces_root": "rel\\x"}), json.dumps({"workspaces_root": 5}), "{nope", "", "[]"):
        (home / "device.json").write_text(text, encoding="utf-8")
        with pytest.raises(PlacesError):
            settings.workspaces_root()


def test_code_root_reads_device_json_and_is_never_guessed(home):
    assert settings.code_root() is None and not home.exists()
    home.mkdir()
    (home / "device.json").write_text(json.dumps({"workspaces_root": ABS}), encoding="utf-8")
    assert settings.code_root() is None  # no default from the core's own place
    (home / "device.json").write_text(json.dumps({"code_root": ABS}), encoding="utf-8")
    assert str(settings.code_root()) == ABS
    (home / "device.json").write_text(json.dumps({"code_root": " "}), encoding="utf-8")
    assert settings.code_root() is None
    for text in (json.dumps({"code_root": "rel\\x"}), json.dumps({"code_root": 5}), "{nope"):
        (home / "device.json").write_text(text, encoding="utf-8")
        with pytest.raises(PlacesError):
            settings.code_root()


def test_adopt_creates_the_file_and_the_folder_and_marks_it(home):
    assert settings.adopt("workspaces_root", ABS, SRC) is True
    got = device(home)
    assert got["workspaces_root"] == ABS
    assert got["copied"]["workspaces_root"]["from"] == SRC and len(got["copied"]["workspaces_root"]["on"]) == 10
    assert str(settings.workspaces_root()) == ABS


def test_adopt_an_app_folder_keeps_the_other_keys(home):
    home.mkdir()
    (home / "device.json").write_text(json.dumps({"data": ABS, "apps": {"iSaya-md": OTHER}, "x": 1}), encoding="utf-8")
    assert settings.adopt("apps.iSaya-Terminal", ABS, "iSaya-md local.json") is True
    got = device(home)
    assert got["data"] == ABS and got["x"] == 1 and got["apps"] == {"iSaya-md": OTHER, "iSaya-Terminal": ABS}
    assert "apps.iSaya-Terminal" in got["copied"]


def test_adopt_never_overwrites_a_present_key_even_when_different(home):
    home.mkdir()
    before = json.dumps({"workspaces_root": OTHER, "apps": {"iSaya-md": OTHER}})
    (home / "device.json").write_text(before, encoding="utf-8")
    assert settings.adopt("workspaces_root", ABS, SRC) is False
    assert settings.adopt("apps.iSaya-md", ABS, SRC) is False
    assert (home / "device.json").read_text(encoding="utf-8") == before


def test_adopt_treats_a_blank_value_as_missing(home):
    home.mkdir()
    (home / "device.json").write_text(json.dumps({"workspaces_root": " "}), encoding="utf-8")
    assert settings.adopt("workspaces_root", ABS, SRC) is True and device(home)["workspaces_root"] == ABS


@pytest.mark.parametrize("text", ["{nope", "", "[]", '{"apps": 3}', '{"copied": []}'])
def test_adopt_refuses_a_broken_file_and_leaves_it_as_it_is(home, text):
    home.mkdir()
    (home / "device.json").write_text(text, encoding="utf-8")
    with pytest.raises(PlacesError) as e:
        settings.adopt("workspaces_root", ABS, SRC)
    assert "device.json" in str(e.value) and "Nothing was changed" in str(e.value)
    assert (home / "device.json").read_text(encoding="utf-8") == text
    assert sorted(p.name for p in home.iterdir() if p.name.startswith("device")) == ["device.json"]  # not renamed aside


def test_adopt_refuses_a_relative_value_a_bad_key_and_a_non_text_value(home):
    with pytest.raises(PlacesError):
        settings.adopt("workspaces_root", "rel\\x", SRC)
    with pytest.raises(PlacesError):
        settings.adopt("workspaces_root", 5, SRC)
    for bad in ("data", "apps", "apps.", "apps.a.b", "copied"):
        with pytest.raises(ValueError):
            settings.adopt(bad, ABS, SRC)
    assert not home.exists()


def test_adopt_reads_a_bom_file(home):
    home.mkdir()
    (home / "device.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"data": ABS}).encode())
    assert settings.adopt("workspaces_root", ABS, SRC) is True
    assert device(home)["data"] == ABS


def test_two_adopts_at_once_both_land(home):
    errors = []

    def go(key, value):
        try:
            settings.adopt(key, value, SRC)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=go, args=(f"apps.A{n}", ABS)) for n in range(8)]
    threads.append(threading.Thread(target=go, args=("workspaces_root", ABS)))
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    got = device(home)
    assert got["workspaces_root"] == ABS and sorted(got["apps"]) == sorted(f"A{n}" for n in range(8))
    assert len(got["copied"]) == 9


def test_adopt_is_refused_by_a_held_lock(home, monkeypatch):
    monkeypatch.setattr(store, "LOCK_WAIT", 0.2)
    home.mkdir()
    (home / "device.json").write_text("{}", encoding="utf-8")
    with store.locked(home / settings.LOCK_FILE, "test"):
        result = []
        t = threading.Thread(target=lambda: result.append(_try()))
        t.start()
        t.join()
    assert isinstance(result[0], store.StoreError)


def _try():
    try:
        settings.adopt("workspaces_root", ABS, SRC)
    except Exception as e:
        return e


def test_the_pytest_guard_applies_without_an_override(monkeypatch):
    monkeypatch.delenv("ISAYA_CORE_HOME")
    with pytest.raises(PlacesError):
        settings.adopt("workspaces_root", ABS, SRC)
    with pytest.raises(PlacesError):
        settings.workspaces_root()
