"""Finding Chrome (chromeprofile.find_chrome) in its usual places, and saying so clearly when it is missing:
isaya.py status / install, launch.py, thumbs.py. Every place here is a temp folder; Chrome is never started."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import chromeprofile  # noqa: E402
import isaya  # noqa: E402
from isaya_terminal import thumbs  # noqa: E402

REL = Path("Google") / "Chrome" / "Application" / "chrome.exe"


@pytest.fixture
def places(tmp_path):
    """An env with the three install places (all empty) and an empty PATH."""
    env = {"ProgramFiles": str(tmp_path / "pf"), "ProgramFiles(x86)": str(tmp_path / "pf86"),
           "LOCALAPPDATA": str(tmp_path / "local"), "PATH": str(tmp_path / "bin")}
    return env


def put_chrome(folder):
    p = Path(folder) / REL
    p.parent.mkdir(parents=True)
    p.write_bytes(b"")
    return p


@pytest.mark.parametrize("var", ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"])
def test_chrome_is_found_in_each_usual_place(places, var):
    assert chromeprofile.find_chrome(places) is None
    p = put_chrome(places[var])
    assert chromeprofile.find_chrome(places) == p


def test_program_files_wins_when_there_are_several(places):
    put_chrome(places["LOCALAPPDATA"])
    put_chrome(places["ProgramFiles(x86)"])
    pf = put_chrome(places["ProgramFiles"])
    assert chromeprofile.find_chrome(places) == pf


def test_chrome_on_path_is_the_last_resort(places, tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "chrome.exe").write_bytes(b"")
    assert chromeprofile.find_chrome(places).name.lower() == "chrome.exe"


def test_unset_variables_are_skipped_not_a_crash():
    assert chromeprofile.chrome_candidates({}) == []
    assert chromeprofile.find_chrome({}) is None
    assert "no install folders known" in chromeprofile.missing_text({})


def test_the_missing_text_names_every_place_and_what_to_do(places):
    text = chromeprofile.missing_text(places)
    assert text.startswith("Chrome not found")
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        assert str(Path(places[var]) / REL) in text
    assert "http://127.0.0.1:8765" in text


def test_no_fixed_chrome_path_is_left_in_the_code():
    for name in ("isaya.py", "launch.py", "isaya_terminal/thumbs.py"):
        assert "Program Files" not in (ROOT / name).read_text(encoding="utf-8"), name


# ---------- where "missing" is said ----------
def test_status_and_install_say_chrome_is_missing(tmp_path, monkeypatch, capsys):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(isaya, "SETTINGS", f)
    monkeypatch.setattr(isaya, "interactive", lambda: False)
    monkeypatch.setattr(isaya, "default_vault", lambda: tmp_path / "Vaults" / "iSaya-Vault")
    monkeypatch.setattr(chromeprofile, "find_chrome", lambda env=None: None)
    f.write_text(json.dumps({}), encoding="utf-8")
    assert isaya.main(["status"]) == 0
    assert "Browser        Chrome not found (looked in:" in capsys.readouterr().out
    assert isaya.main(["install", "--dry-run"]) == 0
    assert "Browser        Chrome not found (looked in:" in capsys.readouterr().out


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setattr(thumbs, "CACHE", tmp_path / "thumbs")
    monkeypatch.setattr(thumbs, "_told", [])
    monkeypatch.setattr(thumbs, "_busy", set())
    p = tmp_path / "page.html"
    p.write_text("<p>hi</p>", encoding="utf-8")
    return p


def test_thumbnails_without_chrome_warn_once_and_start_nothing(page, monkeypatch):
    notes, started = [], []
    monkeypatch.setattr(chromeprofile, "find_chrome", lambda env=None: None)
    monkeypatch.setattr(thumbs.threading, "Thread", lambda **kw: started.append(kw))
    for _ in range(3):
        assert thumbs.get(page, "0123456789abcdef", 8765, warn=notes.append) is None
    assert started == [] and len(notes) == 1 and notes[0].startswith("No thumbnails for HTML previews: Chrome not found")


def test_thumbnails_use_the_chrome_that_was_found(page, monkeypatch, tmp_path):
    started = []

    class FakeThread:
        def __init__(self, target, args, daemon):
            started.append(args)

        def start(self):
            pass

    chrome = tmp_path / "chrome.exe"
    monkeypatch.setattr(chromeprofile, "find_chrome", lambda env=None: chrome)
    monkeypatch.setattr(thumbs.threading, "Thread", FakeThread)
    assert thumbs.get(page, "0123456789abcdef", 8765) is None
    assert len(started) == 1 and started[0][0] == chrome and started[0][1] == "0123456789abcdef"  # Chrome asks /file by id
