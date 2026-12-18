"""Golden check, core part B: the core's design functions give exactly what the apps' code gave
(tests/golden/design.json). The fixtures are golden.py's own; only the functions called are the core's."""
import json
import sys
from pathlib import Path

from isaya_core import design

CORE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CORE / "tools"))
import golden  # noqa: E402

CLOSED_PORT_URL = golden.CLOSED_PORT_URL


def core_design(tmp_path):
    """golden.item_design, with the core's read(path=...) in place of the Terminal's design_state."""
    file = tmp_path / "design.json"
    read = lambda: design.read(url=CLOSED_PORT_URL, path=file)  # noqa: E731
    out = {"terminal_read_without_file": read()}
    still = {**golden._side("Sphere", "#ff5a2c"), "morph": None, "updated": 1700000000000, "extra": "dropped"}
    golden.write(file, json.dumps(still))
    out["terminal_read_still"] = read()
    done = {**golden._side("Sphere", "#ff5a2c"), "morph": {"to": golden._side("Wave", "#2c8aff"), "start": 1000, "duration": 1000}}
    golden.write(file, json.dumps(done))
    out["terminal_read_finished_morph"] = read()
    out["terminal_current_mid_morph"] = design.current(design.validate(done), now=1500)
    golden.write(file, "{not json")
    out["terminal_read_broken_file"] = read()
    file.unlink()
    out["db_default"] = design.DEFAULT
    return out


def test_design_matches_the_golden_output(tmp_path):
    want = json.loads((golden.GOLDEN / "design.json").read_text(encoding="utf-8"))
    got = json.loads(json.dumps(core_design(tmp_path), ensure_ascii=False))
    assert golden._diff(want, got) == []
