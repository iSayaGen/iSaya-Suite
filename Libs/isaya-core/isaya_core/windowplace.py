r"""Where an app's window was when it closed, so the next window opens there again.

Chrome keeps an app window's place in its profile, but a fresh start of `--app=<url>` does not use it, and Chrome never pulls a
window back from a screen that is gone. So the page reports its own place with its goodbye (`POST /api/bye`), the server keeps it
in `window.json` in the app's data folder (`clean`, `save`), and the launcher opens the next window there (`load`, `flags`), but
only while a screen of that size is connected and the window's title bar would be on a screen. Positions are Chrome's own screen
coordinates (`window.screenX` and `--window-position` use the same ones). Standard library only.
"""
import json
from pathlib import Path

from .store import StoreError, write_whole

FILE = "window.json"
LIMIT = 100_000  # no screen is this far away: anything beyond is not a place
PARKED = -10_000  # Windows parks a minimized window at -32000, divided by the screen's scale (at most 3 or so): not a place
SIZE = (300, 20_000)  # the smallest and largest width or height that counts
TOLERANCE = 2  # pixels: a screen's size in Chrome's units can differ from Windows' by rounding
GRIP = 10  # pixels below the window's top edge: the point of the title bar that has to be on a screen


def _num(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError
    return int(round(value))


def clean(raw):
    """The place in a goodbye, checked: {x, y, w, h, screen: {w, h}}. Raises ValueError for anything else."""
    if not isinstance(raw, dict) or not isinstance(raw.get("screen"), dict):
        raise ValueError
    place = {"x": _num(raw.get("x"), -LIMIT, LIMIT), "y": _num(raw.get("y"), -LIMIT, LIMIT),
             "w": _num(raw.get("w"), *SIZE), "h": _num(raw.get("h"), *SIZE),
             "screen": {"w": _num(raw["screen"].get("w"), *SIZE), "h": _num(raw["screen"].get("h"), *SIZE)}}
    if place["x"] <= PARKED or place["y"] <= PARKED:
        raise ValueError
    return place


def save(home, place):
    """Writes the place whole (temp name + replace). A failed write only means the next window opens at the default place."""
    try:
        home = Path(home)
        home.mkdir(parents=True, exist_ok=True)
        write_whole(home / FILE, place)  # a temp name per thread: two quick closes cannot mix their JSON
    except (OSError, StoreError):
        pass


def load(home):
    """The last saved place, or None when there is none or it does not make sense."""
    try:
        return clean(json.loads((Path(home) / FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def _reach(left, top, right, bottom, scale, main):
    """(w, h, (left, top, right, bottom)) of one screen in Chrome's units. `left`..`bottom` are real pixels, `scale` is this
    screen's and `main` the main screen's. Chrome lays screens out from the main one, so with two scales a screen's corner lies
    somewhere between its real position divided by either of them: the box covers both."""
    w, h = (right - left) / scale, (bottom - top) / scale
    xs, ys = (left / scale, left / main), (top / scale, top / main)
    return round(w), round(h), (min(xs), min(ys), max(xs) + w, max(ys) + h)


def screens():
    """One (w, h, box) per connected screen in Chrome's units (see _reach), or None when Windows cannot say."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, shcore = ctypes.windll.user32, ctypes.windll.shcore
    except (ImportError, AttributeError, OSError):
        return None

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    found = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def one(monitor, _dc, _rect, _data):
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)) and not shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)):
            r = info.rcMonitor
            found.append((r.left, r.top, r.right, r.bottom, dpi_x.value / 96, bool(info.dwFlags & 1)))  # 1: MONITORINFOF_PRIMARY
        return True

    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # per monitor: real pixels and each screen's own scale
    try:
        if not user32.EnumDisplayMonitors(None, None, PROC(one), 0):
            return None
    finally:
        if old:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
    main = next((scale for *_, scale, primary in found if primary), 1.0)
    return [_reach(left, top, right, bottom, scale, main) for left, top, right, bottom, scale, _ in found] or None


def flags(place, connected):
    """Chrome's size and position flags for the saved place, or [] when there is none, its screen is not connected or its title
    bar would be on no screen. `connected`: what screens() gives; an entry without a box is checked by size alone."""
    if not place or not connected:
        return []
    want = place["screen"]
    if not any(abs(s[0] - want["w"]) <= TOLERANCE and abs(s[1] - want["h"]) <= TOLERANCE for s in connected):
        return []
    x, y = place["x"] + place["w"] // 2, place["y"] + GRIP
    boxes = [s[2] for s in connected if len(s) > 2]
    if boxes and not any(left <= x <= right and top <= y <= bottom for left, top, right, bottom in boxes):
        return []
    return [f"--window-size={place['w']},{place['h']}", f"--window-position={place['x']},{place['y']}"]
