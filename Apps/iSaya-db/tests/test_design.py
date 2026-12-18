"""Following iSaya Terminal's design through isaya-core: the design module (live, saved, last good, default; bad values refused),
GET /api/design behind the usual guards, /api/status in words without paths, and no Terminal code ever imported.

The live design comes from a small fake server in the test, never from a real Terminal. The saved state is a design.json in a
temp "Terminal data" folder (ISAYA_HOME, set in conftest)."""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from isaya_db import corelink, design, server
from isaya_db.app import App
from isaya_db.settings import Settings
from tests.test_server import start

REPO = Path(__file__).resolve().parent.parent
GREEN = {"bg": "#020c09", "panel": "#061410", "panel2": "#0a1c16", "line": "#13302a", "line2": "#1d473d",
         "accent": "#2de2a6", "accent2": "#9dff57"}
SIDE = {"design": {"id": "helix", "name": "Double Helix", "group": "space"}, "scheme": None, "tokens": GREEN,
        "background": "radial-gradient(circle,#04241c,#010806)"}
GOOD = {"v": 1, **SIDE, "morph": None, "live": True}
# Today's built-in look, written out: the record read from the core's tokens.css must stay equal to it.
DEFAULT = {
    "v": 1,
    "design": {"id": "sphere", "name": "Vault Sphere", "group": "orb"},
    "scheme": None,
    "tokens": {"bg": "#0a0a0b", "panel": "#101012", "panel2": "#151518", "line": "#232327", "line2": "#2e2e33",
               "accent": "#ff5a2c", "accent2": "#ff8a4c"},
    "background": "#0a0a0b",
    "morph": None,
    "live": False,
    "default": True,
}


@pytest.fixture
def core():
    return corelink.load(Settings(home=Path("unused")))[0]


@pytest.fixture
def data():
    """The Terminal's data folder as the core finds it (ISAYA_HOME): design.json is written here."""
    folder = Path(os.environ["ISAYA_HOME"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "design.json").unlink(missing_ok=True)
    yield folder
    (folder / "design.json").unlink(missing_ok=True)


def save(data, state):
    (data / "design.json").write_text(json.dumps(state), encoding="utf-8")


class Live:
    """A fake Terminal server: answers GET /design with `body` (a JSON value), or with an error while body is None."""

    def __init__(self):
        self.body = None
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if outer.body is None:
                    self.send_error(503)
                    return
                raw = json.dumps(outer.body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *a):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"


@pytest.fixture
def live(monkeypatch):
    made = Live()
    monkeypatch.setattr(design, "LIVE_URL", made.url)
    yield made
    made.httpd.shutdown()
    made.httpd.server_close()


# ---- the design module

def test_a_live_design_is_served_cleaned(core, live, tmp_path):
    live.body = {**GOOD, "extra": "dropped", "default": True}
    out = design.Design(core, tmp_path).now()
    assert out["tokens"] == GREEN and out["live"] is True and "extra" not in out and "default" not in out


def test_a_saved_state_is_drawn_with_live_false(core, data, tmp_path):
    save(data, {**GOOD, "live": False})
    out = design.Design(core, tmp_path).now()
    assert out["design"]["id"] == "helix" and out["live"] is False


def test_the_live_design_wins_over_the_saved_one(core, live, data, tmp_path):
    save(data, {**GOOD, "design": {"id": "old", "name": "Old", "group": "space"}})
    live.body = GOOD
    assert design.Design(core, tmp_path).now()["design"]["id"] == "helix"


def test_the_saved_state_is_read_even_when_the_terminal_folder_is_missing(core, data, tmp_path):
    save(data, GOOD)
    assert design.Design(core, tmp_path / "nothing").now()["design"]["id"] == "helix"


def test_morph_progress_is_kept_and_mixed_tokens_sent(core, data, tmp_path):
    now = time.time() * 1000
    save(data, {**GOOD, "tokens": DEFAULT["tokens"], "morph": {"to": SIDE, "start": now - 5000, "duration": 10000}})
    out = design.Design(core, tmp_path).now()
    assert 0.4 < out["morph"]["progress"] < 0.7 and out["morph"]["to"]["tokens"] == GREEN
    assert out["tokens"]["accent"] not in (DEFAULT["tokens"]["accent"], GREEN["accent"])


@pytest.mark.parametrize("bad", ["x", None, float("nan"), True, 5, -1])
def test_a_bad_progress_cannot_get_through(core, live, tmp_path, bad):
    live.body = {**GOOD, "morph": {"to": SIDE, "start": 1000, "duration": 15000, "progress": bad}}
    out = design.Design(core, tmp_path).now()
    assert 0 <= out["morph"]["progress"] <= 1


@pytest.mark.parametrize("bad", [
    {**GOOD, "background": "url(x)"}, {**GOOD, "background": "red; color: blue"}, {**GOOD, "background": "x</style>"},
    {**GOOD, "tokens": {**GREEN, "bg": "red"}}, {**GOOD, "tokens": {**GREEN, "accent": "#2DE2A6; x"}},
    {**GOOD, "tokens": {k: v for k, v in GREEN.items() if k != "line"}}, {**GOOD, "design": {"id": "x", "name": "<b>", "group": "space"}},
    {**GOOD, "morph": {"to": {**SIDE, "background": "url(y)"}, "start": 1, "duration": 5}}, ["not", "an", "object"], "text", 5,
])
def test_a_bad_value_is_refused_and_the_last_good_kept(core, live, tmp_path, bad):
    live.body = GOOD
    d = design.Design(core, tmp_path)
    assert d.now()["live"] is True
    live.body = bad
    out = d.now()
    assert out["tokens"] == GREEN and out["design"]["id"] == "helix" and out["live"] is False and "default" not in out


def test_a_bad_value_with_nothing_before_gives_the_default(core, live, tmp_path):
    live.body = {**GOOD, "background": "url(x)"}
    assert design.Design(core, tmp_path).now() == DEFAULT


def test_last_good_is_kept_when_the_terminal_stops_answering(core, live, tmp_path):
    live.body = GOOD
    d = design.Design(core, tmp_path)
    d.now()
    live.body = None  # the server now answers with an error, and there is no design.json
    out = d.now()
    assert out["design"]["id"] == "helix" and out["live"] is False


def test_a_broken_design_json_with_the_server_down_gives_the_default(core, data, tmp_path):
    (data / "design.json").write_text("{broken", encoding="utf-8")
    assert design.Design(core, tmp_path).now()["default"] is True


def test_no_server_and_no_design_json_gives_the_default(core, data, tmp_path):
    assert design.Design(core, tmp_path).now() == DEFAULT


def test_without_the_core_the_page_keeps_its_own_look(tmp_path):
    out = design.Design(None, tmp_path).now()
    assert out["default"] is True and out["tokens"] is None and out["live"] is False


def test_the_default_passes_the_cores_check_and_cannot_be_changed(core, tmp_path):
    assert core.design.validate(DEFAULT)
    d = design.Design(core, tmp_path)
    d.now()["tokens"]["bg"] = "changed"
    assert d.now()["tokens"]["bg"] == "#0a0a0b"


def test_the_default_is_read_from_the_cores_tokens_file(core, tmp_path):
    record, error = design.default_record(core)
    assert error == "" and record == DEFAULT
    assert design.Design(core, tmp_path).default == DEFAULT


def test_the_module_attribute_default_is_the_parsed_record(core):
    assert design.DEFAULT == DEFAULT


def test_the_page_tokens_are_not_copied_in_the_apps_css():
    theme = (server.STATIC / "css" / "theme.css").read_text(encoding="utf-8")
    for value in DEFAULT["tokens"].values():
        assert value not in theme


# ---- the tokens.css parser

def test_parse_takes_the_custom_properties_of_root():
    text = ":root{ --a:#111; --b : 12px ;--c:#222 }\nbody{--x:1}"
    assert design.parse_tokens(text) == {"a": "#111", "b": "12px", "c": "#222"}


def test_parse_drops_comments_and_keeps_commas_and_quotes():
    text = """/* :root{--no:1} */
:root {
  /* --gone: 2; */
  --mono: "JetBrains Mono", Consolas, monospace; --semi: "a;b";
  --q: 'x y', z;
}"""
    assert design.parse_tokens(text) == {"mono": '"JetBrains Mono", Consolas, monospace', "semi": '"a;b"', "q": "'x y', z"}


def test_parse_ignores_other_rules_and_font_face():
    text = """@font-face{font-family:"X";src:url(a.woff2) format("woff2")}
:root{--a:1}
.k{--b:2}"""
    assert design.parse_tokens(text) == {"a": "1"}


@pytest.mark.parametrize("text", ["", "body{--a:1}", ":root{}", ":root{color:red}", "/* :root{--a:1} */"])
def test_parse_refuses_a_file_without_root_properties(text):
    with pytest.raises(ValueError):
        design.parse_tokens(text)


def fake_core(tmp_path, css):
    """A stand-in for the core module: its __file__ names a folder with web/tokens.css (or none when css is None)."""
    folder = tmp_path / "fakecore"
    (folder / "web").mkdir(parents=True)
    if css is not None:
        (folder / "web" / "tokens.css").write_text(css, encoding="utf-8")
    class Fake:
        __file__ = str(folder / "__init__.py")
    return Fake


@pytest.mark.parametrize("css", [None, "no root here", ":root{--bg:#000}"])  # missing file, no :root, a token missing
def test_a_missing_or_broken_tokens_file_is_an_error_not_a_crash(tmp_path, css):
    record, error = design.default_record(fake_core(tmp_path, css))
    assert record is None and "tokens.css" in error and str(tmp_path) not in error


def test_a_broken_tokens_file_shows_in_status_and_the_design_route_keeps_working(tmp_path, monkeypatch):
    app = App(Settings(home=tmp_path / "home"))
    app.design = design.Design(fake_core(tmp_path, None), tmp_path)
    look = app.look_status()
    assert look["ok"] is False and "tokens.css" in look["reason"] and str(tmp_path) not in look["reason"]
    out = app.design.now()
    assert out["default"] is True and out["tokens"] is None


def test_status_says_the_look_is_fine(tmp_path):
    assert App(Settings(home=tmp_path / "home")).status()["look"] == {"ok": True, "reason": ""}


# ---- the routes

@pytest.fixture
def served(tmp_path, live):
    folder = tmp_path / "Terminal"
    folder.mkdir()
    made = start(App(Settings(home=tmp_path / "home", terminal=folder)))
    yield made
    made.server.shutdown()


def test_the_design_route_answers_the_live_design(served, live):
    live.body = GOOD
    out = served.get_json("/api/design")
    assert out["tokens"] == GREEN and out["live"] is True


def test_the_design_route_has_the_api_guards(served, live):
    live.body = GOOD
    response, _ = served.get("/api/design", token=False)
    assert response.status == 403
    response, _ = served.get("/api/design", token=False, headers={server.TOKEN_HEADER: "wrong"})
    assert response.status == 403
    response, _ = served.get("/api/design", headers={"Host": "evil.example:80"})
    assert response.status == 403
    response, _ = served.get("/api/design", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status == 403
    response, _ = served.post("/api/design", {})
    assert response.status == 404
    response, _ = served.get("/api/design")
    assert response.getheader("Cache-Control") == "no-store" and response.getheader("Access-Control-Allow-Origin") is None


def test_status_says_the_terminal_was_found(served):
    assert served.get_json("/api/status")["terminal"] == {"found": True, "reason": ""}


def test_without_the_terminal_the_route_gives_the_default_and_status_says_why_without_a_path(tmp_path, data):
    made = start(App(Settings(home=tmp_path / "home", terminal=tmp_path / "missing-terminal")))
    try:
        assert made.get_json("/api/design") == DEFAULT
        response, raw = made.get("/api/status")
        status = json.loads(raw)["terminal"]
        assert status["found"] is False and "own look" in status["reason"]
        assert str(tmp_path).encode() not in raw and b"missing-terminal" not in raw and b"\\\\" not in raw
    finally:
        made.server.shutdown()


def test_an_app_without_a_terminal_setting_says_so(tmp_path):
    app = App(Settings(home=tmp_path / "home"))
    assert app.terminal_status()["found"] is False and "No iSaya Terminal folder" in app.terminal_status()["reason"]
    assert app.design.now()["default"] is True


# ---- the core is missing

def test_quiet_mode_keeps_the_app_alive_and_status_says_why(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "no-core"))
    monkeypatch.setattr(corelink, "interactive", lambda: False)
    app = App(Settings(home=tmp_path / "home"))
    status = app.status()["terminal"]
    assert app.core is None and status["found"] is False and "isaya-core" in status["reason"] and "\n" not in status["reason"]
    assert str(tmp_path) not in status["reason"] and app.design.now()["tokens"] is None and app.design.now()["default"] is True


def test_normal_mode_raises_the_full_message(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "no-core"))
    monkeypatch.setattr(corelink, "interactive", lambda: True)
    with pytest.raises(corelink.core_boot.CoreError) as e:
        App(Settings(home=tmp_path / "home"))
    assert "isaya-core" in e.value.message and "ISAYA_CORE" in e.value.message


def run(code, env_extra):
    env = {**os.environ, **env_extra}
    return subprocess.run([sys.executable, "-I", "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)


def test_run_py_stops_with_a_clear_message_when_the_core_is_missing(tmp_path):
    code = ("import sys; sys.path.insert(0, '.'); sys.stdin = type('T', (), {'isatty': lambda self: True})(); "
            "import run; sys.exit(run.main(['serve']))")
    done = run(code, {"ISAYA_CORE": str(tmp_path / "no-core")})
    assert done.returncode == 1 and "isaya-core" in done.stderr and "ISAYA_CORE" in done.stderr


def test_a_detached_window_start_without_the_core_says_why_in_one_line(tmp_path):
    """The window needs the core's launch helpers, so a detached `run.py` stops with one line for its starter, and never
    gets as far as the launcher (no server, no window). `run.py serve` still runs without the core (see above)."""
    code = ("import sys; sys.path.insert(0, '.'); sys.stdin = type('T', (), {'isatty': lambda self: False})(); "
            "import run; code = run.main([]); sys.exit(code * 10 + ('isaya_db.launcher' in sys.modules))")
    done = run(code, {"ISAYA_CORE": str(tmp_path / "no-core"), "ISAYA_DB_HOME": str(tmp_path / "home")})
    assert done.returncode == 10 and "isaya-core" in done.stderr and len(done.stderr.strip().splitlines()) == 1


def test_no_module_of_a_terminal_folder_is_loaded(tmp_path):
    """ISAYA_TERMINAL points at a missing folder: starting the app imports nothing from any Terminal folder."""
    code = """
import sys, json, os
sys.path.insert(0, '.')
import run
from isaya_db.app import App
from isaya_db.settings import load
a = App(load()); a.design.now(); a.status()
def terminal_file(m):  # a Terminal folder is one that holds launch.py next to its package isaya_terminal
    f = getattr(m, '__file__', None)
    d = os.path.dirname(f) if f else ''
    return bool(f) and any(os.path.isfile(os.path.join(p, 'launch.py')) and os.path.isdir(os.path.join(p, 'isaya_terminal')) for p in (d, os.path.dirname(d)))
bad = [n for n, m in list(sys.modules.items()) if terminal_file(m)]
names = [n for n in ('isaya_terminal', 'launch', 'server', 'hook', 'isaya') if n in sys.modules]
print(json.dumps([bad, names]))
"""
    done = run(code, {"ISAYA_TERMINAL": str(tmp_path / "missing-terminal"), "ISAYA_DB_HOME": str(tmp_path / "h")})
    assert done.returncode == 0, done.stderr
    bad, names = json.loads(done.stdout.strip().splitlines()[-1])
    assert bad == [] and names == []
