r"""Checks for the raw copier (vaultlib.py + adapters/claude_code/vault_copy.py).
Everything is synthetic: a fake .claude, a fake desktop app folder and a fake vault in tmp_path, made-up ids."""
import json
import os
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
import vault_copy  # noqa: E402
from isaya_terminal import vaultlib  # noqa: E402
from isaya_terminal.vaultlib import lp  # noqa: E402

NOW = 1793000000.0  # a fixed moment, so version names and gone dates are predictable
S1 = "11111111-aaaa-4bbb-8ccc-000000000001"  # desktop title + sidebar group + a subagent
S2 = "22222222-aaaa-4bbb-8ccc-000000000002"  # same id in two project folders
S3 = "33333333-aaaa-4bbb-8ccc-000000000003"  # path over 260 chars
S4 = "44444444-aaaa-4bbb-8ccc-000000000004"  # plain session with a custom title in the transcript
PF_A, PF_B = "C--work-alpha", "C--work-beta"
PF_LONG = "C--" + "deep-folder-" * 17  # ~200 chars


def line(**kw):
    return (json.dumps(kw) + "\n").encode()


def transcript(sid, cwd, n=3, title=None):
    out = b"".join(line(type="user", sessionId=sid, cwd=cwd, timestamp=f"2026-10-20T10:00:0{i}Z", message="synthetic") for i in range(n))
    return out + (line(type="custom-title", customTitle=title, sessionId=sid) if title else b"")


def put(path, data):
    os.makedirs(lp(os.path.dirname(os.fspath(path))), exist_ok=True)
    with open(lp(path), "wb") as f:
        f.write(data)


def read(path):
    with open(lp(path), "rb") as f:
        return f.read()


def tree(root):
    """{relative path: (bytes, mtime_ns) or "dir"} of everything under root."""
    out, base = {}, lp(root)
    for dp, _ds, fs in os.walk(base):
        rel = dp[len(base):]
        out[rel or "."] = "dir"
        for f in fs:
            p = os.path.join(dp, f)
            out[os.path.join(rel, f)] = (read(p), os.stat(p).st_mtime_ns)
    return out


@pytest.fixture
def env(tmp_path):
    claude, app, vault = tmp_path / "claude", tmp_path / "app", tmp_path / "vault"
    (vault / "store").mkdir(parents=True)
    pj = claude / "projects"
    put(pj / PF_A / f"{S1}.jsonl", transcript(S1, "C:/work/alpha", title="Old transcript title"))
    put(pj / PF_A / S1 / "subagents" / "agent-a1.jsonl", transcript(S1, "C:/work/alpha", n=2))
    put(pj / PF_A / S1 / "tool-results" / "out.txt", b"not a transcript")
    put(pj / PF_A / f"{S2}.jsonl", transcript(S2, "C:/work/alpha"))
    put(pj / PF_B / f"{S2}.jsonl", transcript(S2, "C:/work/beta", n=2))
    put(pj / PF_LONG / f"{S3}.jsonl", transcript(S3, "C:/deep"))
    put(pj / PF_LONG / S3 / "subagents" / ("agent-" + "x" * 40 + ".jsonl"), transcript(S3, "C:/deep", n=1))
    put(pj / PF_A / f"{S4}.jsonl", transcript(S4, "C:/work/alpha", title="Transcript title"))
    put(pj / PF_A / "memory" / "MEMORY.md", b"- synthetic memory\n")
    scopes = {"acc/org": {"groups": [{"id": "g1", "name": "Synthetic group"}], "assignments": {"code:local_one": "g1"}}}
    put(app / "claude_desktop_config.json", json.dumps({"preferences": {"epitaxyPrefs": {"dframe-group-scopes": scopes}}}).encode())
    put(app / "claude-code-sessions" / "acc" / "org" / "local_one.json",
        json.dumps({"cliSessionId": S1, "title": "Desktop title", "isArchived": False}).encode())
    ns = SimpleNamespace(claude=claude, app=app, vault=vault, pj=pj, store=vault / "store",
                         raw=vault / "store" / "raw" / "claude-code", meta=vault / "store" / "meta")
    yield ns
    shutil.rmtree(lp(tmp_path), ignore_errors=True)  # pytest's own cleanup cannot remove paths over 260 chars


def run(env, **kw):
    return vault_copy.sweep(env.claude, env.app, env.vault, **{"now": NOW, **kw})


def hjson(env, sid):
    return json.loads(read(env.meta / "sessions" / "claude-code" / f"{sid}.harness.json"))


def sources(env):
    return sorted(k for k, v in tree(env.pj).items() if k.endswith(".jsonl"))


def log_lines(env):
    return [json.loads(x) for x in read(env.meta / "copier-log.jsonl").decode().splitlines()]


# ---------- the sweep ----------
def test_second_run_copies_nothing_and_log_matches_source(env):
    n = len(sources(env))
    assert n == 7
    r1 = run(env)
    assert r1["errors"] == [] and r1["mode"] == "full" and not r1["locked"]
    assert (r1["seen"], r1["copied"], r1["skipped"], r1["versioned"]) == (n, n, 0, 0)
    metas = {p.name: p.stat().st_mtime_ns for p in (env.meta / "sessions" / "claude-code").iterdir()}
    r2 = run(env, now=NOW + 60)
    assert (r2["seen"], r2["copied"], r2["skipped"], r2["versioned"]) == (n, 0, n, 0)
    assert {p.name: p.stat().st_mtime_ns for p in (env.meta / "sessions" / "claude-code").iterdir()} == metas  # nothing rewritten, no .bak
    log = log_lines(env)
    assert len(log) == 2 and log[0]["seen"] == n and log[1]["skipped"] == n and log[1]["copied"] == 0
    assert read(env.raw / S1 / f"{S1}.jsonl") == read(env.pj / PF_A / f"{S1}.jsonl")
    assert read(env.raw / S1 / "subagents" / "agent-a1.jsonl") == read(env.pj / PF_A / S1 / "subagents" / "agent-a1.jsonl")
    assert not (env.raw / S1 / "tool-results").exists()


def test_path_over_260_chars(env):
    src = env.pj / PF_LONG / S3 / "subagents" / ("agent-" + "x" * 40 + ".jsonl")
    assert len(str(src)) > 260
    assert run(env)["errors"] == []
    assert read(env.raw / S3 / "subagents" / ("agent-" + "x" * 40 + ".jsonl")) == read(src)
    h = hjson(env, S3)
    assert h["cwd"] == "C:/deep" and any(s["path"] == str(src) for s in h["sources"])  # recorded without the \\?\ prefix


def test_source_tree_is_never_written(env):
    before = (tree(env.claude), tree(env.app))
    run(env)
    assert (tree(env.claude), tree(env.app)) == before
    (env.pj / PF_A / f"{S4}.jsonl").unlink()  # the gone path too
    before = (tree(env.claude), tree(env.app))
    run(env, now=NOW + 60)
    run(env, now=NOW + 120, only_session=S1)
    assert (tree(env.claude), tree(env.app)) == before


def test_append_growth_with_half_line_is_copied_not_versioned(env):
    src = env.pj / PF_A / f"{S4}.jsonl"
    run(env)
    with open(src, "ab") as f:
        f.write(b'{"type":"user","timestamp":"2026-10-21T09:00:00Z","mess')  # Claude is mid-write
    r = run(env, now=NOW + 60)
    assert (r["copied"], r["versioned"]) == (1, 0)
    assert read(env.raw / S4 / f"{S4}.jsonl") == read(src)
    assert hjson(env, S4)["last_ts"] == "2026-10-20T10:00:02Z"  # the half line is ignored
    with open(src, "ab") as f:
        f.write(b'age":"synthetic"}\n')
    r = run(env, now=NOW + 120)
    assert (r["copied"], r["versioned"]) == (1, 0)
    assert sorted(p.name for p in (env.raw / S4).iterdir()) == [f"{S4}.jsonl"]
    h = hjson(env, S4)
    assert h["last_ts"] == "2026-10-21T09:00:00Z" and h["last_copied"] == vault_copy._iso(NOW + 120)
    assert h["first_copied"] == vault_copy._iso(NOW)


def test_shrunk_source_keeps_old_copy(env):
    src = env.pj / PF_A / f"{S4}.jsonl"
    run(env)
    old = read(src)
    put(src, old[: len(old) // 2])
    r = run(env, now=NOW + 60)
    assert (r["copied"], r["versioned"]) == (0, 1)
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(NOW + 60))
    assert read(env.raw / S4 / f"{S4}.{ts}.jsonl") == old
    assert read(env.raw / S4 / f"{S4}.jsonl") == read(src)
    assert f"claude-code/{S4}/{S4}.{ts}.jsonl" in hjson(env, S4)["files"]


def test_rewritten_source_same_size_keeps_old_copy_and_never_overwrites_a_version(env):
    src = env.pj / PF_A / f"{S4}.jsonl"
    run(env)
    first = read(src)
    second = b"X" + first[1:]
    put(src, second)
    os.utime(src, (NOW + 10, NOW + 10))
    assert run(env, now=NOW + 60)["versioned"] == 1
    third = b"Y" + first[1:]
    put(src, third)
    os.utime(src, (NOW + 20, NOW + 20))
    assert run(env, now=NOW + 60)["versioned"] == 1  # same second: a second version name
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(NOW + 60))
    assert read(env.raw / S4 / f"{S4}.{ts}.jsonl") == first
    assert read(env.raw / S4 / f"{S4}.{ts}-2.jsonl") == second
    assert read(env.raw / S4 / f"{S4}.jsonl") == third


def test_deleted_session_is_marked_gone_and_back(env):
    src = env.pj / PF_A / f"{S4}.jsonl"
    keep = read(src)
    run(env)
    src.unlink()
    r = run(env, now=NOW + 60)
    today = time.strftime("%Y-%m-%d", time.localtime(NOW + 60))
    assert r["gone"] == 1 and hjson(env, S4)["gone_from_harness"] == today
    assert read(env.raw / S4 / f"{S4}.jsonl") == keep  # raw copy kept
    assert run(env, now=NOW + 3 * 86400)["gone"] == 0 and hjson(env, S4)["gone_from_harness"] == today  # first date kept
    put(src, keep)
    r = run(env, now=NOW + 4 * 86400)
    assert r["back"] == 1 and hjson(env, S4)["gone_from_harness"] is None


def test_missing_projects_folder_marks_nothing_gone(env):
    run(env)
    shutil.rmtree(lp(env.pj))
    r = run(env, now=NOW + 60)
    assert r["gone"] == 0 and any("projects folder" in e for e in r["errors"])
    assert hjson(env, S4)["gone_from_harness"] is None


def test_tombstoned_session_is_never_copied(env):
    put(env.meta / "tombstones.json", json.dumps({"version": 1, "forgotten": [{"harness": "claude-code", "id": S4, "ts": NOW}]}).encode())
    r = run(env)
    assert r["errors"] == [] and r["seen"] == 6
    assert not (env.raw / S4).exists() and not (env.meta / "sessions" / "claude-code" / f"{S4}.harness.json").exists()
    assert (env.raw / S1 / f"{S1}.jsonl").exists()


def test_unreadable_tombstones_stop_the_sweep(env):
    put(env.meta / "tombstones.json", b"{broken")
    r = run(env)
    assert r["copied"] == 0 and any("tombstones.json" in e for e in r["errors"])
    assert not (env.store / "raw").exists() and not (env.meta / "sessions").exists()
    assert read(env.meta / "tombstones.json") == b"{broken"  # never reset


def test_missing_store_refuses_and_creates_nothing(env, tmp_path):
    nowhere = tmp_path / "no-vault"
    r = vault_copy.sweep(env.claude, env.app, nowhere, now=NOW)
    assert r["errors"] and r["copied"] == 0 and not nowhere.exists()


def test_fresh_lock_skips_the_sweep(env):
    lock = env.meta / "copier.lock"
    put(lock, b"someone else")
    r = run(env)
    assert r["locked"] is True and r["copied"] == 0 and not (env.store / "raw").exists()
    assert read(lock) == b"someone else"  # not ours: left alone
    assert log_lines(env)[-1]["locked"] is True


def test_stale_lock_is_taken_over(env):
    lock = env.meta / "copier.lock"
    put(lock, b"crashed run")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    r = run(env)
    assert r["locked"] is False and r["copied"] == 7 and not lock.exists()


def test_harness_json_fields(env):
    run(env)
    h1 = hjson(env, S1)
    assert (h1["title"], h1["title_source"], h1["harness_group"], h1["desktop_archived"]) == ("Desktop title", "desktop", "Synthetic group", False)
    assert (h1["cwd"], h1["first_ts"], h1["last_ts"]) == ("C:/work/alpha", "2026-10-20T10:00:00Z", "2026-10-20T10:00:02Z")
    assert h1["files"] == [f"claude-code/{S1}/{S1}.jsonl", f"claude-code/{S1}/subagents/agent-a1.jsonl"]
    assert h1["bytes"] == sum(len(read(env.raw / S1 / p)) for p in (f"{S1}.jsonl", "subagents/agent-a1.jsonl"))
    assert h1["gone_from_harness"] is None and h1["harness"] == "claude-code" and h1["id"] == S1
    h4 = hjson(env, S4)
    assert (h4["title"], h4["title_source"], h4["harness_group"], h4["desktop_archived"]) == ("Transcript title", "transcript", None, None)
    text = read(env.meta / "sessions" / "claude-code" / f"{S4}.harness.json").decode()
    assert text == json.dumps(h4, indent=1, sort_keys=True) + "\n"


def test_same_id_in_two_project_folders(env):
    run(env)
    dup = f"{S2}.dup-{vault_copy._hash8(PF_B)}.jsonl"
    assert read(env.raw / S2 / f"{S2}.jsonl") == read(env.pj / PF_A / f"{S2}.jsonl")
    assert read(env.raw / S2 / dup) == read(env.pj / PF_B / f"{S2}.jsonl")
    h = hjson(env, S2)
    assert h["primary_projfolder"] == PF_A and sorted(s["projfolder"] for s in h["sources"]) == [PF_A, PF_B]
    (env.pj / PF_A / f"{S2}.jsonl").unlink()  # the primary disappears: the plain name stays reserved for it
    r = run(env, now=NOW + 60)
    assert r["versioned"] == 0 and r["gone"] == 0
    assert hjson(env, S2)["primary_projfolder"] == PF_A
    assert read(env.raw / S2 / f"{S2}.jsonl") == transcript(S2, "C:/work/alpha", title=None)


def test_single_session_mode(env):
    r = run(env, only_session=S1)
    assert r["mode"] == "single" and (r["seen"], r["copied"]) == (2, 2) and r["memory_snapshots"] == 0
    assert sorted(p.name for p in env.raw.iterdir()) == [S1]
    run(env)
    (env.pj / PF_A / f"{S4}.jsonl").unlink()
    r = run(env, now=NOW + 60, only_session=S1)
    assert r["gone"] == 0 and hjson(env, S4)["gone_from_harness"] is None


def test_single_session_rejects_unsafe_id(env):
    for bad in ("../x", "a\\b", "", "memory"):
        r = run(env, only_session=bad)
        assert r["errors"] and r["copied"] == 0
    assert not (env.store / "raw").exists()


def test_memory_snapshot_only_when_changed(env):
    assert run(env)["memory_snapshots"] == 1
    day = time.strftime("%Y-%m-%d", time.localtime(NOW))
    snaps = env.raw / "_memory" / PF_A
    assert read(snaps / day / "MEMORY.md") == b"- synthetic memory\n"
    assert run(env, now=NOW + 60)["memory_snapshots"] == 0
    put(env.pj / PF_A / "memory" / "MEMORY.md", b"- synthetic memory, changed\n")
    assert run(env, now=NOW + 60)["memory_snapshots"] == 1
    later = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(NOW + 60))
    assert sorted(p.name for p in snaps.iterdir()) == [day, later]
    assert read(snaps / later / "MEMORY.md") == b"- synthetic memory, changed\n"
    assert run(env, now=NOW + 120)["memory_snapshots"] == 0


# ---------- vaultlib ----------
def test_copy_guarded_vanished_source_leaves_dst_untouched(tmp_path):
    dst = tmp_path / "copy.jsonl"
    dst.write_bytes(b"old copy\n")
    with pytest.raises(OSError):
        vaultlib.copy_guarded(tmp_path / "gone.jsonl", dst, NOW)
    assert dst.read_bytes() == b"old copy\n" and sorted(p.name for p in tmp_path.iterdir()) == ["copy.jsonl"]


def test_write_atomic_keeps_bak_and_read_json_strict(tmp_path):
    f = tmp_path / "x.json"
    assert vaultlib.read_json_strict(f, {"d": 1}) == {"d": 1}
    vaultlib.write_atomic(f, '{"a": 1}')
    vaultlib.write_atomic(f, b'{"a": 2}')
    assert json.loads(f.read_text()) == {"a": 2} and json.loads((tmp_path / "x.json.bak").read_text()) == {"a": 1}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.json", "x.json.bak"]
    f.write_text("{nope")
    with pytest.raises(ValueError):
        vaultlib.read_json_strict(f, {})


def test_lp_is_idempotent():
    p = vaultlib.lp("relative/dir")
    assert vaultlib.lp(p) == p and os.path.isabs(vaultlib.plain(p))
    if os.name == "nt":
        assert p.startswith("\\\\?\\") and "/" not in p


def test_unexpected_failure_still_reports_logs_and_unlocks(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("synthetic")
    monkeypatch.setattr(vault_copy, "discover", boom)
    r = run(env)
    assert any("sweep failed" in e for e in r["errors"]) and log_lines(env)[-1]["errors"] == r["errors"]
    assert not (env.meta / "copier.lock").exists()
