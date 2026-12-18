"""Preview pins: comments pinned on a preview file (position + text), copied to Claude as one feedback list.

pins.json stays in this app's data folder (it is the Terminal's own, not iSaya-md's comments). Every change takes an
operating-system lock on pins.lock, reads the file again under it, and writes it whole (isaya_core.store), so a reader never
sees half a file. A change that cannot be saved raises StoreError (the text is meant for the person); nothing is half-written.
The Later inbox is isaya-core's (isaya_core.notes); the /note skill calls it directly: python -m isaya_core.notes add.
"""
import time

from . import paths

if paths.CORE is None:  # no usable core (missing, wrong API, wrong folder): one clear line, never a traceback
    raise ImportError((paths.CORE_ERROR or "isaya-core could not be loaded.").splitlines()[0])

from isaya_core import ids, store  # noqa: E402  (only after the core check above)
from isaya_core.notes import MAX_TEXT  # noqa: E402  a pin keeps as much text as a Later note
from isaya_core.store import StoreError  # noqa: E402,F401  what a failed save raises

PINS = paths.DATA / "pins.json"


def _pins_lock():
    return PINS.with_name("pins.lock")  # worked out at call time, so a test that moves PINS moves this too


# ---------- preview pins ----------
def pins_get(path):
    return store.read_lenient(PINS, {}).get(ids.path_key(path), [])


def pins_set(path, pins):
    clean = []
    for p in pins[:100]:
        clean.append({"x": max(0.0, min(1.0, float(p["x"]))), "y": max(0.0, float(p["y"])), "text": str(p.get("text", ""))[:MAX_TEXT],
                      "el": str(p.get("el", ""))[:200], "ts": float(p.get("ts", time.time()))})
    with store.locked(_pins_lock()):
        data = store.read_strict(PINS, {})
        if clean:
            data[ids.path_key(path)] = clean
        else:
            data.pop(ids.path_key(path), None)
        store.write_whole(PINS, data)
    return clean


def pins_count():
    """path key (isaya_core.ids.path_key) -> number of pins (the gallery shows a small badge)."""
    return {k: len(v) for k, v in store.read_lenient(PINS, {}).items()}

