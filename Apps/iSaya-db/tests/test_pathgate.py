"""The path gate: every refused spelling is refused before the disk is touched, tricky but real names pass, and no reason
ever repeats the path."""
import os
import sys
from pathlib import Path

import pytest

from isaya_db import pathgate
from isaya_db.pathgate import GateError, check

REFUSED = [
    # empty, too long, NUL
    ("", "empty"), ("   ", "empty"), (None, "empty"), (b"C:\\x.db", "empty"),
    ("C:\\" + "a" * (pathgate.MAX_CHARS - 2), "too_long"),
    ("C:\\a\0b.db", "bad_char"),
    # URLs
    ("file:///C:/data/x.db", "url"), ("FILE:C:/data/x.db", "url"), ("file://server/share/x.db", "url"),
    # network and device-namespace spellings
    ("\\\\server\\share\\x.db", "network"), ("//server/share/x.db", "network"), ("\\\\?\\C:\\data\\x.db", "network"),
    ("\\\\.\\C:\\data\\x.db", "network"), ("\\\\?\\UNC\\server\\share\\x.db", "network"), ("/\\server\\share\\x.db", "network"),
    ("\\/server/share/x.db", "network"), ("\\\\.\\PhysicalDrive0", "network"),
    # not a full drive-letter path
    ("x.db", "not_full"), ("data\\x.db", "not_full"), (".\\x.db", "not_full"), ("..\\x.db", "not_full"),
    ("\\data\\x.db", "not_full"), ("/data/x.db", "not_full"), ("C:x.db", "not_full"), ("C:", "not_full"),
    ("1:\\x.db", "not_full"), ("CC:\\x.db", "not_full"), (" C:\\x.db", "not_full"),
    # alternate data streams
    ("C:\\data\\x.db:hidden", "stream"), ("C:\\data\\x.db::$DATA", "stream"), ("C:\\a:b\\x.db", "stream"),
    ("C:/data/x.db:$DATA", "stream"),
    # trailing dots and spaces in any part, and the . and .. parts with them
    ("C:\\data\\x.db.", "trailing"), ("C:\\data\\x.db ", "trailing"), ("C:\\data.\\x.db", "trailing"),
    ("C:\\data \\x.db", "trailing"), ("C:\\..\\x.db", "trailing"), ("C:\\data\\.\\x.db", "trailing"),
    ("C:/data/../x.db", "trailing"), ("C:\\data\\x.db...", "trailing"),
    # Windows device names, with or without an extension, in any part
    ("C:\\CON", "device"), ("C:\\con.db", "device"), ("C:\\data\\NUL.txt", "device"), ("C:\\Com1.db", "device"),
    ("C:\\LPT9", "device"), ("C:\\aux .db", "device"), ("C:\\COM\u00b9", "device"), ("C:\\CONIN$", "device"),
    ("C:/prn/x.db", "device"), ("C:\\data\\lpt1.tar.gz", "device"), ("C:\\COM0", "device"),
]


@pytest.fixture
def no_disk(monkeypatch):
    """Fails the test if anything after the spelling step runs."""
    def touched(*args, **kwargs):
        raise AssertionError("the disk was touched")
    monkeypatch.setattr(pathgate, "drive_type", touched)
    monkeypatch.setattr(pathgate.Path, "resolve", touched)


@pytest.mark.parametrize("raw, reason", REFUSED, ids=[repr(r)[:40] for r, _ in REFUSED])
def test_refused_spellings_never_touch_the_disk(no_disk, raw, reason):
    with pytest.raises(GateError) as refused:
        check(raw)
    assert refused.value.reason == reason
    assert str(refused.value) == pathgate.REASONS[reason]
    if isinstance(raw, str) and len(raw.strip()) > 3:  # the path itself, not a drive letter the example shares
        assert raw not in str(refused.value)


def test_an_unknown_reason_word_is_its_own_text():
    assert str(GateError("odd")) == "odd" and GateError("gone").reason == "gone"


def test_the_longest_allowed_spelling_passes_the_spelling_step(no_disk):
    pathgate.spelling("C:\\" + "a" * (pathgate.MAX_CHARS - 3))


ALLOWED = ["with space.db", "hash#1.db", "per%20cent.db", "na\u00efve-\u65e5\u672c.db", "no extension", "x.sqlite",
           "a&b;c=d,e+f!(g)[h]{i}'j'.db", "~tilde.db", "dots.in.the.name.db", "trailing-dash-.db"]


@pytest.mark.parametrize("name", ALLOWED)
def test_tricky_real_names_pass(tmp_path, name):
    folder = tmp_path / "folder with space #1 \u00e9"
    folder.mkdir()
    file = folder / name
    file.write_bytes(b"x")
    assert check(str(file)) == file.resolve()
    assert check(str(file).replace("\\", "/")) == file.resolve()


def test_a_doubled_separator_is_folded(tmp_path):
    file = tmp_path / "x.db"
    file.write_bytes(b"x")
    assert check(str(tmp_path) + "\\\\x.db") == file.resolve()


@pytest.mark.parametrize("make, reason", [
    (lambda base: base / "missing.db", "gone"),
    (lambda base: base / "missing" / "x.db", "gone"),
    (lambda base: base, "not_file"),
])
def test_what_is_not_a_file(tmp_path, make, reason):
    with pytest.raises(GateError) as refused:
        check(str(make(tmp_path)))
    assert refused.value.reason == reason


def test_a_file_used_as_a_folder_is_gone(tmp_path):
    file = tmp_path / "x.db"
    file.write_bytes(b"x")
    with pytest.raises(GateError) as refused:
        check(str(file) + "\\y.db")
    assert refused.value.reason == "gone"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file names")
@pytest.mark.parametrize("name", ["what?.db", "star*.db", "less<.db", "pipe|.db", 'quote".db'])
def test_names_windows_does_not_allow_are_refused_not_raised(tmp_path, name):
    with pytest.raises(GateError) as refused:
        check(str(tmp_path / name))
    assert refused.value.reason in ("unreadable", "gone")


def test_a_network_drive_is_refused_before_the_disk(tmp_path, monkeypatch):
    def touched(*args, **kwargs):
        raise AssertionError("the disk was touched")
    asked = []
    monkeypatch.setattr(pathgate, "drive_type", lambda root: asked.append(root) or pathgate.DRIVE_REMOTE)
    monkeypatch.setattr(pathgate.Path, "resolve", touched)
    with pytest.raises(GateError) as refused:
        check("z:\\data\\x.db")
    assert refused.value.reason == "network" and asked == ["Z:\\"]


def test_a_link_to_a_network_share_is_refused(tmp_path, monkeypatch):
    file = tmp_path / "x.db"
    file.write_bytes(b"x")
    monkeypatch.setattr(pathgate.Path, "resolve", lambda self, strict=False: Path("\\\\server\\share\\x.db"))
    with pytest.raises(GateError) as refused:
        check(str(file))
    assert refused.value.reason == "network"


def test_a_link_to_a_volume_without_a_drive_letter_is_refused(tmp_path, monkeypatch):
    file = tmp_path / "x.db"
    file.write_bytes(b"x")
    monkeypatch.setattr(pathgate.Path, "resolve", lambda self, strict=False: Path("\\\\?\\Volume{0}\\x.db"))
    with pytest.raises(GateError) as refused:
        check(str(file))
    assert refused.value.reason == "network"


def test_a_real_path_on_a_network_drive_is_refused(tmp_path, monkeypatch):
    file = tmp_path / "x.db"
    file.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(pathgate, "drive_type", lambda root: calls.append(root) or (pathgate.DRIVE_REMOTE if len(calls) > 1 else 3))
    with pytest.raises(GateError) as refused:
        check(str(file))
    assert refused.value.reason == "network" and len(calls) == 2


@pytest.mark.parametrize("error, reason", [(PermissionError, "no_access"), (OSError, "unreadable"), (ValueError, "unreadable"),
                                           (RuntimeError, "unreadable"), (NotADirectoryError, "gone")])
def test_disk_errors_become_reasons(tmp_path, monkeypatch, error, reason):
    def fails(self, strict=False):
        raise error("C:\\private\\x.db")
    monkeypatch.setattr(pathgate.Path, "resolve", fails)
    with pytest.raises(GateError) as refused:
        check(str(tmp_path / "x.db"))
    assert refused.value.reason == reason and "private" not in str(refused.value)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows drive types")
def test_the_system_drive_is_local():
    assert pathgate.drive_type("C:\\") in (2, 3, 6)  # removable, fixed or RAM disk, never remote


# ---- links read on paper (step 3)

def junction(link, target):
    """A real junction, as `mklink /J` makes it; the test is skipped where none can be made."""
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    except (ImportError, AttributeError, OSError) as e:
        pytest.skip(f"no junction here: {e}")
    return link


def no_resolve(monkeypatch):
    def touched(*args, **kwargs):
        raise AssertionError("the link was followed")
    monkeypatch.setattr(pathgate.Path, "resolve", touched)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
def test_a_junction_to_a_local_folder_passes(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "x.db").write_bytes(b"x")
    link = junction(tmp_path / "j", real)
    assert check(str(link / "x.db")) == (real / "x.db").resolve()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
def test_a_chain_of_junctions_is_walked(tmp_path):
    real = tmp_path / "real"
    (real / "sub").mkdir(parents=True)
    (real / "sub" / "x.db").write_bytes(b"x")
    second = junction(tmp_path / "j2", real)
    first = junction(tmp_path / "j1", second)
    assert check(str(first / "sub" / "x.db")) == (real / "sub" / "x.db").resolve()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
@pytest.mark.parametrize("target", [r"\\?\UNC\host\share\data", r"\??\UNC\host\share", r"\\host\share\data",
                                    "//host/share", r"\\?\Volume{00000000-0000-0000-0000-000000000000}\data", r"\\.\pipe\x"])
def test_a_junction_whose_target_is_a_share_is_refused_before_it_is_followed(tmp_path, monkeypatch, target):
    real = tmp_path / "real"
    real.mkdir()
    link = junction(tmp_path / "j", real)
    readlink = pathgate.os.readlink
    monkeypatch.setattr(pathgate.os, "readlink", lambda p: target if str(p) == str(link) else readlink(p))
    no_resolve(monkeypatch)
    with pytest.raises(GateError) as refused:
        check(str(link / "x.db"))
    assert refused.value.reason == "network" and "host" not in str(refused.value)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
def test_a_junction_to_a_network_drive_is_refused(tmp_path, monkeypatch):
    real = tmp_path / "real"
    real.mkdir()
    link = junction(tmp_path / "j", real)
    readlink = pathgate.os.readlink
    monkeypatch.setattr(pathgate.os, "readlink", lambda p: r"\\?\Z:\data" if str(p) == str(link) else readlink(p))
    monkeypatch.setattr(pathgate, "drive_type", lambda root: pathgate.DRIVE_REMOTE if root == "Z:\\" else 3)
    no_resolve(monkeypatch)
    with pytest.raises(GateError) as refused:
        check(str(link / "x.db"))
    assert refused.value.reason == "network"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
def test_a_loop_of_junctions_is_refused(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    second = junction(tmp_path / "j2", real)
    first = junction(tmp_path / "j1", second)
    os.rmdir(second)  # removes the junction, not its target
    junction(second, first)
    with pytest.raises(GateError) as refused:
        check(str(first / "x.db"))
    assert refused.value.reason == "unreadable"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows symbolic links")
def test_a_symlink_to_a_share_is_refused_before_any_access(tmp_path, monkeypatch):
    link = tmp_path / "x.db"
    try:
        os.symlink(r"\\host\share\x.db", link, target_is_directory=False)
    except OSError as e:
        pytest.skip(f"this process may not make symbolic links (developer mode or admin rights): {e}")
    no_resolve(monkeypatch)
    with pytest.raises(GateError) as refused:
        check(str(link))
    assert refused.value.reason == "network"


@pytest.mark.parametrize("folder, target, expected", [
    (r"C:\a\b", r"..\c", r"C:\a\c"), (r"C:\a", r"\d\e", r"C:\d\e"), (r"C:\a", "x", r"C:\a\x"),
    (r"C:\a", r"\\?\D:\x", r"D:\x"), (r"C:\a", "\\??\\D:\\x\\", r"D:\x"),
])
def test_link_targets_on_paper(monkeypatch, folder, target, expected):
    monkeypatch.setattr(pathgate, "drive_type", lambda root: 3)
    assert pathgate._target(folder, target) == expected


def test_a_drive_relative_target_is_refused(monkeypatch):
    monkeypatch.setattr(pathgate, "drive_type", lambda root: 3)
    with pytest.raises(GateError) as refused:
        pathgate._target(r"C:\a", "D:x")
    assert refused.value.reason == "unreadable"


@pytest.mark.parametrize("target", [r"C:\data\x.db:stream", r"C:\data\NUL", r"C:\data\x.db."])
def test_a_link_target_follows_the_spelling_rules(target):
    with pytest.raises(GateError):
        pathgate._target(r"C:\folder", target)
