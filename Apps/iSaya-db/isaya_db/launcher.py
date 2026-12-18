r"""`python run.py`: finds or starts the server, then shows the window.

A server that answers /ping as this app and runs this code is reused; one that runs older code finishes its work and is replaced.
Anything else on the port is reported, never touched. Windows says whether a window is open: then it comes to the front, also from
minimized, and no second one opens. These shared parts live in isaya-core (`isaya_core.launchkit`, one `kit` here); this file keeps
what is iSaya-db's own.

`--open PATH` puts the path through the path gate first. Then the path travels only in a POST body to /api/open, which answers an
opaque id; a path never goes into a URL. A live window gets the id on its next tick, a new window opens at /?open=<id>.

The window is Chrome in app mode with its own profile in %LOCALAPPDATA%\iSaya-db\app-profile. Every process goes
through `spawn`, so tests can run all of this without starting anything real.
"""
import http.client
import json
import os
import re
import subprocess
import time

from isaya_core import launchkit as shared
from isaya_core import windowid
from isaya_core import windowplace
from isaya_core.launchkit import BROWSERS, DETACHED, OTHER, QUIET, WITH_WINDOW, Stop, find_browser  # noqa: F401 (the app's names for them)

from . import pathgate, settings
from .app import APP_NAME, code_fingerprint
from .server import HOST, TOKEN_HEADER
from .settings import REPO

TOKEN = re.compile(r'<meta name="isaya-db-token" content="([^"]+)"')
SOURCE_ID = re.compile(r"[0-9a-f]{16}")
# The helpers every iSaya app shares (isaya-core's launchkit). Tests patch this kit (its probe, its timings), never module names.
kit = shared.Kit("iSaya-db", APP_NAME, REPO, HOST, app_id=windowid.APP_IDS["iSaya-db"], token=(TOKEN, TOKEN_HEADER))


def other(port):
    """The port when it is not the app's own (--port): its window has an identity of its own (Kit.window_id). Else None."""
    return None if port == settings.load().port else port


def window_open(port):
    """True when Windows shows a window of the server on `port` (the server asks only after a long silence, before it stops)."""
    return bool(kit.windows(other(port)))


def window_flags(area):
    """90 % of the work area, centred. Nothing when the area is unknown."""
    if not area:
        return []
    left, top, w, h = area
    width, height = int(w * 0.9), int(h * 0.9)
    return [f"--window-size={width},{height}", f"--window-position={left + (w - width) // 2},{top + (h - height) // 2}"]


def size_flags(saved=None, connected=None, area=None):
    """Where the window opens: where it was closed (isaya_core.windowplace) while that screen is connected, else centred on the
    main screen."""
    if saved is None:
        saved = windowplace.load(settings.load().home)
    return windowplace.flags(saved, windowplace.screens() if connected is None else connected) \
        or window_flags(shared.work_area() if area is None else area)


def open_window(port, source_id, spawn, env=None, area=None, saved=None, connected=None):
    url = f"http://{HOST}:{port}/" + (f"?open={source_id}" if source_id else "")
    browser = find_browser(env)
    if browser is None:
        raise Stop(f"Chrome was not found (the app needs Chrome). The server runs: open {url} in any browser.")
    # A window in the background keeps its heartbeat, or the launcher would think it gone and open a second one.
    # Chrome does not reopen an --app window where it was closed, so the launcher says where (size_flags).
    window = spawn([str(browser), f"--app={url}", f"--user-data-dir={kit.profile_folder(env)}", "--no-first-run", "--no-default-browser-check",
                    "--disable-background-timer-throttling", *size_flags(saved, connected, area)], **QUIET)
    windowid.start(kit.window_id(other(port)), getattr(window, "pid", None))  # its own taskbar button and icon (decision 0014)


def hand_over(port, path):
    """Posts a gated path to /api/open and gives back the server's id. The server runs the gate again; a refusal is
    reported in its words."""
    try:
        code, data = kit.post(port, "/api/open", {"path": str(path)})
    except (OSError, http.client.HTTPException):
        raise Stop("The iSaya db server stopped answering.") from None
    try:
        answer = json.loads(data)
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        answer = {}
    if code != 200 or not isinstance(answer.get("id"), str) or not SOURCE_ID.fullmatch(answer["id"]):
        reason = answer.get("reason")
        raise Stop(f"The file cannot be opened: {reason}" if isinstance(reason, str) else "The iSaya db server refused to open the file.")
    return answer["id"]


def full(raw):
    """A relative path from the command line, joined to the current folder as plain text. Never os.path.abspath: that would
    drop trailing dots and spaces and turn CON into a device path before the gate could see them. Anything else is left to the gate."""
    if raw and ":" not in raw and raw[0] not in "\\/":
        return os.path.normpath(os.path.join(os.getcwd(), raw))
    return raw


def launch(port, file=None, spawn=subprocess.Popen, env=None, sleep=time.sleep, clock=time.monotonic, area=None):
    """Makes sure a server running this code and a window exist, that the window is in front, and that `file` reaches the page.
    Raises Stop with what went wrong."""
    path = None
    if file is not None:
        try:
            path = pathgate.check(full(file))
        except pathgate.GateError as e:
            raise Stop(f"The file cannot be opened: {e}") from None
    with kit.alone(port):
        kit.ready(port, code_fingerprint(), spawn, sleep, clock)
        source_id = hand_over(port, path) if path is not None else None
        windows = kit.windows(other(port))
        if windows:
            kit.front(windows)
        else:
            open_window(port, source_id, spawn, env, area)
            kit.wait_for_window(other(port), sleep, clock)
