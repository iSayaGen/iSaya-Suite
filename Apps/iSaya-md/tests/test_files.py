"""Reading and saving, byte for byte. The file on disk must never change unless a save returned."""
import os
import stat

import pytest

from conftest import write
from isaya_md import files

MAX = 1000


def base(path):
    return files.digest(path.read_bytes())


def temp_files(folder):
    return [p.name for p in folder.iterdir() if p.name != "a.md"]


@pytest.fixture
def md(tmp_path):
    return tmp_path / "a.md"


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(files, "RETRY_WAIT", 0)


@pytest.mark.parametrize("raw, encoding, eol", [
    (b"one\ntwo\n", "utf-8", "lf"),
    (b"one\r\ntwo\r\n", "utf-8", "crlf"),
    (b"one\r\ntwo\nthree\r", "utf-8", "mixed"),
    (b"\xef\xbb\xbfone\r\ntwo", "utf-8-bom", "crlf"),
    (b"no final newline", "utf-8", "none"),
    (b"", "utf-8", "none"),
    (b"\xef\xbb\xbf", "utf-8-bom", "none"),
    (b"\xef\xbb\xbf\xef\xbb\xbftwo marks\n", "utf-8-bom", "lf"),
    ("café \U0001f3b5\n".encode(), "utf-8", "lf"),
])
def test_byte_round_trip(md, raw, encoding, eol):
    write(md, raw)
    got = files.read(md, MAX)
    assert (got["encoding"], got["eol"], got["readonly"]) == (encoding, eol, False)
    assert got["hash"] == files.digest(raw) and got["size"] == len(raw) and got["mtime_ns"] == md.stat().st_mtime_ns
    assert got["text"].encode() == raw.removeprefix(files.BOM)
    out = files.save(md, got["text"], got["hash"], MAX)
    assert md.read_bytes() == raw
    assert out["hash"] == files.digest(raw) and out["mtime_ns"] == md.stat().st_mtime_ns


def test_bom_stays_out_of_the_text_and_comes_back_on_save(md):
    write(md, b"\xef\xbb\xbfold\n")
    got = files.read(md, MAX)
    assert got["text"] == "old\n"
    files.save(md, "new\n", got["hash"], MAX)
    assert md.read_bytes() == b"\xef\xbb\xbfnew\n"


def test_line_endings_are_written_exactly_as_sent(md):
    write(md, b"x")
    files.save(md, "a\r\nb\nc", base(md), MAX)
    assert md.read_bytes() == b"a\r\nb\nc"


def test_matching_save_answers_the_new_hash_and_time(md):
    write(md, "old\n")
    out = files.save(md, "new\n", base(md), MAX)
    assert md.read_bytes() == b"new\n"
    assert out == {"hash": files.digest(b"new\n"), "mtime_ns": md.stat().st_mtime_ns, "size": 4}


def test_mismatch_writes_nothing(md):
    write(md, "theirs\n")
    before = md.stat().st_mtime_ns
    with pytest.raises(files.Answer) as e:
        files.save(md, "mine\n", files.digest(b"what I read"), MAX)
    assert e.value.code == 409 and e.value.body["hash"] == base(md)
    assert md.read_bytes() == b"theirs\n" and md.stat().st_mtime_ns == before and temp_files(md.parent) == []


def test_a_change_during_the_save_is_caught_before_the_replace(md, monkeypatch):
    write(md, "old\n")
    hash_read = base(md)
    real_temp = files._temp_file

    def other_program_writes(real, data):
        tmp = real_temp(real, data)
        write(md, "theirs\n")
        return tmp

    monkeypatch.setattr(files, "_temp_file", other_program_writes)
    with pytest.raises(files.Answer) as e:
        files.save(md, "mine\n", hash_read, MAX)
    assert e.value.code == 409 and md.read_bytes() == b"theirs\n" and temp_files(md.parent) == []


def test_a_deleted_file_is_not_created_again(md):
    write(md, "old\n")
    hash_read = base(md)
    md.unlink()
    with pytest.raises(files.Answer) as e:
        files.save(md, "mine\n", hash_read, MAX)
    assert e.value.code == 409 and e.value.body["hash"] is None and not md.exists()


def test_non_utf8_is_read_with_replacements_and_refused_on_save(md):
    write(md, b"caf\xe9\n")
    got = files.read(md, MAX)
    assert got["readonly"] is True and got["encoding"] == "other" and got["text"] == "caf�\n"
    with pytest.raises(files.Answer) as e:
        files.save(md, "x\n", got["hash"], MAX)
    assert e.value.code == 422 and md.read_bytes() == b"caf\xe9\n"


def test_utf16_counts_as_other(md):
    write(md, "text\n".encode("utf-16"))
    got = files.read(md, MAX)
    assert got["encoding"] == "other" and got["readonly"] is True


def test_read_only_file_is_flagged_and_refused(md):
    write(md, "keep\n")
    os.chmod(md, stat.S_IREAD)
    try:
        got = files.read(md, MAX)
        assert got["readonly"] is True and got["encoding"] == "utf-8" and got["text"] == "keep\n"
        with pytest.raises(files.Answer) as e:
            files.save(md, "x\n", got["hash"], MAX)
        assert e.value.code == 422 and md.read_bytes() == b"keep\n"
    finally:
        os.chmod(md, stat.S_IWRITE | stat.S_IREAD)


def test_lone_surrogates_are_refused(md):
    write(md, "keep\n")
    with pytest.raises(files.Answer) as e:
        files.save(md, "bad \ud800 text", base(md), MAX)
    assert e.value.code == 400 and md.read_bytes() == b"keep\n" and temp_files(md.parent) == []


@pytest.mark.parametrize("size, ok", [(MAX - 1, True), (MAX, False), (MAX + 1, False)])
def test_size_limit_matches_the_walk(md, size, ok):
    write(md, "x")
    if ok:
        files.save(md, "y" * size, base(md), MAX)
        assert md.stat().st_size == size
    else:
        with pytest.raises(files.Answer) as e:
            files.save(md, "y" * size, base(md), MAX)
        assert e.value.code == 413 and md.read_bytes() == b"x"


def test_the_bom_counts_towards_the_size(md):
    write(md, b"\xef\xbb\xbfx")
    with pytest.raises(files.Answer):
        files.save(md, "y" * (MAX - 3), base(md), MAX)


def test_a_file_that_stays_locked_gives_423_and_stays_intact(md, monkeypatch, fast):
    write(md, "keep\n")
    tries = []

    def locked(src, dst):
        tries.append(src)
        raise PermissionError(13, "in use")

    monkeypatch.setattr(files.os, "replace", locked)
    with pytest.raises(files.Answer) as e:
        files.save(md, "x\n", base(md), MAX)
    assert e.value.code == 423 and e.value.body["reason"] and len(tries) == files.REPLACE_TRIES
    assert md.read_bytes() == b"keep\n" and temp_files(md.parent) == []


def test_a_short_lock_is_waited_out(md, monkeypatch, fast):
    write(md, "old\n")
    replace = os.replace
    tries = []

    def locked_once(src, dst):
        tries.append(src)
        if len(tries) == 1:
            raise PermissionError(13, "in use")
        replace(src, dst)

    monkeypatch.setattr(files.os, "replace", locked_once)
    files.save(md, "new\n", base(md), MAX)
    assert md.read_bytes() == b"new\n" and temp_files(md.parent) == []


def test_another_replace_error_leaves_everything_clean(md, monkeypatch):
    write(md, "keep\n")

    def full(src, dst):
        raise OSError(28, "no space left")

    monkeypatch.setattr(files.os, "replace", full)
    with pytest.raises(files.Answer) as e:
        files.save(md, "x\n", base(md), MAX)
    assert e.value.code == 500 and md.read_bytes() == b"keep\n" and temp_files(md.parent) == []


def test_a_failed_write_leaves_everything_clean(md, monkeypatch):
    write(md, "keep\n")

    def no_sync(fd):
        raise OSError(5, "disk error")

    monkeypatch.setattr(files.os, "fsync", no_sync)
    with pytest.raises(files.Answer) as e:
        files.save(md, "x\n", base(md), MAX)
    assert e.value.code == 500 and md.read_bytes() == b"keep\n" and temp_files(md.parent) == []


def test_a_folder_that_refuses_new_files_gives_423(md, monkeypatch):
    write(md, "keep\n")

    def refused(**kw):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(files.tempfile, "mkstemp", refused)
    with pytest.raises(files.Answer) as e:
        files.save(md, "x\n", base(md), MAX)
    assert e.value.code == 423 and md.read_bytes() == b"keep\n"


def test_the_temp_file_is_next_to_the_target_and_not_markdown(md, monkeypatch):
    write(md, "old\n")
    seen = []
    replace = os.replace

    def spy(src, dst):
        seen.append(src)
        replace(src, dst)

    monkeypatch.setattr(files.os, "replace", spy)
    files.save(md, "new\n", base(md), MAX)
    assert seen[0].parent == md.parent and seen[0].suffix == ".tmp"


def test_reading_a_file_that_grew_too_large_is_refused(md):
    write(md, "x" * MAX)
    with pytest.raises(files.Answer) as e:
        files.read(md, MAX)
    assert e.value.code == 413


def test_a_vanished_file(md):
    with pytest.raises(files.Answer) as e:
        files.read(md, MAX)
    assert e.value.code == 404
    with pytest.raises(files.Answer) as e:
        files.stat(md)
    assert e.value.code == 404


def test_a_lone_cr_counts_as_mixed():
    assert files.line_endings(b"a\rb") == "mixed"
