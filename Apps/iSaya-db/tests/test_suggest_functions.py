"""The functions the query box suggests (suggest.js FUNCTIONS) are all ones the server lets a query call."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from isaya_db import server
from isaya_db.adapters import sqlite_query

NODE = shutil.which("node")


def test_suggested_functions_are_allowed_by_the_server():
    if NODE is None:
        pytest.skip("Node is not installed")
    url = (Path(server.STATIC) / "js" / "suggest.js").as_uri()
    script = f"import {{FUNCTIONS}} from {json.dumps(url)}; console.log(JSON.stringify(FUNCTIONS));"
    done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    names = json.loads(done.stdout)
    assert names
    assert set(names) <= sqlite_query.FUNCTIONS, sorted(set(names) - sqlite_query.FUNCTIONS)
