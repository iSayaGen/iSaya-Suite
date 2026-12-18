r"""What every app's launcher shares: finding, starting or replacing the app's own server, and its one window.

Each app builds one `Kit` with its own names and keeps what differs in its own launcher (window size, --open). A launch is:

    with kit.alone(port):                 # two quick clicks: the second waits for the first one's window
        kit.ready(port, code, spawn)      # a server that runs this code, started or replaced when needed
        windows = kit.windows()           # Windows itself says whether the app is open (app ID, else the Chrome profile)
        kit.front(windows)                # or: open one, then kit.wait_for_window()

A server that answers /ping as the app and runs the same code is reused. One that runs older code is asked to stop
(POST /api/quit) and replaced. Anything else on the port is reported (`OTHER`), never touched. A server a launcher starts gets
`--stop-with-window`: it stops with its last window (isaya_core.lifetime).

The window is Chrome in app mode (ecosystem decision 0006: Chrome only) with the app's own profile in
%LOCALAPPDATA%\<app>\app-profile. Every process goes through the caller's `spawn`, and the timings are attributes of the
kit, so an app's tests can run all of this without starting anything real (patch the app's kit, not module names). While
pytest runs a test, `windows` finds none and `front` does nothing unless the test replaces them: no test may move a real window.
Standard library only.
"""
import hashlib
import http.client
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import windowid

ALIVE_SECONDS = 8
GRACE_SECONDS = 4  # a restarted server has not heard the page yet: the window may still be there
CLOSED_SECONDS = 1.5  # after a page said it was closing: another window (a pop-out) ticks once a second
START_SECONDS = 20  # a new server may take a moment before its /ping answers (iSaya-md's first walk of a large vault)
TIMEOUT = 2
CONNECT_SECONDS = 0.25  # a local port that listens takes a connection at once; a closed one makes Windows retry for 2 seconds
STOP_SECONDS = 10  # a server asked to stop frees its port within this, unless it finishes a long copy first
WINDOW_SECONDS = 10  # a new window shows within this
WITH_WINDOW = "--stop-with-window"  # what a launcher adds to the server's command line
OTHER = "other"  # something holds the port, and it is not this app
BROWSERS = (r"Google\Chrome\Application\chrome.exe",)  # Chrome only (ecosystem decision 0006, amended 2026-12-09)
PLACES = ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA")
QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True}
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


class Stop(Exception):
    """A clear reason to stop, for the person who ran the command."""


def pythonw():
    """The windowless Python next to this one, else this one."""
    quiet = Path(sys.executable).with_name("pythonw.exe")
    return str(quiet) if quiet.is_file() else sys.executable


def find_browser(env=None):
    """Chrome, from the usual install folders. Environment variables only, never a personal path."""
    env = os.environ if env is None else env
    for browser in BROWSERS:
        for folder in PLACES:
            if env.get(folder) and (Path(env[folder]) / browser).is_file():
                return Path(env[folder]) / browser
    return None


def work_area():
    """(left, top, width, height) of the screen without the taskbar, in the scaled pixels Chrome's window flags use
    (this process is not DPI aware, so Windows hands it scaled values). None when it cannot be read."""
    try:
        import ctypes

        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
        rc = RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rc), 0):  # SPI_GETWORKAREA
            return None
        return rc.l, rc.t, rc.r - rc.l, rc.b - rc.t
    except (AttributeError, OSError):
        return None


def code_fingerprint(repo, patterns):
    """A short hash over the names, sizes and change times of an app's server code (`patterns`: globs below `repo`) and of this
    core. The server takes it once at its start and shows it in /ping; a launcher compares it with its own, so a server that
    still runs older code is replaced. Names are relative: no personal path goes into it."""
    core = Path(__file__).resolve().parent
    files = [(f.relative_to(repo).as_posix(), f) for pattern in patterns for f in Path(repo).glob(pattern)]
    files += [("core/" + f.relative_to(core).as_posix(), f) for f in core.rglob("*.py")]
    digest = hashlib.sha256()
    for name, f in sorted(set(files)):
        try:
            st = f.stat()
        except OSError:
            continue
        digest.update(f"{name} {st.st_size} {st.st_mtime_ns};".encode())
    return digest.hexdigest()[:16]


class Kit:
    """One app's launcher helpers. `app`: its name in messages and in the profile folder ("iSaya-db"); `ping_name`: what its
    /ping answers as `app` ("isaya-db"); `repo`: its folder; `host`: where its server listens; `serve`: the command that runs the
    server, the port comes after it; `app_id`: the taskbar identity of its window (windowid.APP_IDS); `token`: (pattern that
    finds the page's token, the header that carries it), for the requests a launcher sends as the page would; `profile`: the
    window's profile folder when it is not the usual one."""

    def __init__(self, app, ping_name, repo, host="127.0.0.1", serve=("run.py", "serve", "--port"), app_id="", token=None,
                 profile=None):
        self.app, self.ping_name, self.repo, self.host = app, ping_name, Path(repo), host
        self.name = app.replace("-", " ")  # as messages show it ("iSaya db")
        self.serve, self.app_id, self.token, self._profile = tuple(serve), app_id, token, profile
        self.connect_seconds = CONNECT_SECONDS
        self.stop_seconds = STOP_SECONDS
        self.window_seconds = WINDOW_SECONDS
        self.alive_seconds = ALIVE_SECONDS
        self.grace_seconds = GRACE_SECONDS
        self.closed_seconds = CLOSED_SECONDS
        self.start_seconds = START_SECONDS
        self.timeout = TIMEOUT

    def connection(self, port):
        return http.client.HTTPConnection(self.host, port, timeout=self.timeout)

    def command(self, port):
        """The command that runs this app's server in a console, for messages."""
        script, *rest = self.serve
        return f'python "{self.repo / script}" {" ".join([*rest, str(port)])}'

    def ask(self, conn, port, method, target, body=None, headers=None):
        """(status, body bytes) of one request on `conn`, with this server as its Host."""
        conn.request(method, target, body=body, headers={"Host": f"{self.host}:{port}", **(headers or {})})
        response = conn.getresponse()
        return response.status, response.read()

    def probe(self, port):
        """The /ping answer of this app's server; None when nothing listens; OTHER when something else holds the port."""
        conn = self.connection(port)
        conn.timeout = self.connect_seconds
        try:
            try:
                conn.connect()
            except OSError:
                return None
            conn.sock.settimeout(self.timeout)
            code, data = self.ask(conn, port, "GET", "/ping")
            answer = json.loads(data)
        except (OSError, ValueError, http.client.HTTPException):
            return OTHER
        finally:
            conn.close()
        return answer if code == 200 and isinstance(answer, dict) and answer.get("app") == self.ping_name else OTHER

    def alive(self, answer):
        """Going away (API 1.5): `windows` asks Windows instead. True when the window's last answer says it is open and ticked recently."""
        seconds = answer.get("since_poll")
        return not answer.get("closed") and isinstance(seconds, (int, float)) and seconds < self.alive_seconds

    def settle(self, port, answer, sleep=time.sleep, clock=time.monotonic):
        """Going away (API 1.5), with `alive`. The server's answer once a window has had its chance to tick. A window that ticked a while ago is plainly gone and
        gets no wait; one that is not heard yet (a restarted server) is waited for, `grace_seconds` at most. A page that said it
        was closing gets `closed_seconds`: time enough for another open window to tick, far less than the heartbeat's 8 seconds."""
        end = clock() + (self.closed_seconds if answer.get("closed") else self.grace_seconds)
        while not self.alive(answer):
            seconds = answer.get("since_poll")
            if isinstance(seconds, (int, float)) and seconds >= self.alive_seconds + self.grace_seconds:
                break
            if clock() >= end:
                break
            sleep(0.5)
            answer = self.probe(port)
            if not isinstance(answer, dict):
                break  # the server went away while waiting: the window is not ours to wait for
        return answer

    def start_server(self, port, spawn):
        """Start the server detached (no console window) on `port`, to stop with its window. The process `spawn` gave."""
        script, *rest = self.serve
        return spawn([pythonw(), str(self.repo / script), *rest, str(port), WITH_WINDOW], cwd=str(self.repo),
                     creationflags=DETACHED, **QUIET)

    def wait_for_server(self, port, sleep=time.sleep, clock=time.monotonic, process=None):
        """The server's /ping answer, once it is up. A port that accepts but does not answer as this app yet is waited for too;
        only a port that still does not answer as this app at the end counts as taken. `process`: what start_server gave; when it
        has ended, there is nothing to wait for."""
        end = clock() + self.start_seconds
        while True:
            ended = getattr(process, "poll", lambda: None)() is not None
            answer = self.probe(port)
            if isinstance(answer, dict):
                return answer
            if clock() >= end or ended:
                see = f"To see why, run this in PowerShell:\n{self.command(port)}"
                if answer == OTHER:
                    raise Stop(f"Port {port} is held by another program, or the {self.name} server did not answer within "
                               f"{self.start_seconds} seconds. {see}")
                raise Stop(f"The {self.name} server did not start. {see}")
            sleep(0.1)

    # ---- a server that runs this code

    def post(self, port, target, body):
        """(status, body bytes) of a POST as the page sends it: the token comes from the page, like any page's."""
        pattern, header = self.token
        conn = self.connection(port)
        try:
            code, page = self.ask(conn, port, "GET", "/")
            found = pattern.search(page.decode("utf-8", "replace"))
            if code != 200 or not found:
                raise Stop(f"The {self.name} server did not give its page.")
            return self.ask(conn, port, "POST", target, json.dumps(body).encode(),
                            {"Content-Type": "application/json", header: found[1]})
        finally:
            conn.close()

    def wait_until_free(self, port, sleep=time.sleep, clock=time.monotonic):
        end = clock() + self.stop_seconds
        while self.probe(port) is not None:
            if clock() >= end:
                raise Stop(f"The {self.name} server on port {port} is still finishing its work (a save or a backup). "
                           "Try again in a minute.")
            sleep(0.1)

    def stop_old(self, port, sleep=time.sleep, clock=time.monotonic):
        """Asks a server that runs older code to stop and waits until its port is free. Raises Stop when it cannot be stopped
        (a server from before /api/quit answers 404)."""
        try:
            code, _ = self.post(port, "/api/quit", {})
        except (OSError, http.client.HTTPException):
            code = None  # it may have stopped before the answer arrived: the port tells
        if code not in (200, None):
            raise Stop(f"An older {self.name} server runs on port {port} and cannot be asked to stop. Restart Windows "
                       "(or end it in the Task Manager), then open the app again.")
        self.wait_until_free(port, sleep, clock)

    def ready(self, port, code, spawn, sleep=time.sleep, clock=time.monotonic):
        """The /ping answer of a server on `port` that runs this code (`code`: code_fingerprint), started or replaced when needed,
        and told that a window is coming, so it does not stop meanwhile. Raises Stop with what went wrong."""
        for _ in range(3):  # a server that was on its way out: the next round starts a new one
            answer = self.probe(port)
            if answer == OTHER:
                raise Stop(f"Port {port} is held by another program. Close that program, or set another port for "
                           f"{self.name} (\"port\" in its local.json, or --port N).")
            if isinstance(answer, dict) and answer.get("stopping"):
                self.wait_until_free(port, sleep, clock)
                answer = None
            elif isinstance(answer, dict) and answer.get("code") != code:
                self.stop_old(port, sleep, clock)
                answer = None
            if answer is None:
                process = self.start_server(port, spawn)
                answer = self.wait_for_server(port, sleep, clock, process)
            try:
                if self.post(port, "/api/hold", {})[0] == 200:
                    return answer
            except (OSError, http.client.HTTPException):
                pass
            sleep(0.2)
        raise Stop(f"The {self.name} server stopped answering on port {port}.")

    # ---- the window

    def window_id(self, port=None):
        """The app ID of the window on `port`. None: the app's own port. A server on another port (--port) has a window of its own
        identity, so it is never taken for the app's."""
        return self.app_id if port is None else f"{self.app_id}.{port}"

    def windows(self, port=None):
        """The app's open windows, the topmost first ([] when there is none). `port`: see window_id."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return []
        return windowid.find(self.window_id(port), self.profile_folder() if port is None else None)

    def front(self, windows):
        """Brings them to the front, also from minimized. False when Windows refused."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return False
        return windowid.show(windows)

    def wait_for_window(self, port=None, sleep=time.sleep, clock=time.monotonic):
        """Waits until the window that was just opened is there, so a second click finds it. False after `window_seconds`."""
        end = clock() + self.window_seconds
        while not self.windows(port):
            if clock() >= end:
                return False
            sleep(0.1)
        return True

    @contextmanager
    def alone(self, port):
        """One launcher of this app at a time: two quick clicks must not open two windows. Waits for the other one at most as long
        as it may take; after that it goes on."""
        handle = None
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            for name in ("ReleaseMutex", "CloseHandle"):
                getattr(kernel32, name).argtypes = [wintypes.HANDLE]
            kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            handle = kernel32.CreateMutexW(None, False, f"Local\\{self.app_id or self.ping_name}.{port}.launch")
            got = handle and kernel32.WaitForSingleObject(handle, int((self.start_seconds + self.window_seconds) * 1000)) in (0, 0x80)
        except (AttributeError, OSError):
            got = False
        try:
            yield
        finally:
            if got:
                kernel32.ReleaseMutex(handle)
            if handle:
                kernel32.CloseHandle(handle)

    def profile_folder(self, env=None):
        """The folder of the app window's own Chrome profile."""
        if self._profile is not None:
            return Path(self._profile)
        env = os.environ if env is None else env
        base = Path(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") else Path.home() / "AppData" / "Local"
        return base / self.app / "app-profile"
