"""Checks for the parts that make the copier run: the Stop hook, `isaya.py vault sweep` and the server's sweep round.
All synthetic: temp folders, made-up ids, a fake provider. The real hook, server and folders are never used."""
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import hook  # noqa: E402
import isaya  # noqa: E402
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402

S1 = "aaaaaaaa-1111-4222-8333-000000000001"
S2 = "aaaaaaaa-1111-4222-8333-000000000002"


# ---------- hook: Stop starts one detached copy ----------
@pytest.fixture
def popen(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(hook.subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setenv("ISAYA_VAULT", str(tmp_path / "vault"))
    return calls


def run_hook(monkeypatch, payload):
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(payload).encode())))
    hook.main()


def test_stop_spawns_one_detached_copy(popen, monkeypatch, tmp_path):
    run_hook(monkeypatch, {"hook_event_name": "Stop", "session_id": S1, "cwd": str(tmp_path)})
    assert len(popen) == 1
    (args,), kw = popen[0]
    assert args == [sys.executable, str(paths.APP / "isaya.py"), "vault", "sweep", "--session", S1, "--quiet"]
    assert kw["stdin"] == kw["stdout"] == kw["stderr"] == subprocess.DEVNULL
    assert kw["close_fds"] is True and kw["cwd"] == str(paths.APP)
    assert not (tmp_path / "vault").exists()  # the hook never makes the vault folder


def test_other_events_spawn_nothing(popen, monkeypatch):
    for ev in ("PostToolUse", "UserPromptSubmit", "SessionStart"):
        run_hook(monkeypatch, {"hook_event_name": ev, "session_id": S1})
    assert popen == []


def test_no_vault_spawns_nothing(popen, monkeypatch):
    monkeypatch.delenv("ISAYA_VAULT")
    monkeypatch.setattr(paths, "DATA", ROOT / "no-such-data")  # no local.json either
    run_hook(monkeypatch, {"hook_event_name": "Stop", "session_id": S1})
    assert popen == []


@pytest.mark.parametrize("sid", ["..\\x", "../x", "a b", "", "x" * 129])
def test_bad_session_id_spawns_nothing(popen, monkeypatch, sid):
    run_hook(monkeypatch, {"hook_event_name": "Stop", "session_id": sid})
    assert popen == []


def test_failing_popen_is_silent(monkeypatch, tmp_path, capsys):
    def boom(*a, **k):
        raise OSError("no process for you")
    monkeypatch.setattr(hook.subprocess, "Popen", boom)
    monkeypatch.setenv("ISAYA_VAULT", str(tmp_path / "vault"))
    run_hook(monkeypatch, {"hook_event_name": "Stop", "session_id": S1})
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


# ---------- isaya.py vault sweep ----------
@pytest.fixture
def claude_sessions():
    """Two tiny transcripts in the (temp) Claude folder; removed again afterwards."""
    pf = paths.CLAUDE / "projects" / "C--synthetic-proj"
    pf.mkdir(parents=True)
    for sid in (S1, S2):
        (pf / f"{sid}.jsonl").write_text(json.dumps({"type": "user", "cwd": "C:\\synthetic", "timestamp": "2026-10-20T10:00:00Z"}) + "\n", encoding="utf-8")
    yield pf
    shutil.rmtree(pf.parent / pf.name, ignore_errors=True)


def stored(vault, sid):
    return (vault / "store" / "raw" / "claude-code" / sid / f"{sid}.jsonl").is_file()


def test_vault_sweep_copies_then_skips(claude_sessions, monkeypatch, tmp_path, capsys):
    vault = tmp_path / "vault"
    monkeypatch.setenv("ISAYA_VAULT", str(vault))
    assert isaya.main(["vault", "sweep"]) == 0
    assert stored(vault, S1) and stored(vault, S2)
    assert "copied 2" in capsys.readouterr().out
    assert isaya.main(["vault", "sweep"]) == 0
    assert "copied 0" in capsys.readouterr().out


def test_vault_sweep_one_session_and_quiet(claude_sessions, monkeypatch, tmp_path, capsys):
    vault = tmp_path / "vault"
    monkeypatch.setenv("ISAYA_VAULT", str(vault))
    assert isaya.main(["vault", "sweep", "--session", S1, "--quiet"]) == 0
    assert capsys.readouterr().out == ""
    assert stored(vault, S1) and not stored(vault, S2)


def test_vault_sweep_needs_a_vault(monkeypatch, capsys):
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    monkeypatch.setattr(paths, "DATA", ROOT / "no-such-data")
    assert isaya.main(["vault", "sweep"]) == 1
    assert "Vault off" in capsys.readouterr().out


def test_vault_without_command_is_a_usage_error():
    with pytest.raises(SystemExit):
        isaya.main(["vault"])
    with pytest.raises(SystemExit):
        isaya.main(["status", "sweep"])


# ---------- server: the sweep round ----------
class FakeProvider:
    def __init__(self, rep=None, boom=False, caps=("vault",)):
        self.name, self.rep, self.boom, self.capabilities, self.calls = "fake", rep, boom, frozenset(caps), []

    def sweep_vault(self, vault, only_session=None):
        self.calls.append(vault)
        if self.boom:
            raise RuntimeError("synthetic failure")
        return self.rep


def report(**kw):
    return {"ts": "2026-10-20T10:00:00Z", "copied": 3, "errors": [], "locked": False, **kw}


@pytest.fixture
def rounds(monkeypatch, tmp_path):
    server.HEALTH.clear()
    server._sweep["last"] = None
    monkeypatch.setattr(server, "vault_home", lambda: (tmp_path / "vault", ""))

    def use(prov):
        monkeypatch.setattr(server, "PROVIDER", prov)
        return prov
    yield use
    server.HEALTH.clear()
    server._sweep["last"] = None


def test_round_stores_the_report(rounds):
    p = rounds(FakeProvider(report()))
    server.vault_round()
    assert len(p.calls) == 1 and server._sweep["last"]["copied"] == 3 and server.HEALTH == []
    assert server.last_sweep() == {"ts": "2026-10-20T10:00:00Z", "copied": 3, "errors": 0}


def test_round_reports_errors_but_not_locked(rounds):
    rounds(FakeProvider(report(errors=["a.jsonl: PermissionError", "b"])))
    server.vault_round()
    assert server.HEALTH[0]["where"] == "server" and "a.jsonl" in server.HEALTH[0]["msg"] and server.last_sweep()["errors"] == 2
    server.HEALTH.clear()
    rounds(FakeProvider(report(locked=True)))
    server.vault_round()
    assert server.HEALTH == []


def test_round_survives_an_exception(rounds):
    rounds(FakeProvider(boom=True))
    server.vault_round()  # must not raise
    assert "RuntimeError" in server.HEALTH[0]["msg"]


def test_round_does_nothing_without_a_vault_or_capability(rounds, monkeypatch):
    p = rounds(FakeProvider(report(), caps=()))
    server.vault_round()
    monkeypatch.setattr(server, "vault_home", lambda: (None, "Vault off: x"))
    p.capabilities = frozenset({"vault"})
    server.vault_round()
    assert p.calls == [] and server._sweep["last"] is None


def test_status_has_last_sweep(rounds):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    rounds(FakeProvider(report()))
    server.vault_round()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/status", timeout=10) as r:
            assert json.loads(r.read())["vault"]["last_sweep"]["copied"] == 3
    finally:
        httpd.shutdown()
