r"""`python run.py`: finds or starts the server, then shows the window.

A server that answers /ping as this app and runs this code is reused; one that runs older code finishes its work and is replaced.
Anything else on the port is reported, never touched. Windows says whether a window is open: then it comes to the front, also from
minimized, and no second one opens. These shared parts live in isaya-core (`isaya_core.launchkit`, one `kit` here); this file keeps
what is iSaya-md's own. A file reaches the page by its id, never as a path in a URL.

The window is Chrome in app mode with its own profile in %LOCALAPPDATA%\iSaya-md\app-profile. Every process goes
through `spawn`, so tests can run all of this without starting anything real.
"""
import http.client
import os
import re
import subprocess
import time

from isaya_core import launchkit as shared
from isaya_core import windowid
from isaya_core import windowplace as place
from isaya_core.ids import file_id
from isaya_core.launchkit import BROWSERS, DETACHED, OTHER, QUIET, WITH_WINDOW, Stop, find_browser  # noqa: F401 (the app's names for them)

from . import settings
from .app import APP_NAME, code
from .server import HOST, TOKEN_HEADER
from .settings import REPO, data_home

WIDE = 1100  # the page's breakpoint (shell.css): wider than this, Tree, Page and Map sit side by side
TOKEN = re.compile(r'<meta name="isaya-md-token" content="([^"]+)"')
# The helpers every iSaya app shares (isaya-core's launchkit). Tests patch this kit (its probe, its timings), never module names.
kit = shared.Kit("iSaya-md", APP_NAME, REPO, HOST, app_id=windowid.APP_IDS["iSaya-md"], token=(TOKEN, TOKEN_HEADER))


def other(port):
    """The port when it is not the app's own (--port): its window has an identity of its own (Kit.window_id). Else None."""
    return None if port == settings.load().port else port


def window_open(port):
    """True when Windows shows a window of the server on `port` (the server asks only after a long silence, before it stops)."""
    return bool(kit.windows(other(port)))


def window_flags(area):
    """Size and place the window so Tree, Page and Map sit side by side: the page puts them in a row above WIDE pixels.
    90 % of the work area, at least WIDE + some room when the screen has it, centred. Nothing when the area is unknown."""
    if not area:
        return []
    left, top, w, h = area
    width = min(w, max(int(w * 0.9), WIDE + 180))
    height = min(h, int(h * 0.9))
    return [f"--window-size={width},{height}", f"--window-position={left + (w - width) // 2},{top + (h - height) // 2}"]


def size_flags(saved=None, connected=None, area=None):
    """Where the window opens: where it was closed (isaya_core.windowplace) while that screen is connected, else wide on the main screen."""
    if saved is None:
        saved = place.load(data_home())
    return place.flags(saved, place.screens() if connected is None else connected) \
        or window_flags(shared.work_area() if area is None else area)


def open_window(port, wanted, spawn, env=None, area=None, saved=None, connected=None):
    """Open the app window on the server at `port` (optionally showing file id `wanted`); raises Stop when Chrome is missing."""
    url = f"http://{HOST}:{port}/" + (f"?open={wanted}" if wanted else "")
    browser = find_browser(env)
    if browser is None:
        raise Stop(f"Chrome was not found (the app needs Chrome). The server runs: open {url} in any browser.")
    # A window in the background keeps its heartbeat, or the launcher would think it gone and open a second one.
    # Chrome does not reopen an --app window where it was closed, so the launcher says where (size_flags).
    window = spawn([str(browser), f"--app={url}", f"--user-data-dir={kit.profile_folder(env)}", "--no-first-run", "--no-default-browser-check",
                    "--disable-background-timer-throttling", *size_flags(saved, connected, area)], **QUIET)
    windowid.start(kit.window_id(other(port)), getattr(window, "pid", None))  # its own taskbar button and icon (decision 0014)


def hand_over(port, wanted):
    """Gives a file id to the open window through /api/open."""
    try:
        code, _ = kit.post(port, "/api/open", {"id": wanted})
    except (OSError, http.client.HTTPException):
        raise Stop("The iSaya md server stopped answering.") from None
    if code != 200:
        raise Stop("The iSaya md server refused to open the file.")


def launch(port, file=None, spawn=subprocess.Popen, env=None, sleep=time.sleep, clock=time.monotonic):
    """Makes sure a server and a window exist, that the window is in front, and that `file` reaches the page. Raises Stop with
    what went wrong."""
    wanted = None
    if file is not None:
        path = os.path.abspath(file)  # abspath, not resolve: files are listed where they are found, links included
        if not os.path.isfile(path):
            raise Stop(f"No such file: {file}")
        wanted = file_id(path)
    with kit.alone(port):
        answer = kit.ready(port, code(), spawn, sleep, clock)
        windows = kit.windows(other(port))
        if windows and not answer.get("popout_only"):  # a pop-out alone: the main window is opened again beside it
            if wanted:
                hand_over(port, wanted)
            kit.front(windows)
        else:
            open_window(port, wanted, spawn, env)
            kit.wait_for_window(other(port), sleep, clock)
