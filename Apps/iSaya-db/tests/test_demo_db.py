"""Tests for the demo database generator and the demo writer."""
import importlib.util
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = _load("make_demo_db")
writer = _load("demo_writer")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return gen.make_demo(tmp_path_factory.mktemp("demo") / "demo.db", rows=2000)


def q(path, sql, args=()):
    con = sqlite3.connect(path)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def names(path, kind):
    return {r[0] for r in q(path, "SELECT name FROM sqlite_master WHERE type=?", (kind,))}


def fks(path, table):
    return q(path, f'PRAGMA foreign_key_list("{table}")')


def test_marker(demo):
    assert q(demo, "SELECT count(*) FROM _isaya_demo") == [(1,)]


def test_tables_and_view(demo):
    t = names(demo, "table")
    for n in ["artists", "albums", "tracks", "playlists", "playlist_tracks", "staff", "discs",
              "genres", "import_log", "countries", "returns", "order", 'artist "alias"',
              "legacy_ids", "plays", "_isaya_demo"]:
        assert n in t, n
    assert "album_summary" in names(demo, "view")
    assert q(demo, "SELECT count(*) FROM album_summary")[0][0] > 0


def test_relations(demo):
    assert [(r[2], r[3], r[4]) for r in fks(demo, "albums")] == [("artists", "artist_id", "id")]
    assert any(r[2] == "discs" for r in fks(demo, "tracks"))
    pt = {r[2] for r in fks(demo, "playlist_tracks")}
    assert pt == {"playlists", "tracks"}
    assert [(r[2], r[3], r[4]) for r in fks(demo, "staff")] == [("staff", "manager_id", "id")]
    assert fks(demo, "genres") == []
    assert any(r[2] == "countries" for r in fks(demo, "artists"))


def test_composite_pk_and_fk(demo):
    pk = {r[1]: r[5] for r in q(demo, "PRAGMA table_info(discs)")}
    assert pk["album_id"] == 1 and pk["disc_no"] == 2
    comp = [r for r in fks(demo, "tracks") if r[2] == "discs"]
    assert {(r[3], r[4]) for r in comp} == {("album_id", "album_id"), ("disc_no", "disc_no")}
    assert len({r[0] for r in comp}) == 1  # one FK with two columns


def test_no_pk_without_rowid_empty(demo):
    assert all(r[5] == 0 for r in q(demo, "PRAGMA table_info(import_log)"))
    sql = q(demo, "SELECT sql FROM sqlite_master WHERE name='countries'")[0][0]
    assert "WITHOUT ROWID" in sql
    assert q(demo, "SELECT count(*) FROM returns") == [(0,)]


def test_odd_names(demo):
    assert "rowid" in {r[1] for r in q(demo, "PRAGMA table_xinfo(legacy_ids)")}
    assert "unit price" in {r[1] for r in q(demo, 'PRAGMA table_xinfo("order")')}


def test_nulls_blobs_unicode(demo):
    assert q(demo, "SELECT count(*) FROM artists WHERE bio IS NULL")[0][0] > 0
    assert q(demo, "SELECT count(*) FROM tracks WHERE lyrics IS NULL")[0][0] > 0
    assert q(demo, "SELECT count(*) FROM tracks WHERE duration_ms IS NULL")[0][0] > 0
    assert q(demo, "SELECT max(length(sample)) FROM tracks")[0][0] >= 200 * 1024
    assert q(demo, "SELECT count(*) FROM tracks WHERE typeof(sample)='blob' AND length(sample)<100")[0][0] > 0
    cover = q(demo, "SELECT cover FROM albums WHERE cover IS NOT NULL")[0][0]
    assert cover.startswith(b"\x89PNG\r\n\x1a\n") and cover.endswith(b"IEND\xaeB`\x82")
    lens = [r[0] for r in q(demo, "SELECT length(liner_notes) FROM albums WHERE liner_notes IS NOT NULL")]
    assert min(lens) >= 5000 and max(lens) <= 20000
    all_names = " ".join(r[0] for r in q(demo, "SELECT name FROM artists"))
    assert any(ord(c) > 0x4E00 for c in all_names)      # CJK
    assert any(0x0600 <= ord(c) <= 0x06FF for c in all_names)  # Arabic (RTL)
    assert any(ord(c) > 0x1F000 for c in all_names)     # emoji


def test_dates(demo):
    types = {r[0] for r in q(demo, "SELECT typeof(logged_at) FROM import_log")}
    assert {"text", "integer", "null"} <= types
    assert q(demo, "SELECT typeof(released_at) FROM albums LIMIT 1") == [("integer",)]
    assert q(demo, "SELECT signed_at FROM artists WHERE signed_at IS NOT NULL LIMIT 1")[0][0][4] == "-"


def test_fts(demo):
    if "track_fts" not in names(demo, "table"):
        pytest.skip("fts5 not available")
    sql = q(demo, "SELECT sql FROM sqlite_master WHERE name='track_fts'")[0][0]
    assert "fts5" in sql.lower()
    assert q(demo, "SELECT count(*) FROM track_fts")[0][0] == q(demo, "SELECT count(*) FROM tracks")[0][0]


def test_plays_and_integrity(demo):
    assert q(demo, "SELECT count(*) FROM plays") == [(2000,)]
    assert any(r[2] == "tracks" for r in fks(demo, "plays"))
    assert q(demo, "PRAGMA foreign_key_check") == []


def test_deterministic(tmp_path):
    a = gen.make_demo(tmp_path / "a.db", rows=200)
    b = gen.make_demo(tmp_path / "b.db", rows=200)
    sql = "SELECT group_concat(title) FROM tracks"
    assert q(a, sql) == q(b, sql)


def test_wide(tmp_path):
    p = gen.make_demo(tmp_path / "w.db", wide=True, rows=50)
    wide = {n for n in names(p, "table") if len(n) == 4 and n[0] == "t" and n[1:].isdigit()}
    assert len(wide) == 120 and "t000" in wide and "t119" in wide
    assert q(p, "PRAGMA foreign_key_check") == []
    assert fks(p, "t119")[0][2] == "t059"


def test_wal(tmp_path):
    p = gen.make_demo(tmp_path / "wal.db", wal=True, rows=50)
    assert q(p, "PRAGMA journal_mode") == [("wal",)]


def test_regenerate_over_demo_and_refuse_real(tmp_path):
    p = tmp_path / "d.db"
    gen.make_demo(p, rows=10)
    gen.make_demo(p, rows=20)  # a demo may be replaced
    assert q(p, "SELECT count(*) FROM plays") == [(20,)]
    other = tmp_path / "real.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE x (a)")
    con.commit()
    con.close()
    before = other.read_bytes()
    with pytest.raises(FileExistsError):
        gen.make_demo(other, rows=10)
    junk = tmp_path / "notes.txt"
    junk.write_text("hello")
    with pytest.raises(FileExistsError):
        gen.make_demo(junk, rows=10)
    assert other.read_bytes() == before and junk.read_text() == "hello"
    r = subprocess.run([sys.executable, str(TOOLS / "make_demo_db.py"), "--out", str(other)],
                       capture_output=True, text=True)
    assert r.returncode == 2 and "refusing" in r.stderr


def test_writer(tmp_path):
    p = gen.make_demo(tmp_path / "d.db", rows=10)
    r = subprocess.run([sys.executable, str(TOOLS / "demo_writer.py"), str(p), "--every", "0", "--count", "3"],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert q(p, "SELECT count(*) FROM plays") == [(13,)]


def test_writer_refuses_non_demo(tmp_path):
    other = tmp_path / "real.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE plays (id INTEGER PRIMARY KEY, track_id, played_at, ms)")
    con.commit()
    con.close()
    r = subprocess.run([sys.executable, str(TOOLS / "demo_writer.py"), str(other), "--count", "1"],
                       capture_output=True, text=True)
    assert r.returncode == 2 and "not a generated demo" in r.stderr
    assert q(other, "SELECT count(*) FROM plays") == [(0,)]
    missing = subprocess.run([sys.executable, str(TOOLS / "demo_writer.py"), str(tmp_path / "nope.db")],
                             capture_output=True, text=True)
    assert missing.returncode == 2
    assert not (tmp_path / "nope.db").exists()


def test_default_size_is_fast(tmp_path):
    t = time.time()
    p = gen.make_demo(tmp_path / "big.db")
    assert q(p, "SELECT count(*) FROM plays") == [(100_000,)]
    assert time.time() - t < 5
