"""Saved queries: `queries.json` in the data folder, `{<source id>: [{id, name, sql, created, updated}]}`.

The file is always written whole, through a temporary file and `os.replace`, under a lock (with two servers on one data folder
the last writer wins). The data never goes into the database a query runs on.

A file that is not a JSON object is kept aside as `queries.broken-<time>.json` and the store starts empty: the user's text is
never overwritten. A file that cannot be read right now (locked, no rights) is not "empty": the change fails with a clear
answer and the file is left as it is. Items of other sources are written back as they were found, and so is an item of this
source that fails the shape check (never shown, never deleted); a valid item keeps keys of its own when it is updated.
"""
import json
import os
import re
import secrets
import threading
import time

FILE = "queries.json"
MAX_NAME = 80
MAX_SQL = 100_000
MAX_PER_SOURCE = 200
ITEM_ID = re.compile(r"[0-9a-f]{16}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class QueriesError(Exception):
    """A refusal with a sentence for the user: `status` is the HTTP code, `error` the short word. Never holds a path."""

    def __init__(self, status, error, reason):
        super().__init__(error)
        self.status, self.error, self.reason = status, error, reason


def _unavailable():
    return QueriesError(503, "store_unavailable", "The saved queries cannot be read or written right now. Nothing was changed.")


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _item(raw):
    """A stored item if it has the right shape, else None."""
    if not isinstance(raw, dict):
        return None
    ok = (isinstance(raw.get("id"), str) and ITEM_ID.fullmatch(raw["id"]) and isinstance(raw.get("name"), str) and raw["name"]
          and isinstance(raw.get("sql"), str) and raw["sql"] and _number(raw.get("created")) and _number(raw.get("updated")))
    return {k: raw[k] for k in ("id", "name", "sql", "created", "updated")} if ok else None


def check_name(name):
    if not isinstance(name, str):
        raise QueriesError(400, "bad_request", "A name is text.")
    name = name.strip()
    if not 1 <= len(name) <= MAX_NAME or CONTROL.search(name):
        raise QueriesError(400, "bad_request", f"A name is 1 to {MAX_NAME} characters on one line.")
    return name


def check_sql(sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > MAX_SQL:
        raise QueriesError(400, "bad_request", f"A query is text of 1 to {MAX_SQL:,} characters.")
    return sql


def check_id(item_id):
    if not isinstance(item_id, str) or not ITEM_ID.fullmatch(item_id):
        raise QueriesError(400, "bad_request", "The id of a saved query is 16 hex characters.")
    return item_id


class Queries:
    def __init__(self, home):
        self.file = home / FILE
        self._lock = threading.Lock()

    def _load(self):
        """The whole stored object. {} when there is no file or it was broken (then kept aside). Raises QueriesError when the
        file exists but cannot be read, or a broken one cannot be set aside (the next write would overwrite it)."""
        try:
            text = self.file.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except UnicodeDecodeError:
            text = ""
        except OSError:
            raise _unavailable() from None
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict) and all(isinstance(v, list) for v in data.values()):
            return data
        aside = self.file.with_name(f"queries.broken-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}.json")
        try:
            os.replace(self.file, aside)
        except OSError:
            raise _unavailable() from None
        return {}

    def _write(self, data):
        from isaya_core.store import StoreError, write_whole  # here, not at the top: run.py imports this module before the core is loaded
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            write_whole(self.file, data)  # the core's atomic write: fsync, a temp name per thread, retries on Windows locks
        except (OSError, StoreError):
            raise _unavailable() from None

    @staticmethod
    def _items(data, source_id):
        return [i for i in map(_item, data.get(source_id, [])) if i]

    def listing(self, source_id):
        """[{id, name, sql, updated}], the most recently saved first."""
        with self._lock:
            items = self._items(self._load(), source_id)
        items.sort(key=lambda i: i["updated"], reverse=True)
        return [{"id": i["id"], "name": i["name"], "sql": i["sql"], "updated": i["updated"]} for i in items]

    def save(self, source_id, name, sql, item_id=None, now=None):
        """No id: a new item. An id of an item: rename or update it. An id nothing has: recreate it with that id (undo)."""
        name, sql = check_name(name), check_sql(sql)
        if item_id is not None:
            check_id(item_id)
        now = round(time.time() if now is None else now, 3)
        with self._lock:
            data = self._load()
            stored = data.get(source_id, [])  # the raw list: changed in place, so nothing else in it moves or is lost
            valid = [raw for raw in stored if _item(raw)]
            found = next((raw for raw in valid if raw["id"] == item_id), None) if item_id else None
            if found:
                found.update(name=name, sql=sql, updated=now)  # keys of its own stay
                made = found
            else:
                if len(valid) >= MAX_PER_SOURCE:
                    raise QueriesError(400, "too_many", f"At most {MAX_PER_SOURCE} saved queries per database. Delete one first.")
                made = {"id": item_id or secrets.token_hex(8), "name": name, "sql": sql, "created": now, "updated": now}
                stored.append(made)
            data[source_id] = stored
            self._write(data)
        return {"id": made["id"], "name": made["name"], "sql": made["sql"], "updated": made["updated"]}

    def delete(self, source_id, item_id):
        """Removes the valid item with that id; an item that fails the shape check is never shown, so never deleted."""
        check_id(item_id)
        with self._lock:
            data = self._load()
            stored = data.get(source_id, [])
            rest = [raw for raw in stored if not (_item(raw) and raw["id"] == item_id)]
            if len(rest) != len(stored):
                data[source_id] = rest
                self._write(data)
