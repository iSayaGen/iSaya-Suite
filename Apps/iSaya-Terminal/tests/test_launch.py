"""launch.py: the server and the window, and what it says when something is wrong. No real server, browser or window: the kit's
port, process and window calls are replaced (the kit itself is tested in isaya-core)."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import chromeprofile  # noqa: E402
import core_boot  # noqa: E402
import launch  # noqa: E402
from isaya_terminal import paths  # noqa: E402
from isaya_core import launchkit, windowid  # noqa: E402


@pytest.fixture
def kit(monkeypatch):
    """A kit that reaches nothing: `ready` is fine, no window is open. kit.log says what was asked of it."""
    k = launch.kit()
    k.log, k.open, k.window_seconds = [], [], 0
    monkeypatch.setattr(k, "ready", lambda port, code, *a: k.log.append(("ready", port, code)))
    monkeypatch.setattr(k, "windows", lambda port=None: list(k.open))
    monkeypatch.setattr(k, "front", lambda windows: k.log.append(("front", windows)) or True)
    monkeypatch.setattr(launch, "kit", lambda: k)
    monkeypatch.setattr(windowid, "start", lambda app_id, pid, spawn=None: k.log.append(("tag", app_id, pid)))
    return k


@pytest.fixture
def chrome(tmp_path, monkeypatch):
    monkeypatch.setattr(chromeprofile, "find_chrome", lambda env=None: tmp_path / "chrome.exe")
    return tmp_path / "chrome.exe"


class Spawn:
    pid = 77

    def __init__(self):
        self.calls = []

    def __call__(self, args, **kw):
        self.calls.append(args)
        return self


def test_it_opens_a_window_when_none_is_open(kit, chrome):
    spawn = Spawn()
    launch.launch(spawn=spawn)
    (args,) = spawn.calls
    assert args[0] == str(chrome) and "--app=http://127.0.0.1:8765/" in args
    assert f"--user-data-dir={paths.CACHE / 'app-profile'}" in args
    assert kit.log == [("ready", 8765, launch.code()), ("tag", "iSayaGen.iSayaTerminal", 77)]


def test_the_window_opens_where_it_was_closed(kit, chrome, tmp_path, monkeypatch):
    from isaya_core import windowplace
    monkeypatch.setattr(paths, "DATA", tmp_path)
    monkeypatch.setattr(launchkit, "work_area", lambda: (0, 0, 1500, 800))
    windowplace.save(tmp_path, {"x": -100, "y": -1253, "w": 1537, "h": 817, "screen": {"w": 2560, "h": 1440}})
    second = (2560, 1440, (-625, -1440, 1935, 0))
    for screens, place, size in (([second], "-100,-1253", "1537,817"), ([(1536, 864, (0, 0, 1536, 864))], "0,0", "1500,800")):  # there, then unplugged
        monkeypatch.setattr(windowplace, "screens", lambda s=screens: s)
        spawn = Spawn()
        launch.launch(spawn=spawn)
        assert f"--window-position={place}" in spawn.calls[0] and f"--window-size={size}" in spawn.calls[0]


def test_a_second_click_brings_the_open_window_to_the_front(kit, chrome):
    kit.open, spawn = [5], Spawn()
    launch.launch(spawn=spawn)
    assert spawn.calls == [] and kit.log[-1] == ("front", [5])


def test_another_port_has_its_own_window_identity(kit, chrome):
    launch.launch(port=9999, spawn=Spawn())
    assert ("tag", "iSayaGen.iSayaTerminal.9999", 77) in kit.log


def test_the_server_is_started_to_stop_with_its_window():
    spawn = Spawn()
    launch.kit().start_server(8765, spawn)
    assert spawn.calls == [[launchkit.pythonw(), str(ROOT / "server.py"), "8765", launchkit.WITH_WINDOW]]


@pytest.mark.parametrize("shortcut", [False, True])
def test_without_chrome_it_says_where_it_looked(kit, monkeypatch, capsys, shortcut):
    shown = []
    monkeypatch.setattr(core_boot, "_message", lambda title, text: shown.append(text))
    monkeypatch.setattr(chromeprofile, "find_chrome", lambda env=None: None)
    assert launch.main(["--shortcut"] if shortcut else []) == 1
    err = capsys.readouterr().err
    text = shown[0] if shortcut else err
    assert "Chrome not found (looked in:" in text and "http://127.0.0.1:8765" in text
    assert bool(shown) is shortcut and bool(err) is not shortcut


def test_every_reason_reaches_the_person(kit, monkeypatch):
    shown = []
    monkeypatch.setattr(core_boot, "_message", lambda title, text: shown.append((title, text)))

    def taken(*a):
        raise launchkit.Stop("Port 8765 is held by another program.")
    monkeypatch.setattr(kit, "ready", taken)
    assert launch.main(["--shortcut"]) == 1
    monkeypatch.setattr(kit, "ready", lambda *a: 1 / 0)  # something nobody thought of
    assert launch.main(["--shortcut"]) == 1
    monkeypatch.setattr(paths, "CORE", None)
    monkeypatch.setattr(paths, "CORE_ERROR", "iSaya Terminal cannot start: isaya-core was not found.")
    assert launch.main(["--shortcut"]) == 1
    assert [t for t, _ in shown] == ["iSaya Terminal"] * 3
    assert "held by another" in shown[0][1] and "ZeroDivisionError" in shown[1][1] and "isaya-core" in shown[2][1]


def test_help_starts_nothing():
    r = subprocess.run([sys.executable, str(ROOT / "launch.py"), "--help"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "--shortcut" in r.stdout
