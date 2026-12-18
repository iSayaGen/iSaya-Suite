r"""The Later inbox: ideas parked mid-task ("do this later"), shared by every iSaya app. Format: formats\later.md.

Files, all in the shared data folder (`places.data_folder()`):
    later.json        the notes (format 1: {"v": 1, "notes": [...]})
    later-undo.json   the last removals (delete, Clear done), so Undo can bring them back
    later.lock        one OS lock for both files (isaya_core.store)

Command line:
    python -m isaya_core.notes add "text" [project folder]   park an idea (the /note skill's call)
    python -m isaya_core.notes migrate                        move the notes from the Terminal's old data folder
    python -m isaya_core migrate [--report]                   format 0 -> 1 (convert(); also moves the comments)

Rules:
- A note's `project` is stored as a neutral key (keys.py) and handed out as the local path: callers give and get local
  paths. A key with no path on this device is handed out as it is stored.
- A format-0 later.json (a bare list) is refused with a line naming `python -m isaya_core migrate`; it is never kept aside.
- Every path is worked out at call time. A data folder that cannot be worked out raises StoreError with its reason.
- Before migrate, the notes lived in the Terminal's own data folder (`places.terminal_folders().data`). While a
  live later.json FILE is there (and that folder is not the data folder), every call refuses (StoreError naming
  migrate), whether or not the data folder holds a later.json yet: otherwise the inbox would look empty and the
  first add would start a second inbox. migrate itself still runs. After migrate a folder named later.json stands
  there (the tripwire); it is not a live file, so the core works, and an old writer fails loudly instead of
  starting a new file.
- Odd entries never crash a call: a note without an id (or not an object) is skipped and stays in the file as it
  is; an undo step of an unknown shape is not counted, and a restore that meets one on top drops it (StoreError).
- Test guard: under pytest the old place is looked up only when ISAYA_HOME is set (never the real folder).
- A change that cannot be saved raises StoreError (the text is meant for the person); nothing is half-written.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from . import ids, keys, places, store
from .store import StoreError

MAX_TEXT = 2000
ACTIONS = ("done", "undo", "delete", "clear_done", "move", "restore")  # what later_change accepts
UNDO_KEEP = 20  # removals (delete / Clear done) the Later Undo button can bring back
LATER_NAME, UNDO_NAME, LOCK_NAME = "later.json", "later-undo.json", "later.lock"
SPLIT = ("The Later notes are in two places: the Terminal's old data folder and the shared data folder. "
         "Run: python -m isaya_core migrate. Nothing was changed.")
NOT_MOVED = ("The Later notes are still in the Terminal's old data folder, not yet in the shared data folder. "
             "Run: python -m isaya_core migrate. Nothing was changed.")
BAD_STEP = "The newest Undo step could not be read and was dropped. Nothing else was changed."


# ---------- where ----------
def data_folder():
    """The shared data folder, or StoreError saying why it cannot be worked out."""
    try:
        return places.data_folder()
    except places.PlacesError as e:
        raise StoreError(f"The Later notes have no folder: {e}") from None


def later_path():
    """later.json in the shared data folder (it may not exist yet)."""
    return data_folder() / LATER_NAME


def undo_path():
    """Path of later-undo.json in the shared data folder."""
    return data_folder() / UNDO_NAME


def lock_path():
    """Path of the lock file the Later notes share with their undo file."""
    return data_folder() / LOCK_NAME


def old_folder():
    """The Terminal's data folder, where later.json lived before migrate, or None. Never the real one under pytest."""
    if places._under_pytest() and places._env("ISAYA_HOME") is None:
        raise StoreError("refused under pytest: set ISAYA_HOME to a temp folder in the test setup "
                         "(the Terminal's real data folder is never used by tests)")
    try:
        return places.terminal_folders().data
    except Exception as e:
        raise StoreError(f"The Terminal's data folder could not be worked out ({e.__class__.__name__}).") from None


def _same(a, b):
    return places._key(a) == places._key(b)


def _refuse_split(new_dir):
    """StoreError while an old live later.json FILE exists (not yet migrated), with or without a new later.json."""
    old = old_folder()
    if old is None or _same(old, new_dir):
        return
    if (Path(old) / LATER_NAME).is_file():
        raise StoreError(SPLIT if (new_dir / LATER_NAME).exists() else NOT_MOVED)


def _id(i):
    """A note's id, or None when the entry has no usable one (not an object, no id, not text, empty)."""
    if isinstance(i, dict) and isinstance(i.get("id"), str) and i["id"]:
        return i["id"]
    return None


def _step_ok(e):
    """True for an undo step of the known shape: {"items": [{"at": int, "item": {"id": text, ...}}, ...], ...}."""
    if not (isinstance(e, dict) and isinstance(e.get("items"), list)):
        return False
    return all(isinstance(g, dict) and isinstance(g.get("at"), int) and not isinstance(g["at"], bool)
               and _id(g.get("item")) is not None for g in e["items"])


def _where():
    """(later.json, later-undo.json, later.lock) after the split check."""
    folder = data_folder()
    _refuse_split(folder)
    return folder / LATER_NAME, folder / UNDO_NAME, folder / LOCK_NAME


# ---------- Later inbox (later.json format 1: {"v": 1, "notes": [...]}, `project` a neutral key) ----------
FORMAT = 1
OLD_FORMAT = ("The Later notes are still in format 0 (full local paths), not yet in format 1. Run: python -m isaya_core migrate. "
              "Nothing was changed.")


def _newer(v):
    return (f"later.json is format {v}, newer than this isaya-core knows ({FORMAT}). Update isaya-core. Nothing was changed.")


def _table():
    try:
        return keys.roots()
    except places.PlacesError as e:
        raise StoreError(f"The Later notes cannot name their projects: {e}") from None


def _to_key(project, table):
    """What a note stores as its project: "" (General), a neutral key, or a text that is no absolute path, as given."""
    project = str(project)[:300]
    if not project or keys.is_key(project) or not os.path.isabs(project):
        return project
    return keys.neutral(project, table)


def _to_local(project, table):
    """What callers see: the local path of a key, or the stored text when it has none on this device."""
    if isinstance(project, str) and keys.is_key(project):
        p = keys.local(project, table)
        return str(p) if p is not None else project
    return project


def _shown(items, table):
    return [{**i, "project": _to_local(i.get("project"), table)} if isinstance(i, dict) and "project" in i else i for i in items]


def _doc(data):
    """The notes list of a parsed later.json; StoreError for format 0 or a newer format; None when it makes no sense."""
    if isinstance(data, list):
        raise StoreError(OLD_FORMAT)
    if isinstance(data, dict):
        v = data.get("v")
        if isinstance(v, int) and not isinstance(v, bool) and v > FORMAT:
            raise StoreError(_newer(v))
        if v == FORMAT and not isinstance(v, bool) and isinstance(data.get("notes"), list):
            return data
    return None


def _read_doc(later):
    """later.json under the lock, for a change: {"v": 1, "notes": [...]}. Missing: an empty one. Format 0 (a bare list) or a
    newer format: StoreError (never kept aside). Not JSON or another shape: kept aside, an empty one."""
    raw = store._read_bytes(later)
    if raw is None:
        return {"v": FORMAT, "notes": []}
    try:
        doc = _doc(json.loads(raw.decode("utf-8-sig")))
    except (ValueError, RecursionError):
        doc = None
    if doc is None:
        store.keep_aside(later)
        return {"v": FORMAT, "notes": []}
    return doc


def later_list():
    """The notes for display, `project` as a local path. Format 0 or a newer format: StoreError saying what to do."""
    later, _, _ = _where()
    data = store.read_lenient(later, None)
    doc = _doc(data) if data is not None else None
    return _shown(doc["notes"], _table()) if doc else []


def later_add(text, project=""):
    """Add a Later note (white space tidied, cut to MAX_TEXT); returns the note, or None for empty text."""
    text = " ".join(str(text).split())[:MAX_TEXT]
    if not text:
        return None
    later, undo, lock = _where()
    table = _table()
    with store.locked(lock):
        _refuse_split(later.parent)  # again under the lock: a migrate may have just finished or started
        doc = _read_doc(later)
        items = doc["notes"]
        taken = {_id(i) for i in items}
        stack = store.read_lenient(undo, [])  # ids held for Undo count too: restore skips an id that is already there
        if isinstance(stack, list):
            taken |= {_id(g.get("item")) for e in stack if _step_ok(e) for g in e["items"]}
        now = time.time()
        stamp = now
        while f"{stamp:.3f}" in taken:  # two writers in the same millisecond: the id stays unique, its format the same
            stamp += 0.001
        item = {"id": f"{stamp:.3f}", "ts": now, "text": text, "project": _to_key(project, table), "done": False}
        items.append(item)
        store.write_whole(later, doc)
    return _shown([item], table)[0]


def later_undo_info():
    """{n, last}: how many removals Undo can still bring back, and what the newest one was ("" when none)."""
    _, undo, _ = _where()
    stack = store.read_lenient(undo, [])
    good = [e for e in stack if _step_ok(e)] if isinstance(stack, list) else []  # an odd step is not counted
    last = good[-1].get("label", "") if good else ""
    return {"n": len(good), "last": last if isinstance(last, str) else ""}


def later_change(item_id, action, project=""):
    """action: done | undo | delete | clear_done | move (to project; "" = General) | restore.
    delete and clear_done take effect at once; the removed notes go on an undo stack (later-undo.json,
    newest last, at most UNDO_KEEP). restore puts the newest removal back where it was. Returns the notes as later_list does.
    Any other action raises ValueError before anything is read or written."""
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}: one of {', '.join(ACTIONS)}")
    later, undo, lock = _where()
    table = _table()
    with store.locked(lock):
        _refuse_split(later.parent)
        doc = _read_doc(later)
        items = doc["notes"]
        if action in ("delete", "clear_done"):
            # entries without an id are never removed: they stay in the file as they are
            gone = [(n, i) for n, i in enumerate(items) if _id(i) is not None
                    and (i.get("done") if action == "clear_done" else i["id"] == item_id)]
            if not gone:
                return _shown(items, table)
            label = "Idea deleted" if action == "delete" else f"{len(gone)} finished idea{'s' if len(gone) > 1 else ''} cleared"
            stack = store.read_strict(undo, [])[-(UNDO_KEEP - 1):]
            stack.append({"ts": time.time(), "label": label, "items": [{"at": n, "item": i} for n, i in gone]})
            store.write_whole(undo, stack)  # first: if later.json then fails, restore finds the notes still there and skips them
            ids_ = {i["id"] for _, i in gone}
            doc["notes"] = items = [i for i in items if _id(i) not in ids_]
        elif action == "restore":
            stack = store.read_strict(undo, [])
            if not stack:
                return _shown(items, table)
            if not _step_ok(stack[-1]):  # never stuck on it, never a crash: drop it and say so
                store.write_whole(undo, stack[:-1])
                raise StoreError(BAD_STEP)
            have = {_id(i) for i in items}
            for g in sorted(stack[-1]["items"], key=lambda g: g["at"]):  # ascending, so each lands at its old place
                if g["item"]["id"] not in have:
                    items.insert(min(g["at"], len(items)), g["item"])
            store.write_whole(later, doc)
            store.write_whole(undo, stack[:-1])
            return _shown(items, table)
        else:
            for i in items:
                if _id(i) is None or i["id"] != item_id:
                    continue
                if action == "move":
                    i["project"] = _to_key(project, table)
                else:
                    i["done"] = action == "done"
        store.write_whole(later, doc)
    return _shown(items, table)


# ---------- convert: later.json format 0 (full paths) -> format 1 (neutral keys) ----------
def convert_plan(items, table):
    """[(id, old project, new project, path_key back, ok)] for every note with a project."""
    rows = []
    for i in items:
        if not isinstance(i, dict) or not isinstance(i.get("project"), str) or not i["project"]:
            continue
        old = i["project"]
        new = _to_key(old, table)
        if new == old:
            rows.append((_id(i), old, new, None, True))  # General, a key already, or no absolute path: stays
            continue
        back = keys.local(new, table)
        back_key = ids.path_key(back) if back is not None else None
        rows.append((_id(i), old, new, back_key, back is not None and _same_folder(back, old)))
    return rows


def _same_folder(a, b):
    """The same folder, compared as the apps compare paths (path_key), a trailing separator ignored."""
    return ids.path_key(a).rstrip("\\/") == ids.path_key(b).rstrip("\\/")


def no_home(table):
    """The refusal when this device has no home root: every key would be a device-only local: key."""
    if keys.HOME in table:
        return ""
    return ('This device has no home root for neutral keys ("home" in device.json and ISAYA_ROOT are not set), '
            'so every path would become a device-only key. Run setup (it writes "home"), or set ISAYA_ROOT to the iSaya '
            "folder. Nothing was changed.")


def _check_converted(old_items, notes_, old_stack, new_stack, table):
    """'' when the converted notes are the old ones (same ids, order and fields) with each project back as the same folder."""
    if len(notes_) != len(old_items):
        return "the new later.json does not hold the same number of notes"
    for a, b in zip(old_items, notes_):
        if {k: v for k, v in a.items() if k != "project"} != {k: v for k, v in b.items() if k != "project"}:
            return f"note {a.get('id')} differs in more than its project"
        if isinstance(a.get("project"), str) and a["project"] != b.get("project"):
            back = _to_local(b.get("project"), table)
            if not (isinstance(back, str) and os.path.isabs(back) and os.path.isabs(a["project"]) and _same_folder(back, a["project"])):
                return f"note {a.get('id')} has another project now"
    if (old_stack is None) != (new_stack is None) or (old_stack is not None and len(old_stack) != len(new_stack)):
        return "the undo stack has another length"
    return ""


def _convert_stack(stack, table):
    out = []
    for e in stack:
        if _step_ok(e):
            e = {**e, "items": [{**g, "item": {**g["item"], "project": _to_key(g["item"].get("project", ""), table)}}
                                if isinstance(g["item"].get("project"), str) else g for g in e["items"]]}
        out.append(e)
    return out


def convert(report=False, say=print):
    """later.json format 0 (a bare list, `project` a full local path) -> format 1 (neutral keys), later-undo.json's notes too.
    Backup first (core home backups\\<time>\\ with hashes.txt), then checks every note. report=True changes nothing (no lock
    file is made). Safe to run again. Returns a summary dict; raises StoreError (nothing changed)."""
    folder = data_folder()
    later, undo, lock = folder / LATER_NAME, folder / UNDO_NAME, folder / LOCK_NAME
    table = _table()
    raw = None
    try:
        raw = later.read_bytes()
    except FileNotFoundError:
        say("Later notes: no later.json: nothing to convert.")
        return {"state": "nothing"}
    except OSError as e:
        raise StoreError(f"{later} could not be read ({e.__class__.__name__}). Nothing was changed.") from None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise StoreError(f"{later} is not valid JSON. Nothing was changed; fix or remove it by hand first.") from None
    if not isinstance(data, list):
        if _doc(data) is None:  # a newer format raises
            raise StoreError(f"{later} is not a Later inbox. Nothing was changed; fix or remove it by hand first.")
        say("Later notes: already format 1.")
        return {"state": "already"}
    refusal = no_home(table)
    rows = convert_plan(data, table)
    say(f"Later notes: {len(data)} note{'s' if len(data) != 1 else ''} in {later}, format 0 -> 1")
    for nid, old, new, back, ok in rows:
        say(f"  {'ok ' if ok else 'BAD'} {nid}: {new}   (was {old}; back: {back})")
    bad = [r for r in rows if not r[4]]
    local = sum(1 for r in rows if str(r[2]).startswith(keys.LOCAL + ":"))
    if local:
        say(f"  {local} project{'s' if local != 1 else ''} in no root: device-only keys (local:), shown only on this device.")
    if report:
        if bad:
            say(f"REFUSED: {len(bad)} project{'s' if len(bad) != 1 else ''} would not come back as the same folder (BAD above).")
        if refusal:
            say("REFUSED: " + refusal)
        return {"state": "report", "rows": rows, "bad": len(bad) + bool(refusal)}
    if refusal:
        raise StoreError(refusal)
    if bad:
        raise StoreError(f"{len(bad)} project{'s' if len(bad) != 1 else ''} would not come back as the same folder. Nothing was changed.")
    with store.locked(lock):
        old_raw, old_items = _read_exact(later)
        if old_raw is None or old_raw != raw:
            raise StoreError("later.json changed while the conversion started. Nothing was changed; run migrate again.")
        _note_ids(old_items, later)
        undo_raw, old_stack = _read_exact(undo)
        files = {"later.json": old_raw}
        sources = {"later.json": later}
        if undo_raw is not None:
            files["later-undo.json"] = undo_raw
            sources["later-undo.json"] = undo
        backup = _backup(files, folder, folder, time.strftime("%Y%m%d-%H%M%S"))
        hashes = {name: _sha(b) for name, b in files.items()}
        say(f"Backup: {backup} ({len(files)} file{'s' if len(files) > 1 else ''} and hashes.txt)")
        new_items = [{**i, "project": _to_key(i["project"], table)} if isinstance(i.get("project"), str) else i for i in old_items]
        new_stack = _convert_stack(old_stack, table) if old_stack is not None else None
        why = _check_converted(old_items, new_items, old_stack, new_stack, table)  # before anything is written
        if why:
            raise StoreError(f"check failed before writing: {why}. Nothing was changed.")
        if new_stack is not None:
            store.write_whole(undo, new_stack)
        store.write_whole(later, {"v": FORMAT, "notes": new_items})
        got = store.read_lenient(later, None)  # the same check on what is on disk now
        doc = _doc(got) if isinstance(got, dict) else None
        why = "the new later.json cannot be read back" if doc is None else _check_converted(
            old_items, doc["notes"], old_stack, store.read_lenient(undo, None) if new_stack is not None else None, table)
        if not why:
            why = next((f"the backup of {n} differs" for n in sources if _sha(backup.joinpath(n).read_bytes()) != hashes[n]), "")
        if why:
            lost = store._put_back(later, old_raw) + store._put_back(undo, undo_raw)
            raise StoreError(f"check failed: {why}. The old files were put back as they were.{lost}")
        say(f"Checked: {len(old_items)} notes (ids, order, text, done flags, projects back as the same folder) and the backup.")
    return {"state": "converted", "notes": len(old_items), "backup": str(backup)}


# ---------- migrate: the Terminal's data folder -> the shared data folder ----------
def _read_exact(p):
    """(bytes, list) of a file that must be a JSON list, or (None, None) when missing. Anything else: StoreError.
    Unlike store.read_strict, a broken file is never moved aside: migrate refuses instead."""
    try:
        raw = p.read_bytes()
    except FileNotFoundError:
        return None, None
    except OSError as e:
        raise StoreError(f"{p} could not be read ({e.__class__.__name__}). Nothing was moved.") from None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise StoreError(f"{p} is not valid JSON. Nothing was moved; fix or remove it by hand first.") from None
    if not isinstance(data, list):
        raise StoreError(f"{p} does not hold a list. Nothing was moved; fix or remove it by hand first.")
    return raw, data


def _note_ids(items, p):
    ids = []
    for i in items:
        if not (isinstance(i, dict) and isinstance(i.get("id"), str) and i["id"]):
            raise StoreError(f"{p} holds an entry without an id. Nothing was moved; fix it by hand first.")
        ids.append(i["id"])
    if len(set(ids)) != len(ids):
        raise StoreError(f"{p} holds the same id twice. Nothing was moved; fix it by hand first.")
    return ids


def _undo_key(entry, p):
    """An undo step's id: its time and the ids of the notes it holds."""
    try:
        return json.dumps([entry["ts"], [g["item"]["id"] for g in entry["items"]]])
    except (KeyError, TypeError):
        raise StoreError(f"{p} holds an undo step of an unknown shape. Nothing was moved; fix it by hand first.") from None


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _free(p):
    """p, or p with -1, -2 ... added, whichever does not exist yet."""
    if not os.path.lexists(p):
        return p
    for n in range(1, 1000):
        q = p.with_name(f"{p.name}-{n}")
        if not os.path.lexists(q):
            return q
    raise StoreError(f"There is no free name for {p}. Nothing more was changed.")


def _backup(files, new_dir, old_dir, stamp):
    """Copies of the files (name -> bytes) plus hashes.txt in <core_home>\\backups\\<stamp>. Returns the folder."""
    try:
        home = places.core_home()
    except places.PlacesError as e:
        raise StoreError(f"No folder for the backup: {e}. Nothing was moved.") from None
    folder = _free(home / "backups" / stamp)
    for d in (new_dir, old_dir):
        if places.is_inside(folder, d):
            raise StoreError(f"The backup folder {folder} would lie inside a data folder ({d}). Nothing was moved.")
    try:
        folder.mkdir(parents=True)
        lines = []
        for name, raw in files.items():
            (folder / name).write_bytes(raw)
            lines.append(f"{_sha(raw)}  {name}")
        (folder / "hashes.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        for name, raw in files.items():
            if _sha((folder / name).read_bytes()) != _sha(raw):
                raise StoreError(f"The backup copy of {name} differs from the original. Nothing was moved.")
    except OSError as e:
        raise StoreError(f"The backup in {folder} could not be written ({e.__class__.__name__}). Nothing was moved.") from None
    return folder


def _read_target(p):
    """(bytes, notes, doc) of the shared later.json: format 0 (a list; doc None) or format 1 (doc the whole object), or
    (None, None, None) when missing. Anything else: StoreError (never moved aside)."""
    try:
        raw = p.read_bytes()
    except FileNotFoundError:
        return None, None, None
    except OSError as e:
        raise StoreError(f"{p} could not be read ({e.__class__.__name__}). Nothing was moved.") from None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise StoreError(f"{p} is not valid JSON. Nothing was moved; fix or remove it by hand first.") from None
    if isinstance(data, list):
        return raw, data, None
    doc = _doc(data)  # a newer format raises
    if doc is None:
        raise StoreError(f"{p} is not a Later inbox. Nothing was moved; fix or remove it by hand first.")
    return raw, doc["notes"], doc


def _verify(new_later, new_undo, old_items, expected, copied, want_undo, sources, hashes):
    """Raises StoreError naming the first check that fails. Reads the new files again from disk."""
    _, got, _ = _read_target(new_later)
    if got is None:
        raise StoreError("check failed: the new later.json is missing")
    got_ids = _note_ids(got, new_later)
    by_id = {i["id"]: i for i in got}
    for i in old_items:
        if i["id"] not in by_id:
            raise StoreError(f"check failed: note {i['id']} is missing in the new later.json")
    if len(got_ids) != len(expected) or set(got_ids) != expected:
        raise StoreError(f"check failed: {len(got_ids)} notes in the new later.json, {len(expected)} expected")
    for i in old_items:
        if i["id"] in copied and by_id[i["id"]] != i:
            raise StoreError(f"check failed: note {i['id']} (done flag or text) differs from the old one")
    _, got_undo = _read_exact(new_undo)
    if (got_undo or []) != want_undo:
        raise StoreError("check failed: the undo stack in the new later-undo.json is not the expected one")
    for name, p in sources.items():
        try:
            now = _sha(p.read_bytes())
        except OSError as e:
            raise StoreError(f"check failed: {p} could not be read again ({e.__class__.__name__})") from None
        if now != hashes[name]:
            raise StoreError(f"check failed: {p} changed during the move (its bytes differ from the backup)")


def migrate(say=print):
    """Moves later.json and later-undo.json from the Terminal's data folder into the shared data folder.
    Safe to run again. Returns a summary dict; raises StoreError (nothing moved, or old files left in place)."""
    new_dir = data_folder()
    old_dir = old_folder()
    if old_dir is None:
        say("No old Terminal data folder: nothing to move.")
        return {"state": "nothing"}
    old_dir = Path(old_dir)
    if _same(old_dir, new_dir):
        say(f"The old and the new place are the same folder ({new_dir}): nothing to move.")
        return {"state": "same"}
    say(f"Old place: {old_dir}")
    say(f"New place: {new_dir}")
    old_later, old_undo = old_dir / LATER_NAME, old_dir / UNDO_NAME
    new_later, new_undo = new_dir / LATER_NAME, new_dir / UNDO_NAME
    date = time.strftime("%Y%m%d")
    if old_later.is_dir():
        say("Already moved: the old place holds the tripwire folder later.json.")
        return {"state": "already"}
    if not old_later.exists():
        if any(old_dir.glob(f"{LATER_NAME}.moved-*")):  # stopped between the rename and the tripwire folder
            try:
                old_later.mkdir()
            except OSError as e:
                raise StoreError(f"The tripwire folder {old_later} could not be made ({e.__class__.__name__}).") from None
            say("Already moved; the missing tripwire folder later.json was made at the old place.")
            return {"state": "already"}
        say("No later.json at the old place: nothing to move.")
        return {"state": "nothing"}

    locks = sorted([old_dir / LOCK_NAME, new_dir / LOCK_NAME], key=places._key)  # fixed order: two runs never deadlock
    with store.locked(locks[0]), store.locked(locks[1]):
        say("Locked both places.")
        old_raw, old_items = _read_exact(old_later)
        if old_raw is None:
            raise StoreError(f"{old_later} went away while the move started. Nothing was moved; run migrate again.")
        old_undo_raw, old_stack = _read_exact(old_undo)
        new_raw, new_items, new_doc = _read_target(new_later)
        new_undo_raw, new_stack = _read_exact(new_undo)
        if new_doc is not None:  # the shared inbox is format 1 already (e.g. from another device): the old notes join as format 1
            table = _table()
            refusal = no_home(table)
            if refusal:
                raise StoreError(refusal)
            old_items = [{**i, "project": _to_key(i["project"], table)} if isinstance(i, dict) and isinstance(i.get("project"), str) else i
                         for i in old_items]
            old_stack = _convert_stack(old_stack, table) if old_stack is not None else None
        old_ids = _note_ids(old_items, old_later)
        new_ids = _note_ids(new_items or [], new_later)
        old_keys = [_undo_key(e, old_undo) for e in (old_stack or [])]
        new_keys = [_undo_key(e, new_undo) for e in (new_stack or [])]

        files = {"old-later.json": old_raw}
        sources = {"old-later.json": old_later}
        for name, raw, p in (("old-later-undo.json", old_undo_raw, old_undo), ("new-later.json", new_raw, new_later),
                             ("new-later-undo.json", new_undo_raw, new_undo)):
            if raw is not None:
                files[name] = raw
                sources[name] = p
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = _backup(files, new_dir, old_dir, stamp)
        hashes = {name: _sha(raw) for name, raw in files.items()}
        say(f"Backup: {backup} ({len(files)} file{'s' if len(files) > 1 else ''} and hashes.txt)")

        have = set(new_ids)
        kept = [i for i in old_ids if i in have]
        copied = [i for i in old_items if i["id"] not in have]
        merged = list(new_items or []) + copied
        have_keys = set(new_keys)
        stack = list(new_stack or []) + [e for e, k in zip(old_stack or [], old_keys) if k not in have_keys]
        stack = stack[-UNDO_KEEP:]
        if new_undo_raw is None and not stack:
            pass  # no undo file on either side: none is made
        elif stack != (new_stack or []) or new_undo_raw is None:
            store.write_whole(new_undo, stack)  # first, like later_change
        if new_raw is None or merged != new_items:
            store.write_whole(new_later, {**new_doc, "notes": merged} if new_doc is not None else merged)
        say(f"Copied {len(copied)} note{'s' if len(copied) != 1 else ''}"
            + (f"; {len(kept)} already in the new place, kept as they were: {', '.join(kept)}" if kept else "") + ".")

        olds = {name: p for name, p in sources.items() if name.startswith("old-")}  # the new files were just rewritten
        _verify(new_later, new_undo, old_items, set(new_ids) | set(old_ids), {i["id"] for i in copied}, stack,
                olds, hashes)
        say("Checked: ids, count, done flags, undo stack and bytes.")

        try:
            if old_undo.is_file():
                os.rename(old_undo, _free(old_dir / f"{UNDO_NAME}.moved-{date}"))
            moved = _free(old_dir / f"{LATER_NAME}.moved-{date}")
            os.rename(old_later, moved)
            old_later.mkdir()
        except OSError as e:
            raise StoreError(f"The notes were copied and checked, but the tripwire at the old place could not be set "
                             f"({e.__class__.__name__}). Run migrate again.") from None
        say(f"Tripwire: {moved.name} and a folder later.json at the old place.")
    summary = {"state": "moved", "notes": len(merged), "copied": len(copied), "kept": kept, "undo": len(stack),
               "backup": str(backup)}
    say(f"Done: {len(merged)} notes and {len(stack)} undo step{'s' if len(stack) != 1 else ''} in {new_dir}. "
        f"Backup: {backup}")
    return summary


def _main(argv):
    if len(argv) >= 2 and argv[0] == "add":
        try:
            item = later_add(argv[1], argv[2] if len(argv) > 2 else os.getcwd())
        except StoreError as e:
            print("Not parked:", e)
            return 1
        print("Parked in Later:" if item else "Nothing to park (empty text).", item["text"] if item else "")
        return 0
    if argv == ["migrate"]:
        try:
            migrate()
        except StoreError as e:
            print("Not moved:", e)
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
