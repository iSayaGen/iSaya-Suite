r"""Shared synthetic helpers for the vault tests (backup, forget, search). Made-up ids and folders like C:\work\demo;
a tmp vault via ISAYA_VAULT and a tmp event log. Import the fixtures by name: `from vault_helpers import vault, srv`."""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
from isaya_terminal import paths  # noqa: E402
import server  # noqa: E402

S1 = "aaaa1111-0000-4000-8000-00000000000a"
S2 = "bbbb2222-0000-4000-8000-00000000000b"
S3 = "cccc3333-0000-4000-8000-00000000000c"
S4 = "dddd4444-0000-4000-8000-00000000000d"
H = "claude-code"


def jl(*recs):
    return "".join(json.dumps(r) + "\n" for r in recs).encode()


def user(text, ts, cwd=r"C:\work\demo", sid=S1):
    return {"type": "user", "sessionId": sid, "cwd": cwd, "timestamp": ts, "message": {"role": "user", "content": text}}


def assistant(text, ts):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "model": "m", "content": [{"type": "text", "text": text}]}}


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def meta_dir(vault):
    return Path(vault) / "store" / "meta" / "sessions" / H


def put_meta(vault, sid, **kw):
    m = {"harness": H, "id": sid, "cwd": r"C:\work\demo", "first_ts": "2026-10-20T10:00:00Z", "last_ts": "2026-10-20T11:00:00Z",
         "title": f"Session {sid[:4]}", "harness_group": None, "files": [f"{H}/{sid}/{sid}.jsonl"], "gone_from_harness": None, **kw}
    write(meta_dir(vault) / f"{sid}.harness.json", json.dumps(m))
    return m


def put_raw(vault, sid, name, data):
    return write(Path(vault) / "store" / "raw" / H / sid / name, data)


def tree_hash(root):
    """Every file and folder under root with its sha256: equal = nothing changed."""
    out = []
    for d, dirs, files in os.walk(root):
        dirs.sort()
        out.append(("dir", os.path.relpath(d, root)))
        for f in sorted(files):
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out.append((os.path.relpath(p, root), hashlib.sha256(fh.read()).hexdigest()))
    return out


def events_file(data, *recs):
    write(Path(data) / "events.jsonl", jl(*recs))


def ev(sid, cwd, **kw):
    return {"v": 0, "harness": H, "ts": 1.0, "session": sid, "cwd": cwd, "kind": "edit", "summary": "x", **kw}


@pytest.fixture
def vault(tmp_path, monkeypatch):
    """A tmp vault (ISAYA_VAULT) and a tmp event log (paths.DATA), opened like the app does."""
    v = tmp_path / "vault"
    monkeypatch.setenv("ISAYA_VAULT", str(v))
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(paths, "DATA", data)
    vp, why = paths.open_vault()
    assert vp is not None, why
    return vp


@pytest.fixture
def claude_project():
    """A synthetic project folder in the (temp) Claude folder; removed afterwards."""
    pf = paths.CLAUDE / "projects" / "C--work-search-demo"
    pf.mkdir(parents=True)
    yield pf
    shutil.rmtree(pf, ignore_errors=True)


class FakeProvider:
    name, capabilities = "fake", frozenset({"vault", "groups"})

    def __init__(self, groups=None, rep=None):
        self.g, self.rep, self.calls = groups or {}, rep, 0

    def groups(self):
        return dict(self.g)

    def sweep_vault(self, vault, only_session=None):
        self.calls += 1
        return self.rep

    def disk_rows(self):
        return []


@pytest.fixture
def srv(monkeypatch, vault):
    """The server module pointed at the tmp vault (no HTTP needed)."""
    state = {"events": []}
    monkeypatch.setattr(server, "read_events", lambda since: (list(state["events"]), len(state["events"])))
    monkeypatch.setattr(server, "vault_home", lambda: (vault, ""))
    monkeypatch.setattr(server, "PROVIDER", FakeProvider())
    for d in (server._users, server._metas, server._reported, server._nagged):
        d.clear()
    server._sess.update(next=0, map={})
    server._reg.update(vault=None, reg=None)
    server.HEALTH.clear()
    yield state
    server._reg.update(vault=None, reg=None)
    server.HEALTH.clear()
