r"""python -m isaya_core migrate [--report]

Moves the shared data to the current formats, each with a backup first (core home backups\<time>\ with hashes.txt) and a
check of every entry: the Later notes from the Terminal's old data folder (notes.migrate, not in --report), later.json format 0 -> 1 (notes.convert) and iSaya-md's pins.json -> comments.json (comments.migrate).
--report only says what is where and what would change; it changes nothing. Safe to run again. Exit 1 when something was
refused or failed (the line says why), else 0.
"""
import sys

from . import comments, notes
from .store import StoreError


def main(argv):
    """`python -m isaya_core migrate [--report]`: convert the old data files; returns the exit code."""
    if not argv or argv[0] != "migrate" or len(argv) > 2 or (len(argv) == 2 and argv[1] != "--report"):
        print(__doc__)
        return 2
    report = len(argv) == 2
    bad = 0
    say = lambda line: print(line, flush=True)  # noqa: E731
    if report:
        old = notes.old_folder()
        if old is not None and (old / notes.LATER_NAME).is_file():
            say(f"Later notes: a live later.json is still in the Terminal's old data folder ({old}); the run moves it first.")
    else:
        try:
            notes.migrate(say=say)  # the Terminal's old data folder -> the shared one (format 0 as it was); a no-op once moved
        except StoreError as e:
            say("Not moved: " + str(e))
            return 1
    for step in (notes.convert, comments.migrate):
        try:
            result = step(report=report, say=say)
            bad += result.get("bad", 0) if isinstance(result, dict) else 0
        except StoreError as e:
            print(("Cannot move: " if report else "Not moved: ") + str(e), flush=True)
            return 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
