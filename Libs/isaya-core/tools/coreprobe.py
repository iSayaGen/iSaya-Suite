r"""Which isaya_core does an app load? For tools\check-apps.ps1 (the guard against a run on the wrong core).

    python tools\coreprobe.py APP_FOLDER

Loads the app's own core_boot the way its tests do and prints the folder of the isaya_core it got.
Exit 0 and one line "<folder>" on success; exit 1 when the app finds no core.
"""
import importlib
import os
import sys
from pathlib import Path


def main(argv):
    """Print the folder of the isaya_core that the app at argv[0] loads; returns the exit code."""
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    repo = Path(argv[0]).resolve()
    sys.path.insert(0, str(repo))
    if (repo / "isaya_md").is_dir():
        boot, name = importlib.import_module("isaya_md.core_boot"), "iSaya-md"
    elif (repo / "isaya_db").is_dir():
        boot, name = importlib.import_module("isaya_db.core_boot"), "iSaya-db"
    else:
        boot, name = importlib.import_module("core_boot"), "iSaya Terminal"
    core = boot.load(name, (1, 0), repo, quiet=True)
    if core is None:
        print("no core found: " + str(getattr(boot, "last_error", "")), file=sys.stderr)
        return 1
    print(os.path.normcase(str(Path(core.__file__).resolve().parent.parent)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
