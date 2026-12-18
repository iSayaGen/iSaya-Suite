r"""Gives an app's Chrome window its own taskbar identity (ecosystem decision 0014).

Chrome sets no app ID on an `--app=` window, so Windows files every such window under chrome.exe: the apps group with each other
and with a pinned Chrome, and the group shows Chrome's icon. This sets one fixed app ID per app on the app's windows
(`System.AppUserModel.ID`); the window keeps its own icon (the favicon) and gets its own taskbar button.

`start(app_id, pid)` runs this file detached: it tags the visible top-level windows of Chrome's process `pid` (the one the launcher
just started) as they appear, and ends when that process does. The ID lives as long as the window, so every window needs it again,
and a window the app opens later (a pop-out) is tagged by the same loop. Nothing here may stop an app from opening: every failure
is swallowed. Windows only; elsewhere it does nothing. Standard library only (ctypes).

`find(app_id, profile)` gives an app's open windows and `show(windows)` brings them to the front, also from minimized
(ecosystem decision 0016). APP_IDS is the one list of the apps' ids: the windows and the shortcuts carry the same one.
"""
import sys
import time

APP_IDS = {"iSaya-Terminal": "iSayaGen.iSayaTerminal", "iSaya-md": "iSayaGen.iSayaMd", "iSaya-db": "iSayaGen.iSayaDb"}
CHROME_CLASS = "Chrome_WidgetWin_1"
PROFILE_CLASS = "Chrome_MessageWindow"  # Chrome's hidden window, one per running profile; its title is the profile's folder
SEARCH_SECONDS = 30  # how long the loop looks fast (every second) after the start; after that every 3 seconds
FAST, SLOW = 1.0, 3.0
GIVE_UP_SECONDS = 60  # a process that never shows a window of its own is left alone after this

# PKEY_AppUserModel_ID: {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}, 5
_FMTID = (0x9F4C2855, 0x9F79, 0x4B39, bytes.fromhex("A8D0E1D42DE1D5F3"))
_IID_PROPERTY_STORE = (0x886D8EEB, 0x8CF2, 0x4446, bytes.fromhex("8D02CDBA1DBDCF99"))
_VT_LPWSTR = 31
_STILL_ACTIVE = 259


def _api():
    """The Windows calls this needs, with 64-bit-safe signatures; None when this is not Windows."""
    import ctypes
    from ctypes import wintypes

    if not hasattr(ctypes, "windll"):
        return None

    class GUID(ctypes.Structure):
        _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    def guid(parts):
        g = GUID()
        g.d1, g.d2, g.d3 = parts[0], parts[1], parts[2]
        g.d4[:] = parts[3]
        return g

    class KEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_uint32)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16), ("r3", ctypes.c_uint16),
                    ("value", ctypes.c_void_p), ("extra", ctypes.c_void_p)]

    user32, shell32, shlwapi, kernel32, ole32 = (ctypes.WinDLL(n, use_last_error=True)
                                                 for n in ("user32", "shell32", "shlwapi", "kernel32", "ole32"))
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    for name in ("IsIconic", "SetForegroundWindow", "BringWindowToTop"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.FlashWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    shlwapi.SHStrDupW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    ole32.PropVariantClear.argtypes = [ctypes.POINTER(PROPVARIANT)]
    ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED: the property store of another process's window needs COM; fine if already on
    return dict(ctypes=ctypes, wintypes=wintypes, GUID=GUID, KEY=KEY, PV=PROPVARIANT, guid=guid, user32=user32, shell32=shell32,
                shlwapi=shlwapi, kernel32=kernel32, ole32=ole32)


def windows_of(pid, cls=CHROME_CLASS, api=None):
    """Handles of the visible top-level windows (no owner) of class `cls` that belong to process `pid` (None: to any process),
    the topmost first. A minimized window counts as visible."""
    api = api or _api()
    if api is None:
        return []
    ct, wt, user32 = api["ctypes"], api["wintypes"], api["user32"]
    found = []

    def each(hwnd, _):
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ct.byref(owner))
        if pid in (None, owner.value) and user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):  # GW_OWNER
            name = ct.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, name, 64)
            if name.value == cls:
                found.append(hwnd)
        return True

    user32.EnumWindows(ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(each), 0)
    return found


def _call(ct, store, index, restype, *args):
    """One method of the COM object `store` (an IPropertyStore) by its place in the vtable."""
    table = ct.cast(store, ct.POINTER(ct.POINTER(ct.c_void_p)))[0]
    proto = ct.WINFUNCTYPE(restype, ct.c_void_p, *[a[0] for a in args])
    return proto(table[index])(store, *[a[1] for a in args])


def app_id_of(hwnd, api=None):
    """The app ID of a window as text ('' when none is set), or None when it cannot be read."""
    api = api or _api()
    if api is None:
        return None
    ct = api["ctypes"]
    store = ct.c_void_p()
    if api["shell32"].SHGetPropertyStoreForWindow(hwnd, ct.byref(api["guid"](_IID_PROPERTY_STORE)), ct.byref(store)) != 0:
        return None
    try:
        key = api["KEY"](api["guid"](_FMTID), 5)
        value = api["PV"]()
        if _call(ct, store, 5, ct.c_long, (ct.c_void_p, ct.byref(key)), (ct.c_void_p, ct.byref(value))) != 0:
            return None
        text = ct.wstring_at(value.value) if value.vt == _VT_LPWSTR and value.value else ""
        api["ole32"].PropVariantClear(ct.byref(value))
        return text
    finally:
        _call(ct, store, 2, ct.c_ulong)  # Release


def set_app_id(hwnd, app_id, api=None):
    """Sets the app ID of a window. True when Windows accepted it."""
    api = api or _api()
    if api is None:
        return False
    ct = api["ctypes"]
    store = ct.c_void_p()
    if api["shell32"].SHGetPropertyStoreForWindow(hwnd, ct.byref(api["guid"](_IID_PROPERTY_STORE)), ct.byref(store)) != 0:
        return False
    text = ct.c_void_p()
    try:
        if api["shlwapi"].SHStrDupW(app_id, ct.byref(text)) != 0:
            return False
        value = api["PV"]()
        value.vt, value.value = _VT_LPWSTR, text.value  # the property store copies it; PropVariantClear frees ours
        key = api["KEY"](api["guid"](_FMTID), 5)
        done = _call(ct, store, 6, ct.c_long, (ct.c_void_p, ct.byref(key)), (ct.c_void_p, ct.byref(value))) == 0
        api["ole32"].PropVariantClear(ct.byref(value))
        return done and _call(ct, store, 7, ct.c_long) == 0  # Commit
    finally:
        _call(ct, store, 2, ct.c_ulong)  # Release


def find(app_id, profile=None, cls=CHROME_CLASS, api=None):
    """The open windows of an app, the topmost first: those with its app ID, else those of the Chrome that runs its `profile`
    folder (a window that has no ID yet). [] when there is none or Windows cannot say."""
    try:
        api = api or _api()
        if api is None:
            return []
        tagged = [hwnd for hwnd in windows_of(None, cls, api) if app_id_of(hwnd, api) == app_id]
        if tagged or profile is None:
            return tagged
        hidden = api["user32"].FindWindowExW(api["wintypes"].HWND(-3), None, PROFILE_CLASS, str(profile))  # HWND_MESSAGE
        if not hidden:
            return []
        pid = api["wintypes"].DWORD()
        api["user32"].GetWindowThreadProcessId(hidden, api["ctypes"].byref(pid))
        return windows_of(pid.value, cls, api)
    except Exception:  # noqa: BLE001 (not found: the launcher opens a window)
        return []


def show(windows, api=None):
    """Brings these windows to the front, minimized ones restored; the first one ends on top and gets the keyboard. True when
    Windows let it. Windows may refuse when the calling program was not started by a click of the user: then the taskbar
    button blinks."""
    api = api or _api()
    if api is None or not windows:
        return False
    user32, kernel32 = api["user32"], api["kernel32"]
    for hwnd in reversed(windows):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE: also back to full size when it was that before
        user32.BringWindowToTop(hwnd)
    top = windows[0]
    if user32.SetForegroundWindow(top) and user32.GetForegroundWindow() == top:
        return True
    front = user32.GetForegroundWindow()  # refused: try once more as part of the program that is in front
    theirs = user32.GetWindowThreadProcessId(front, None) if front else 0
    ours = kernel32.GetCurrentThreadId()
    joined = bool(theirs) and theirs != ours and user32.AttachThreadInput(ours, theirs, True)
    try:
        user32.BringWindowToTop(top)
        user32.SetForegroundWindow(top)
    finally:
        if joined:
            user32.AttachThreadInput(ours, theirs, False)
    if user32.GetForegroundWindow() == top:
        return True
    user32.FlashWindow(top, True)
    return False


def process_alive(pid, api=None):
    api = api or _api()
    if api is None:
        return False
    ct, wt, k32 = api["ctypes"], api["wintypes"], api["kernel32"]
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = wt.DWORD()
        return bool(k32.GetExitCodeProcess(handle, ct.byref(code))) and code.value == _STILL_ACTIVE
    finally:
        k32.CloseHandle(handle)


def tag_once(pid, app_id, done, cls=CHROME_CLASS, api=None):
    """Tags the windows of `pid` not in `done` yet; adds each handle to `done`. Returns how many it tagged."""
    count = 0
    for hwnd in windows_of(pid, cls, api):
        if hwnd in done:
            continue
        if app_id_of(hwnd, api) == app_id or set_app_id(hwnd, app_id, api):
            done.add(hwnd)
            count += 1
    return count


def run(pid, app_id, cls=CHROME_CLASS, sleep=time.sleep, clock=time.monotonic, api=None):
    """The loop: tag the windows of `pid` while the process lives. Ends when the process ends, or when it still has no window
    after GIVE_UP_SECONDS (Chrome handed the window to another running browser and left)."""
    api = api or _api()
    if api is None:
        return
    start, done = clock(), set()
    while process_alive(pid, api):
        tag_once(pid, app_id, done, cls, api)
        if not done and clock() - start > GIVE_UP_SECONDS:
            return
        sleep(FAST if clock() - start < SEARCH_SECONDS else SLOW)


def start(app_id, pid, spawn=None):
    """Runs this file detached for the Chrome process `pid`. Never raises: a missing helper only means a grouped taskbar button."""
    try:
        if sys.platform != "win32" or not pid:
            return
        import subprocess
        from pathlib import Path

        quiet = Path(sys.executable).with_name("pythonw.exe")
        python = str(quiet) if quiet.is_file() else sys.executable
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        (spawn or subprocess.Popen)([python, str(Path(__file__).resolve()), str(int(pid)), app_id], creationflags=flags,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    except Exception:  # noqa: BLE001 (never stops an app from opening)
        pass


if __name__ == "__main__":
    try:
        run(int(sys.argv[1]), sys.argv[2])
    except Exception:  # noqa: BLE001
        pass
