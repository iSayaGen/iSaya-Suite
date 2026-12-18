"""The crash log: what it writes, what it never writes, and that it can never hurt the server."""
import faulthandler
import re
import sys
import threading
from types import SimpleNamespace

import pytest

import run
from isaya_core.lifetime import Lifetime
from isaya_md import app as app_module, runlog, server as server_module

SECRET = "private-notes.md"
LINE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d pid=\d+ port=8123 ")


@pytest.fixture
def hooks(monkeypatch):
    """The hooks before the log took over, as recorders. Nothing leaves this test, whatever it does."""
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: seen.append(args))
    monkeypatch.setattr(threading, "excepthook", lambda args: seen.append(args))
    return seen


@pytest.fixture
def log(tmp_path, hooks):
    made = runlog.RunLog(tmp_path / "data", 8123, alive_seconds=3600)
    made.start()
    yield made
    made.stop()


def text(log):
    return log.log.read_text(encoding="utf-8")


def fail():
    raise ValueError(f"could not read {SECRET}")


def caught():
    try:
        fail()
    except ValueError as e:
        return e


def test_started_and_stopped_lines(log):
    log.stop("interrupt")
    lines = text(log).splitlines()
    assert [LINE.sub("", line) for line in lines] == ["started", "stopped interrupt"]
    assert all(LINE.match(line) for line in lines)


def test_no_reason_means_no_stopped_line(log):
    log.stop()
    assert "stopped" not in text(log)


def test_error_has_the_type_and_frames_but_no_message(log):
    e = caught()
    log.error("serve_forever", type(e), e.__traceback__)
    written = text(log)
    assert "error serve_forever ValueError" in written
    assert "test_runlog.py:" in written and " in fail" in written and " in caught" in written
    assert SECRET not in written and "could not read" not in written and "raise ValueError" not in written
    assert str(log.folder.parent) not in written  # the file name only, never its folder


def test_uncaught_error_is_written_and_passed_on(log, hooks):
    e = caught()
    sys.excepthook(type(e), e, e.__traceback__)
    assert "error main ValueError" in text(log) and SECRET not in text(log)
    assert hooks == [(type(e), e, e.__traceback__)]


def test_error_in_a_thread_is_written_and_passed_on(log, hooks):
    thread = threading.Thread(target=fail)
    thread.start()
    thread.join()
    assert "error thread ValueError" in text(log) and SECRET not in text(log)
    assert len(hooks) == 1


def test_a_thread_ending_itself_is_no_error(log, hooks):
    thread = threading.Thread(target=sys.exit)
    thread.start()
    thread.join()
    assert "error" not in text(log)


def test_a_very_deep_error_stays_short(log):
    def deep(n):
        if n:
            deep(n - 1)
        raise KeyError("x")
    try:
        deep(300)
    except KeyError as e:
        log.error("thread", type(e), e.__traceback__)
    assert len(text(log).splitlines()) == 2 + runlog.MAX_FRAMES


def test_rotates_with_faulthandler_holding_the_file(log):
    assert faulthandler.is_enabled()
    with open(log.log, "ab") as file:
        file.write(b"x" * runlog.MAX_BYTES)
    log.stop("shutdown")
    old = log.log.with_name("server.log.1")
    assert old.stat().st_size >= runlog.MAX_BYTES
    assert LINE.sub("", text(log)) == "stopped shutdown\n"


def test_faulthandler_follows_the_new_file_after_a_rotation(log):
    with open(log.log, "ab") as file:
        file.write(b"x" * runlog.MAX_BYTES)
    log._write("next")
    assert faulthandler.is_enabled()
    faulthandler.dump_traceback(file=log._fault)
    assert "most recent call first" in text(log)


def test_rotation_replaces_the_older_file(log):
    old = log.log.with_name("server.log.1")
    old.write_text("oldest", encoding="utf-8")
    with open(log.log, "ab") as file:
        file.write(b"x" * runlog.MAX_BYTES)
    log._write("next")
    assert "oldest" not in old.read_text(encoding="utf-8")


def test_alive_is_written_at_once_and_then_replaced(tmp_path, hooks, monkeypatch):
    times = iter(f"time-{n}" for n in range(100_000))
    monkeypatch.setattr(runlog, "now", lambda: next(times))
    log = runlog.RunLog(tmp_path, 8123, alive_seconds=0.001)
    log._beat()
    first = log.alive.read_text(encoding="utf-8")
    log.start()
    try:
        for _ in range(2000):
            current = log.alive.read_text(encoding="utf-8")
            if current != first:
                break
            threading.Event().wait(0.005)
    finally:
        log.stop()
    assert re.fullmatch(r"time-\d+\n", current) and current != first


def test_alive_holds_the_time_and_nothing_else(log):
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d\n", log.alive.read_text(encoding="utf-8"))


def test_a_write_failure_does_not_raise(tmp_path, hooks):
    blocked = tmp_path / "a file, not a folder"
    blocked.write_text("x", encoding="utf-8")
    log = runlog.RunLog(blocked, 8123, alive_seconds=3600)
    log.start()
    e = caught()
    log.error("thread", type(e), e.__traceback__)
    sys.excepthook(type(e), e, e.__traceback__)
    log._beat()
    log.stop("shutdown")
    assert blocked.read_text(encoding="utf-8") == "x"
    assert not faulthandler.is_enabled()


def test_a_failure_while_writing_does_not_raise(log, monkeypatch):
    def refused(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr("builtins.open", refused)
    log._write("x")
    log._beat()
    monkeypatch.undo()


def test_a_rename_that_is_refused_loses_nothing(log, monkeypatch):
    def refused(*args):
        raise PermissionError("in use")
    with open(log.log, "ab") as file:
        file.write(b"x" * runlog.MAX_BYTES)
    monkeypatch.setattr(runlog.os, "replace", refused)
    log._write("next")
    assert text(log).endswith("next\n")
    assert faulthandler.is_enabled()


def test_a_strange_error_type_does_not_raise(log):
    log.error("thread", None, None)
    assert "error thread" in text(log)


def test_stop_undoes_start(tmp_path, hooks):
    before = sys.excepthook, threading.excepthook
    log = runlog.RunLog(tmp_path, 8123, alive_seconds=3600)
    log.start()
    assert sys.excepthook != before[0] and threading.excepthook != before[1]
    log.stop("shutdown")
    assert (sys.excepthook, threading.excepthook) == before
    assert not faulthandler.is_enabled()
    log.log.unlink()  # Windows refuses this while anything holds the file
    for thread in threading.enumerate():
        if thread.name == "runlog-alive":
            thread.join(5)
            assert not thread.is_alive()


def test_works_without_stderr_or_stdout(tmp_path, hooks, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)  # what pythonw gives a program
    monkeypatch.setattr(sys, "stdout", None)
    log = runlog.RunLog(tmp_path, 8123, alive_seconds=3600)
    log.start()
    assert faulthandler.is_enabled()
    log.stop("shutdown")
    assert "started" in text(log) and "stopped shutdown" in text(log)


# ---- wired from run.py serve

class FakeServer:
    server_address = ("127.0.0.1", 8123)
    closed = False
    outcome = None

    def __init__(self, app, port):
        pass

    def serve_forever(self):
        if type(self).outcome:
            raise type(self).outcome

    def shutdown(self):
        pass

    def server_close(self):
        type(self).closed = True


@pytest.fixture
def served(tmp_path, hooks, monkeypatch):
    settled = SimpleNamespace(home=tmp_path, port=8123)
    monkeypatch.setattr(run.settings, "resolve", lambda loaded, core: settled if (loaded, core) == ("loaded", "core") else None)
    monkeypatch.setattr(app_module, "App", lambda s, core: SimpleNamespace(settings=s, core=core, status=lambda: {"reasons": []}, life=Lifetime()))
    server = type("Server", (FakeServer,), {})
    monkeypatch.setattr(server_module, "Server", server)
    return server, tmp_path / "server.log"


def test_serve_logs_a_normal_end(served):
    server, file = served
    assert run.serve(None, "loaded", "core") == 0
    assert [LINE.sub("", line) for line in file.read_text(encoding="utf-8").splitlines()] == ["started", "stopped shutdown"]
    assert server.closed


def test_serve_builds_the_app_from_the_settled_settings_and_the_given_core(served, monkeypatch):
    """run.py loads the settings and the core once; serve settles the settings (device.json) and hands both to App."""
    built = []
    real = app_module.App
    monkeypatch.setattr(app_module, "App", lambda s, core: built.append((s, core)) or real(s, core))
    assert run.serve(None, "loaded", "core") == 0
    assert built[0][0].port == 8123 and built[0][1] == "core"


def test_serve_logs_ctrl_c_and_still_ends_well(served):
    server, file = served
    server.outcome = KeyboardInterrupt()
    assert run.serve(None, "loaded", "core") == 0
    assert file.read_text(encoding="utf-8").endswith("stopped interrupt\n")


def test_serve_logs_a_crash_once_and_lets_it_go_on(served):
    server, file = served
    server.outcome = OSError(f"cannot read {SECRET}")
    with pytest.raises(OSError, match=SECRET):
        run.serve(None, "loaded", "core")
    written = file.read_text(encoding="utf-8")
    assert written.count("error ") == 1 and "error serve_forever OSError" in written
    assert SECRET not in written and "stopped" not in written and server.closed


def test_serve_writes_nothing_when_the_port_is_taken(served, monkeypatch):
    def taken(app, port):
        raise OSError("in use")
    _, file = served
    monkeypatch.setattr(server_module, "Server", taken)
    assert run.serve(None, "loaded", "core") == 1
    assert not file.exists()
