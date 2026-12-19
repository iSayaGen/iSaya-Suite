"""Opens iSaya Terminal: `python launch.py`, or a click on its shortcut (`--shortcut`).

1. Makes the data and cache folders if they are missing (paths.ensure_folders).
2. Finds the server, or starts it hidden, or replaces one that runs older code (isaya_core.launchkit). A server started here
   stops with the last window (isaya_core.lifetime); `python server.py` by hand keeps running.
3. Brings the open window to the front, or opens one in Chrome (chromeprofile.find_chrome).

When it cannot, it says why and what to do, and exits 1: on stderr, or in a small Windows message for a start from a shortcut,
which has no console. The server uses `kit()` and `code()` from here too, so both always mean the same window and the same code.
"""
import argparse
import re
import subprocess
import sys
import time

from isaya_terminal import chromeprofile  # lean profile flags + one-time tidy of Chrome's unused downloads
import core_boot
from isaya_terminal import paths

HERE = paths.APP
PORT = 8765
PING = "isaya-terminal"  # what /ping answers as `app`
TOKEN = re.compile(r'name="isaya-token" content="([^"]+)"')
TOKEN_HEADER = "X-Isaya-Token"
CODE = ("*.py", "isaya_terminal/**/*.py", "adapters/**/*.py")  # the server's code, for the fingerprint


def kit():
    """The shared launcher helpers for this app (isaya-core's launchkit). Needs the core."""
    from isaya_core import launchkit, windowid
    return launchkit.Kit("iSaya Terminal", PING, HERE, serve=("server.py",), app_id=windowid.APP_IDS["iSaya-Terminal"],
                         token=(TOKEN, TOKEN_HEADER), profile=paths.CACHE / "app-profile")


def code():
    """The fingerprint of this code (shown in /ping, compared by the launcher)."""
    from isaya_core import launchkit
    return launchkit.code_fingerprint(HERE, CODE)


def open_window(chrome, port, k, spawn=subprocess.Popen, own=True):
    """One window where it was closed last (isaya_core.windowplace) while that screen is connected, else over the whole main screen,
    with its own taskbar button and icon (ecosystem decision 0014)."""
    from isaya_core import launchkit, windowid, windowplace
    profile = k.profile_folder()
    chromeprofile.prune(profile)  # the window is closed right now, so the profile is free to tidy
    where = windowplace.flags(windowplace.load(paths.DATA), windowplace.screens())
    if not where:
        x, y, w, h = launchkit.work_area() or (0, 0, 1600, 900)
        where = [f"--window-position={x},{y}", f"--window-size={w},{h}"]
    window = spawn([str(chrome), f"--app=http://127.0.0.1:{port}/", f"--user-data-dir={profile}",
                    *where, *chromeprofile.FLAGS], **launchkit.QUIET)
    windowid.start(k.window_id(None if own else port), getattr(window, "pid", None))


def launch(port=PORT, spawn=subprocess.Popen, sleep=time.sleep, clock=time.monotonic, k=None):
    """Makes sure the server runs and its window is in front. Raises launchkit.Stop with what went wrong."""
    from isaya_core import launchkit
    k, other = k or kit(), None if port == PORT else port
    with k.alone(port):
        k.ready(port, code(), spawn, sleep, clock)
        windows = k.windows(other)
        if windows:
            k.front(windows)
            return
        chrome = chromeprofile.find_chrome()
        if chrome is None:
            raise launchkit.Stop(chromeprofile.missing_text())
        open_window(chrome, port, k, spawn, own=other is None)
        k.wait_for_window(other, sleep, clock)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="launch.py", description="Opens iSaya Terminal.")
    ap.add_argument("--port", type=int, default=PORT, help=f"port of the server (default: {PORT})")
    ap.add_argument("--shortcut", action="store_true", help="started by a shortcut: show an error in a small window")
    a = ap.parse_args(argv)

    def stop(text):
        core_boot.report("iSaya Terminal", text, window=a.shortcut)
        return 1
    if paths.CORE is None:  # no usable isaya-core: say so and start nothing
        return stop(paths.CORE_ERROR)
    from isaya_core import launchkit
    try:
        paths.ensure_folders()  # before the window opens: its browser profile goes into CACHE (decision 0006)
        if paths.DATA is None or paths.CACHE is None:
            return stop("The data folders are not known: APPDATA or LOCALAPPDATA is not set.")
        launch(a.port)
    except launchkit.Stop as e:
        return stop(str(e))
    except Exception as e:  # never silent: a shortcut has no console
        return stop(f"iSaya Terminal could not be opened ({e.__class__.__name__}: {e}).\n"
                    f'To see more, run this in PowerShell:\npython "{HERE / "launch.py"}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
