"""Generate a fictional demo SQLite database (a small record label).

The demo covers every feature and edge case the viewer must handle.
Usage: python tools/make_demo_db.py [--out PATH] [--wide] [--wal] [--rows N]
Standard library only; deterministic (seed 42).
"""
from __future__ import annotations

import argparse
import random
import sqlite3
import struct
import sys
import zlib
from pathlib import Path

MARKER = "_isaya_demo"
DEMO_VERSION = 1
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "demo" / "demo.db"

COUNTRIES = [
    ("NO", "Norvale", "North"), ("PT", "Portelha", "South"), ("JP", "Nihonia", "East"),
    ("BR", "Brasilha", "West"), ("EG", "Misraya", "South"), ("IS", "Eldfjall", "North"),
]
GENRES = ["Ambient", "Folk", "Jazz", "Synthpop", "Post-rock", "Classical", "Dub", "Choral"]
ARTIST_NAMES = [
    "Aurelia Vance", "Björn Åkerlund", "Café Ténèbres", "Étienne Marchetti", "Zoë Quill",
    "Niko Brandt", "星屑オーケストラ", "夜の雨", "ليالي الصحراء", "Los Faroles Azules",
    "Mariposa 🦋 Club", "Halcyon Drift", "Ísold Þórsdóttir", "Tomás Beltrán", "The Paper Lanterns",
    "Sable & Finch", "Ørnulf Sæther", "Priya Nandakumar", "窓辺の猫", "Moss Cartel",
    "Delphine Aubry", "Kasimir Wójcik", "Nightbloom 🌙", "Ruins of Tuesday", "Okonkwo Trio",
    "Ljósbrot", "Hollow Pines", "Marguerite Lund", "Salt Harbour Choir", "Vesper Glass",
]
WORDS = ("amber river static lantern velvet harbour echo meadow paper ember tide quiet "
         "orbit mirror cedar violet signal dusk morning glass thread silver field "
         "ocean whisper copper fable north winter garden spark").split()
STAFF_NAMES = ["Ingrid Calloway", "Reza Almasi", "Mei-Ling Hartmann", "Joaquín Ferrer",
               "Sunniva Dahl", "Tobias Reinhardt", "Amara Osei", "Lucía Valdés",
               "Haruto Mizuno", "Kerstin Boll", "Dmitri Volkov", "Fatima Zahra"]
UNICODE_SNIPPETS = ["Café crème brûlée", "naïve façade", "Zażółć gęślą jaźń", "日本語のライナーノーツ",
                    "星空の下で録音された", "음악이 흐른다", "🎶🎹🎸", "مرحبا بالعالم", "שלום עולם"]


def _png(w: int = 8, h: int = 8) -> bytes:
    """A valid tiny RGB PNG built with zlib/struct."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    raw = b"".join(
        b"\x00" + b"".join(bytes((x * 30 % 256, y * 30 % 256, 160)) for x in range(w))
        for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _text(rng: random.Random, n_chars: int) -> str:
    out, size = [], 0
    while size < n_chars:
        sent = " ".join(rng.choice(WORDS) for _ in range(rng.randint(6, 14))).capitalize() + "."
        if rng.random() < 0.08:
            sent += " " + rng.choice(UNICODE_SNIPPETS) + "."
        if rng.random() < 0.1:
            sent += "\n\n"
        out.append(sent)
        size += len(sent) + 1
    return " ".join(out)[:n_chars]


def _title(rng: random.Random) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(1, 3))).title()


SCHEMA = '''
CREATE TABLE _isaya_demo (version INTEGER NOT NULL);
CREATE TABLE countries (code TEXT PRIMARY KEY, name TEXT NOT NULL, region TEXT) WITHOUT ROWID;
CREATE TABLE genres (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE artists (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT REFERENCES countries(code),
  formed_year INTEGER, signed_at TEXT, bio TEXT);
CREATE TABLE albums (
  id INTEGER PRIMARY KEY, artist_id INTEGER NOT NULL REFERENCES artists(id),
  title TEXT NOT NULL, released_at INTEGER, liner_notes TEXT, cover BLOB);
CREATE TABLE discs (
  album_id INTEGER NOT NULL REFERENCES albums(id), disc_no INTEGER NOT NULL, title TEXT,
  PRIMARY KEY (album_id, disc_no));
CREATE TABLE tracks (
  id INTEGER PRIMARY KEY, album_id INTEGER NOT NULL, disc_no INTEGER NOT NULL,
  track_no INTEGER NOT NULL, title TEXT NOT NULL, duration_ms INTEGER,
  genre_id INTEGER REFERENCES genres(id), lyrics TEXT, sample BLOB,
  FOREIGN KEY (album_id, disc_no) REFERENCES discs(album_id, disc_no));
CREATE TABLE staff (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT,
  manager_id INTEGER REFERENCES staff(id), hired_on TEXT);
CREATE TABLE playlists (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, curator_id INTEGER REFERENCES staff(id));
CREATE TABLE playlist_tracks (
  playlist_id INTEGER NOT NULL REFERENCES playlists(id),
  track_id INTEGER NOT NULL REFERENCES tracks(id), position INTEGER,
  PRIMARY KEY (playlist_id, track_id));
CREATE TABLE import_log (logged_at, source TEXT, message TEXT, status TEXT);
CREATE TABLE returns (id INTEGER PRIMARY KEY, album_id INTEGER REFERENCES albums(id), reason TEXT);
CREATE TABLE "order" (
  id INTEGER PRIMARY KEY, album_id INTEGER REFERENCES albums(id), qty INTEGER,
  "unit price" REAL, note TEXT);
CREATE TABLE "artist ""alias""" (
  id INTEGER PRIMARY KEY, artist_id INTEGER REFERENCES artists(id), alias TEXT);
CREATE TABLE legacy_ids (id INTEGER PRIMARY KEY, "rowid" TEXT, note TEXT);
CREATE TABLE plays (
  id INTEGER PRIMARY KEY, track_id INTEGER NOT NULL REFERENCES tracks(id),
  played_at TEXT NOT NULL, ms INTEGER);
CREATE VIEW album_summary AS
  SELECT al.id AS album_id, al.title AS album, ar.name AS artist,
         COUNT(DISTINCT d.disc_no) AS discs, COUNT(t.id) AS tracks
  FROM albums al JOIN artists ar ON ar.id = al.artist_id
  LEFT JOIN discs d ON d.album_id = al.id
  LEFT JOIN tracks t ON t.album_id = al.id AND t.disc_no = d.disc_no
  GROUP BY al.id;
'''


def _has_marker(path: Path) -> bool:
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                               (MARKER,)).fetchone() is not None
        finally:
            con.close()
    except sqlite3.Error:
        return False


def _fts5_available() -> bool:
    con = sqlite3.connect(":memory:")
    try:
        con.execute("CREATE VIRTUAL TABLE x USING fts5(a)")
        return True
    except sqlite3.Error:
        return False
    finally:
        con.close()


def make_demo(path, *, wide: bool = False, wal: bool = False, rows: int = 100_000) -> Path:
    """Build a demo database at `path` and return it.

    Raises FileExistsError if `path` exists and lacks the marker table.
    """
    path = Path(path)
    if path.exists():
        if not _has_marker(path):
            raise FileExistsError(
                f"{path} exists and is not a generated demo database; refusing to overwrite.")
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(path) + suffix).unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=OFF")
        con.executescript(SCHEMA)
        con.execute("INSERT INTO _isaya_demo VALUES (?)", (DEMO_VERSION,))
        con.executemany("INSERT INTO countries VALUES (?,?,?)", COUNTRIES)
        con.executemany("INSERT INTO genres VALUES (?,?)", list(enumerate(GENRES, 1)))

        staff = []  # self-reference: id 1 has no manager
        for i, name in enumerate(STAFF_NAMES, 1):
            mgr = None if i == 1 else rng.randint(1, i - 1)
            hired = f"20{rng.randint(10, 24):02d}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
            staff.append((i, name, rng.choice(["A&R", "Engineer", "Publicist", "Manager", None]), mgr, hired))
        con.executemany("INSERT INTO staff VALUES (?,?,?,?,?)", staff)

        artists = []
        for i, name in enumerate(ARTIST_NAMES, 1):
            bio = None if i % 4 == 0 else _text(rng, rng.randint(200, 900))
            signed = None if i % 7 == 0 else (
                f"20{rng.randint(5, 24):02d}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}")
            artists.append((i, name, rng.choice(COUNTRIES)[0],
                            rng.choice([None, 1998, 2004, 2011, 2016, 2020]), signed, bio))
        con.executemany("INSERT INTO artists VALUES (?,?,?,?,?,?)", artists)

        png = _png()
        albums, discs, tracks = [], [], []
        track_id = 0
        for ai in range(1, len(ARTIST_NAMES) * 3 + 1):
            artist_id = (ai - 1) % len(ARTIST_NAMES) + 1
            liner = None if ai % 5 == 0 else _text(rng, rng.randint(5_000, 20_000))
            albums.append((ai, artist_id, _title(rng), rng.randint(946_684_800, 1_735_689_600),
                           liner, png if ai == 1 else None))
            for disc_no in range(1, rng.choice([1, 1, 2]) + 1):
                discs.append((ai, disc_no, None if disc_no == 1 else f"Disc {disc_no}"))
                for tn in range(1, rng.randint(4, 10) + 1):
                    track_id += 1
                    if track_id == 1:
                        sample = rng.randbytes(200 * 1024)
                    elif track_id % 3 == 0:
                        sample = rng.randbytes(rng.randint(8, 64))
                    else:
                        sample = None
                    title = _title(rng)
                    if track_id % 11 == 0:
                        title += " " + rng.choice(UNICODE_SNIPPETS)
                    tracks.append((
                        track_id, ai, disc_no, tn, title,
                        None if track_id % 9 == 0 else rng.randint(60_000, 480_000),
                        rng.choice([None] + list(range(1, len(GENRES) + 1))),
                        None if track_id % 2 else _text(rng, rng.randint(100, 600)), sample))
        con.executemany("INSERT INTO albums VALUES (?,?,?,?,?,?)", albums)
        con.executemany("INSERT INTO discs VALUES (?,?,?)", discs)
        con.executemany("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?)", tracks)

        con.executemany("INSERT INTO playlists VALUES (?,?,?)", [
            (i, f"Mix {_title(rng)}", rng.choice([None] + list(range(1, len(STAFF_NAMES) + 1))))
            for i in range(1, 13)])
        con.executemany("INSERT INTO playlist_tracks VALUES (?,?,?)", [
            (p, t, pos) for p in range(1, 13)
            for pos, t in enumerate(rng.sample(range(1, track_id + 1), 15), 1)])

        # logged_at: ISO text, unix ints, a float, other formats, garbage, empty, NULL
        mixed = ["2024-03-01T10:00:00Z", 1709287200, "03/01/2024", "not a date", "", None,
                 "2024-13-45", "yesterday", 1709287200.5, "2024-03-01"]
        con.executemany("INSERT INTO import_log VALUES (?,?,?,?)", [
            (mixed[i % len(mixed)], rng.choice(["csv", "api", "manual"]),
             rng.choice([None, "ok", "row skipped", "duplicate " + rng.choice(UNICODE_SNIPPETS)]),
             rng.choice(["ok", "warn", "error", None])) for i in range(40)])
        con.executemany('INSERT INTO "order" VALUES (?,?,?,?,?)', [
            (i, rng.randint(1, len(albums)), rng.randint(1, 500),
             None if i % 6 == 0 else round(rng.uniform(5, 40), 2),
             None if i % 3 else "rush") for i in range(1, 31)])
        con.executemany('INSERT INTO "artist ""alias""" VALUES (?,?,?)', [
            (i, rng.randint(1, len(ARTIST_NAMES)), f"a.k.a. {_title(rng)}") for i in range(1, 16)])
        con.executemany("INSERT INTO legacy_ids VALUES (?,?,?)", [
            (i, f"OLD-{1000 + i}", None if i % 2 else "migrated") for i in range(1, 11)])

        if _fts5_available():
            con.execute("CREATE VIRTUAL TABLE track_fts USING fts5(title)")
            con.execute("INSERT INTO track_fts(rowid, title) SELECT id, title FROM tracks")
        else:
            print("note: SQLite FTS5 not available; skipping track_fts")

        con.executemany(
            "INSERT INTO plays (track_id, played_at, ms) VALUES (?,?,?)",
            ((rng.randint(1, track_id),
              f"2024-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
              f"T{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:00",
              rng.randint(1_000, 480_000)) for _ in range(rows)))

        if wide:  # binary tree of FKs: t(i) -> t((i-1)//2)
            for i in range(120):
                name = f"t{i:03d}"
                if i == 0:
                    con.execute(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY, label TEXT)")
                    con.executemany(f"INSERT INTO {name} VALUES (?,?)",
                                    [(r, f"{name}-{r}") for r in range(1, 4)])
                else:
                    parent = f"t{(i - 1) // 2:03d}"
                    con.execute(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY, label TEXT, "
                                f"parent_id INTEGER REFERENCES {parent}(id))")
                    con.executemany(f"INSERT INTO {name} VALUES (?,?,?)",
                                    [(r, f"{name}-{r}", rng.randint(1, 3)) for r in range(1, 4)])
        con.commit()
        if wal:
            con.execute("PRAGMA journal_mode=WAL")
            con.commit()
    finally:
        con.close()
    return path


def _summary(path: Path) -> str:
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        total = 0
        for n in names:
            try:
                total += con.execute('SELECT COUNT(*) FROM "%s"' % n.replace('"', '""')).fetchone()[0]
            except sqlite3.Error:
                pass
    finally:
        con.close()
    return f"{path}: {len(names)} tables, {total} rows, {path.stat().st_size / 1024 / 1024:.1f} MB"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate the iSaya-db demo database.")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--wide", action="store_true", help="add 120 tables t000..t119")
    ap.add_argument("--wal", action="store_true", help="set journal_mode=WAL")
    ap.add_argument("--rows", type=int, default=100_000, help="rows in plays")
    a = ap.parse_args(argv)
    try:
        out = make_demo(a.out, wide=a.wide, wal=a.wal, rows=a.rows)
    except FileExistsError as e:
        print(e, file=sys.stderr)
        return 2
    print(_summary(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
