"""The byte promise end to end: a real server, a real EditorState in node, and the bytes on disk compared afterwards. Skips without node."""
import json
import shutil
import subprocess

import pytest

from conftest import REPO, node_args, write

NODE = shutil.which("node")
BOM = b"\xef\xbb\xbf"
# name: (bytes on disk, position of the edit, bytes after a one character edit there)
CASES = {
    "lf": (b"one\ntwo\n", 5, b"one\ntXwo\n"),
    "crlf": (b"one\r\ntwo\r\n", 5, b"one\r\ntXwo\r\n"),
    "mixed": (b"one\r\ntwo\nthree\rfour\n", 5, b"one\r\ntXwo\nthree\rfour\n"),
    "bom": (BOM + b"one\r\ntwo\r\n", 5, BOM + b"one\r\ntXwo\r\n"),
    "no final newline": (b"one\ntwo", 5, b"one\ntXwo"),
    "empty": (b"", 0, b"X"),
    "non-ascii": ("käse \U0001f600 ü\r\nзаметка\r\n".encode(), 8,
                  "käse \U0001f600 Xü\r\nзаметка\r\n".encode()),
}


@pytest.fixture
def setup(world, serve):
    if NODE is None:
        pytest.skip("node is not installed")
    file = write(world.alpha / "e2e.md", "")
    return file, serve(world.app())


def edit(client, file, change):
    job = {"port": client.port, "token": client.token, "path": str(file), "edit": change}
    args, env = node_args()
    done = subprocess.run([NODE, *args, str(REPO / "tests" / "js" / "editor-save-driver.mjs"), json.dumps(job)], capture_output=True, text=True,
                          encoding="utf-8", timeout=30, cwd=str(REPO), env=env)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize("name", CASES)
def test_a_save_without_an_edit_leaves_every_byte(setup, name):
    file, client = setup
    file.write_bytes(CASES[name][0])
    assert edit(client, file, {}) == {"status": 200, "dirty": False}
    assert file.read_bytes() == CASES[name][0]


@pytest.mark.parametrize("name", CASES)
def test_a_one_character_edit_changes_one_character(setup, name):
    file, client = setup
    raw, at, want = CASES[name]
    file.write_bytes(raw)
    assert edit(client, file, {"at": at, "insert": "X"}) == {"status": 200, "dirty": True}
    assert file.read_bytes() == want


def test_a_crlf_file_with_a_pasted_lf_block(setup):
    file, client = setup
    file.write_bytes(b"one\r\ntwo\r\n")
    assert edit(client, file, {"at": 3, "paste": "\nfirst\nsecond"})["status"] == 200
    assert file.read_bytes() == b"one\r\nfirst\r\nsecond\r\ntwo\r\n"
