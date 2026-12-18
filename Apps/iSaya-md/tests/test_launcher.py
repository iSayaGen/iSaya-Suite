"""`python run.py`: reusing a server, refusing a foreign port, one window only. No test starts a real browser or server process, and
none asks Windows for windows (the kit gives none under pytest; `shown` stands in for them)."""
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from conftest import write
from isaya_md import launcher
from isaya_core.ids import file_id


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
def browsers(tmp_path, monkeypatch):
    """An environment with a fake Chrome in a fake Program Files; the real install folders are out of reach."""
    env = {"ProgramFiles": str(tmp_path / "pf"), "ProgramFiles(x86)": str(tmp_path / "pf86"), "ProgramW6432": str(tmp_path / "pf64"),
           "LOCALAPPDATA": str(tmp_path / "local")}
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    write(Path(env["ProgramFiles"]) / launcher.BROWSERS[0], b"")
    return env


class Clock:
    """A clock that only moves when something sleeps: the launcher's wait costs no real time."""

    def __init__(self):
        self.now = 0.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def fast():
    clock = Clock()
    return {"sleep": clock.sleep, "clock": clock}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def foreign():
    """Another program on a port, answering HTTP but not as this app."""
    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def shown(monkeypatch):
    """The open windows Windows would report: shown.append(5). shown.front: what was brought to the front."""
    class Windows(list):
        front = []
    open_now = Windows()
    open_now.front = []
    monkeypatch.setattr(launcher.kit, "windows", lambda port=None: list(open_now))
    monkeypatch.setattr(launcher.kit, "front", lambda windows: open_now.front.append(windows) or True)
    monkeypatch.setattr(launcher.kit, "window_seconds", 0)
    return open_now


def test_probe_tells_free_mine_and_other(world, serve, foreign):
    client = serve(world.app())
    assert launcher.kit.probe(free_port()) is None
    assert launcher.kit.probe(client.port) == {"app": "isaya-md", "code": launcher.code(), "since_poll": None}
    assert launcher.kit.probe(foreign) == launcher.OTHER


def test_a_port_that_never_answers_counts_as_other(monkeypatch):
    monkeypatch.setattr(launcher.kit, "timeout", 0.2)
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        assert launcher.kit.probe(silent.getsockname()[1]) == launcher.OTHER


def test_a_foreign_port_is_reported_and_nothing_starts(foreign, browsers):
    spawn = Spawned()
    with pytest.raises(launcher.Stop, match="another program"):
        launcher.launch(foreign, spawn=spawn, env=browsers)
    assert not spawn.calls


def test_no_server_starts_one_detached_then_opens_a_window(world, browsers):
    from isaya_md.server import Server
    port = free_port()
    started = []

    def come_up():
        server = Server(world.app(), port)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        started.append(server)

    spawn = Spawned(lambda: None if started else come_up())
    try:
        launcher.launch(port, spawn=spawn, env=browsers, **fast())
    finally:
        for server in started:
            server.shutdown()
            server.server_close()
    assert len(spawn.servers) == 1 and len(spawn.windows) == 1
    args, kw = spawn.calls[0]
    assert args[1:] == [str(launcher.REPO / "run.py"), "serve", "--port", str(port), launcher.WITH_WINDOW]
    assert kw["creationflags"] == launcher.DETACHED and kw["stdout"] == subprocess.DEVNULL


def test_a_server_that_never_comes_up_is_a_clear_stop(browsers, monkeypatch):
    monkeypatch.setattr(launcher.kit, "start_seconds", 0)
    monkeypatch.setattr(launcher.kit, "timeout", 0.2)
    spawn = Spawned()
    with pytest.raises(launcher.Stop, match="did not start"):
        launcher.launch(free_port(), spawn=spawn, env=browsers)
    assert spawn.servers and not spawn.windows


def test_a_running_server_without_a_window_gets_one(world, serve, browsers):
    client = serve(world.app())
    spawn = Spawned()
    launcher.launch(client.port, spawn=spawn, env=browsers, **fast())
    assert not spawn.servers
    window = spawn.windows[0]
    assert window[0].endswith("chrome.exe") and f"--app=http://127.0.0.1:{client.port}/" in window
    assert f"--user-data-dir={Path(browsers['LOCALAPPDATA']) / 'iSaya-md' / 'app-profile'}" in window


def test_an_open_window_comes_to_the_front_and_no_second_one_opens(world, serve, browsers, shown):
    client = serve(world.app())
    shown.append(5)
    spawn = Spawned()
    launcher.launch(client.port, spawn=spawn, env=browsers)
    assert not spawn.calls and shown.front == [[5]]


def test_a_popout_alone_does_not_stand_in_for_the_main_window(world, serve, browsers, shown):
    client = serve(world.app())
    client.get_json("/api/tick?page=popout-1")
    shown.append(5)
    spawn = Spawned()
    launcher.launch(client.port, spawn=spawn, env=browsers, **fast())
    assert len(spawn.windows) == 1 and shown.front == []


def test_a_server_with_older_code_is_replaced(world, browsers, shown):
    from isaya_md.server import Server
    port, servers = free_port(), []

    def run_one(code=None):
        app = world.app()
        app.code = code or app.code
        server = Server(app, port)

        def serve_and_close():
            server.serve_forever(poll_interval=0.01)
            server.server_close()
        threading.Thread(target=serve_and_close, daemon=True).start()
        servers.append(server)
    run_one("older")
    spawn = Spawned(lambda: run_one() if len(servers) == 1 else None)
    try:
        launcher.launch(port, spawn=spawn, env=browsers)
        assert len(spawn.servers) == 1 and len(spawn.windows) == 1
        assert launcher.kit.probe(port)["code"] == launcher.code() and servers[0].app.life.stopping
    finally:
        servers[-1].shutdown()


def test_another_port_has_a_window_identity_of_its_own(world):
    from isaya_md import settings
    assert launcher.other(settings.load().port) is None and launcher.other(9999) == 9999


def test_the_window_opens_wide_enough_for_three_columns():
    flags = launcher.window_flags((0, 0, 1536, 816))
    assert flags == ["--window-size=1382,734", "--window-position=77,41"]
    width = int(flags[0].split("=")[1].split(",")[0])
    assert width > launcher.WIDE
    assert launcher.window_flags((0, 0, 1200, 700))[0] == "--window-size=1200,630"  # a small screen: as wide as it goes
    assert launcher.window_flags(None) == []


def test_the_window_flags_reach_the_browser(world, serve, browsers):
    spawn = Spawned()
    launcher.open_window(1, None, spawn, browsers, area=(100, 0, 2000, 1000))
    assert "--window-size=1800,900" in spawn.windows[0] and "--window-position=200,50" in spawn.windows[0]


PLACE = {"x": 684, "y": -1440, "w": 1258, "h": 1398, "screen": {"w": 2560, "h": 1440}}


def test_the_window_reopens_where_it_was_closed_while_that_screen_is_connected(world, serve, browsers):
    spawn = Spawned()
    launcher.open_window(1, None, spawn, browsers, area=(0, 0, 1536, 816), saved=PLACE, connected=[(1536, 864), (2560, 1440)])
    assert "--window-size=1258,1398" in spawn.windows[0] and "--window-position=684,-1440" in spawn.windows[0]


def test_a_window_whose_screen_is_gone_opens_wide_on_the_main_screen(world, serve, browsers):
    spawn = Spawned()
    launcher.open_window(1, None, spawn, browsers, area=(0, 0, 1536, 816), saved=PLACE, connected=[(1536, 864)])
    assert "--window-size=1382,734" in spawn.windows[0] and "--window-position=77,41" in spawn.windows[0]


def test_no_saved_place_or_unknown_screens_gives_the_wide_default(world, serve, browsers):
    for saved, connected in ((None, [(2560, 1440)]), (PLACE, [])):
        spawn = Spawned()
        launcher.open_window(1, None, spawn, browsers, area=(0, 0, 1536, 816), saved=saved, connected=connected)
        assert "--window-size=1382,734" in spawn.windows[0]


def test_the_saved_place_is_read_from_the_data_folder(world, serve, browsers):
    from isaya_core import windowplace as place
    place.save(launcher.data_home(), PLACE)
    spawn = Spawned()
    launcher.open_window(1, None, spawn, browsers, area=(0, 0, 1536, 816), connected=[(2560, 1440)])
    assert "--window-position=684,-1440" in spawn.windows[0]


def test_the_window_keeps_its_heartbeat_in_the_background(browsers):
    spawn = Spawned()
    launcher.open_window(1, None, spawn, env=browsers)
    assert "--disable-background-timer-throttling" in spawn.windows[0]


def test_open_with_an_open_window_posts_the_id(world, serve, browsers, shown):
    client = serve(world.app())
    shown.append(5)
    file = write(world.alpha / "a.md", "text\n")
    spawn = Spawned()
    launcher.launch(client.port, str(file), spawn=spawn, env=browsers)
    assert not spawn.calls
    assert client.get_json("/api/tick")[1]["open"] == file_id(file)


def test_the_id_is_the_listed_files_id(world, serve, browsers, shown):
    client = serve(world.app())
    shown.append(5)
    file = write(world.alpha / "a.md", "text\n")
    launcher.launch(client.port, str(file), spawn=Spawned(), env=browsers)
    listed = {f["id"] for f in client.get_json("/api/files")[1]["files"]}
    assert client.get_json("/api/tick")[1]["open"] in listed


def test_open_with_no_window_puts_the_id_in_the_url_never_the_path(world, serve, browsers):
    client = serve(world.app())
    file = write(world.alpha / "secret-name.md", "text\n")
    spawn = Spawned()
    launcher.launch(client.port, str(file), spawn=spawn, env=browsers, **fast())
    window = " ".join(spawn.windows[0])
    assert f"/?open={file_id(file)}" in window and "secret-name" not in window


def test_open_needs_a_real_file(world, serve, browsers):
    client = serve(world.app())
    spawn = Spawned()
    with pytest.raises(launcher.Stop, match="No such file"):
        launcher.launch(client.port, str(world.alpha / "missing.md"), spawn=spawn, env=browsers)
    assert not spawn.calls


def test_no_browser_says_where_the_server_is(world, serve, tmp_path):
    client = serve(world.app())
    with pytest.raises(launcher.Stop, match=f"http://127.0.0.1:{client.port}/"):
        launcher.launch(client.port, spawn=Spawned(), env={"LOCALAPPDATA": str(tmp_path)}, **fast())


def test_run_py_reports_a_stop_in_one_line(foreign, monkeypatch, capsys):
    import run
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *a, **k: pytest.fail("nothing may start"))
    assert run.main(["--port", str(foreign)]) == 1
    assert len(capsys.readouterr().err.strip().splitlines()) == 1


def test_a_start_from_a_shortcut_shows_a_message(foreign, monkeypatch, capsys, tmp_path):
    import run
    from isaya_md import core_boot
    said = []
    monkeypatch.setattr(core_boot, "_message", lambda title, text: said.append((title, text)))
    assert run.main(["--shortcut", "--port", str(foreign)]) == 1
    monkeypatch.setattr(launcher, "launch", lambda port, file: 1 / 0)  # something nobody thought of
    assert run.main(["--shortcut"]) == 1
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "no-core"))
    assert run.main(["--shortcut"]) == 1
    assert [title for title, _ in said] == ["iSaya md"] * 3 and capsys.readouterr().err == ""
    assert "another program" in said[0][1] and "ZeroDivisionError" in said[1][1]
    assert "isaya-core" in said[2][1] and "git clone" in said[2][1]  # the full message, with what to do


def test_run_py_passes_port_and_file_to_the_launcher(monkeypatch):
    import run
    seen = []
    monkeypatch.setattr(launcher, "launch", lambda port, file: seen.append((port, file)))
    assert run.main(["--port", "9000", "--open", "x.md"]) == 0
    assert seen == [(9000, "x.md")]


def test_run_py_uses_the_port_from_settings(monkeypatch, world):
    import run
    world.configure(port=9123)
    seen = []
    monkeypatch.setattr(launcher, "launch", lambda port, file: seen.append(port))
    assert run.main([]) == 0
    assert seen == [9123]


def test_serve_keeps_its_own_port_option(monkeypatch):
    import run
    seen = []
    monkeypatch.setattr(run, "serve", lambda port, loaded, core, with_window: seen.append((port, with_window)) or 0)
    assert run.main(["serve", "--port", "9001"]) == 0 and run.main(["--port", "9002", "serve"]) == 0 and run.main(["serve"]) == 0
    assert run.main(["serve", "--port", "9003", launcher.WITH_WINDOW]) == 0
    assert seen == [(9001, False), (9002, False), (None, False), (9003, True)]
