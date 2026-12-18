"""The design: live state, last good state, default. isaya_core.design.read() is replaced (or asked on a closed port, see conftest):
a real Terminal may be running."""
import json
import os
import time
from pathlib import Path

import pytest

from conftest import write
from isaya_md import design
from isaya_md.terminal import Terminal

TOKENS = {"bg": "#020c09", "panel": "#061410", "panel2": "#0a1c16", "line": "#13302a", "line2": "#1d473d", "accent": "#2de2a6", "accent2": "#9dff57"}
SIDE = {"design": {"id": "helix", "name": "Double Helix", "group": "space"}, "scheme": None, "tokens": TOKENS, "background": "radial-gradient(circle,#04241c,#010806)"}
GOOD = {"v": 1, **SIDE, "morph": None, "live": True}


@pytest.fixture
def ds(terminal, monkeypatch):
    def feed(value):
        monkeypatch.setattr(terminal.core.design, "read", (lambda *a, **k: value) if not callable(value) else lambda *a, **k: value())
        return design.Design(terminal)
    return feed


def test_valid_state_is_cleaned_and_live_kept(ds):
    d = ds({**GOOD, "extra": "dropped"})
    out = d.now()
    assert out["live"] is True and out["tokens"] == TOKENS and "extra" not in out and "default" not in out


@pytest.mark.parametrize("live", [True, False])
def test_live_means_an_open_terminal_window(ds, live):
    assert ds({**GOOD, "live": live}).now()["live"] is live


def test_morph_progress_survives_the_check(ds):
    morph = {"to": SIDE, "start": time.time() * 1000, "duration": 15000, "ease": "smoothstep", "progress": 0.4}
    out = ds({**GOOD, "morph": morph}).now()
    assert out["morph"]["progress"] == 0.4 and out["morph"]["to"]["tokens"] == TOKENS


@pytest.mark.parametrize("bad", ["x", None, float("nan"), True, 5, -1])
def test_a_bad_progress_cannot_get_through(ds, bad):
    morph = {"to": SIDE, "start": 1000, "duration": 15000, "progress": bad}
    assert 0 <= ds({**GOOD, "morph": morph}).now()["morph"]["progress"] <= 1


def test_none_ever_gives_the_default(ds):
    out = ds(None).now()
    assert out["live"] is False and out["default"] is True and out["design"]["name"] == "Vault Sphere"
    assert out["tokens"] == {"bg": "#0a0a0b", "panel": "#101012", "panel2": "#151518", "line": "#232327", "line2": "#2e2e33",
                             "accent": "#ff5a2c", "accent2": "#ff8a4c"}


def test_the_default_passes_the_cores_own_check(terminal):
    assert terminal.core.design.validate(design.DEFAULT)


def test_the_default_cannot_be_changed_by_a_caller(ds):
    d = ds(None)
    d.now()["tokens"]["bg"] = "changed"
    assert d.now()["tokens"]["bg"] == "#0a0a0b"


@pytest.mark.parametrize("bad", [
    {**GOOD, "background": "url(x)"}, {**GOOD, "background": "red; color: blue"}, {**GOOD, "tokens": {**TOKENS, "bg": "red"}},
    {**GOOD, "design": {"id": "x", "name": "<b>", "group": "space"}}, ["not", "an", "object"], "text", 5,
])
def test_invalid_state_never_gets_through(ds, bad, monkeypatch):
    d = ds(GOOD)
    d.now()
    monkeypatch.setattr(d.terminal.core.design, "read", lambda *a, **k: bad)
    out = d.now()
    assert out["tokens"] == TOKENS and out["live"] is False


def test_invalid_with_nothing_before_gives_the_default(ds):
    assert ds({**GOOD, "background": "url(x)"}).now()["default"] is True


def test_last_good_is_kept_when_the_terminal_stops_answering(ds, monkeypatch):
    d = ds(GOOD)
    d.now()
    monkeypatch.setattr(d.terminal.core.design, "read", lambda *a, **k: None)
    out = d.now()
    assert out["design"]["id"] == "helix" and out["live"] is False and "default" not in out


def test_read_raising_is_survived(ds):
    def boom():
        raise RuntimeError("boom")
    assert ds(boom).now()["default"] is True


def test_terminal_missing_gives_the_default(core, tmp_path):
    assert design.Design(Terminal(tmp_path / "nothing", core)).now()["default"] is True


def test_terminal_off_uses_its_saved_state(world):
    file = Path(os.environ["ISAYA_HOME"]) / "design.json"  # the Terminal's data folder, in temp (conftest)
    write(file, json.dumps({"v": 1, **SIDE, "morph": None}))
    try:
        out = world.app().design.now()
        assert out["design"]["id"] == "helix" and out["live"] is False
    finally:
        file.unlink()


def test_a_broken_saved_state_gives_the_default(world):
    file = Path(os.environ["ISAYA_HOME"]) / "design.json"
    write(file, "{broken")
    try:
        assert world.app().design.now()["default"] is True
    finally:
        file.unlink()


def test_a_missing_terminal_folder_still_reads_the_saved_state(world):
    """The live server, then design.json in the Terminal's data folder: neither needs the Terminal's code or folder."""
    world.configure(terminal=str(world.base / "nothing"))
    world.monkeypatch.delenv("ISAYA_TERMINAL")
    file = Path(os.environ["ISAYA_HOME"]) / "design.json"
    write(file, json.dumps({"v": 1, **SIDE, "morph": None}))
    try:
        app = world.app()
        assert not app.terminal.found and app.design.now()["design"]["id"] == "helix"
    finally:
        file.unlink()
