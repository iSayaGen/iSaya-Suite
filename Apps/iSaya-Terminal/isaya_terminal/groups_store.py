r"""The group a person picked for a session themselves: one file per harness in the shared data folder, harness\<harness>\groups.json.

  {"format": 1, "groups": {"<session id>": {"group": str | null, "updated": "2026-12-19T10:00:00Z"}}}

  read_all(data)                    {(harness, session id): group} of every readable file (cached by mtime); the others are reported once
  put(data, harness, sid, group)    save one choice (None clears it); other fields of the entry stay
  drop(data, harness, sid)          take one session out (vault forget). True when it was there
A file that cannot be read is never written: put and drop raise (ValueError or store.StoreError).
"""
import json
import time
from pathlib import Path

from . import paths  # noqa: F401  loads isaya-core first
from . import vaultlib
from isaya_core import store

NAME, LOCK, FORMAT = "groups.json", "groups.lock", 1


def file_of(data, harness):
    return Path(data) / "harness" / harness / NAME


def _parse(file):
    got = vaultlib.read_json_strict(file, {"format": FORMAT, "groups": {}})
    if not (isinstance(got, dict) and isinstance(got.get("groups"), dict) and all(
            isinstance(e, dict) and (e.get("group") is None or isinstance(e["group"], str)) for e in got["groups"].values())):
        raise ValueError("groups.json has an unexpected shape")
    return got


def read_all(data, cache=None, report=None):
    cache = {} if cache is None else cache
    out = {}
    try:
        files = sorted((Path(data) / "harness").glob("*/" + NAME))
    except OSError:
        files = []
    for f in files:
        try:
            st = f.stat()
            sig = (st.st_mtime_ns, st.st_size)
            if cache.get(f, (None,))[0] != sig:
                cache[f] = (sig, None)  # stays so when it cannot be read: not parsed again until it changes
                cache[f] = (sig, _parse(f)["groups"])
        except Exception as e:
            if report:
                report(("groups", str(f), cache.get(f, (None,))[0]),
                       f"{f.parent.name}/{NAME} unreadable ({e.__class__.__name__}); the groups you picked are ignored until it is fixed")
        for sid, entry in ((cache.get(f) or (None, None))[1] or {}).items():
            if entry.get("group") and entry["group"].strip():
                out[(f.parent.name, sid)] = entry["group"].strip()
    return out


def change(data, harness, edit):
    """edit(groups) changes the entries in place; saved whole, under the file's lock, only when something changed."""
    f = file_of(data, harness)
    f.parent.mkdir(parents=True, exist_ok=True)
    with store.locked(f.with_name(LOCK), "session groups"):
        got = _parse(f)
        before = json.dumps(got["groups"], sort_keys=True)
        edit(got["groups"])
        if json.dumps(got["groups"], sort_keys=True) == before:
            return False
        vaultlib.write_atomic(f, json.dumps({**got, "format": FORMAT}, indent=1, sort_keys=True) + "\n")
        return True


def put(data, harness, sid, group):
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    change(data, harness, lambda g: g.update({sid: {**g.get(sid, {}), "group": group, "updated": now}}))


def drop(data, harness, sid):
    return file_of(data, harness).is_file() and change(data, harness, lambda g: g.pop(sid, None))
