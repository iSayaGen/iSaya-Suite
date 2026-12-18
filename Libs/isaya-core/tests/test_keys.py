"""keys: device-neutral keys, the roots table in device.json, and the round trip back to the local path."""
import json
import os

import pytest

from isaya_core import ids, keys, settings
from isaya_core.places import PlacesError

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the paths below are Windows paths")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_CORE_HOME", str(tmp_path / "ch"))
    monkeypatch.setenv("ISAYA_ROOT", "C:\\Example\\iSaya")
    monkeypatch.setattr(keys, "device", lambda: "BOX-1")
    return tmp_path / "ch"


def roots_file(home, table):
    home.mkdir(parents=True, exist_ok=True)
    (home / "device.json").write_text(json.dumps({"roots": table}), encoding="utf-8")


def test_home_is_the_override_and_under_pytest_nothing_else(monkeypatch):
    monkeypatch.setenv("ISAYA_ROOT", "C:\\Example\\iSaya")
    assert str(keys.home()) == "C:\\Example\\iSaya"
    monkeypatch.delenv("ISAYA_ROOT")
    assert keys.home() is None  # never the real folder in a test
    monkeypatch.setenv("ISAYA_ROOT", "relative")
    with pytest.raises(PlacesError):
        keys.home()


def test_home_from_device_json_and_never_from_the_core_place(env, monkeypatch):
    from isaya_core import places
    monkeypatch.delenv("ISAYA_ROOT")
    monkeypatch.setattr(places, "_under_pytest", lambda: False)
    monkeypatch.setattr(places, "CORE_DIR", env.parent / "Code" / "iSaya" / "Libs" / "isaya-core")
    assert keys.home() is None  # no "home" set: no home root, even with the core in a Libs folder (decision 0011)
    env.mkdir(parents=True, exist_ok=True)
    (env / "device.json").write_text(json.dumps({"home": "C:\\Private\\iSaya"}), encoding="utf-8")
    assert str(keys.home()) == "C:\\Private\\iSaya"
    assert keys.roots()["home"] == keys.home()
    monkeypatch.setenv("ISAYA_ROOT", "C:\\Example\\iSaya")
    assert str(keys.home()) == "C:\\Example\\iSaya"  # the override wins
    (env / "device.json").write_text(json.dumps({"home": "relative"}), encoding="utf-8")
    monkeypatch.delenv("ISAYA_ROOT")
    with pytest.raises(PlacesError, match='"home" in .*absolute'):
        keys.home()


def test_neutral_inside_home_and_back(env):
    p = "C:\\Example\\iSaya\\Workspaces\\demo\\notes\\Plan.md"
    k = keys.neutral(p)
    assert k == "home:Workspaces/demo/notes/Plan.md"  # the spelling as written, "/" between parts
    assert str(keys.local(k)) == p
    assert ids.path_key(keys.local(k)) == ids.path_key(p)
    assert keys.neutral("C:\\Example\\iSaya") == "home:" and str(keys.local("home:")) == "C:\\Example\\iSaya"
    assert keys.neutral("c:/example/ISAYA/x.md") == "home:x.md"  # case and slashes are folded for the comparison only


def test_the_deepest_root_wins_and_outside_every_root_is_device_only(env):
    roots_file(env, {"music": "C:\\Example\\iSaya\\Music", "docs": "D:\\Docs"})
    assert keys.neutral("C:\\Example\\iSaya\\Music\\a.md") == "music:a.md"
    assert keys.neutral("D:\\Docs\\x\\y.md") == "docs:x/y.md"
    assert keys.neutral("C:\\Example\\iSayaX\\a.md") == "local:BOX-1:C:\\Example\\iSayaX\\a.md"  # a sibling, not inside
    assert str(keys.local("local:BOX-1:C:\\Example\\iSayaX\\a.md")) == "C:\\Example\\iSayaX\\a.md"
    assert keys.local("local:box-1:C:\\x.md") is not None  # a computer name is compared without case
    assert keys.local("local:OTHER:C:\\x.md") is None  # another device's key has no path here
    assert keys.local("unknown:x.md") is None  # a label this device does not know


def test_keys_pass_through_and_bad_input(env):
    assert keys.neutral("home:already/a.md") == "home:already/a.md"
    assert not keys.is_key("C:\\x") and keys.is_key("home:x")  # a drive letter is never a label
    with pytest.raises(ValueError):
        keys.neutral("relative\\x.md")
    for bad in ("home:../x.md", "home:a/../b", "home:a\\b", "home:a//b", "home:./a", "nolabel", "", 5, None):
        assert keys.local(bad) is None
    assert keys.neutral("C:\\Example\\iSaya\\a\\..\\b.md").startswith("local:")  # never made relative across ".."


def test_a_key_never_leaves_its_root(env):
    # a synced comments.json or later.json could hold these: none may name a file outside the root
    for bad in ("home:C:/Windows/win.ini", "home:c:", "home:a/D:/x.md", "home:a.md:stream", "home:/Windows/win.ini",
                "home:a/C:"):
        assert keys.local(bad) is None, bad
    assert keys.neutral("C:\\Example\\iSaya\\a.md:x").startswith("local:")  # a stream is never made a home key
    assert str(keys.local("home:a/b.md")) == "C:\\Example\\iSaya\\a\\b.md"
    rare = "C:\\Example\\\u0130saya"  # a letter whose case folding changes the length: the check must not depend on it
    assert str(keys.local("xx:a.md", {"xx": rare})) == rare + "\\a.md"


def test_fold_folds_case_on_windows(env):
    assert keys.fold("home:Workspaces/A.md") == "home:workspaces/a.md"


def test_roots_table_is_checked(env):
    assert settings.roots() == {}
    for table in ({"home": "C:\\x"}, {"Local": "C:\\x"}, {"x": "C:\\x"}, {"1ab": "C:\\x"}, {"ok": "relative"}, {"ok": 5}, {"ok": ""}):
        roots_file(env, table)
        with pytest.raises(PlacesError):
            settings.roots()
    roots_file(env, {"my-docs_2": "D:\\Docs"})
    assert {k: str(v) for k, v in settings.roots().items()} == {"my-docs_2": "D:\\Docs"}
    (env / "device.json").write_text(json.dumps({"roots": ["no"]}), encoding="utf-8")
    with pytest.raises(PlacesError):
        settings.roots()


@pytest.mark.parametrize("name", ["\u0130x.md", "Stra\u00dfe.md", "\u00c9t\u00e9 \u2615.md", "x\u0301y.md"])
def test_unusual_letters_come_back_as_the_same_file(env, name):
    p = f"C:\\Example\\iSaya\\{name}"
    k = keys.neutral(p)
    assert ids.path_key(keys.local(k)) == ids.path_key(p)


def test_labels_are_one_in_any_case(env):
    roots_file(env, {"Music": "D:/Music", "music": "E:/Other"})
    with pytest.raises(PlacesError, match="twice"):
        settings.roots()
    roots_file(env, {"Music": "D:/Music"})
    assert keys.local("music:a.md") == keys.local("MUSIC:a.md") == keys.local("Music:a.md") is not None
