"""The SQLite adapter: one SQLite file as a read-only `Source` (decisions 0001 and 0002).

Every method opens its own connection with the read-only recipe (`sqlite_access.reading`),
runs its bounded queries in one snapshot, reads every row and closes before it returns. The
object holds a path, never a connection. Table and column names come only from the file's
own listing (exact match) and are quoted; every value is bound.

Case-insensitive `contains`, `starts` and search use LIKE, which folds ASCII letters only:
"É" does not match "é" here, while the fake adapter (str.lower) folds all of Unicode.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass

from isaya_db.adapters import register
from isaya_db.adapters import sqlite_access as access
from isaya_db.adapters import sqlite_query as query
from isaya_db.source import (
    MAX_LIMIT, MAX_QUERY_LIMIT, NO_SUCH_COLUMN, NO_SUCH_TABLE, STAT_PARTS, Column, ColumnStats, Count, Direction, Filter, ForeignKey, Index, Op,
    Page, Sort, Source, SourceError, Table, TableId,
)

SCHEMA = "main"
OFFSET_CAP = 200_000      # offset paging (no usable key) stops here
LIST_LIMIT = 100_000      # LIMIT on catalogue and pragma queries
ROWID_NAMES = ("rowid", "_rowid_", "oid")
# Shadow tables of the virtual table modules SQLite ships: fts5, fts3/fts4, rtree.
SHADOW_SUFFIXES = ("data", "idx", "content", "docsize", "config", "segments", "segdir", "stat",
                   "node", "rowid", "parent")
_VIRTUAL = re.compile(r"\s*CREATE\s+VIRTUAL\s+TABLE\b", re.IGNORECASE)
_LIKE_ESCAPE = " ESCAPE '\\'"
_OPS = {Op.EQ: "=", Op.NE: "<>", Op.LT: "<", Op.GT: ">"}
_VALUE_TYPES = (int, float, str)
TOP_N = 5                 # most common values in column_stats

q = Source.quote_ident


def _bad(message: str) -> SourceError:
    return SourceError("bad_request", message)


def _is_text(declared: str) -> bool:
    t = (declared or "").upper()
    return "TEXT" in t or "CHAR" in t


def _is_blob(declared: str) -> bool:
    return "BLOB" in (declared or "").upper()


def _like(value: str, contains: bool) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return ("%" if contains else "") + escaped + "%"


@dataclass(frozen=True)
class _Meta:
    """One table as this call sees it."""

    name: str
    kind: str
    columns: tuple        # Column, hidden ones included
    visible: tuple        # names a page shows (hidden virtual-table columns left out)
    pk: tuple
    rowid: str | None     # a name that reaches the rowid, when it is not the PK itself
    alias: bool           # the PK is one INTEGER column: the rowid itself

    @property
    def key(self) -> tuple:
        """The row key: the PK, else the rowid, else all visible columns. A rowid table's
        non-INTEGER primary key may hold several NULLs (an old SQLite quirk), so it is not
        always unique: then the rowid follows the PK, for row lookups and as the last
        tie-breaker of a page's order."""
        if self.pk:
            return self.pk + ((self.rowid,) if self.rowid else ())
        return (self.rowid,) if self.rowid else self.visible

    @property
    def keyset(self) -> bool:
        return bool(self.pk or self.rowid)

    @property
    def shown(self) -> tuple:
        """The columns of a page: a key column that is not a real column (the rowid) first,
        so every row carries its whole key, then the visible ones."""
        return tuple(k for k in self.key if k not in self.visible) + self.visible

    @property
    def ref(self) -> str:
        return f"{SCHEMA}.{q(self.name)}"


# --- column statistics -------------------------------------------------------------------

def _stat_parts(meta: _Meta, column: str, blob: bool) -> list[tuple[str, tuple, str]]:
    """The queries of `column_stats` in the order they run: (part, fields, sql). Every one
    steps through the rows (none is a plain table `count(*)`, the one b-tree count step the
    deadline cannot stop), so the deadline stops each of them. The sort of a GROUP BY runs in
    sorter-sized pieces the deadline cannot see into: measured on 3 million rows, at most about
    50 ms between two deadline checks (about 25 ms past the limit in a sweep). A blob column
    gets the counts only."""
    c, ref = q(column), meta.ref
    parts = [("counts", ("filled", "nulls") + (() if blob else ("avg",)),
              f"SELECT count({c}), coalesce(sum({c} IS NULL), 0), avg({c}), "
              f"coalesce(sum(typeof({c}) IN ('text', 'blob')), 0) FROM {ref}")]
    if not blob:
        parts.append(("range", ("min", "max"), f"SELECT min({c}), max({c}) FROM {ref}"))
    # GROUP BY sorts; count(DISTINCT) fills a b-tree row by row, about 15 times slower
    parts.append(("distinct", ("distinct",), f"SELECT count(*) FROM (SELECT 1 FROM {ref} "
                                             f"WHERE {c} IS NOT NULL GROUP BY {c})"))
    if not blob:  # by position: a column named "n" must not meet the count's name
        parts.append(("top", ("top",),
                      f"SELECT {c}, count(*) FROM {ref} WHERE {c} IS NOT NULL "
                      f"GROUP BY {c} ORDER BY 2 DESC, 1 ASC LIMIT {TOP_N}"))
    return parts


def _stat_values(part: str, rows: list) -> dict:
    if part == "counts":
        filled, nulls, avg, not_numbers = rows[0]
        return {"filled": filled, "nulls": nulls,
                "avg": float(avg) if filled and not not_numbers and avg is not None else None}
    if part == "range":
        return {"min": rows[0][0], "max": rows[0][1]}
    if part == "distinct":
        return {"distinct": rows[0][0]}
    return {"top": tuple((v, n) for v, n in rows)}


# --- cursors -----------------------------------------------------------------------------

def _enc(v):
    return {"b": base64.b64encode(v).decode("ascii")} if isinstance(v, bytes) else v


def _dec(v):
    if isinstance(v, dict) and set(v) == {"b"} and isinstance(v["b"], str):
        return base64.b64decode(v["b"].encode("ascii"), validate=True)
    if v is None or isinstance(v, _VALUE_TYPES):
        return v
    raise ValueError("bad cursor value")


def _fingerprint(*parts) -> str:
    raw = json.dumps(parts, default=repr, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()[:12]


def _encode_cursor(fp: str, values=None, offset=None) -> str:
    body = {"h": fp, "v": [_enc(v) for v in values]} if values is not None else {"h": fp, "o": offset}
    return base64.urlsafe_b64encode(json.dumps(body).encode("utf-8")).decode("ascii")


def _decode_cursor(cursor, fp: str, width: int | None):
    """Values after which the page starts (keyset), or the offset (width None)."""
    if not isinstance(cursor, str):
        raise _bad("bad cursor")
    try:
        body = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        if not isinstance(body, dict) or body.get("h") != fp:
            raise ValueError("cursor of another query")
        if width is None:
            off = body["o"]
            if not isinstance(off, int) or isinstance(off, bool) or off < 0:
                raise ValueError("bad offset")
            return off
        values = body["v"]
        if not isinstance(values, list) or len(values) != width:
            raise ValueError("bad width")
        return [_dec(v) for v in values]
    except (ValueError, UnicodeError, KeyError, TypeError):
        raise _bad("bad cursor") from None


def _after(order: list, values: list) -> tuple[str, list]:
    """WHERE part for "rows after `values`" in `order`. Ascending puts NULL first,
    descending puts NULL last, as SQLite's ORDER BY does."""
    terms, params = [], []
    for i, (col, desc) in enumerate(order):
        v, c = values[i], q(col)
        if v is None:
            if desc:
                continue  # in descending order nothing comes after NULL
            cond, cp = f"{c} IS NOT NULL", []
        elif desc:
            cond, cp = f"({c} < ? OR {c} IS NULL)", [v]
        else:
            cond, cp = f"{c} > ?", [v]
        same = [f"{q(o)} IS ?" for o, _ in order[:i]]
        terms.append("(" + " AND ".join(same + [cond]) + ")")
        params += list(values[:i]) + cp
    return ("(" + " OR ".join(terms) + ")" if terms else "0"), params


class SqliteSource(Source):
    """A SQLite file, read strictly read-only. `deadline` is the per-call time limit."""

    capabilities = frozenset({"fk_introspection", "change_token", "query"})

    def __init__(self, locator: str):
        self._path, self._uri = access.prepare(locator)
        access.check_header(self._path)
        self._closed = False
        self.deadline = access.READ_DEADLINE_S

    # --- plumbing ----------------------------------------------------------------------
    def _check_open(self) -> None:
        if self._closed:
            raise SourceError("gone", access.MESSAGES["closed"])

    def _read(self, seconds: float | None = None, snapshot: bool = True):
        self._check_open()
        return access.reading(self._path, self._uri,
                              self.deadline if seconds is None else seconds, snapshot)

    @staticmethod
    def _catalog(con) -> dict:
        """name -> kind, in the file's own order."""
        rows = con.execute(
            "SELECT type, name, rootpage, sql FROM main.sqlite_master "
            "WHERE type IN ('table', 'view') LIMIT ?", (LIST_LIMIT,)).fetchall()
        virtual = [n for t, n, root, sql in rows
                   if t == "table" and not root and _VIRTUAL.match(sql or "")]
        shadows = {f"{v}_{s}".lower() for v in virtual for s in SHADOW_SUFFIXES}
        out = {}
        for kind, name, _root, _sql in rows:
            if kind != "view":
                low = name.lower()
                kind = ("system" if low.startswith("sqlite_") else "virtual" if name in virtual
                        else "shadow" if low in shadows else "table")
            out[name] = kind
        return out

    @staticmethod
    def _check_id(t) -> None:
        if not isinstance(t, TableId):
            raise _bad("table id must be a TableId")
        if t.schema != SCHEMA:
            raise _bad(NO_SUCH_TABLE)

    def _kind(self, con, t: TableId, catalog: dict | None = None) -> str:
        self._check_id(t)
        kind = (catalog if catalog is not None else self._catalog(con)).get(t.name)
        if kind is None:
            raise _bad(NO_SUCH_TABLE)
        return kind

    @staticmethod
    def _columns(con, name: str) -> list[Column]:
        out = []
        for cname, ctype, notnull, default, pk, hidden in con.execute(
                'SELECT name, type, "notnull", dflt_value, pk, hidden '
                "FROM pragma_table_xinfo(?, 'main') LIMIT ?", (name, LIST_LIMIT)):
            out.append(Column(cname, ctype or "", not notnull, default, pk,
                              hidden == 1, hidden in (2, 3)))
        return out

    def _meta(self, con, t: TableId, catalog: dict | None = None) -> _Meta:
        kind = self._kind(con, t, catalog)
        cols = self._columns(con, t.name)
        pk = tuple(c.name for c in sorted((c for c in cols if c.pk), key=lambda c: c.pk))
        visible = tuple(c.name for c in cols if not c.hidden)
        rowid = None
        alias = len(pk) == 1 and next(c for c in cols if c.name == pk[0]).type.upper() == "INTEGER"
        if kind != "view" and not alias:
            taken = {c.name.lower() for c in cols}
            for cand in ROWID_NAMES:
                if cand in taken:
                    continue  # a real column shadows this name
                # WITHOUT ROWID tables (and some virtual tables) have no rowid. The name stays
                # bare: a double-quoted name that matches nothing becomes a string literal.
                try:
                    con.execute(f"SELECT {cand} FROM {SCHEMA}.{q(t.name)} LIMIT 0").fetchall()
                    rowid = cand
                except sqlite3.OperationalError as e:
                    if access.errname(e) != "SQLITE_ERROR":
                        raise
                break
        return _Meta(t.name, kind, tuple(cols), visible, pk, rowid, alias)

    @staticmethod
    def _column(meta: _Meta, name) -> str:
        if not isinstance(name, str) or name not in meta.visible:
            raise _bad(NO_SUCH_COLUMN)
        return name

    # --- listing -----------------------------------------------------------------------
    def list_schemas(self) -> list[str]:
        self._check_open()
        return [SCHEMA]

    def list_tables(self, schema: str) -> list[Table]:
        if schema != SCHEMA:
            self._check_open()
            raise _bad("There is no such schema.")
        with self._read() as con:
            catalog = self._catalog(con)
        return [Table(TableId(SCHEMA, name), kind) for name, kind in catalog.items()]

    def columns(self, t: TableId) -> list[Column]:
        with self._read() as con:
            self._kind(con, t)
            return self._columns(con, t.name)

    def primary_key(self, t: TableId) -> tuple:
        with self._read() as con:
            return self._meta(con, t).pk

    def row_key(self, t: TableId) -> tuple:
        with self._read() as con:
            return self._meta(con, t).key

    def _fks_of(self, con, name: str, catalog: dict, rows=None, cols=None) -> list[ForeignKey]:
        """Outgoing FKs of `name`, composite ones grouped by id. `rows` are its
        (id, seq, table, from, to) rows when already read; `cols` caches column reads by name."""
        if rows is None:
            rows = con.execute(
                'SELECT id, seq, "table", "from", "to" FROM pragma_foreign_key_list(?, \'main\') '
                "LIMIT ?", (name, LIST_LIMIT)).fetchall()
        groups: dict[int, list] = {}
        for fid, seq, ref, frm, to in rows:
            groups.setdefault(fid, []).append((seq, ref, frm, to))
        if not groups:
            return []
        cols = {} if cols is None else cols

        def columns(table):
            if table not in cols:
                cols[table] = self._columns(con, table)
            return cols[table]

        by_lower = {n.lower(): n for n in catalog}
        own = {c.name.lower(): c.name for c in columns(name)}
        out = []
        for fid, parts in sorted(groups.items()):
            parts.sort()
            ref = by_lower.get(parts[0][1].lower(), parts[0][1])
            frm = tuple(own.get(p[2].lower(), p[2]) for p in parts)
            if any(p[3] is None for p in parts):  # target columns omitted: the target's PK
                to = tuple(c.name for c in sorted(
                    (c for c in columns(ref) if c.pk), key=lambda c: c.pk))
            else:
                theirs = {c.name.lower(): c.name for c in columns(ref)}
                to = tuple(theirs.get(p[3].lower(), p[3]) for p in parts)
            out.append(ForeignKey(f"{name}#{fid}", TableId(SCHEMA, name), frm,
                                  TableId(SCHEMA, ref), to))
        return out

    def foreign_keys(self, t: TableId) -> list[ForeignKey]:
        with self._read() as con:
            catalog = self._catalog(con)
            kind = self._kind(con, t, catalog)
            return self._fks_of(con, t.name, catalog) if kind != "view" else []

    def referenced_by(self, t: TableId) -> list[ForeignKey]:
        """One query reads the FK rows of every table; only the tables that point at `t`
        get their columns read. Virtual tables (rootpage 0) are left out, as their module
        may be missing."""
        with self._read() as con:
            catalog = self._catalog(con)
            self._kind(con, t, catalog)
            rows: dict[str, list] = {}
            for name, *row in con.execute(
                    'SELECT m.name, f.id, f.seq, f."table", f."from", f."to" '
                    "FROM main.sqlite_master AS m, pragma_foreign_key_list(m.name, 'main') AS f "
                    "WHERE m.type = 'table' AND m.rootpage <> 0 LIMIT ?", (LIST_LIMIT,)):
                rows.setdefault(name, []).append(row)
            by_lower = {n.lower(): n for n in catalog}
            target = t.name
            out, cols = [], {}
            for name, kind in catalog.items():
                mine = rows.get(name)
                if kind not in ("table", "system", "shadow") or not mine:
                    continue
                if not any(by_lower.get(r[2].lower(), r[2]) == target for r in mine):
                    continue
                out += [f for f in self._fks_of(con, name, catalog, mine, cols) if f.ref_table == t]
            return out

    def indexes(self, t: TableId) -> list[Index]:
        with self._read() as con:
            self._kind(con, t)
            out = []
            for name, unique, partial in con.execute(
                    "SELECT name, \"unique\", partial FROM pragma_index_list(?, 'main') LIMIT ?",
                    (t.name, LIST_LIMIT)).fetchall():
                cols = con.execute(
                    "SELECT name FROM pragma_index_info(?, 'main') ORDER BY seqno LIMIT ?",
                    (name, LIST_LIMIT)).fetchall()
                # name is NULL for an expression (or the rowid) in the index
                out.append(Index(name, tuple(c[0] for c in cols), bool(unique), bool(partial)))
            return out

    # --- counting ----------------------------------------------------------------------
    @staticmethod
    def _count_sql(meta: _Meta) -> str:
        """A table count the deadline can stop. A plain COUNT(*) runs as one b-tree count
        step (the `Count` opcode) that the progress handler never sees, holding the read lock
        for as long as it takes. The LIMIT keeps SQLite from flattening the subquery back
        into that step, so the rows are stepped through and the deadline applies."""
        return f"SELECT count(*) FROM (SELECT 1 FROM {meta.ref} LIMIT -1)"

    def row_count(self, t: TableId, time_limit: float, filters=(), search=None) -> Count:
        """Exact count, or an estimate (exact=False) when `time_limit` seconds run out.

        Tables: counted row by row (`_count_sql`), so the deadline stops the count. When it
        does, the estimate is sqlite_stat1's row count, else max(rowid) (too high after
        deletes), else 0. Views and virtual tables, and any count with filters or a search:
        rows are counted one batch at a time; when the limit runs out, the rows counted so
        far are returned (a lower bound), never the whole table's estimate.
        """
        if isinstance(time_limit, bool) or not isinstance(time_limit, (int, float)):
            raise _bad("time_limit must be a number of seconds")
        filters = list(filters or [])
        with self._read() as con:
            meta = self._meta(con, t)
            clauses, params = self._where(meta, filters, search)
            access.set_deadline(con, min(time_limit, self.deadline))  # never past the read deadline (0002 rule 2)
            if clauses or meta.kind in ("view", "virtual"):
                n = 0
                where = " WHERE " + " AND ".join(clauses) if clauses else ""
                try:
                    cur = con.execute(f"SELECT 1 FROM {meta.ref}{where}", params)
                    while batch := cur.fetchmany(10_000):
                        n += len(batch)
                except sqlite3.OperationalError as e:
                    if access.errname(e) != "SQLITE_INTERRUPT":
                        raise
                    return Count(n, False)
                return Count(n, True)
            try:
                return Count(con.execute(self._count_sql(meta)).fetchone()[0], True)
            except sqlite3.OperationalError as e:
                if access.errname(e) != "SQLITE_INTERRUPT":
                    raise
        return Count(self._estimate(meta), False)

    def _estimate(self, meta: _Meta) -> int:
        """A fresh connection: the counting one is past its deadline."""
        with self._read() as con:
            if "sqlite_stat1" in self._catalog(con):
                row = con.execute("SELECT stat FROM main.sqlite_stat1 WHERE tbl = ? LIMIT 1",
                                  (meta.name,)).fetchone()
                head = (row[0] or "").split(" ")[0] if row else ""
                if head.isdigit():
                    return int(head)
            rowid = meta.rowid or (meta.pk[0] if meta.alias else None)
            if rowid:
                return con.execute(f"SELECT max({q(rowid)}) FROM {meta.ref}").fetchone()[0] or 0
        return 0

    # --- reading rows ------------------------------------------------------------------
    def _where(self, meta: _Meta, filters, search) -> tuple[list, list]:
        clauses, params = [], []
        for f in filters:
            if not isinstance(f, Filter):
                raise _bad("filters must be Filter values")
            c = q(self._column(meta, f.column))
            if f.op is Op.IS_NULL:
                clauses.append(f"{c} IS NULL")
                continue
            if f.op is Op.NOT_NULL:
                clauses.append(f"{c} IS NOT NULL")
                continue
            v = f.value
            if v is None:
                raise _bad(f"filter {f.op.value} needs a value")
            if isinstance(v, bool):
                v = int(v)
            if not isinstance(v, _VALUE_TYPES):
                raise _bad(f"filter {f.op.value} needs a text or number value")
            if f.op in (Op.CONTAINS, Op.STARTS):
                clauses.append(f"{c} LIKE ?{_LIKE_ESCAPE}")
                params.append(_like(str(v), f.op is Op.CONTAINS))
            else:
                clauses.append(f"{c} {_OPS[f.op]} ?")
                params.append(v)
        if search is not None and not isinstance(search, str):
            raise _bad("search must be text")
        if search:
            # text columns, and columns with no declared type (scripts and views make them): those hold anything, so they go through CAST
            text = [f"{q(c.name)} LIKE ?{_LIKE_ESCAPE}" if _is_text(c.type) else f"CAST({q(c.name)} AS TEXT) LIKE ?{_LIKE_ESCAPE}"
                    for c in meta.columns if not c.hidden and (_is_text(c.type) or not (c.type or "").strip())]
            if text:
                clauses.append("(" + " OR ".join(text) + ")")
                params += [_like(search, True)] * len(text)
            else:
                clauses.append("0")
        return clauses, params

    def page(self, t, sort, filters, search, limit, cursor) -> Page:
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise _bad("limit must be a positive integer")
        limit = min(limit, MAX_LIMIT)
        sort, filters = list(sort or []), list(filters or [])
        token = None
        with self._read() as con:
            meta = self._meta(con, t)
            order, seen = [], set()
            for s in sort:
                if not isinstance(s, Sort):
                    raise _bad("sort must be Sort values")
                if self._column(meta, s.column) not in seen:
                    order.append((s.column, s.direction is Direction.DESC))
                    seen.add(s.column)
            for k in (meta.key if meta.keyset else meta.visible):
                if k not in seen:
                    order.append((k, False))
                    seen.add(k)
            clauses, params = self._where(meta, filters, search)
            if not meta.keyset:
                # Offset paging is only right on unchanged data: a cursor from before a
                # change is refused instead of skipping or repeating rows.
                token = access.change_token(self._path)
            fp = _fingerprint(meta.name, meta.keyset, order, search or "", token,
                              [(f.column, f.op.value, f.value) for f in filters])
            offset = 0
            if cursor is not None:
                if meta.keyset:
                    cond, cp = _after(order, _decode_cursor(cursor, fp, len(order)))
                    clauses.append(cond)
                    params += cp
                else:
                    offset = _decode_cursor(cursor, fp, None)
                    if offset > OFFSET_CAP:
                        raise _bad(f"This table has no key, so paging stops after "
                                   f"{OFFSET_CAP:,} rows. Filter or sort it to see the rest.")
            cols = ", ".join(q(c) for c in meta.shown + tuple(c for c, _ in order))
            sql = (f"SELECT {cols} FROM {meta.ref}"
                   + (" WHERE " + " AND ".join(clauses) if clauses else "")
                   + " ORDER BY " + ", ".join(f"{q(c)} {'DESC' if d else 'ASC'}" for c, d in order)
                   + " LIMIT ? OFFSET ?")
            rows = con.execute(sql, params + [limit + 1, offset]).fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        width = len(meta.shown)
        next_cursor = None
        if more:
            next_cursor = (_encode_cursor(fp, values=list(rows[-1][width:])) if meta.keyset
                           else _encode_cursor(fp, offset=offset + limit))
        return Page(meta.shown, [tuple(r[:width]) for r in rows], next_cursor, meta.key)

    def row_by_key(self, t: TableId, key: dict) -> dict | None:
        """`key` uses the names of `row_key(t)`, the rowid's name included (a page carries
        it as its first column); the row comes back with the visible columns."""
        with self._read() as con:
            meta = self._meta(con, t)
            if not isinstance(key, dict) or set(key) != set(meta.key):
                raise _bad("The key must name exactly the row key's columns.")
            parts, params = [], []
            for k in meta.key:
                v = key[k]
                if v is None:
                    parts.append(f"{q(k)} IS NULL")
                    continue
                if not isinstance(v, (*_VALUE_TYPES, bytes)):
                    raise _bad("key values must be text, numbers, bytes or null")
                parts.append(f"{q(k)} = ?")
                params.append(int(v) if isinstance(v, bool) else v)
            row = con.execute(
                f"SELECT {', '.join(q(c) for c in meta.visible)} FROM {meta.ref} "
                f"WHERE {' AND '.join(parts)} LIMIT 1", params).fetchone()
        return dict(zip(meta.visible, row)) if row is not None else None

    # --- details -----------------------------------------------------------------------
    def ddl(self, t: TableId) -> str | None:
        """`sql` of the table or view in sqlite_master: the CREATE statement as stored."""
        with self._read() as con:
            self._kind(con, t)
            row = con.execute("SELECT sql FROM main.sqlite_master WHERE type IN ('table', 'view') "
                              "AND name = ? LIMIT 1", (t.name,)).fetchone()
        return row[0] if row is not None and isinstance(row[0], str) else None

    def column_stats(self, t: TableId, column: str, time_limit: float) -> ColumnStats:
        """One connection and one snapshot; the parts of `_stat_parts` run in order under one
        deadline that counts from the start of the call. A part the deadline stops (or one
        that would start after it) is not run again: it and all later parts are `stopped`."""
        if isinstance(time_limit, bool) or not isinstance(time_limit, (int, float)):
            raise _bad("time_limit must be a number of seconds")
        end = time.perf_counter() + max(0.0, min(float(time_limit), self.deadline))
        got, stopped = {}, []
        with self._read() as con:
            meta = self._meta(con, t)
            name = self._column(meta, column)
            blob = _is_blob(next(c.type for c in meta.columns if c.name == name))
            parts = _stat_parts(meta, name, blob)
            access.set_deadline(con, end - time.perf_counter())  # the same end for every part
            for i, (part, fields, sql) in enumerate(parts):
                if time.perf_counter() > end:
                    stopped = parts[i:]
                    break
                try:
                    rows = con.execute(sql).fetchall()
                except sqlite3.OperationalError as e:
                    if access.errname(e) != "SQLITE_INTERRUPT":
                        raise
                    stopped = parts[i:]
                    break
                got.update((k, v) for k, v in _stat_values(part, rows).items() if k in fields)
        names = {f for _part, fields, _sql in stopped for f in fields}
        return ColumnStats(**got, exact=not names,
                           stopped=tuple(n for n in STAT_PARTS if n in names))

    # --- the rest ----------------------------------------------------------------------
    def execute_readonly(self, sql: str, limit: int, time_limit: float) -> Page:
        """One SELECT, WITH or VALUES statement (decision 0003). Layers, each enough on its own
        to refuse a change: the read-only recipe (0002), the shape check, the authorizer's
        allow-list. One connection without BEGIN: the statement is its own snapshot. Rows are
        read one at a time up to `limit` + 1 and while their values stay under
        MAX_RESULT_BYTES; SQLITE_LIMIT_LENGTH caps any single value, the recipe's heap cap
        (access.HEAP_LIMIT_BYTES) one wide row: past it the answer is `bad_request`."""
        self._check_open()
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise _bad("limit must be a positive integer")
        if isinstance(time_limit, bool) or not isinstance(time_limit, (int, float)):
            raise _bad("time_limit must be a number of seconds")
        limit = min(limit, MAX_QUERY_LIMIT)
        query.check_shape(sql)
        seconds = max(0.0, min(float(time_limit), self.deadline))
        with self._read(seconds, snapshot=False) as con:
            con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, query.MAX_VALUE_BYTES)
            guard = query.Authorizer()
            con.set_authorizer(guard)
            try:
                cur = con.execute(sql)
                try:
                    columns = tuple(d[0] for d in cur.description or ())
                    rows, truncated = self._query_rows(cur, limit)
                finally:
                    cur.close()
            except (sqlite3.Error, sqlite3.Warning) as e:
                raise self._query_error(e, guard, seconds) from None
            except MemoryError:  # SQLITE_NOMEM past the heap cap (or Python itself out of memory)
                raise _bad(query.too_large(access.HEAP_LIMIT_BYTES)) from None
        return Page(columns, rows, None, (), truncated)

    @staticmethod
    def _query_rows(cur, limit: int) -> tuple[list, bool]:
        """One row at a time, so the size guard sees each row before the next is copied into
        Python (a batch would copy them all first). The look-ahead row that decides `truncated`
        may be too large itself: rows were left out either way."""
        rows, size = [], 0
        while (r := cur.fetchone()) is not None:
            rows.append(tuple(r))
            size += query.row_bytes(r)
            if len(rows) == limit or size > query.MAX_RESULT_BYTES:  # stop reading; is anything left?
                try:
                    return rows, cur.fetchone() is not None
                except MemoryError:
                    return rows, True
        return rows, False

    def _query_error(self, e, guard, seconds: float) -> SourceError:
        """Refused when the authorizer denied anything (SQLite reports that as a plain
        SQLITE_ERROR, so the authorizer's own record decides, never the message text)."""
        if guard.denied:
            return query.refused(guard.denied)
        name = access.errname(e)
        if name == "SQLITE_INTERRUPT":
            return access.timeout_error(seconds)
        if name == "SQLITE_TOOBIG":
            return _bad(f"A value in this result is larger than {query.MAX_VALUE_BYTES // 1_000_000} MB.")
        if isinstance(e, (sqlite3.ProgrammingError, sqlite3.Warning)):
            return _bad("Run one statement at a time, without ? parameters.")
        if name in ("SQLITE_ERROR", "SQLITE_RANGE", "SQLITE_MISMATCH") or not name:
            return _bad(query.clean_message(e))
        return access.map_error(e, self._path, seconds)

    def change_token(self) -> str | None:
        self._check_open()
        return access.change_token(self._path)

    def close(self) -> None:
        self._closed = True


register("sqlite", lambda ref: SqliteSource(ref.locator))
