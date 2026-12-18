"""Keep mine: POST /api/keep-copy puts the version on disk in the data folder, on the real server."""
import json
from pathlib import Path

import pytest

from conftest import write
from isaya_md import files


@pytest.fixture
def setup(world, serve):
    world.file = write(world.alpha / "a.md", "disk version\r\n")
    client = serve(world.app())
    world.conflicts = client.app.conflicts
    return world, client


def keep(client, path, **kw):
    response, data = client.request("POST", "/api/keep-copy", body=json.dumps({"path": str(path)}).encode(), headers={"Content-Type": "application/json"}, **kw)
    return response.status, json.loads(data)


def test_the_copy_has_the_bytes_on_disk_and_the_file_stays(setup):
    world, client = setup
    before = world.file.stat()
    code, out = keep(client, world.file)
    copy = Path(out["copy"])
    assert code == 200 and out["hash"] == files.digest(b"disk version\r\n")
    assert copy.parent == world.conflicts and copy.read_bytes() == b"disk version\r\n"
    assert copy.name.endswith("-a.md")
    assert world.file.read_bytes() == b"disk version\r\n" and world.file.stat().st_mtime_ns == before.st_mtime_ns


def test_the_copy_lies_in_the_data_folder_and_never_next_to_the_file(setup):
    world, client = setup
    keep(client, world.file)
    assert world.conflicts == client.app.settings.home / "conflicts"
    assert [p.name for p in world.alpha.iterdir()] == ["a.md"]


def test_a_bom_and_bad_bytes_go_into_the_copy_as_they_are(setup):
    world, client = setup
    raw = b"\xef\xbb\xbfcaf\xe9\n"
    world.file.write_bytes(raw)
    code, out = keep(client, world.file)
    assert code == 200 and out["hash"] == files.digest(raw)
    assert Path(out["copy"]).read_bytes() == raw


def test_a_save_with_the_answered_hash_goes_through(setup):
    world, client = setup
    world.file.write_bytes(b"an agent wrote this\n")
    stale = {"path": str(world.file), "text": "mine\n", "base_hash": files.digest(b"disk version\r\n")}
    assert client.save(stale)[0].status == 409
    _, out = keep(client, world.file)
    response, _ = client.save({**stale, "base_hash": out["hash"]})
    assert response.status == 200 and world.file.read_bytes() == b"mine\n"
    assert Path(out["copy"]).read_bytes() == b"an agent wrote this\n"


def test_two_copies_in_one_second_get_two_names(setup, monkeypatch):
    world, client = setup
    monkeypatch.setattr(files.time, "strftime", lambda _: "20260101-120000")
    keep(client, world.file)
    world.file.write_bytes(b"second\n")
    keep(client, world.file)
    world.file.write_bytes(b"third\n")
    keep(client, world.file)
    names = sorted(p.name for p in world.conflicts.iterdir())
    assert names == ["20260101-120000-2-a.md", "20260101-120000-3-a.md", "20260101-120000-a.md"]
    assert (world.conflicts / "20260101-120000-a.md").read_bytes() == b"disk version\r\n"
    assert (world.conflicts / "20260101-120000-2-a.md").read_bytes() == b"second\n"


def test_an_existing_copy_is_never_replaced(setup, monkeypatch):
    world, client = setup
    monkeypatch.setattr(files.time, "strftime", lambda _: "20260101-120000")
    taken = write(world.conflicts / "20260101-120000-a.md", "older copy\n")
    keep(client, world.file)
    assert taken.read_bytes() == b"older copy\n"


def test_it_needs_the_token(setup):
    world, client = setup
    code, _ = keep(client, world.file, token=False)
    assert code == 403 and not world.conflicts.exists()


def test_refused_paths(setup):
    world, client = setup
    secret = write(world.outside / "b.md", "secret\n")
    bad = [secret, world.alpha / ".." / "outside" / "b.md", str(world.file) + ":stream", write(world.alpha / "n.txt", "x"),
           write(world.vault / "library" / "v.md", "x"), "", str(world.file) + "\0"]
    for path in bad:
        assert keep(client, path) == (403, {"error": "forbidden"}), path
    assert not world.conflicts.exists()


def test_a_listed_file_that_just_vanished_is_404(setup):
    world, client = setup
    client.get_json("/api/files")
    from isaya_md import index
    world.monkeypatch.setattr(index, "REWALK_SECONDS", 3600)
    world.file.unlink()
    code, out = keep(client, world.file)
    assert code == 404 and out["error"] == "gone" and not world.conflicts.exists()


@pytest.mark.parametrize("body", [{}, {"path": 1}, {"path": None}])
def test_bad_bodies(setup, body):
    _, client = setup
    response, _ = client.request("POST", "/api/keep-copy", body=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    assert response.status == 400


def test_a_form_post_is_refused(setup):
    world, client = setup
    response, _ = client.request("POST", "/api/keep-copy", body=b"path=x", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert response.status == 415 and not world.conflicts.exists()


def test_a_copy_that_cannot_be_written_leaves_nothing_behind(setup, monkeypatch):
    world, client = setup

    def full(_):
        raise OSError("disk full")

    monkeypatch.setattr(files.os, "fsync", full)
    code, out = keep(client, world.file)
    assert code == 500 and out["error"] == "write_failed"
    assert not list(world.conflicts.iterdir())
