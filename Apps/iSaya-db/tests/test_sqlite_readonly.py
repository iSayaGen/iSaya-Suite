"""Decision 0002 on the SQLite adapter: it never writes, and creates no file next to a
database except `-wal`/`-shm` for a WAL database whose app is closed.

Ported from the claims of tools/probe_readonly.py (ids in brackets). Temp databases only.
"""
import json
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing

import pytest

from isaya_db.adapters import sqlite_access as access
from isaya_db.adapters.sqlite import SqliteSource
from isaya_db.source import Sort, SourceError, TableId

T = TableId("main", "t")

WRITER_SRC = r'''
import json, os, sqlite3, sys
con = None
for line in sys.stdin:
    cmd = json.loads(line)
    try:
        res = None
        if cmd[0] == "connect":
            con = sqlite3.connect(cmd[1], timeout=5.0, isolation_level=None)
        elif cmd[0] == "exec":
            res = con.execute(cmd[1]).fetchall()
        elif cmd[0] == "crash":
            sys.stdout.flush()
            os._exit(3)
        elif cmd[0] == "quit":
            break
        out = {"ok": True, "res": res}
    except sqlite3.Error as e:
        out = {"ok": False, "err": getattr(e, "sqlite_errorname", "")}
    print(json.dumps(out), flush=True)
'''


class Writer:
    """A second process that owns the database, driven line by line."""

    def __init__(self):
        self.p = subprocess.Popen([sys.executable, "-I", "-c", WRITER_SRC], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self.q = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self.p.stdout:
            self.q.put(json.loads(line))
        self.q.put(None)

    def send(self, *cmd):
        self.p.stdin.write(json.dumps(cmd) + "\n")
        self.p.stdin.flush()

    def reply(self):
        r = self.q.get(timeout=15)
        assert r is not None, "writer process exited"
        return r

    def ok(self, *cmd):
        self.send(*cmd)
        r = self.reply()
        assert r["ok"], r
        return r["res"]

    def crash(self):
        self.send("crash")
        self.p.wait(15)

    def stop(self):
        try:
            if self.p.poll() is None:
                self.send("quit")
                self.p.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait(5)


@pytest.fixture
def writer():
    w = Writer()
    yield w
    w.stop()


def make_db(path, rows=1000, wal=False):
    con = sqlite3.connect(path, isolation_level=None)
    try:
        if wal:
            con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, name TEXT, note TEXT)")
        con.execute("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < ?) "
                    "INSERT INTO t(name, note) SELECT 'name ' || x, printf('%050d', x) FROM c",
                    (rows,))
    finally:
        con.close()  # clean close: a WAL database is checkpointed, -wal/-shm removed
    return path


def listing(folder):
    return sorted(os.listdir(folder))


def stat(path):
    st = os.stat(path)
    return (st.st_mtime_ns, st.st_size)


def view(src):
    """What a viewing session does: every kind of read the adapter has."""
    src.list_tables("main")
    src.columns(T)
    src.foreign_keys(T)
    src.referenced_by(T)
    src.indexes(T)
    src.row_count(T, 2.0)
    page = src.page(T, [Sort("name", "desc")], [], "name", 100, None)
    src.page(T, [Sort("name", "desc")], [], "name", 100, page.next_cursor)
    src.row_by_key(T, {"id": 1})
    src.change_token()


@pytest.mark.parametrize("wal", [False, True], ids=["rollback", "wal"])
def test_session_while_another_process_writes(tmp_path, writer, wal):
    """[R5.session] [R3.wal.owner_open_no_new_files] [R3.rb.reads_leave_nothing]"""
    db = make_db(tmp_path / "s.db", rows=2000, wal=wal)
    writer.ok("connect", str(db))
    writer.ok("exec", "SELECT 1 FROM t LIMIT 1")  # owner open (WAL: -wal/-shm exist now)
    src = SqliteSource(str(db))
    commits, errors, i = 0, [], 0
    writer.send("exec", "INSERT INTO t(name) VALUES ('first')")
    stop = time.monotonic() + 1.0
    while time.monotonic() < stop:  # reads interleave with the owner's commits
        try:
            src.page(T, [Sort("id", "desc")], [], None, 100, None)
        except SourceError as e:
            errors.append(e.code)
        try:
            r = writer.q.get_nowait()
            if not r["ok"]:
                errors.append(r["err"])
            commits += 1
            i += 1
            writer.send("exec", f"INSERT INTO t(name) VALUES ('w{i}')")
        except queue.Empty:
            pass
    writer.reply()
    assert errors == [] and commits > 5
    before, sig = listing(tmp_path), stat(db)  # owner connected but idle
    for _ in range(20):
        view(src)
    assert listing(tmp_path) == before and stat(db) == sig
    assert src.row_count(T, 2.0).n == 2000 + commits + 1


def test_wal_owner_closed_opens_and_reads(tmp_path):
    """The user's choice (c): as DB Browser and DBeaver, SQLite may create -wal/-shm.
    [R3.wal.clean_db_leaves_files]"""
    db = make_db(tmp_path / "w.db", rows=100, wal=True)
    assert listing(tmp_path) == ["w.db"]
    sig = stat(db)
    with open(db, "rb") as f:
        head = f.read()
    src = SqliteSource(str(db))
    token = src.change_token()
    view(src)
    assert src.row_count(T, 2.0).n == 100
    assert set(listing(tmp_path)) <= {"w.db", "w.db-wal", "w.db-shm"}
    assert stat(db) == sig
    with open(db, "rb") as f:
        assert f.read() == head
    assert src.change_token() == token  # the 0-byte -wal we caused counts as "none"


@pytest.mark.skipif(os.name != "nt", reason="uses Windows ACLs")
def test_wal_owner_closed_in_no_create_folder_is_cantopen(tmp_path):
    """[R3.wal.readonly_folder_clean]: SQLite cannot create -wal/-shm there."""
    folder = tmp_path / "nocreate"
    folder.mkdir()
    db = make_db(folder / "w.db", rows=10, wal=True)
    sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True,
                         text=True, check=True).stdout.strip().split(",")[-1].strip().strip('"')
    subprocess.run(["icacls", str(folder), "/deny", f"*{sid}:(WD,AD)"], capture_output=True,
                   check=True)
    try:
        src = SqliteSource(str(db))
        with pytest.raises(SourceError) as e:
            src.row_count(T, 2.0)
        assert e.value.code == "cantopen"
        assert listing(folder) == ["w.db"]
    finally:
        subprocess.run(["icacls", str(folder), "/remove:d", f"*{sid}"], capture_output=True,
                       check=True)


def test_hot_journal_is_needs_recovery(tmp_path, writer):
    """[R3.rb.hot_journal]: the owner crashed mid-change; we refuse and touch nothing."""
    db = make_db(tmp_path / "hj.db", rows=20000)
    writer.ok("connect", str(db))
    writer.ok("exec", "PRAGMA cache_size=10")  # tiny cache: dirty pages spill to the file
    writer.ok("exec", "BEGIN")
    writer.ok("exec", "UPDATE t SET note = note || 'xxxxxxxxxx'")
    writer.crash()
    if not (tmp_path / "hj.db-journal").exists():
        pytest.skip("could not leave a hot journal behind")
    before, sig = listing(tmp_path), stat(db)
    src = SqliteSource(str(db))
    with pytest.raises(SourceError) as e:
        src.page(T, [], [], None, 10, None)
    assert e.value.code == "needs_recovery"
    assert "stopped in the middle of a change" in e.value.message
    assert listing(tmp_path) == before and stat(db) == sig


def test_recipe_refuses_writes_attach_vacuum_into(tmp_path):
    """[R7.writes.rejected] [R7.attach.blocked_by_limit] [R7.load_extension.off]"""
    db = make_db(tmp_path / "a.db", rows=10)
    before, sig = listing(tmp_path), stat(db)
    p, uri = access.prepare(str(db))
    with closing(access.connect(uri, 2.0)) as con:
        for sql, args in (("INSERT INTO t(name) VALUES ('x')", ()),
                          ("DELETE FROM t", ()),
                          ("CREATE TABLE z(a)", ()),
                          ("PRAGMA journal_mode=DELETE", ()),
                          ("ATTACH ? AS x", (str(tmp_path / "n1.db"),)),
                          ("VACUUM INTO ?", (str(tmp_path / "n2.db"),))):
            if sql.startswith("PRAGMA journal_mode"):
                try:  # [R7.journal_mode_change.noop]: fails, or changes nothing
                    con.execute(sql).fetchall()
                except sqlite3.Error:
                    pass
                continue
            with pytest.raises(sqlite3.Error):
                con.execute(sql, args).fetchall()
        with pytest.raises(sqlite3.Error):
            con.load_extension("nothing")
        assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 10
    assert listing(tmp_path) == before and stat(db) == sig
    src = SqliteSource(str(db))
    for sql in ("ATTACH 'n3.db' AS x", "VACUUM INTO 'n4.db'", "DELETE FROM t"):
        with pytest.raises(SourceError) as e:
            src.execute_readonly(sql, 10, 1.0)
        assert e.value.code == "refused"
    assert listing(tmp_path) == before and stat(db) == sig


def test_write_errors_map_to_refused(tmp_path):
    db = make_db(tmp_path / "m.db", rows=1)
    p, uri = access.prepare(str(db))
    with closing(access.connect(uri, 2.0)) as con:
        with pytest.raises(sqlite3.Error) as e:
            con.execute("DELETE FROM t")
    assert access.map_error(e.value, p, 2.0).code == "refused"


def test_not_sqlite_creates_nothing(tmp_path):
    bad = tmp_path / "notes.db"
    bad.write_text("SQLite format 2 but not really", encoding="utf-8")
    (tmp_path / "folder.db").mkdir()
    before = listing(tmp_path)
    for path in (bad, tmp_path / "folder.db"):
        with pytest.raises(SourceError) as e:
            SqliteSource(str(path))
        assert e.value.code == "not_sqlite"
    with pytest.raises(SourceError) as e:
        SqliteSource(str(tmp_path / "missing.db"))
    assert e.value.code == "gone"
    assert listing(tmp_path) == before


def test_header_checked_before_every_connect(tmp_path):
    db = make_db(tmp_path / "h.db", rows=3)
    src = SqliteSource(str(db))
    assert src.row_count(T, 2.0).n == 3
    db.unlink()
    db.write_bytes(b"replaced by something else entirely......")
    with pytest.raises(SourceError) as e:
        src.columns(T)
    assert e.value.code == "not_sqlite"


def test_special_characters_in_path(tmp_path):
    """[R7.uri.special_chars]"""
    folder = tmp_path / "a b#c%20d ü 漢"
    folder.mkdir()
    db = make_db(folder / "x #1 %41 ø.db", rows=5)
    before, sig = listing(folder), stat(db)
    src = SqliteSource(str(db))
    view(src)
    assert src.row_count(T, 2.0).n == 5
    assert listing(folder) == before and stat(db) == sig


def test_change_token_moves_on_commits_not_on_our_reads(tmp_path):
    """[R6.wal_commit_changes_wal_only] [R6.rollback_commit_changes_main] [R6.empty_wal_ignored]"""
    for wal in (False, True):
        db = make_db(tmp_path / f"c{int(wal)}.db", rows=10, wal=wal)
        src = SqliteSource(str(db))
        owner = sqlite3.connect(db, isolation_level=None)
        try:
            owner.execute("SELECT 1 FROM t").fetchall()
            token = src.change_token()
            view(src)
            assert src.change_token() == token
            seen = {token}
            for i in range(3):  # quick same-size commits, too
                owner.execute("UPDATE t SET name = ? WHERE id = 1", (f"n{i}",))
                now = src.change_token()
                assert now not in seen, (wal, i)
                seen.add(now)
            assert src.row_by_key(T, {"id": 1})["name"] == "n2"
        finally:
            owner.close()


def test_change_token_needs_no_sql(tmp_path, monkeypatch):
    db = make_db(tmp_path / "n.db", rows=1)
    src = SqliteSource(str(db))

    def no_sql(*a, **k):
        raise AssertionError("change_token must not connect")
    monkeypatch.setattr(access, "connect", no_sql)
    assert isinstance(src.change_token(), str) and len(src.change_token()) == 16


def test_source_holds_no_connection(tmp_path):
    """[R1.open_handle_blocks_replace]: between calls the owner can replace or delete its file."""
    db = make_db(tmp_path / "r.db", rows=5)
    src = SqliteSource(str(db))
    view(src)
    other = make_db(tmp_path / "other.db", rows=7)
    os.replace(other, db)
    assert src.row_count(T, 2.0).n == 7
    os.remove(db)
    with pytest.raises(SourceError) as e:
        src.row_count(T, 2.0)
    assert e.value.code == "gone"
