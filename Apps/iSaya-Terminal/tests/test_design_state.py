r"""Checks for the live design state (design_state.py + isaya_core.design, GET and POST /design; contract: docs/design-state.md).
The HTTP tests start a real server on a free port; fixtures are synthetic and all files live in the test's temp root."""
import copy
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import design_state as ds  # noqa: E402  the publishing side: path() of design.json
from isaya_core import design  # noqa: E402  validate, current, read: shared with other apps
import server  # noqa: E402

BLACK = {n: "#000000" for n in design.TOKENS}
WHITE = {n: "#ffffff" for n in design.TOKENS}


def side(design_id="alpha", tokens=BLACK, scheme=None):
    return {"design": {"id": design_id, "name": "Alpha Möbius", "group": "space"}, "scheme": scheme, "tokens": dict(tokens),
            "background": "radial-gradient(circle at 50% 45%,rgba(232,180,106,.07),transparent 55%),#0c0e18"}


def state(morph=None, **kw):
    return {**side(**kw), "morph": morph}


def morph(start=1000, duration=1000):
    return {"to": side("beta", WHITE, {"id": "aurora", "stops": ["#00ffa3", "#00e5ff"]}), "start": start, "duration": duration}


# ---------- validate ----------
def test_a_good_state_survives_and_unknown_fields_do_not():
    body = state(morph(), scheme={"id": "negative", "stops": []})
    record = design.validate({**body, "extra": "x", "morph": {**body["morph"], "evil": 1}})
    assert record["v"] == 1 and "extra" not in record and "evil" not in record["morph"]
    assert record["scheme"] == {"id": "negative", "stops": []}
    assert record["morph"]["ease"] == "smoothstep" and record["morph"]["to"]["design"]["id"] == "beta"


def broken(change):
    body = copy.deepcopy(state(morph()))
    change(body)
    return body


@pytest.mark.parametrize("change", [
    lambda b: b["design"].update(id="../evil"),
    lambda b: b["design"].update(id=""),
    lambda b: b["design"].update(id="x" * 65),
    lambda b: b["design"].update(group=None),
    lambda b: b["design"].update(name="<script>"),
    lambda b: b["design"].update(name="x" * 65),
    lambda b: b.update(design="alpha"),
    lambda b: b["tokens"].update(bg="red"),
    lambda b: b["tokens"].update(bg="#FFF"),
    lambda b: b["tokens"].update(bg="#000000;}body{display:none"),
    lambda b: b["tokens"].pop("accent2"),
    lambda b: b["tokens"].update(ink="#000000"),
    lambda b: b.update(scheme={"id": "x", "stops": ["url(x)"]}),
    lambda b: b.update(scheme={"id": "x", "stops": ["#000000"] * 17}),
    lambda b: b.update(scheme="aurora"),
    lambda b: b.update(background="url(/secret)"),
    lambda b: b.update(background="red;position:fixed"),
    lambda b: b.update(background="x" * 1001),
    lambda b: b.update(background=""),
    lambda b: b.update(morph="soon"),
    lambda b: b["morph"].update(start=float("nan")),
    lambda b: b["morph"].update(start=True),
    lambda b: b["morph"].update(start=-1),
    lambda b: b["morph"].update(duration=0),
    lambda b: b["morph"].update(duration=float("inf")),
    lambda b: b["morph"].update(duration=design.MAX_MS + 1),
    lambda b: b["morph"]["to"]["tokens"].update(bg="red"),
    lambda b: b["morph"].pop("to"),
])
def test_bad_states_are_refused(change):
    with pytest.raises(ValueError):
        design.validate(broken(change))


# ---------- current: the state at a moment ----------
def test_no_morph_is_returned_as_it_is():
    record = design.validate(state())
    assert design.current(record, 5000) == record


def test_a_scheduled_morph_has_not_started():
    now = design.current(design.validate(state(morph(start=1000))), 500)
    assert now["morph"]["progress"] == 0 and now["tokens"] == BLACK and now["design"]["id"] == "alpha"


def test_a_running_morph_mixes_the_tokens_with_smoothstep():
    record = design.validate(state(morph(start=1000, duration=1000)))
    half, quarter = design.current(record, 1500), design.current(record, 1250)
    assert half["morph"]["progress"] == .5 and half["tokens"]["bg"] == "#7f7f7f"
    assert quarter["morph"]["progress"] == .25 and quarter["tokens"]["bg"] == "#272727"  # eased .156, not .25
    assert half["design"]["id"] == "alpha" and half["morph"]["to"]["design"]["id"] == "beta"


def test_a_finished_morph_holds_on_its_target():
    now = design.current(design.validate(state(morph(start=1000, duration=1000))), 99_000)
    assert now["morph"] is None and now["design"]["id"] == "beta" and now["tokens"] == WHITE
    assert now["scheme"]["id"] == "aurora"


# ---------- the routes ----------
@pytest.fixture
def base():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(autouse=True)
def fresh():
    def clear():
        ds.path().unlink(missing_ok=True)
        server._design.update(record=None, loaded=False)
        server.last_poll.clear()
    clear()
    yield
    clear()


def ask(url, headers=None, data=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def publish(base, body, token=None):
    return ask(base + "/design", {"Content-Type": "application/json", "X-Isaya-Token": server.TOKEN if token is None else token},
               json.dumps(body).encode())


def test_nothing_published_is_a_404(base):
    assert ask(base + "/design")[0] == 404


def test_progress_comes_from_the_clock_with_no_further_publish(base):
    now = time.time() * 1000
    assert publish(base, state(morph(start=now - 500_000, duration=1_000_000)))[0] == 200
    got = json.loads(ask(base + "/design")[1])
    assert .49 < got["morph"]["progress"] < .52 and got["tokens"]["bg"] not in ("#000000", "#ffffff")
    assert publish(base, state(morph(start=now - 2000, duration=1000)))[0] == 200
    assert json.loads(ask(base + "/design")[1])["design"]["id"] == "beta"  # already over: the target holds


def test_live_says_whether_a_window_polled(base):
    publish(base, state())
    assert json.loads(ask(base + "/design")[1])["live"] is False
    ask(base + "/events?since=0")
    assert json.loads(ask(base + "/design")[1])["live"] is True


def test_publishing_needs_the_page_token(base):
    assert publish(base, state(), token="wrong")[0] == 403
    assert ask(base + "/design")[0] == 404


def test_a_bad_state_is_refused_and_the_old_one_stays(base):
    publish(base, state())
    assert publish(base, state(tokens={**BLACK, "bg": "red"}))[0] == 400
    assert json.loads(ask(base + "/design")[1])["tokens"]["bg"] == "#000000"


def test_other_websites_cannot_read_it_and_no_cors_is_offered(base):
    publish(base, state())
    assert ask(base + "/design", {"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert ask(base + "/design", {"Host": "evil.example"})[0] == 403
    code, _, headers = ask(base + "/design", {"Origin": "http://127.0.0.1:9999"})
    assert code == 200 and not [h for h in headers if h.lower().startswith("access-control")]


def test_a_post_from_another_origin_is_refused_even_with_the_token(base):
    code = ask(base + "/design", {"Origin": "http://127.0.0.1:9999", "X-Isaya-Token": server.TOKEN}, json.dumps(state()).encode())[0]
    assert code == 403


def test_the_state_survives_a_restart(base):
    publish(base, state())
    server._design.update(record=None, loaded=False)  # what a restart forgets
    got = json.loads(ask(base + "/design")[1])
    assert got["design"]["id"] == "alpha" and got["updated"] > 0


def test_a_failed_save_does_not_fail_the_publish(base, monkeypatch):
    def fail(*a, **k):
        raise PermissionError("file in use")
    monkeypatch.setattr(server.vaultlib, "write_atomic", fail)
    assert publish(base, state())[0] == 200
    assert json.loads(ask(base + "/design")[1])["design"]["id"] == "alpha"


# ---------- read(): what another app calls ----------
def test_read_asks_the_running_server(base):
    publish(base, state())
    ask(base + "/events?since=0")
    got = design.read(base, path=ds.path())
    assert got["design"]["id"] == "alpha" and got["live"] is True


def test_read_falls_back_to_the_saved_state(base):
    publish(base, state(morph(start=1000, duration=1000)))
    got = design.read("http://127.0.0.1:9", path=ds.path())  # nothing listens here
    assert got["design"]["id"] == "beta" and got["morph"] is None and got["live"] is False


def test_read_gives_none_when_nothing_is_known():
    assert design.read("http://127.0.0.1:9", path=ds.path()) is None


@pytest.mark.parametrize("text", ["{broken", "[]", '{"design": 1}'])
def test_read_ignores_a_damaged_file(text):
    ds.path().write_text(text, encoding="utf-8")
    assert design.read("http://127.0.0.1:9", path=ds.path()) is None


# ---------- the journey ----------
def journey(count=3, background=None, **kw):
    designs = [side(f"d{i}") for i in range(count)]
    if background:
        for d in designs:
            d.update(background=background, scheme={"id": "x" * 64, "stops": ["#000000"] * 16})
            d["design"].update(name="n" * 64)
    return {"designs": designs, "at": 0, "hold": 60_000, "blend": 1000, "start": time.time() * 1000 - 61_500, "mode": "order",
            "seed": 1, **kw}


def test_a_journey_is_saved_and_the_state_follows_it_without_sending_it(base):
    assert publish(base, {**state(), "journey": journey()})[0] == 200
    got = json.loads(ask(base + "/design")[1])
    assert "journey" not in got and got["design"]["id"] == "d1" and got["morph"]["to"]["design"]["id"] == "d2"
    assert len(json.loads(ds.path().read_text(encoding="utf-8"))["journey"]["designs"]) == 3


def test_the_largest_journey_fits_the_post_limit(base):
    body = {**state(), "journey": journey(design.MAX_DESIGNS, background="a" * 1000)}
    assert len(json.dumps(body)) < 200_000 and publish(base, body)[0] == 200


def test_the_page_clock_gives_the_core_examples():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("ISAYA_NEED_NODE"):
            pytest.fail("node is not installed")
        pytest.skip("node is not installed")
    vectors = Path(design.__file__).resolve().parent.parent / "tests" / "journey-vectors.json"
    done = subprocess.run([node, "--test", str(ROOT / "tests" / "js" / "journey.test.mjs")], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, cwd=str(ROOT), env={**os.environ, "ISAYA_JOURNEY_VECTORS": str(vectors)})
    assert done.returncode == 0, done.stdout + done.stderr
