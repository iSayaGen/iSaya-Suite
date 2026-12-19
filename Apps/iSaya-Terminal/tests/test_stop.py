"""The server's end: pages that say goodbye, /ping, /api/hold and /api/quit, work that is finished first, and the mod switches that
wait on disk. One test runs the real server.py in a process of its own, on a free port and in temp folders."""
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import isaya  # noqa: E402
import launch  # noqa: E402
import server  # noqa: E402
from isaya_core import launchkit, lifetime, places  # noqa: E402


@pytest.fixture
def running(monkeypatch):
    """(port, its Lifetime) of the handler in this process."""
    monkeypatch.setattr(server, "LIFE", lifetime.Lifetime())
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    t.start()
    httpd.thread = t
    yield httpd.server_address[1], server.LIFE, httpd
    httpd.shutdown()
    httpd.server_close()


def ask(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, None if body is None else json.dumps(body).encode(), headers or {})
        r = conn.getresponse()
        return r.status, r.read()
    finally:
        conn.close()


def post(port, path, body, token=None):
    return ask(port, "POST", path, body, {"X-Isaya-Token": server.TOKEN if token is None else token})


def test_ping_says_whose_server_it_is(running, monkeypatch):
    monkeypatch.setattr(server, "CODE", "abc")
    assert json.loads(ask(running[0], "GET", "/ping")[1]) == {"app": launch.PING, "code": "abc", "since_poll": None}


def test_a_page_reports_and_says_goodbye(running):
    port, life, _ = running
    ask(port, "GET", "/events?since=0&app=main&page=one")
    ask(port, "GET", "/events?since=0&app=main&page=two")
    assert post(port, "/api/bye", {"page": "one"})[0] == 200
    assert "closed" not in life.ping()  # the other one is still open
    post(port, "/api/bye", {"page": "two"})
    assert life.ping()["closed"] is True


def test_a_goodbye_says_where_the_window_was(running, tmp_path, monkeypatch):
    import server
    from isaya_core import windowplace
    monkeypatch.setattr(server.paths, "DATA", tmp_path)
    where = {"x": -100, "y": -1253, "w": 1537, "h": 817, "screen": {"w": 2560, "h": 1440}}
    assert post(running[0], "/api/bye", {"page": "one", "place": where})[0] == 200
    for junk in ({**where, "x": -32000, "y": -32000}, "far away", None):  # minimized, nonsense, an older page
        assert post(running[0], "/api/bye", {"page": "one", "place": junk})[0] == 200
    assert windowplace.load(tmp_path) == where


def test_only_a_browser_opening_the_page_counts_as_loading(running):
    port, life, _ = running
    ask(port, "GET", "/")  # the launcher, or the page fetching its new token
    assert life._loads == []
    ask(port, "GET", "/", headers={"Sec-Fetch-Dest": "document"})
    assert len(life._loads) == 1


@pytest.mark.parametrize("path", ["/api/bye", "/api/hold", "/api/quit"])
def test_they_need_the_token(running, path):
    assert post(running[0], path, {}, token="wrong")[0] == 403 and not running[1].stopping


def test_hold_is_refused_once_the_server_is_stopping(running):
    port, life, _ = running
    assert post(port, "/api/hold", {})[0] == 200
    life.stopping = True
    assert post(port, "/api/hold", {})[0] == 409


def test_quit_stops_the_server_after_the_work(running):
    port, life, httpd = running
    with life.work():
        assert post(port, "/api/quit", {})[0] == 200
        assert json.loads(ask(port, "GET", "/ping")[1])["stopping"] is True
        httpd.thread.join(0.3)
        assert httpd.thread.is_alive()
    httpd.thread.join(5)
    assert not httpd.thread.is_alive()


def test_a_vault_round_is_work(monkeypatch):
    life, seen = lifetime.Lifetime(), []
    monkeypatch.setattr(server, "LIFE", life)
    monkeypatch.setattr(server, "_vault_round", lambda: seen.append(life.wait_idle(0)))
    server.vault_round()
    assert seen == [False] and life.wait_idle(0)


def test_the_events_answer_names_the_run(running):
    assert json.loads(ask(running[0], "GET", "/events?since=0")[1])["run"] == server.RUN


# ---------- waiting mod switches ----------
class Mods:
    """A provider with two mods; `on` is their real state."""
    name, capabilities = "claude-code", frozenset({"mods"})

    def __init__(self, **on):
        self.on = {f"{k}@m": v for k, v in on.items()}

    def mod_state(self, pid):
        return self.on.get(pid)

    def apply_mods(self, changes):
        self.on.update(changes)
        return True, "Applied"


@pytest.fixture
def mods(tmp_path, monkeypatch):
    provider = Mods(a=True, b=False)
    monkeypatch.setattr(server, "PROVIDER", provider)
    monkeypatch.setattr(server, "PENDING_FILE", tmp_path / "mods-pending.json")
    monkeypatch.setattr(server, "pending", {})
    monkeypatch.setattr(server, "mod_log", [])
    return provider


def test_a_waiting_switch_survives_the_end_of_the_server(running, mods, monkeypatch):
    busy = ["a session"]
    monkeypatch.setattr(server, "busy_sessions", lambda: busy)
    assert post(running[0], "/mods/toggle", {"id": "a@m", "enabled": False})[0] == 200
    assert json.loads(server.PENDING_FILE.read_text(encoding="utf-8")) == {"a@m": False}
    server.pending.clear()  # the next server
    server.load_pending()
    assert server.pending == {"a@m": False} and "Still waiting" in server.mod_log[0]["msg"]
    busy.clear()
    assert server.apply_pending() is True
    assert mods.on["a@m"] is False and not server.PENDING_FILE.exists()


def test_a_switch_taken_back_is_not_kept(running, mods, monkeypatch):
    monkeypatch.setattr(server, "busy_sessions", lambda: ["a session"])
    post(running[0], "/mods/toggle", {"id": "a@m", "enabled": False})
    post(running[0], "/mods/toggle", {"id": "a@m", "enabled": True})
    assert not server.PENDING_FILE.exists()


def test_switches_that_are_no_longer_needed_are_dropped_with_a_line(mods):
    server.PENDING_FILE.write_text(json.dumps({"a@m": True, "gone@m": True, "b@m": True, "x": "odd"}), encoding="utf-8")
    server.load_pending()
    assert server.pending == {"b@m": True} and json.loads(server.PENDING_FILE.read_text(encoding="utf-8")) == {"b@m": True}
    text = " ".join(m["msg"] for m in server.mod_log)
    assert "No longer needed" in text and "gone" in text and "Still waiting from last time: b on" in text


def test_a_broken_file_of_switches_is_said_not_fatal(mods):
    server.PENDING_FILE.write_text("{", encoding="utf-8")
    server.load_pending()
    assert server.pending == {} and "could not be read" in server.mod_log[0]["msg"]


def test_switches_that_cannot_be_saved_are_said(mods, monkeypatch):
    def full(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(server.vaultlib, "write_atomic", full)
    server.pending["a@m"] = False
    with server.lock:
        server.save_pending()
    assert "could not be saved" in server.mod_log[0]["msg"]


# ---------- new projects with the dashboard closed ----------
def test_the_session_copy_registers_a_new_project(tmp_path, monkeypatch):
    vault, project = tmp_path / "vault", Path(r"C:\work\brand-new")
    meta = vault / "store" / "meta" / "sessions" / "claude-code"
    meta.mkdir(parents=True)
    (meta / "s1.harness.json").write_text(json.dumps({"cwd": str(project)}), encoding="utf-8")
    asked = []
    monkeypatch.setattr(server, "session_groups", lambda: asked.append(1))
    assert isaya.register_project(vault, "claude-code", "s1") is True and asked == [1]
    data = places.data_folder()
    data.mkdir(parents=True, exist_ok=True)
    (data / "projects.json").write_text(json.dumps(
        {"version": 1, "projects": {"x": {"name": "x", "paths": [str(project)], "git_root_commit": None}}}), encoding="utf-8")
    assert isaya.register_project(vault, "claude-code", "s1") is False and asked == [1]  # known: the log is not read
    assert isaya.register_project(vault, "claude-code", "nobody") is False


# ---------- the real server, from start to end ----------
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def process(tmp_path):
    """start(*flags) -> (process, port, token) of a real server.py with folders of its own."""
    started = []
    env = {**os.environ, "ISAYA_HOME": str(tmp_path / "home"), "ISAYA_CACHE": str(tmp_path / "cache"),
           "ISAYA_DATA": str(tmp_path / "shared"), "LOCALAPPDATA": str(tmp_path / "local"), "PYTHONIOENCODING": "utf-8"}
    env.pop("PYTEST_CURRENT_TEST", None)

    def start(*flags):
        port = free_port()
        p = subprocess.Popen([sys.executable, str(ROOT / "server.py"), str(port), *flags], env=env, cwd=tmp_path,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        started.append(p)
        end = time.monotonic() + 20
        while time.monotonic() < end and p.poll() is None:
            try:
                page = ask(port, "GET", "/")[1].decode()
                return p, port, re.search(r'isaya-token" content="([^"]+)"', page)[1]
            except OSError:
                time.sleep(0.05)
        raise AssertionError(p.stderr.read().decode())
    yield start
    for p in started:
        p.kill()
        p.wait()


def test_a_launched_server_ends_with_its_last_page_and_one_by_hand_does_not(process):
    mine, port, token = process(launchkit.WITH_WINDOW)
    by_hand, port2, token2 = process()
    for p, t in ((port, token), (port2, token2)):
        ask(p, "GET", "/events?since=0&page=one")
        assert ask(p, "POST", "/api/bye", {"page": "one"}, {"X-Isaya-Token": t})[0] == 200
    time.sleep(2)
    assert mine.poll() is None  # a reload would report back within this time
    assert mine.wait(15) == 0
    assert by_hand.poll() is None


def test_a_second_server_fails_on_the_port_before_it_touches_anything(process, tmp_path):
    _, port, _ = process()
    r = subprocess.run([sys.executable, str(ROOT / "server.py"), str(port)], capture_output=True, text=True, timeout=30,
                       env={**os.environ, "ISAYA_HOME": str(tmp_path / "other")})
    assert r.returncode == 1 and "cannot be used" in r.stderr and not (tmp_path / "other" / "events-archive").exists()


def test_a_busy_server_lets_a_whole_page_wait():
    """A page asks for many files at once. While the server is busy they have to wait, not be turned away: one missing script
    and the page stays dead."""
    made = server.Server(("127.0.0.1", 0), server.Handler)
    waiting = []
    try:
        for _ in range(60):  # nobody accepts them yet
            waiting.append(socket.create_connection(("127.0.0.1", made.server_address[1]), timeout=5))
    finally:
        for s in waiting:
            s.close()
        made.server_close()


def test_the_page_loads_the_retry_script_first():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    first = re.search(r'<script src=|<link rel="stylesheet"', html)
    assert html[first.start():].startswith('<script src="/core/retry.js"></script>')
