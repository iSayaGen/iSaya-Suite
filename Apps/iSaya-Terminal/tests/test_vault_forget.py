r"""Forget (`isaya.py vault forget`) and the tombstones, now that the vault has only store\ (decision 0010).
All synthetic: a tmp vault, a tmp Claude folder, made-up ids."""
import json
from pathlib import Path

import pytest

from vault_helpers import (H, S1, S2, assistant, claude_project, ev, events_file, jl, meta_dir,  # noqa: F401
                           srv, tree_hash, user, vault, write)
import isaya
from isaya_terminal import paths
import server
from isaya_terminal import vault_forget
from isaya_terminal import vaultlib


@pytest.fixture
def swept(vault, claude_project):
    """Two swept sessions; S1 has a user.json and .bak files."""
    for sid, text in ((S1, "First synthetic task"), (S2, "Second synthetic task")):
        write(claude_project / f"{sid}.jsonl", jl(user(text, "2026-10-20T10:00:00Z", cwd=r"C:\work\search-demo", sid=sid),
                                                 assistant("Done.", "2026-10-20T10:01:00Z")))
    events_file(paths.DATA, ev(S1, r"C:\work\search-demo"), ev(S2, r"C:\work\search-demo"))
    assert isaya.main(["vault", "sweep"]) == 0
    write(meta_dir(vault) / f"{S1}.user.json", json.dumps({"group": "Mine"}))
    write(meta_dir(vault) / f"{S1}.user.json.bak", json.dumps({"group": "Old"}))
    write(meta_dir(vault) / f"{S1}.harness.json.bak", b"{}")
    return {"pf": claude_project}


def test_forget_dry_run_changes_nothing(swept, vault, capsys):
    capsys.readouterr()
    before = tree_hash(vault)
    assert isaya.main(["vault", "forget", S1]) == 0
    out = capsys.readouterr().out
    assert tree_hash(vault) == before
    assert f"store\\raw\\{H}\\{S1}\\" in out and f"{S1}.user.json.bak" in out and "Dry run: nothing removed" in out
    assert "library" not in out and "still has this session" in out
    assert isaya.main(["vault", "forget", S1, "--yes", "--dry-run"]) == 0  # --dry-run wins
    assert tree_hash(vault) == before


def test_forget_yes_removes_the_store_items(swept, vault, capsys):
    capsys.readouterr()
    assert isaya.main(["vault", "forget", S1, "--yes"]) == 0
    out = capsys.readouterr().out
    v = Path(vault)
    assert not (v / "store" / "raw" / H / S1).exists()
    for name in (".harness.json", ".harness.json.bak", ".user.json", ".user.json.bak"):
        assert not (meta_dir(vault) / f"{S1}{name}").exists()
    assert (v / "store" / "raw" / H / S2).is_dir() and (meta_dir(vault) / f"{S2}.harness.json").is_file()  # the other stays
    assert "tombstone added, 5 store items removed." in out and "library" not in out
    assert not (v / "library").exists()  # no notes, no transcript parts: nothing to look for, nothing made
    tomb = json.loads((v / "store" / "meta" / "tombstones.json").read_text(encoding="utf-8"))
    assert [(e["harness"], e["id"]) for e in tomb["forgotten"]] == [(H, S1)]
    assert (swept["pf"] / f"{S1}.jsonl").is_file()  # harness data is never touched
    assert isaya.main(["vault", "sweep"]) == 0  # the next sweep does not bring it back
    assert not (v / "store" / "raw" / H / S1).exists() and not (meta_dir(vault) / f"{S1}.harness.json").exists()
    capsys.readouterr()
    assert isaya.main(["vault", "forget", S1, "--yes"]) == 0  # running it again: nothing left, no second tombstone
    assert "tombstone was already there, 0 store items removed." in capsys.readouterr().out
    assert len(json.loads((v / "store" / "meta" / "tombstones.json").read_text(encoding="utf-8"))["forgotten"]) == 1


def test_forget_leaves_an_old_library_alone(swept, vault):
    old = write(Path(vault) / "library" / "sessions" / "2026-10" / "old note cc-aaaa1111.md", "from an older version")
    assert isaya.main(["vault", "forget", S1, "--yes"]) == 0
    assert old.read_text(encoding="utf-8") == "from an older version"


def test_forget_with_unreadable_tombstones_removes_nothing(swept, vault, capsys):
    tomb = write(Path(vault) / "store" / "meta" / "tombstones.json", b"[1, 2")
    before = tree_hash(vault)
    assert isaya.main(["vault", "forget", S1, "--yes"]) == 1
    assert "tombstones.json unreadable" in capsys.readouterr().out
    assert tree_hash(vault) == before and tomb.read_bytes() == b"[1, 2"


def test_forget_waits_for_a_running_sweep(swept, vault, capsys):
    capsys.readouterr()
    with vaultlib.lock(vault, "copier") as held:
        assert held
        assert isaya.main(["vault", "forget", S1, "--yes"]) == 1
    assert "sweep is running" in capsys.readouterr().out
    assert (Path(vault) / "store" / "raw" / H / S1).is_dir() and not (Path(vault) / "store" / "meta" / "tombstones.json").exists()


@pytest.mark.parametrize("sid", ["../x", "a b", "x" * 129, "..", "a\\b"])
def test_forget_refuses_a_bad_id(vault, capsys, sid):
    assert isaya.main(["vault", "forget", sid, "--yes"]) == 1
    assert "Refused" in capsys.readouterr().out
    assert not (Path(vault) / "store" / "meta" / "tombstones.json").exists()
    assert vault_forget.forget(vault, H, sid)["errors"] and vault_forget.forget_plan(vault, H, sid)["errors"]


def test_forget_needs_an_id_and_render_is_gone():
    with pytest.raises(SystemExit):
        isaya.main(["vault", "forget"])
    with pytest.raises(SystemExit):
        isaya.main(["vault", "render"])  # the command left with the renderer
    with pytest.raises(SystemExit):
        isaya.main(["vault", "sweep", S1])


def test_tombstones_read_strictly(vault):
    tomb = Path(vault) / "store" / "meta" / "tombstones.json"
    assert vault_forget.read_tombstones(vault) == frozenset()
    tomb.write_text(json.dumps({"version": 1, "forgotten": [{"harness": H, "id": S1, "ts": "2026-10-29T00:00:00Z"}]}), encoding="utf-8")
    assert vault_forget.read_tombstones(vault) == {(H, S1)}
    for bad in (b"{broken", b"[]", b'{"forgotten": [{"id": 1}]}'):
        tomb.write_bytes(bad)
        with pytest.raises(ValueError):
            vault_forget.read_tombstones(vault)
        assert tomb.read_bytes() == bad  # never reset


def test_server_hides_forgotten_sessions(srv, vault):
    write(meta_dir(vault) / f"{S1}.harness.json", json.dumps({"harness": H, "id": S1, "cwd": r"C:\work\demo"}))
    write(meta_dir(vault) / f"{S2}.harness.json", json.dumps({"harness": H, "id": S2, "cwd": r"C:\work\demo"}))
    write(Path(vault) / "store" / "meta" / "tombstones.json",
          json.dumps({"version": 1, "forgotten": [{"harness": H, "id": S1, "ts": "2026-10-29T00:00:00Z"}]}))
    assert set(server.vault_metas(vault)) == {(H, S2)}
    write(Path(vault) / "store" / "meta" / "tombstones.json", b"{broken")
    server.vault_metas(vault)
    assert any("tombstones.json unreadable" in h["msg"] and "library" not in h["msg"] for h in server.HEALTH)
