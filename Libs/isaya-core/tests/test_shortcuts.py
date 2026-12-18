"""shortcuts: real shortcut files, made and read by Windows itself, only ever in temp folders."""
import os
import sys
from pathlib import Path

import pytest

from isaya_core import shortcuts, windowid
from isaya_core.shortcuts import Link

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")


@pytest.fixture
def repo(tmp_path):
    """A clone with the three apps, in a folder with a space and a non-ASCII letter."""
    top = tmp_path / "Code für mich" / "iSaya-Suite"
    for folder, _, script, _ in shortcuts.APPS:
        (top / "Apps" / folder).mkdir(parents=True)
        (top / "Apps" / folder / script).write_text("", encoding="utf-8")
        (top / "Apps" / folder / shortcuts.ICON).write_bytes(b"")
    return top


@pytest.fixture
def python(tmp_path):
    folder = tmp_path / "Python"
    folder.mkdir()
    for name in ("python.exe", "pythonw.exe"):
        (folder / name).write_bytes(b"")
    return folder / "python.exe"


@pytest.fixture
def folders(tmp_path):
    out = {n: tmp_path / "shell" / n for n in ("start", "desktop", "taskbar")}
    for f in out.values():
        f.mkdir(parents=True)
    return out


def foreign(path):
    link = Link(os.environ["COMSPEC"], "/c exit", "", "", "Somebody.Else", "theirs")
    shortcuts.write(path, link)
    return path.read_bytes()


def actions(changes):
    return sorted((c.action, c.where, c.path.name) for c in changes)


def test_a_shortcut_reads_back_as_written(tmp_path):
    link = Link(str(tmp_path / "pythonw.exe"), f'"{tmp_path / "läunch.py"}" --shortcut', str(tmp_path), str(tmp_path / "i.ico"),
                "iSayaGen.Test", "About it")
    f = tmp_path / "x.lnk"
    shortcuts.write(f, link)
    assert shortcuts.read(f) == link
    assert [x.name for x in tmp_path.iterdir()] == ["x.lnk"]  # no temp file left


def test_what_the_shortcuts_say(repo, python):
    links = shortcuts.specs(repo, python)
    assert list(links) == ["iSaya Terminal", "iSaya md", "iSaya db"]
    for (folder, _name, script, _), link in zip(shortcuts.APPS, links.values()):
        app = repo / "Apps" / folder
        assert link.target == str(python.with_name("pythonw.exe")) and link.folder == str(app)
        assert link.arguments == f'"{app / script}" --shortcut'
        assert link.icon == str(app / "icon.ico") and link.app_id == windowid.APP_IDS[folder]


def test_an_app_that_is_not_there_gets_no_shortcut(repo, python):
    (repo / "Apps" / "iSaya-db" / "run.py").unlink()
    assert list(shortcuts.specs(repo, python)) == ["iSaya Terminal", "iSaya md"]


def test_install_then_again_then_remove(repo, python, folders):
    wanted = shortcuts.specs(repo, python)
    first = shortcuts.plan(wanted, folders)
    assert {c.action for c in first} == {"make"} and {c.where for c in first} == {"start"} and len(first) == 3
    assert len(shortcuts.apply(first)) == 3
    assert {c.action for c in shortcuts.plan(wanted, folders)} == {"same"}
    with_desktop = [c for c in shortcuts.plan(wanted, folders, desktop=True) if c.action != "same"]
    assert len(with_desktop) == 3 and {(c.action, c.where) for c in with_desktop} == {("make", "desktop")}
    shortcuts.apply(with_desktop)
    gone = shortcuts.plan_removal(folders)
    assert len(gone) == 6 and {c.action for c in gone} == {"remove"}
    shortcuts.apply(gone)
    assert not list(folders["start"].iterdir()) and not list(folders["desktop"].iterdir())


def test_a_moved_repo_or_python_is_repaired_in_place(repo, python, folders, tmp_path):
    shortcuts.apply(shortcuts.plan(shortcuts.specs(repo, python), folders, desktop=True))
    moved = tmp_path / "elsewhere"
    repo.rename(moved)
    changes = shortcuts.plan(shortcuts.specs(moved, python), folders)  # no desktop wish: ours there are repaired all the same
    assert len(changes) == 6 and {c.action for c in changes} == {"repair"}
    shortcuts.apply(changes)
    assert str(moved) in shortcuts.read(folders["desktop"] / "iSaya md.lnk").arguments


def test_a_renamed_or_moved_shortcut_of_ours_gets_no_twin(repo, python, folders):
    wanted = shortcuts.specs(repo, python)
    shortcuts.apply(shortcuts.plan(wanted, folders))
    (folders["start"] / "Tools").mkdir()
    (folders["start"] / "iSaya md.lnk").rename(folders["start"] / "Tools" / "Markdown.lnk")
    assert {c.action for c in shortcuts.plan(wanted, folders)} == {"same"}


def test_an_older_shortcut_of_ours_is_taken_over(repo, python, folders, tmp_path):
    """One made by hand before this existed: the same app ID, another icon, no flag."""
    old = Link(str(python), '"old\\launch.py"', str(tmp_path), str(tmp_path / "private.ico"), windowid.APP_IDS["iSaya-Terminal"], "")
    for where in folders:
        shortcuts.write(folders[where] / "iSaya Terminal.lnk", old)
    wanted = shortcuts.specs(repo, python)
    shortcuts.apply(shortcuts.plan(wanted, folders))
    for where in folders:  # the pin as well
        assert [f.name for f in folders[where].glob("iSaya Terminal*")] == ["iSaya Terminal.lnk"]
        assert shortcuts.read(folders[where] / "iSaya Terminal.lnk").same(wanted["iSaya Terminal"])
    assert not (folders["taskbar"] / "iSaya md.lnk").exists()  # nothing is ever pinned


def test_a_foreign_shortcut_is_never_touched(repo, python, folders):
    f = folders["start"] / "iSaya md.lnk"
    before = foreign(f)
    changes = shortcuts.plan(shortcuts.specs(repo, python), folders)
    assert ("foreign", "start", "iSaya md.lnk") in actions(changes)
    shortcuts.apply(changes)
    assert f.read_bytes() == before
    assert "iSaya md.lnk" not in [c.path.name for c in shortcuts.plan_removal(folders)]


def test_a_broken_file_is_not_ours(folders):
    (folders["start"] / "broken.lnk").write_bytes(b"nothing")
    assert shortcuts.ours(folders["start"]) == {}


def test_a_file_that_changed_hands_after_the_plan_stays(repo, python, folders):
    wanted = shortcuts.specs(repo, python)
    shortcuts.apply(shortcuts.plan(wanted, folders))
    removal = [c for c in shortcuts.plan_removal(folders) if c.path.name == "iSaya db.lnk"]
    before = foreign(folders["start"] / "iSaya db.lnk")
    with pytest.raises(shortcuts.ShortcutError):
        shortcuts.apply(removal)
    assert (folders["start"] / "iSaya db.lnk").read_bytes() == before


def test_a_pin_is_named_not_deleted(repo, python, folders):
    f = folders["taskbar"] / "iSaya Terminal.lnk"
    shortcuts.write(f, shortcuts.specs(repo, python)["iSaya Terminal"])
    (change,) = shortcuts.plan_removal(folders)
    assert change.action == "unpin" and "Unpin" in change.text
    assert shortcuts.apply([change]) == [] and f.exists()


def test_the_real_folders_are_out_of_reach_for_tests():
    with pytest.raises(RuntimeError):
        shortcuts.places()


def test_a_virtual_environment_gives_its_base_python(tmp_path, monkeypatch):
    base = tmp_path / "python.exe"
    base.write_bytes(b"")
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "venv" / "python.exe"))
    monkeypatch.setattr(sys, "_base_executable", str(base), raising=False)
    assert shortcuts.lasting_python() == (base, "")
    monkeypatch.setattr(sys, "_base_executable", str(tmp_path / "gone.exe"), raising=False)
    assert shortcuts.lasting_python()[0] is None


def test_every_app_has_its_window_id():
    assert {a[0] for a in shortcuts.APPS} == set(windowid.APP_IDS) and len(set(windowid.APP_IDS.values())) == 3
    assert all(isinstance(Path(a[2]), Path) for a in shortcuts.APPS)
