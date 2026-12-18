r"""The backup (`isaya.py vault backup`, the Disk row, /status, the reminder) and the server's vault round.
All synthetic: robocopy only copies between tmp folders; the real vault and backup drives are never used."""
import json
import shutil
import time
from pathlib import Path

import pytest

from vault_helpers import H, S1, S2, put_meta, srv, vault, write  # noqa: F401  (fixtures by name)
import isaya
from isaya_terminal import paths
import server
from isaya_terminal import vault_backup
from isaya_terminal import vaultlib


def fake_run(code, out=b""):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return type("P", (), {"returncode": code, "stdout": out, "stderr": b""})()
    run.calls = calls
    return run


def state(vault):
    return json.loads((Path(vault) / "store" / "meta" / "backup.json").read_text(encoding="utf-8"))


def test_flags_never_delete_or_move(vault, tmp_path):
    cmd = vault_backup.command("robocopy", vault, tmp_path / "bk")
    upper = [c.upper() for c in cmd]
    for bad in ("/MIR", "/PURGE", "/MOV", "/MOVE"):
        assert bad not in upper and bad not in [f.upper() for f in vault_backup.FLAGS]
    assert cmd[1] == str(Path(vault) / "store") and cmd[2] == str(tmp_path / "bk" / "store") and "/E" in cmd
    assert cmd[cmd.index("/XF") + 1:][:2] == ["*.lock", "*.tmp"]  # the backup's own locks never land in the backup
    assert vault_backup.SOURCES == (("store",),)  # only the store: there is no library any more (decision 0010)


@pytest.mark.parametrize("code,ok", [(0, True), (1, True), (3, True), (7, True), (8, False), (16, False)])
def test_exit_code_mapping(vault, tmp_path, code, ok):
    run = fake_run(code, b"synthetic robocopy summary\r\n")
    rc, lines = vault_backup.backup(vault, str(tmp_path / "bk"), now=1793000000.0, run=run, which=lambda n: "robocopy")
    st = state(vault)
    assert rc == (0 if ok else 1) and st["last_exit"] == code and st["last_run"] == "2026-10-26T07:33:20Z"
    assert st["last_ok"] == ("2026-10-26T07:33:20Z" if ok else None) and st["target"] == str((tmp_path / "bk").resolve())
    assert len(run.calls) == 1 and ("Backup OK" if ok else "Backup FAILED") in lines[0]
    assert not any("library" in ln for ln in lines)
    if not ok:
        assert "synthetic robocopy summary" in "\n".join(lines)


def test_a_failed_backup_keeps_the_last_good_date(vault, tmp_path):
    vault_backup.backup(vault, str(tmp_path / "bk"), now=1793000000.0, run=fake_run(1), which=lambda n: "robocopy")
    vault_backup.backup(vault, None, now=1793100000.0, run=fake_run(8), which=lambda n: "robocopy")  # remembered target
    st = state(vault)
    assert st["last_ok"] == "2026-10-26T07:33:20Z" and st["last_exit"] == 8 and st["last_run"] != st["last_ok"]


def test_backup_without_a_target_says_how(vault, capsys):
    assert isaya.main(["vault", "backup"]) == 1
    out = capsys.readouterr().out
    assert "--target" in out and not (Path(vault) / "store" / "meta" / "backup.json").exists()


def test_target_refusals(vault, tmp_path, monkeypatch, capsys):
    one = tmp_path / "OneDriveSync"
    monkeypatch.setenv("OneDrive", str(one))
    for target in (Path(vault) / "store" / "x", tmp_path, paths.APP / "backup", one / "bk", tmp_path / "OneDrive - Org" / "bk"):
        assert isaya.main(["vault", "backup", "--target", str(target)]) == 1, target
        assert "Refused" in capsys.readouterr().out
    assert isaya.main(["vault", "backup", "--target", "relative\\bk"]) == 1
    assert "full path" in capsys.readouterr().out
    assert not (Path(vault) / "store" / "meta" / "backup.json").exists()  # nothing written


def test_unreadable_backup_json_is_never_overwritten(vault, tmp_path, capsys):
    f = write(Path(vault) / "store" / "meta" / "backup.json", b"{nope")
    assert isaya.main(["vault", "backup", "--target", str(tmp_path / "bk")]) == 1
    assert "unreadable" in capsys.readouterr().out and f.read_bytes() == b"{nope"


def test_backup_waits_for_a_running_sweep(vault, tmp_path):
    with vaultlib.lock(vault, "copier") as held:
        assert held
        rc, lines = vault_backup.backup(vault, str(tmp_path / "bk"), run=fake_run(0), which=lambda n: "robocopy")
    assert rc == 1 and "running" in lines[0]


@pytest.mark.skipif(not shutil.which("robocopy"), reason="robocopy is not available")
def test_real_robocopy_never_deletes_in_the_target(vault, tmp_path, capsys):
    store = Path(vault) / "store"
    write(store / "raw" / H / S1 / f"{S1}.jsonl", b"synthetic one\n")
    write(store / "raw" / H / S2 / f"{S2}.jsonl", b"synthetic two\n")
    write(Path(vault) / "library" / "notes" / "old.md", "from an older version")  # an old library is not backed up
    target = tmp_path / "backup-drive"
    assert isaya.main(["vault", "backup", "--target", str(target)]) == 0
    first = capsys.readouterr().out
    copied = target / "store" / "raw" / H / S1 / f"{S1}.jsonl"
    assert copied.read_bytes() == b"synthetic one\n" and not (target / "library").exists()
    assert first.count("Backup OK") == 1
    (store / "raw" / H / S1 / f"{S1}.jsonl").unlink()  # deleted from the vault ...
    assert isaya.main(["vault", "backup"]) == 0  # ... the target is remembered
    assert copied.read_bytes() == b"synthetic one\n"  # ... and stays in the backup
    st = state(vault)
    assert st["last_ok"] and 0 <= st["last_exit"] <= 7 and st["target"] == str(target.resolve())


def test_disk_row_status_and_reminder(srv, vault):
    row = server.vault_rows()[0]
    assert row["name"] == "Session vault" and row["paths"] == [Path(vault)] and "Never backed up" in row["note"]
    assert "python isaya.py vault backup --target" in row["note"] and "library" not in row["note"]
    now = time.time()
    st = {"version": 1, "target": "E:\\bk", "last_ok": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 3 * 86400 - 60)),
          "last_exit": 1, "last_run": None}
    write(Path(vault) / "store" / "meta" / "backup.json", json.dumps(st))
    put_meta(vault, S1, gone_from_harness="2026-10-01")
    put_meta(vault, S2)
    note = server.vault_rows()[0]["note"]
    assert "Last backup 3 days ago." in note and "1 session kept after the harness deleted them." in note
    assert vault_backup.days_since(vault) == 3
    server._measure_disk()
    assert any(i["name"] == "Session vault" for i in server._disk["items"])
    server.backup_nag(vault)
    assert server.HEALTH == []  # 3 days: no reminder
    st["last_ok"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 20 * 86400))
    write(Path(vault) / "store" / "meta" / "backup.json", json.dumps(st))
    server.backup_nag(vault)
    server.backup_nag(vault)
    assert len(server.HEALTH) == 1 and "20 days" in server.HEALTH[0]["msg"]  # once per server run


def test_status_has_backup_days(srv, vault):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}/status"
        with urllib.request.urlopen(url, timeout=10) as r:
            assert json.loads(r.read())["vault"]["backup_days"] is None
        write(Path(vault) / "store" / "meta" / "backup.json", json.dumps(
            {"version": 1, "target": "E:\\bk", "last_ok": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400 * 2 - 5)),
             "last_exit": 0, "last_run": None}))
        with urllib.request.urlopen(url, timeout=10) as r:
            assert json.loads(r.read())["vault"]["backup_days"] == 2
    finally:
        httpd.shutdown()


# ---------- the server's vault round: sweep + reminder, never a library ----------
def rep(**kw):
    return {"ts": "2026-10-20T10:00:00Z", "copied": 0, "versioned": 0, "gone": 0, "back": 0, "errors": [], "locked": False, **kw}


def test_vault_round_writes_no_library(srv, vault):
    server.PROVIDER.rep = rep(copied=2)
    server.vault_round()
    server.vault_round()
    assert server.PROVIDER.calls == 2 and server.HEALTH == []
    assert not (Path(vault) / "library").exists()  # nothing renders any more
    assert not hasattr(server, "render_round") and not hasattr(server, "vault_library")


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def put_state(vault, **kw):
    write(Path(vault) / "store" / "meta" / "backup.json", json.dumps({"version": 1, "target": "E:\\bk", "last_ok": None,
                                                                      "last_exit": None, "last_run": None, **kw}))


def test_daily_backup_is_due_only_with_a_target_and_an_old_backup(vault):
    now = 1793000000.0
    assert vault_backup.due(vault, now) is False  # never backed up: the first target is the user's choice
    put_state(vault, last_ok=iso(now - 3600), last_run=iso(now - 3600))
    assert vault_backup.due(vault, now) is False  # an hour old
    put_state(vault, last_ok=iso(now - 25 * 3600), last_run=iso(now - 25 * 3600))
    assert vault_backup.due(vault, now) is True  # older than a day
    put_state(vault, last_ok=iso(now - 30 * 3600), last_run=iso(now - 2 * 3600), last_exit=16)
    assert vault_backup.due(vault, now) is False  # failed 2 hours ago: wait before retrying
    put_state(vault, last_ok=iso(now - 30 * 3600), last_run=iso(now - 7 * 3600), last_exit=16)
    assert vault_backup.due(vault, now) is True
    put_state(vault, last_ok=None, last_run=None)
    assert vault_backup.due(vault, now) is True  # a target but no good backup yet
    write(Path(vault) / "store" / "meta" / "backup.json", b"{nope")
    assert vault_backup.due(vault, now) is False  # unreadable: never guess


def test_vault_round_backs_up_daily_and_reports_failures(srv, vault, monkeypatch):
    calls = []
    real = vault_backup.backup

    def backup(v, target=None, **kw):
        calls.append(v)
        return real(v, target, run=fake_run(code["c"]), which=lambda n: "robocopy")
    code = {"c": 1}
    monkeypatch.setattr(vault_backup, "backup", backup)
    server.PROVIDER.rep = rep()
    server.vault_round()
    assert calls == []  # no target yet: nothing runs by itself
    put_state(vault, target=str(Path(vault).parent / "bk"), last_ok=iso(time.time() - 2 * 86400),
              last_run=iso(time.time() - 2 * 86400))
    server.vault_round()
    server.vault_round()
    assert len(calls) == 1 and state(vault)["last_ok"] > iso(time.time() - 60) and server.HEALTH == []  # once, then not due
    put_state(vault, target=str(Path(vault).parent / "bk"), last_ok=iso(time.time() - 2 * 86400),
              last_run=iso(time.time() - 2 * 86400))
    code["c"] = 16
    server.vault_round()
    server.vault_round()
    assert len(calls) == 2  # failed: not retried at once
    assert sum("vault backup: Backup FAILED" in h["msg"] for h in server.HEALTH) == 1


def test_vault_round_reports_a_sweep_error(srv):
    server.PROVIDER.rep = rep(errors=["synthetic sweep error"])
    server.vault_round()
    assert any("synthetic sweep error" in h["msg"] for h in server.HEALTH)
