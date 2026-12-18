"""The row panel's pure helpers (copy and chips), run with Node when it is installed: the CSV formula guard, quoting, blobs,
cut text, JSON values, the words on filter chips, and the filter box's `^` (starts with)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from isaya_db import server

JS = Path(server.STATIC) / "js"
NODE = shutil.which("node")

SCRIPT = """
import {csvCell, toCsv, plain, jsonValue} from %(copy)s;
import {describe} from %(chips)s;
const {parseFilter} = await import(%(grid)s);
const out = {
  cells: ["=1+1", "+1", "-x", "@sum", "\\tx", "\\rx", "plain", "a,b", 'q"q', "l\\nl"].map(csvCell),
  numbers: [-5, 3.5, {$int: "-9007199254740993"}, {$float: "-inf"}, null].map(csvCell),
  blob: csvCell({$blob: 12, hex: "00"}),
  cut: csvCell({$text: "=head", len: 900}),
  csv: toCsv(["id", "name"], [[1, "-x"], [2, null]]),
  plain: [null, {$blob: 3, hex: ""}, {$text: "h", len: 9}, {$int: "5"}].map(plain),
  json: [null, 1, "s", {$blob: 3, hex: ""}, {$int: "5"}, {$float: "nan"}].map(jsonValue),
  words: ["hymn", ">200000", "=5", "!=5", "≠5", "<3", "null", "!null", "^Hy", "^ a b"].map(describe),
  starts: ["^Hy", " ^ a b ", "^", "^5", "x^y"].map((t) => parseFilter("c", t, "INTEGER")),
};
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_copy_and_chip_helpers():
    script = SCRIPT % {"copy": json.dumps((JS / "copy.js").as_uri()), "chips": json.dumps((JS / "chips.js").as_uri()),
                       "grid": json.dumps((JS / "grid.js").as_uri())}
    done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["cells"] == ["'=1+1", "'+1", "'-x", "'@sum", "'\tx", "\"'\rx\"", "plain", '"a,b"', '"q""q"', '"l\nl"']
    assert out["numbers"] == ["-5", "3.5", "-9007199254740993", "-inf", ""]
    assert out["blob"] == "<blob 12 bytes>"
    assert out["cut"] == "'=head…"
    assert out["csv"] == "id,name\r\n1,'-x\r\n2,\r\n"
    assert out["plain"] == ["", "<blob 3 bytes>", "h", "5"]
    assert out["json"] == [None, 1, "s", "<blob 3 bytes>", "5", "nan"]
    assert out["words"] == ["contains hymn", "> 200000", "= 5", "≠ 5", "≠ 5", "< 3", "is empty", "is not empty", "starts with Hy",
                            "starts with a b"]
    assert out["starts"] == [{"column": "c", "op": "starts", "value": "Hy"}, {"column": "c", "op": "starts", "value": "a b"}, None,
                             {"column": "c", "op": "starts", "value": "5"}, {"column": "c", "op": "contains", "value": "x^y"}]
