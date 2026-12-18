"""Insert a row into `plays` of a generated demo database every few seconds.

For live tests of "reload when the file changes". Refuses any file without
the `_isaya_demo` marker table (exit 2), so it never touches a real database.
Usage: python tools/demo_writer.py PATH [--every SECONDS] [--count N]
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

MARKER = "_isaya_demo"


def is_demo(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                               (MARKER,)).fetchone() is not None
        finally:
            con.close()
    except sqlite3.Error:
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Insert plays rows into a demo database.")
    ap.add_argument("path")
    ap.add_argument("--every", type=float, default=3.0, help="seconds between inserts")
    ap.add_argument("--count", type=int, default=0, help="stop after N inserts (0 = until Ctrl+C)")
    a = ap.parse_args(argv)
    path = Path(a.path)
    if not is_demo(path):
        print(f"Refusing: {path} is not a generated demo database (no {MARKER} table).",
              file=sys.stderr)
        return 2
    con = sqlite3.connect(path, timeout=10)
    n = 0
    try:
        while a.count == 0 or n < a.count:
            track = con.execute("SELECT id FROM tracks ORDER BY RANDOM() LIMIT 1").fetchone()[0]
            con.execute("INSERT INTO plays (track_id, played_at, ms) VALUES (?, datetime('now'), ?)",
                        (track, 1000 + n * 7 % 400_000))
            con.commit()
            n += 1
            print(f"inserted play {n} (track {track})", flush=True)
            if a.count == 0 or n < a.count:
                time.sleep(a.every)
    except KeyboardInterrupt:
        pass
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
