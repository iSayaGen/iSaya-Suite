"""windowid: the taskbar identity of an app window (decision 0014). The real Windows calls run on a small window of this test
process; the loop and `start` run on fakes. No browser is started."""
import ctypes
import os
import sys

import pytest

from isaya_core import windowid

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows taskbar identity")


@pytest.fixture
def window():
    """A real, visible top-level window of this process (class 'Static', so tests pass cls='Static')."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_void_p, ctypes.c_void_p]
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    hwnd = user32.CreateWindowExW(0, "Static", "windowid test", 0x10000000, 0, 0, 50, 50, None, None, None, None)  # WS_VISIBLE
    assert hwnd
    yield hwnd
    user32.DestroyWindow(hwnd)


@windows_only
def test_set_and_read_back(window):
    assert windowid.app_id_of(window) == ""
    assert windowid.set_app_id(window, "iSayaGen.Test") is True
    assert windowid.app_id_of(window) == "iSayaGen.Test"


@windows_only
def test_finds_only_windows_of_the_process_and_class(window):
    assert window in windowid.windows_of(os.getpid(), "Static")
    assert window not in windowid.windows_of(os.getpid() + 1, "Static")
    assert window not in windowid.windows_of(os.getpid())  # not a Chrome window


@windows_only
def test_tag_once_tags_each_window_once(window):
    done = set()
    assert windowid.tag_once(os.getpid(), "iSayaGen.Test", done, "Static") >= 1
    assert window in done
    assert windowid.tag_once(os.getpid(), "iSayaGen.Test", done, "Static") == 0


@windows_only
def test_process_alive():
    assert windowid.process_alive(os.getpid()) is True
    assert windowid.process_alive(0x7FFFFFF0) is False


@windows_only
def test_run_ends_when_the_process_has_no_window_for_too_long(monkeypatch):
    clock = iter(range(0, 10_000, 20))
    monkeypatch.setattr(windowid, "process_alive", lambda pid, api=None: True)
    monkeypatch.setattr(windowid, "windows_of", lambda pid, cls=windowid.CHROME_CLASS, api=None: [])
    windowid.run(1234, "iSayaGen.Test", sleep=lambda s: None, clock=lambda: next(clock))  # returns instead of looping forever


@windows_only
def test_run_tags_a_window_and_ends_with_the_process(window, monkeypatch):
    alive = iter([True, True, False])
    monkeypatch.setattr(windowid, "process_alive", lambda pid, api=None: next(alive))
    windowid.run(os.getpid(), "iSayaGen.Run", cls="Static", sleep=lambda s: None)
    assert windowid.app_id_of(window) == "iSayaGen.Run"


def test_start_runs_this_file_detached():
    calls = []
    windowid.start("iSayaGen.Test", 4321, spawn=lambda cmd, **kw: calls.append((cmd, kw)))
    if sys.platform == "win32":
        (cmd, kw), = calls
        assert cmd[1].endswith("windowid.py") and cmd[2:] == ["4321", "iSayaGen.Test"] and kw["stdout"] is not None
    else:
        assert calls == []


def test_start_never_raises_and_ignores_no_pid():
    def boom(*a, **k):
        raise OSError("no")
    windowid.start("iSayaGen.Test", 4321, spawn=boom)
    windowid.start("iSayaGen.Test", None, spawn=boom)


@windows_only
def test_find_by_the_app_id(window):
    name = f"iSayaGen.Find.{os.getpid()}"  # another test run may be going on
    assert windowid.find(name, cls="Static") == []
    windowid.set_app_id(window, name)
    assert windowid.find(name, cls="Static") == [window]
    assert windowid.find(name, profile="C:\\no\\such\\profile", cls="Static") == [window]
    assert windowid.find("iSayaGen.Other", profile="C:\\no\\such\\profile", cls="Static") == []


def test_find_gives_nothing_when_windows_cannot_say(monkeypatch):
    def boom(*a, **k):
        raise OSError("no")
    monkeypatch.setattr(windowid, "windows_of", boom)
    assert windowid.find("iSayaGen.Find") == []


def test_show_nothing():
    assert windowid.show([]) is False


@windows_only
def test_show_restores_every_window_and_puts_the_first_on_top():
    """On a fake of Windows' calls: no real window may jump to the front during a test run."""
    calls = []

    class User:
        front = 99

        def __getattr__(self, name):
            def call(*a):
                calls.append((name, *a))
                return {"IsIconic": a[0] == 2 if a else 0, "GetForegroundWindow": self.front, "GetWindowThreadProcessId": 7,
                        "AttachThreadInput": 1}.get(name, 1)
            return call

    class Refuses(User):
        pass

    class Kernel:
        def GetCurrentThreadId(self):
            return 5
    user = User()
    user.front = 1
    assert windowid.show([1, 2], {"user32": user, "kernel32": Kernel()}) is True
    assert ("ShowWindow", 2, 9) in calls and ("ShowWindow", 1, 9) not in calls and ("SetForegroundWindow", 1) in calls
    calls.clear()
    assert windowid.show([1], {"user32": Refuses(), "kernel32": Kernel()}) is False
    assert ("FlashWindow", 1, True) in calls and calls.count(("AttachThreadInput", 5, 7, False)) == 1
