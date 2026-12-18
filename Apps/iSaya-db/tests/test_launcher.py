"""`python run.py`: reusing a server, refusing a foreign port, one window only, and --open through the gate.
No test starts a real browser or server process: every start goes through a fake `spawn`."""
import os
import re
import socket
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import run
from isaya_db import app as app_module, launcher
from isaya_db.app import App
from isaya_db.server import Server
from isaya_db.settings import REPO, Settings
from isaya_db.source import SourceRef

AREA = (0, 0, 1000, 800)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """No test here may reach the real data folder or the real browser profile."""
    for name in ("ISAYA_DB_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))


CODE = "c0de" * 4
REAL_FINGERPRINT = app_module.code_fingerprint  # taken before same_code replaces it


@pytest.fixture(autouse=True)
def same_code(monkeypatch):
    """Servers made here and the launcher see one fixed code fingerprint, so files edited during a test run change nothing."""
    monkeypatch.setattr(app_module, "code_fingerprint", lambda: CODE)
    monkeypatch.setattr(launcher, "code_fingerprint", lambda: CODE)


class Spawned:
    """Stands in for subprocess.Popen and remembers what would have started."""

    def __init__(self, on_start=None):
        self.calls = []
        self.on_start = on_start

    def __call__(self, args, **kw):
        self.calls.append((args, kw))
        if self.on_start:
            self.on_start()

    @property
    def windows(self):
        return [a for a, _ in self.calls if any(x.startswith("--app=") for x in a)]

    @property
    def servers(self):
        return [a for a, _ in self.calls if "serve" in a]


@pytest.fixture
def shown(monkeypatch):
    """The open windows Windows would report: shown.append(5). shown.front: what was brought to the front."""
    class Windows(list):
        pass
    open_now = Windows()
    open_now.front = []
    monkeypatch.setattr(launcher.kit, "windows", lambda port=None: list(open_now))
    monkeypatch.setattr(launcher.kit, "front", lambda windows: open_now.front.append(windows) or True)
    monkeypatch.setattr(launcher.kit, "window_seconds", 0)
    return open_now


class Clock:
    """A clock that only moves when something sleeps: the launcher's waits cost no real time."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def fast():
    clock = Clock()
    return {"sleep": clock.sleep, "clock": clock}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def browsers(tmp_path):
    """An environment with a fake Chrome in a fake Program Files; the real install folders are out of reach."""
    env = {"ProgramFiles": str(tmp_path / "pf"), "ProgramFiles(x86)": str(tmp_path / "pf86"), "ProgramW6432": str(tmp_path / "pf64"),
           "LOCALAPPDATA": str(tmp_path / "local")}
    chrome = Path(env["ProgramFiles"]) / launcher.BROWSERS[0]
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"")
    return env


@pytest.fixture
def servers(tmp_path):
    """servers(port=0) -> a real iSaya-db server in this process; all are stopped after the test."""
    started = []

    def make(port=0):
        app = App(Settings(home=tmp_path / "home"))
        made = Server(app, port)
        threading.Thread(target=made.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        made.app = app
        started.append(made)
        return made

    yield make
    for made in started:
        made.shutdown()
        made.server_close()


@pytest.fixture
def foreign():
    """Another program on a port, answering HTTP but not as this app. `hits` counts what reached it."""
    hits = []

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    other = HTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    other.hits = hits
    yield other
    other.shutdown()
    other.server_close()


@pytest.fixture
def db(tmp_path):
    file = tmp_path / "a folder #2" / "demo n\u00e4me %41.db"
    file.parent.mkdir()
    con = sqlite3.connect(file)  # the server's open checks the SQLite header
    try:
        con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        con.commit()
    finally:
        con.close()
    return file


def port_of(made):
    return made.server_address[1]



# ---- probe

def test_probe_tells_free_mine_and_other(servers, foreign):
    mine = servers()
    assert launcher.kit.probe(free_port()) is None
    assert launcher.kit.probe(port_of(mine)) == {"app": "isaya-db", "since_poll": None, "code": CODE}
    assert launcher.kit.probe(port_of(foreign)) == launcher.OTHER


def test_a_port_that_never_answers_counts_as_other(monkeypatch):
    monkeypatch.setattr(launcher.kit, "timeout", 0.2)
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        assert launcher.kit.probe(silent.getsockname()[1]) == launcher.OTHER


# ---- the port

def test_a_foreign_port_is_reported_and_nothing_starts(foreign, browsers):
    spawn = Spawned()
    with pytest.raises(launcher.Stop, match="another program"):
        launcher.launch(port_of(foreign), spawn=spawn, env=browsers, **fast())
    assert not spawn.calls


def test_no_server_starts_one_detached_then_opens_a_window(servers, browsers):
    port = free_port()
    spawn = Spawned(on_start=lambda: None if spawn.windows else servers(port))
    launcher.launch(port, spawn=spawn, env=browsers, area=AREA, **fast())
    (server_args, server_kw), (window_args, window_kw) = spawn.calls
    assert server_args[1:] == [str(REPO / "run.py"), "serve", "--port", str(port), launcher.WITH_WINDOW]
    assert server_kw["cwd"] == str(REPO) and server_kw["creationflags"] == launcher.DETACHED
    assert server_kw["stdin"] == server_kw["stdout"] == server_kw["stderr"] == launcher.subprocess.DEVNULL
    assert window_args[0] == str(Path(browsers["ProgramFiles"]) / launcher.BROWSERS[0])
    assert f"--app=http://127.0.0.1:{port}/" in window_args
    assert f"--user-data-dir={Path(browsers['LOCALAPPDATA']) / 'iSaya-db' / 'app-profile'}" in window_args
    assert "--disable-background-timer-throttling" in window_args
    assert "--window-size=900,720" in window_args and "--window-position=50,40" in window_args


# ---- a server running older code

def test_a_server_running_older_code_is_stopped_and_a_fresh_one_started(servers, browsers):
    old = servers()
    old.app.fingerprint = "0" * 16  # the code changed since this server started
    port = port_of(old)
    spawn = Spawned(on_start=lambda: None if spawn.windows else servers(port))
    launcher.launch(port, spawn=spawn, env=browsers, area=AREA, **fast())
    assert len(spawn.servers) == 1 and len(spawn.windows) == 1
    assert old.socket.fileno() == -1  # the old one stopped and let go of the port
    assert launcher.kit.probe(port)["code"] == CODE


def test_a_server_from_before_the_fingerprint_counts_as_older(monkeypatch, servers, browsers):
    old = servers()
    monkeypatch.setattr(old.app, "ping", lambda: {"app": "isaya-db", "since_poll": None})  # no `code`
    port = port_of(old)
    spawn = Spawned(on_start=lambda: None if spawn.windows else servers(port))
    launcher.launch(port, spawn=spawn, env=browsers, area=AREA, **fast())
    assert len(spawn.servers) == 1 and launcher.kit.probe(port)["code"] == CODE


def test_the_same_code_is_reused(servers, browsers):
    mine = servers()
    spawn = Spawned()
    launcher.launch(port_of(mine), spawn=spawn, env=browsers, area=AREA, **fast())
    assert not spawn.servers and len(spawn.windows) == 1


@pytest.fixture
def old_without_quit():
    """A server from before /api/quit: answers /ping and its page as this app, and 404 to the quit."""
    asked = []

    class Old(BaseHTTPRequestHandler):
        def reply(self, code, body, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/ping":
                return self.reply(200, b'{"app": "isaya-db", "since_poll": null}')
            self.reply(200, b'<meta name="isaya-db-token" content="tok">', "text/html")

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            asked.append((self.path, self.headers.get("X-Isaya-Db-Token")))
            self.reply(404, b'{"error": "not_found"}')

        def log_message(self, *args):
            pass

    other = HTTPServer(("127.0.0.1", 0), Old)
    threading.Thread(target=other.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    other.asked = asked
    yield other
    other.shutdown()
    other.server_close()


def test_an_older_server_without_quit_is_reported_and_nothing_starts(old_without_quit, browsers):
    spawn = Spawned()
    with pytest.raises(launcher.Stop, match="older iSaya db server") as stopped:
        launcher.launch(port_of(old_without_quit), spawn=spawn, env=browsers, **fast())
    assert not spawn.calls and old_without_quit.asked == [("/api/quit", "tok")]
    assert "\n" not in str(stopped.value)


def test_the_fingerprint_follows_names_sizes_and_times(tmp_path):
    (tmp_path / "isaya_db" / "sub").mkdir(parents=True)
    (tmp_path / "run.py").write_text("x")
    code = tmp_path / "isaya_db" / "sub" / "a.py"
    code.write_text("a")
    one = REAL_FINGERPRINT(tmp_path)
    assert REAL_FINGERPRINT(tmp_path) == one and len(one) == 16
    os.utime(code, ns=(code.stat().st_atime_ns, code.stat().st_mtime_ns + 1_000_000_000))
    two = REAL_FINGERPRINT(tmp_path)
    assert two != one
    (tmp_path / "isaya_db" / "notes.txt").write_text("not code")
    (tmp_path / "isaya_db" / "sub" / "__pycache__").mkdir()
    (tmp_path / "isaya_db" / "sub" / "__pycache__" / "a.cpython-311.pyc").write_bytes(b"x")
    assert REAL_FINGERPRINT(tmp_path) == two
    (tmp_path / "isaya_db" / "b.py").write_text("")
    assert REAL_FINGERPRINT(tmp_path) != two


def test_a_slow_server_is_waited_for(monkeypatch):
    answers = iter([None, None, launcher.OTHER, launcher.OTHER, {"app": "isaya-db", "since_poll": None}])
    monkeypatch.setattr(launcher.kit, "probe", lambda port: next(answers))
    assert launcher.kit.wait_for_server(1, **fast()) == {"app": "isaya-db", "since_poll": None}


def test_a_server_that_never_comes_says_so(monkeypatch):
    monkeypatch.setattr(launcher.kit, "probe", lambda port: None)
    with pytest.raises(launcher.Stop, match="did not start"):
        launcher.kit.wait_for_server(1, **fast())


def test_a_port_taken_while_starting_says_so(monkeypatch):
    monkeypatch.setattr(launcher.kit, "probe", lambda port: launcher.OTHER)
    with pytest.raises(launcher.Stop, match="another program"):
        launcher.kit.wait_for_server(1, **fast())


# ---- one window

def test_an_open_window_comes_to_the_front_and_no_second_one_opens(servers, browsers, shown):
    mine = servers()
    shown.append(5)
    spawn = Spawned()
    launcher.launch(port_of(mine), spawn=spawn, env=browsers, **fast())
    assert not spawn.calls and shown.front == [[5]]


def test_another_port_has_a_window_identity_of_its_own():
    assert launcher.other(launcher.settings.load().port) is None and launcher.other(9999) == 9999


def test_a_start_from_a_shortcut_shows_a_message(foreign, monkeypatch, capsys, tmp_path):
    from isaya_db import core_boot
    said = []
    monkeypatch.setattr(core_boot, "_message", lambda title, text: said.append((title, text)))
    assert run.main(["--shortcut", "--port", str(port_of(foreign))]) == 1
    monkeypatch.setattr(launcher, "launch", lambda port, file: 1 / 0)  # something nobody thought of
    assert run.main(["--shortcut"]) == 1
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "no-core"))
    assert run.main(["--shortcut"]) == 1
    assert [title for title, _ in said] == ["iSaya db"] * 3 and capsys.readouterr().err == ""
    assert "another program" in said[0][1] and "ZeroDivisionError" in said[1][1]
    assert "isaya-core" in said[2][1] and "git clone" in said[2][1]  # the full message, with what to do


def test_no_browser_says_where_the_server_is(servers, tmp_path):
    mine = servers()
    with pytest.raises(launcher.Stop, match=f"http://127.0.0.1:{port_of(mine)}/"):
        launcher.launch(port_of(mine), spawn=Spawned(), env={"LOCALAPPDATA": str(tmp_path)}, **fast())


def test_window_flags():
    assert launcher.window_flags(None) == []
    assert launcher.window_flags((100, 20, 2000, 1000)) == ["--window-size=1800,900", "--window-position=200,70"]


# ---- --open

def test_open_with_a_new_window_sends_an_id_never_a_path(servers, browsers, db):
    mine = servers()
    spawn = Spawned()
    launcher.launch(port_of(mine), str(db), spawn=spawn, env=browsers, area=AREA, **fast())
    source_id = SourceRef("sqlite", str(db.resolve())).id
    (window,) = spawn.windows
    assert f"--app=http://127.0.0.1:{port_of(mine)}/?open={source_id}" in window
    flat = " ".join(window).lower()
    assert db.name.lower() not in flat and db.parent.name.lower() not in flat
    assert [s["id"] for s in mine.app.sources()] == [source_id]


def test_open_with_an_open_window_hands_the_id_to_its_next_tick(servers, browsers, db, shown):
    mine = servers()
    shown.append(5)
    spawn = Spawned()
    launcher.launch(port_of(mine), str(db), spawn=spawn, env=browsers, **fast())
    assert not spawn.calls
    assert mine.app.tick() == {"open": SourceRef("sqlite", str(db.resolve())).id}


@pytest.mark.parametrize("raw", ["\\\\server\\share\\x.db", "file:///C:/x.db", "C:\\x.db:s", "C:\\NUL", "C:\\x.db.", "missing.db"])
def test_a_refused_path_stops_before_anything_is_contacted(foreign, browsers, raw):
    spawn = Spawned()
    with pytest.raises(launcher.Stop, match="cannot be opened") as stopped:
        launcher.launch(port_of(foreign), raw, spawn=spawn, env=browsers, **fast())
    assert not spawn.calls and not foreign.hits
    assert raw not in str(stopped.value)


def test_a_relative_path_is_joined_to_the_current_folder(tmp_path, monkeypatch, db):
    monkeypatch.chdir(db.parent)
    assert launcher.full(db.name) == str(db)
    assert launcher.full(os.path.join("..", db.parent.name, db.name)) == str(db)
    assert launcher.full("x.db.") == str(db.parent / "x.db.")  # kept for the gate to refuse
    for raw in ("C:\\x.db", "\\\\server\\x.db", "/x.db", "file:x.db", ""):
        assert launcher.full(raw) == raw


def test_a_server_refusal_is_reported_in_its_words(servers):
    mine = servers()
    with pytest.raises(launcher.Stop, match="not a full path"):
        launcher.hand_over(port_of(mine), "x.db")


def test_run_open_with_a_refused_path_exits_1_with_one_sentence(capsys, foreign):
    assert run.main(["--port", str(port_of(foreign)), "--open", "\\\\server\\share\\x.db"]) == 1
    err = capsys.readouterr().err.strip()
    assert err.startswith("The file cannot be opened:") and "\n" not in err and "server\\share" not in err
    assert not foreign.hits


def test_run_on_a_foreign_port_exits_1(capsys, foreign):
    assert run.main(["--port", str(port_of(foreign))]) == 1
    assert "another program" in capsys.readouterr().err


def test_profile_folder(tmp_path):
    assert launcher.kit.profile_folder({"LOCALAPPDATA": str(tmp_path)}) == tmp_path / "iSaya-db" / "app-profile"


def test_the_page_token_pattern_matches_the_page():
    page = (REPO / "static" / "index.html").read_text(encoding="utf-8").replace("__ISAYA_DB_TOKEN__", "abc-_123")
    assert launcher.TOKEN.search(page)[1] == "abc-_123"
    assert re.search(r"<meta name=\"isaya-db-token\"", page)


PLACE = {"x": -600, "y": -1400, "w": 1200, "h": 900, "screen": {"w": 2560, "h": 1440}}


def test_the_window_opens_where_it_was_closed_while_that_screen_is_connected():
    both, one = [(1536, 864), (2560, 1440)], [(1536, 864)]
    area = (0, 0, 1000, 800)
    assert launcher.size_flags(PLACE, both, area) == ["--window-size=1200,900", "--window-position=-600,-1400"]
    assert launcher.size_flags(PLACE, one, area) == launcher.window_flags(area)


def test_the_saved_place_is_read_from_the_data_folder(tmp_path, monkeypatch):
    from isaya_core import windowplace
    monkeypatch.setenv("ISAYA_DB_HOME", str(tmp_path))
    windowplace.save(tmp_path, PLACE)
    assert launcher.size_flags(connected=[(2560, 1440)], area=(0, 0, 1000, 800))[1] == "--window-position=-600,-1400"
