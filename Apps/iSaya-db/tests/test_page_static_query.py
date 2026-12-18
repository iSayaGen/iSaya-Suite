"""The query box's pure helpers (sqlhl.js), run with Node when it is installed: the highlighter's pieces, quoting a name for
insertion, the history list, and the words of a time. Also: the page's files for the query box are wired in."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from isaya_db import server

STATIC = Path(server.STATIC)
JS = STATIC / "js"
NODE = shutil.which("node")

SCRIPT = """
import {tokenize, quoteName, nameText, pushHistory, cleanHistory, oneLine, firstLine, whenText} from %(sqlhl)s;
const kinds = (sql) => tokenize(sql).filter((t) => t.kind).map((t) => [t.kind, t.text]);
const now = new Date(2026, 5, 10, 15, 0).getTime();
const out = {
  select: kinds("SELECT count(*) AS n, upper(name) FROM t WHERE x = 'a''b' -- note\\nORDER BY 1"),
  joined: ["SELECT 'unterminated", "/* open comment", "a - b / c", "x [y z] `w` \\"q\\"\\"r\\"", "", "'é' -- 日本"].map((s) => tokenize(s).map((t) => t.text).join("") === s),
  quoted: kinds('SELECT "select", [from], `where` FROM t'),
  fnVsKw: kinds("IN (1) values(1) coalesce (1)"),
  quote: ["tracks", "Order", "order", "my table", 'a"b', "1x", "_ok9", "ünï"].map(quoteName),
  names: [nameText("main", "tracks"), nameText("aux", "my table"), nameText("name"), nameText("main")].map((x) => x),
  push: (() => {
    let h = [];
    for (let i = 0; i < 25; i++) h = pushHistory(h, `SELECT ${i}`, i);
    const before = h.map((x) => x.sql);
    const again = pushHistory(h, " SELECT 20 ", 99);
    return {len: h.length, first: h[0].sql, last: h[19].sql, same: JSON.stringify(h.map((x) => x.sql)) === JSON.stringify(before),
            again: again.map((x) => x.sql).slice(0, 3), againLen: again.length, empty: pushHistory(h, "  ", 1).length};
  })(),
  clean: cleanHistory([{sql: "SELECT 1", at: 1}, {sql: "", at: 1}, {sql: 1, at: 1}, null, {sql: "x", at: "no"}, {sql: "ok", at: NaN}]).length,
  lines: [oneLine("a\\n  b\\tc"), oneLine("x".repeat(200)).length, firstLine("\\n\\n  SELECT 1\\nFROM t"), firstLine("")],
  when: [whenText(new Date(2026, 5, 10, 9, 5).getTime(), now), whenText(new Date(2026, 5, 9, 23, 59).getTime(), now),
         whenText(new Date(2026, 4, 1, 12, 0).getTime(), now)],
};
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_sql_helpers():
    script = SCRIPT % {"sqlhl": json.dumps((JS / "sqlhl.js").as_uri())}
    done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["select"] == [["kw", "SELECT"], ["fn", "count"], ["kw", "AS"], ["fn", "upper"], ["kw", "FROM"], ["kw", "WHERE"],
                             ["str", "'a''b'"], ["cm", "-- note"], ["kw", "ORDER"], ["kw", "BY"]]
    assert out["joined"] == [True] * 6  # the pieces always join back to the text
    assert out["quoted"] == [["kw", "SELECT"], ["kw", "FROM"]]  # quoted names are not keywords
    assert out["fnVsKw"] == [["kw", "IN"], ["kw", "values"], ["fn", "coalesce"]]
    assert out["quote"] == ["tracks", '"Order"', '"order"', '"my table"', '"a""b"', '"1x"', "_ok9", '"ünï"']
    assert out["names"] == ["tracks", 'aux."my table"', "name", "main"]
    push = out["push"]
    assert push["len"] == 20 and push["first"] == "SELECT 24" and push["last"] == "SELECT 5" and push["same"] is True
    assert push["again"] == [" SELECT 20 ", "SELECT 24", "SELECT 23"] and push["againLen"] == 20 and push["empty"] == 20
    assert out["clean"] == 1
    assert out["lines"] == ["a b c", 141, "SELECT 1", ""]
    assert out["when"] == ["09:05", "yesterday", "2026-05-01"]


def test_the_query_box_is_wired_in():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '/static/css/query.css' in html
    main = (JS / "main.js").read_text(encoding="utf-8")
    assert 'from "./query.js"' in main and "query.install(" in main
    assert re.search(r'isaya-db\.querybox', (JS / "viewmenu.js").read_text(encoding="utf-8"))
    assert "queryBox" in (JS / "diagram.js").read_text(encoding="utf-8")
