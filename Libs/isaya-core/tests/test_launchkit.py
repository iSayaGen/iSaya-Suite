"""launchkit: the launcher helpers every app shares. No test starts a browser or a server process: `spawn` is a fake, and the
only servers are small HTTP servers in this process. The apps' own tests run their launch flow on top of this."""
import json
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from isaya_core import launchkit


@pytest.fixture
def kit(tmp_path):
    return launchkit.Kit("Some-App", "some-app", tmp_path / "repo")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def pinger():
    """pinger(body) -> port of a server in this process whose /ping answers `body`; all are stopped after the test."""
    started = []

    def make(body):
        class Ping(BaseHTTPRequestHandler):
            def do_GET(self):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Ping)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        started.append(server)
        return server.server_address[1]

    yield make
    for server in started:
        server.shutdown()
        server.server_close()


class Clock:
    """A clock that only moves when something sleeps: the waits cost no real time."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def fast():
    clock = Clock()
    return {"sleep": clock.sleep, "clock": clock}


# ---- probe

def test_probe_tells_free_mine_and_other(kit, pinger):
    assert kit.probe(free_port()) is None
    assert kit.probe(pinger({"app": "some-app", "since_poll": None})) == {"app": "some-app", "since_poll": None}
    assert kit.probe(pinger({"app": "another-app"})) == launchkit.OTHER
    assert kit.probe(pinger(b"not json")) == launchkit.OTHER
    assert kit.probe(pinger([1, 2])) == launchkit.OTHER


def test_a_port_that_never_answers_counts_as_other(kit):
    kit.timeout = 0.2
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        assert kit.probe(silent.getsockname()[1]) == launchkit.OTHER


# ---- alive and settle

def test_alive(kit):
    assert kit.alive({"since_poll": 7.9})
    assert not kit.alive({"since_poll": 8}) and not kit.alive({"since_poll": None}) and not kit.alive({})
    assert not kit.alive({"since_poll": 0.1, "closed": True})


def test_settle_waits_for_a_window_not_heard_yet(kit, monkeypatch):
    answers = [{"since_poll": None}, {"since_poll": 0.3}]
    monkeypatch.setattr(kit, "probe", lambda port: answers.pop(0))
    clock = Clock()
    assert kit.settle(1, {"since_poll": None}, clock.sleep, clock) == {"since_poll": 0.3}
    assert clock.now <= kit.grace_seconds


def test_settle_gives_up_after_the_grace(kit, monkeypatch):
    monkeypatch.setattr(kit, "probe", lambda port: {"since_poll": None})
    clock = Clock()
    kit.settle(1, {"since_poll": None}, clock.sleep, clock)
    assert kit.grace_seconds <= clock.now < kit.grace_seconds + 1


def test_settle_gives_a_window_gone_long_ago_no_wait(kit, monkeypatch):
    monkeypatch.setattr(kit, "probe", lambda port: pytest.fail("no wait expected"))
    clock = Clock()
    gone = {"since_poll": kit.alive_seconds + kit.grace_seconds}
    assert kit.settle(1, gone, clock.sleep, clock) == gone and clock.now == 0


def test_settle_after_a_bye_waits_only_the_short_time(kit, monkeypatch):
    monkeypatch.setattr(kit, "probe", lambda port: {"since_poll": 0.5, "closed": True})
    clock = Clock()
    kit.settle(1, {"since_poll": 0.5, "closed": True}, clock.sleep, clock)
    assert clock.now <= kit.closed_seconds + 0.5


@pytest.mark.parametrize("gone", [None, launchkit.OTHER])
def test_settle_stops_when_the_server_goes_away(kit, monkeypatch, gone):
    monkeypatch.setattr(kit, "probe", lambda port: gone)
    assert kit.settle(1, {"since_poll": None}, **fast()) == gone


# ---- starting the server

def test_start_server_runs_serve_detached_and_quiet(kit):
    calls = []
    kit.start_server(8123, lambda args, **kw: calls.append((args, kw)))
    ((args, kw),) = calls
    assert args == [launchkit.pythonw(), str(kit.repo / "run.py"), "serve", "--port", "8123", "--stop-with-window"]
    assert kw["cwd"] == str(kit.repo) and kw["creationflags"] == launchkit.DETACHED
    assert kw["stdin"] == kw["stdout"] == kw["stderr"] == launchkit.subprocess.DEVNULL and kw["close_fds"]


def test_a_slow_server_is_waited_for(kit, monkeypatch):
    answers = iter([None, None, launchkit.OTHER, {"app": "some-app", "since_poll": None}])
    monkeypatch.setattr(kit, "probe", lambda port: next(answers))
    assert kit.wait_for_server(1, **fast()) == {"app": "some-app", "since_poll": None}


def test_a_server_that_never_comes_names_the_app(kit, monkeypatch):
    monkeypatch.setattr(kit, "probe", lambda port: None)
    with pytest.raises(launchkit.Stop, match="The Some App server did not start"):
        kit.wait_for_server(1, **fast())


def test_a_port_taken_while_starting_says_so(kit, monkeypatch):
    monkeypatch.setattr(kit, "probe", lambda port: launchkit.OTHER)
    with pytest.raises(launchkit.Stop, match="another program"):
        kit.wait_for_server(1, **fast())


def test_the_start_wait_is_the_kits(kit, monkeypatch):
    kit.start_seconds = 0
    monkeypatch.setattr(kit, "probe", lambda port: None)
    clock = Clock()
    with pytest.raises(launchkit.Stop):
        kit.wait_for_server(1, clock.sleep, clock)
    assert clock.now == 0


# ---- the window's parts

def test_chrome_only(tmp_path):
    env = {"ProgramFiles": str(tmp_path / "pf"), "LOCALAPPDATA": str(tmp_path / "local")}
    assert launchkit.find_browser(env) is None
    edge = Path(env["LOCALAPPDATA"]) / r"Microsoft\Edge\Application\msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.write_bytes(b"")
    assert launchkit.find_browser(env) is None  # ecosystem decision 0006: Edge is not a fallback
    chrome = Path(env["ProgramFiles"]) / launchkit.BROWSERS[0]
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"")
    assert launchkit.find_browser(env) == chrome


def test_profile_folder_is_the_apps_own(kit, tmp_path):
    assert kit.profile_folder({"LOCALAPPDATA": str(tmp_path)}) == tmp_path / "Some-App" / "app-profile"
    assert kit.profile_folder({}).parts[-2:] == ("Some-App", "app-profile")


def test_the_windowless_python_when_there_is_one(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    assert launchkit.pythonw() == str(tmp_path / "python.exe")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    assert launchkit.pythonw() == str(tmp_path / "pythonw.exe")


def test_work_area_is_four_numbers_or_none():
    area = launchkit.work_area()
    assert area is None or (len(area) == 4 and all(isinstance(n, int) for n in area))


# ---- a server that runs this code

class Server:
    """An app's server in this process: /ping, its page with a token, /api/hold and /api/quit (which frees the port)."""

    def __init__(self, port=0, code="new", quits=True, holds=200, busy=0.0):
        outer = self
        self.asked = []

        class Handler(BaseHTTPRequestHandler):
            def reply(self, status, data):
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/ping":
                    return self.reply(200, json.dumps({"app": "some-app", "since_poll": None, "code": code}).encode())
                self.reply(200, b'<meta name="tok" content="secret">')

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))  # an unread body may cut the connection
                outer.asked.append((self.path, self.headers.get("X-Token")))
                if self.path == "/api/hold":
                    return self.reply(holds, b"{}")
                self.reply(200 if quits else 404, b"{}")
                if quits:
                    threading.Thread(target=outer.close, args=(busy,), daemon=True).start()

            def log_message(self, *args):
                pass

        self.http = HTTPServer(("127.0.0.1", port), Handler)
        self.port = self.http.server_address[1]
        self.open = True
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self, wait=0.0):
        time.sleep(wait)
        if self.open:
            self.open = False
            self.http.shutdown()
            self.http.server_close()


@pytest.fixture
def app(kit, monkeypatch):
    """A kit whose spawn starts a Server of the new code in this process: app.servers holds them all."""
    monkeypatch.setattr(HTTPServer, "allow_reuse_address", False)
    kit.token = (re.compile(r'content="([^"]+)"'), "X-Token")
    kit.servers = []

    def spawn(args, **_):
        kit.servers.append(Server(int(args[-2])))
    kit.spawn = spawn
    yield kit
    for server in kit.servers:
        server.close()


def test_ready_starts_a_server_and_holds_it(app):
    port = free_port()
    assert app.ready(port, "new", app.spawn)["code"] == "new"
    assert len(app.servers) == 1 and app.servers[0].asked == [("/api/hold", "secret")]
    app.ready(port, "new", app.spawn)
    assert len(app.servers) == 1  # the same code: reused


def test_ready_replaces_a_server_that_runs_older_code(app):
    old = Server(code="old")
    app.servers.append(old)
    assert app.ready(old.port, "new", app.spawn)["code"] == "new"
    assert old.asked == [("/api/quit", "secret")] and not old.open and len(app.servers) == 2


def test_an_older_server_that_knows_no_quit_is_reported(app):
    old = Server(code="old", quits=False)
    app.servers.append(old)
    with pytest.raises(launchkit.Stop, match="cannot be asked to stop"):
        app.ready(old.port, "new", app.spawn)
    assert len(app.servers) == 1


def test_an_older_server_still_at_work_is_reported_not_killed(app):
    app.stop_seconds = 0.2
    old = Server(code="old", busy=1.5)
    app.servers.append(old)
    with pytest.raises(launchkit.Stop, match="still finishing its work"):
        app.ready(old.port, "new", app.spawn)


def test_ready_leaves_another_program_alone(app, pinger):
    port = pinger({"app": "another"})
    with pytest.raises(launchkit.Stop, match="held by another program"):
        app.ready(port, "new", app.spawn)
    assert app.servers == []


def test_a_server_on_its_way_out_is_waited_for_and_a_new_one_started(app, monkeypatch):
    port = free_port()
    answers = [{"app": "some-app", "code": "new", "stopping": True}]
    real = app.probe
    monkeypatch.setattr(app, "probe", lambda p: answers.pop(0) if answers else real(p))
    assert app.ready(port, "new", app.spawn)["code"] == "new" and len(app.servers) == 1


def test_a_server_that_ended_at_once_is_not_waited_for(kit):
    class Ended:
        def poll(self):
            return 1
    began = time.monotonic()
    with pytest.raises(launchkit.Stop, match="did not start"):
        kit.wait_for_server(free_port(), process=Ended())
    assert time.monotonic() - began < 2


def test_a_closed_port_is_seen_at_once(kit):
    began = time.monotonic()
    assert kit.probe(free_port()) is None
    assert time.monotonic() - began < 1  # Windows itself would try for 2 seconds


def test_the_fingerprint_follows_the_code(tmp_path):
    repo = tmp_path / "app"
    (repo / "pkg").mkdir(parents=True)
    (repo / "run.py").write_text("1", encoding="utf-8")
    (repo / "pkg" / "a.py").write_text("1", encoding="utf-8")
    (repo / "notes.md").write_text("1", encoding="utf-8")
    parts = ("run.py", "pkg/**/*.py")
    first = launchkit.code_fingerprint(repo, parts)
    assert re.fullmatch(r"[0-9a-f]{16}", first) and launchkit.code_fingerprint(repo, parts) == first
    (repo / "notes.md").write_text("22", encoding="utf-8")
    assert launchkit.code_fingerprint(repo, parts) == first
    (repo / "pkg" / "a.py").write_text("22", encoding="utf-8")
    assert launchkit.code_fingerprint(repo, parts) != first


# ---- the window

def test_a_window_on_another_port_has_its_own_identity():
    kit = launchkit.Kit("Some-App", "some-app", ".", app_id="iSayaGen.Some")
    assert kit.window_id() == "iSayaGen.Some" and kit.window_id(9999) == "iSayaGen.Some.9999"


def test_no_test_sees_or_moves_a_real_window(kit, monkeypatch):
    monkeypatch.setattr(launchkit.windowid, "find", lambda *a: pytest.fail("a real window"))
    monkeypatch.setattr(launchkit.windowid, "show", lambda *a: pytest.fail("a real window"))
    assert kit.windows() == [] and kit.front([1]) is False


def test_wait_for_window(kit, monkeypatch):
    answers = iter([[], [], [5]])
    monkeypatch.setattr(kit, "windows", lambda port=None: next(answers))
    assert kit.wait_for_window(**fast()) is True
    monkeypatch.setattr(kit, "windows", lambda port=None: [])
    assert kit.wait_for_window(**fast()) is False


def test_one_launcher_at_a_time(kit):
    port, order, inside = free_port(), [], threading.Event()

    def second():
        inside.wait(5)
        with kit.alone(port):
            order.append("second")
    t = threading.Thread(target=second)
    t.start()
    with kit.alone(port):
        inside.set()
        time.sleep(0.3)
        order.append("first")
    t.join(5)
    assert order == ["first", "second"]
