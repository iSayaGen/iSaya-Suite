r"""Snapshot and compare files, for tools\check-apps.ps1 (real data must not change during a test run).

    python tools\datacheck.py paths [REAL_ROOT]          the real folders to watch, as JSON
    python tools\datacheck.py snapshot OUT PATH [PATH..]  size, mtime and SHA256 of every file under each PATH
    python tools\datacheck.py compare BEFORE AFTER       prints each changed path; exit 1 when any changed

A PATH that does not exist is a valid snapshot entry ("missing"); it changes when it appears.
REAL_ROOT is for a device whose device.json names no data folder yet (setup not run): the real data folder
is then taken as REAL_ROOT\Data, so the run can still watch it.
This script only reads the watched paths; it writes only OUT.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MISSING = "missing"


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _entry(path):
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns, _sha256(path)]


def snapshot(paths):
    """{path: [size, mtime_ns, sha256]} for every file under each path; {root: "missing"} for an absent one."""
    result = {}
    for raw in paths:
        root = Path(raw)
        if root.is_file():
            result[str(root)] = _entry(root)
        elif root.is_dir():
            result[str(root)] = "folder"
            for folder, dirs, files in os.walk(root):
                dirs.sort()
                for name in sorted(files):
                    full = Path(folder) / name
                    try:
                        result[str(full)] = _entry(full)
                    except OSError as e:  # unreadable file: still recorded, so a change in state shows
                        result[str(full)] = f"unreadable: {e.strerror or e}"
        else:
            result[str(root)] = MISSING
    return result


def diff(before, after):
    """Sorted list of paths whose entry differs (added, removed or changed)."""
    return sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))


def main(argv):
    """Entry point: the paths, snapshot and compare commands (see the module docstring); returns the exit code."""
    if argv[:1] == ["paths"]:
        from isaya_core import places
        real = places._real_paths_for_check_apps()
        if real["data"] is None and len(argv) > 1:
            real["data"], real["data_reason"] = str(Path(argv[1]) / "Data"), None
        print(json.dumps(real))
        return 0
    if len(argv) >= 3 and argv[0] == "snapshot":
        Path(argv[1]).write_text(json.dumps(snapshot(argv[2:]), indent=1), encoding="utf-8")
        return 0
    if len(argv) == 3 and argv[0] == "compare":
        before, after = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv[1:])
        changed = diff(before, after)
        for p in changed:
            print(p)
        return 1 if changed else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
