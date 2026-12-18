"""design: validate, the morph at a moment, load and read. Ported from the Terminal's test_design_state.py (all but the
Terminal's own routes). Fixtures are synthetic; files live in tmp_path; the HTTP test runs a stub on a free port."""
import copy
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from isaya_core import design as ds

BLACK = {n: "#000000" for n in ds.TOKENS}
WHITE = {n: "#ffffff" for n in ds.TOKENS}
CLOSED = "http://127.0.0.1:9"  # nothing listens here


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
    record = ds.validate({**body, "extra": "x", "morph": {**body["morph"], "evil": 1}})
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
    lambda b: b["tokens"].update(bg="#FFFFFF"),  # upper case is refused too
    lambda b: b["tokens"].update(bg="#000000;}body{display:none"),
    lambda b: b["tokens"].pop("accent2"),
    lambda b: b["tokens"].update(ink="#000000"),
    lambda b: b.update(scheme={"id": "x", "stops": ["url(x)"]}),
    lambda b: b.update(scheme={"id": "x", "stops": ["#000000"] * 17}),
    lambda b: b.update(scheme="aurora"),
    lambda b: b.update(background="url(/secret)"),
    lambda b: b.update(background="URL(x)"),
    lambda b: b.update(background="url(//any-host/x.png)"),  # an outside website: the "url" check refuses it
    lambda b: b.update(background="linear-gradient(#000, #111), uRl(//any-host/x.png)"),
    lambda b: b.update(background="red;position:fixed"),
    lambda b: b.update(background="#000 }</style><script>"),
    lambda b: b.update(background="'x'"),
    lambda b: b.update(background="x" * 1001),
    lambda b: b.update(background=""),
    lambda b: b.update(morph="soon"),
    lambda b: b["morph"].update(start=float("nan")),
    lambda b: b["morph"].update(start=True),
    lambda b: b["morph"].update(start=-1),
    lambda b: b["morph"].update(duration=0),
    lambda b: b["morph"].update(duration=float("inf")),
    lambda b: b["morph"].update(duration=ds.MAX_MS + 1),
    lambda b: b["morph"]["to"]["tokens"].update(bg="red"),
    lambda b: b["morph"].pop("to"),
    lambda b: b.update(updated="soon"),
])
def test_bad_states_are_refused(change):
    with pytest.raises(ValueError):
        ds.validate(broken(change))


# ---------- current: the state at a moment ----------
def test_no_morph_is_returned_as_it_is():
    record = ds.validate(state())
    assert ds.current(record, 5000) == record


def test_a_scheduled_morph_has_not_started():
    now = ds.current(ds.validate(state(morph(start=1000))), 500)
    assert now["morph"]["progress"] == 0 and now["tokens"] == BLACK and now["design"]["id"] == "alpha"


def test_morph_at_zero_half_and_one():
    record = ds.validate(state(morph(start=1000, duration=1000)))
    zero, half, quarter, one = (ds.current(record, t) for t in (1000, 1500, 1250, 2000))
    assert zero["morph"]["progress"] == 0 and zero["tokens"] == BLACK
    assert half["morph"]["progress"] == .5 and half["tokens"]["bg"] == "#7f7f7f"
    assert quarter["morph"]["progress"] == .25 and quarter["tokens"]["bg"] == "#272727"  # eased .156, not .25
    assert half["design"]["id"] == "alpha" and half["morph"]["to"]["design"]["id"] == "beta"
    assert one["morph"] is None and one["tokens"] == WHITE and one["design"]["id"] == "beta"


def test_a_finished_morph_holds_on_its_target():
    now = ds.current(ds.validate(state(morph(start=1000, duration=1000))), 99_000)
    assert now["morph"] is None and now["design"]["id"] == "beta" and now["tokens"] == WHITE
    assert now["scheme"]["id"] == "aurora"


# ---------- load and read ----------
def test_load_reads_a_saved_record(tmp_path):
    f = tmp_path / "design.json"
    f.write_text(json.dumps({**state(), "updated": 5}), encoding="utf-8")
    assert ds.load(f)["design"]["id"] == "alpha" and ds.load(str(f))["updated"] == 5


@pytest.mark.parametrize("text", ["{broken", "[]", '{"design": 1}', ""])
def test_a_damaged_file_gives_none(tmp_path, text):
    f = tmp_path / "design.json"
    f.write_text(text, encoding="utf-8")
    assert ds.load(f) is None
    assert ds.read(CLOSED, path=f) is None
    assert f.read_text(encoding="utf-8") == text  # never touched


def test_read_falls_back_to_the_saved_state(tmp_path):
    f = tmp_path / "design.json"
    f.write_text(json.dumps(state(morph(start=1000, duration=1000))), encoding="utf-8")
    got = ds.read(CLOSED, path=f)
    assert got["design"]["id"] == "beta" and got["morph"] is None and got["live"] is False


def test_read_gives_none_when_nothing_is_known(tmp_path):
    assert ds.read(CLOSED) is None
    assert ds.read(CLOSED, path=tmp_path / "design.json") is None
    assert list(tmp_path.iterdir()) == []


def test_read_is_fast_when_the_server_is_down():
    t0 = time.monotonic()
    assert ds.read(CLOSED, timeout=0.3) is None
    assert time.monotonic() - t0 < 2


@pytest.fixture
def stub():
    """A stand-in for the Terminal's GET /design on a free port."""
    reply = {"code": 200, "body": b""}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/design":
                self.send_error(404)
                return
            self.send_response(reply["code"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(reply["body"])

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", reply
    srv.shutdown()
    srv.server_close()


def test_read_asks_the_running_server(stub, tmp_path):
    url, reply = stub
    reply["body"] = json.dumps({**ds.current(ds.validate(state())), "live": True}).encode()
    f = tmp_path / "design.json"
    f.write_text(json.dumps(state(design_id="saved")), encoding="utf-8")
    got = ds.read(url, path=f)
    assert got["design"]["id"] == "alpha" and got["live"] is True  # the server wins over the file


def test_read_uses_the_file_when_the_server_has_nothing(stub, tmp_path):
    url, reply = stub
    reply["code"] = 404
    f = tmp_path / "design.json"
    f.write_text(json.dumps(state(design_id="saved")), encoding="utf-8")
    assert ds.read(url, path=f)["design"]["id"] == "saved"
    reply.update(code=200, body=b"{not json")
    assert ds.read(url, path=f)["design"]["id"] == "saved"


def test_default_is_a_valid_design():
    record = ds.validate(ds.DEFAULT)
    assert record["tokens"] == ds.DEFAULT["tokens"] and ds.DEFAULT["default"] is True and ds.DEFAULT["live"] is False


# ---------- the journey ----------
VECTORS = json.loads((Path(__file__).parent / "journey-vectors.json").read_text(encoding="utf-8"))


def journey(ids=("alpha", "beta", "gamma"), **kw):
    designs = [side(i, BLACK if n % 2 == 0 else WHITE) for n, i in enumerate(ids)]
    return {"designs": designs, "at": 0, "hold": 1000, "blend": 1000, "start": 10_000, "mode": "order", "seed": 7, **kw}


def travelling(morph=None, **kw):
    return ds.validate({**state(morph), "journey": journey(**kw)})


@pytest.mark.parametrize("case", VECTORS, ids=[c["name"] for c in VECTORS])
def test_position_gives_the_shared_examples(case):
    j = {**case["journey"], "designs": [None] * case["journey"]["count"]}
    assert list(ds.position(j, case["now"])) == case["expect"]


@pytest.mark.parametrize("count", [2, 3, 4, 17])
@pytest.mark.parametrize("seed", [0, 5, 99])
def test_random_never_repeats_and_every_round_shows_every_design(count, seed):
    j = {"designs": [None] * count, "at": count - 1, "hold": 1, "blend": 1, "start": 1, "mode": "random", "seed": seed}
    seen = []
    for step in range(count * 40):
        here, there, _ = ds.position(j, 1 + step * 2)
        assert here != there
        seen.append(here)
    assert seen[0] == count - 1  # it starts on the design showing
    for r in range(40):
        assert sorted(seen[r * count:(r + 1) * count]) == list(range(count))


def test_current_works_out_the_journey_from_the_clock_and_leaves_it_out():
    record = travelling()
    stay = ds.current(record, 10_500)
    assert "journey" not in stay and stay["design"]["id"] == "alpha" and stay["tokens"] == BLACK
    assert stay["morph"]["to"]["design"]["id"] == "beta" and stay["morph"]["start"] == 11_000 and stay["morph"]["progress"] == 0
    half = ds.current(record, 11_500)
    assert half["morph"]["progress"] == .5 and half["tokens"]["bg"] == "#7f7f7f"
    later = ds.current(record, 10_000 + 7 * 2000 + 10)
    assert later["design"]["id"] == "beta" and later["morph"]["to"]["design"]["id"] == "gamma"
    assert ds.validate(later).get("journey") is None


def test_current_before_the_start_shows_the_first_design():
    now = ds.current(travelling(at=2), 1)
    assert now["design"]["id"] == "gamma" and now["morph"]["start"] == 11_000


def test_a_change_that_ends_where_the_journey_begins_counts_until_then():
    quick = {"to": side("gamma", WHITE), "start": 6000, "duration": 4000}
    record = travelling(morph=quick, at=2)
    mid = ds.current(record, 8000)
    assert mid["design"]["id"] == "alpha" and mid["morph"]["to"]["design"]["id"] == "gamma" and "journey" not in mid
    after = ds.current(record, 10_500)
    assert after["design"]["id"] == "gamma" and after["morph"]["to"]["design"]["id"] == "alpha"


@pytest.mark.parametrize("change", [
    {"designs": "x"}, {"designs": [side("alpha")]}, {"designs": [side("alpha"), side("alpha")]},
    {"designs": [side("alpha"), {**side("beta"), "background": "red;x"}]},
    {"designs": [side(f"d{i}") for i in range(ds.MAX_DESIGNS + 1)]},
    {"at": 3}, {"at": -1}, {"at": 0.0}, {"at": True}, {"hold": 0}, {"hold": ds.MAX_HOLD_MS + 1}, {"blend": 0},
    {"blend": ds.MAX_MS + 1}, {"start": 0}, {"start": float("nan")}, {"start": 10 ** 400}, {"mode": "shuffle"},
    {"seed": -1}, {"seed": 2147483646}, {"seed": 1.5}, {"seed": None},
])
def test_a_bad_journey_is_refused(change):
    with pytest.raises(ValueError):
        ds.validate({**state(), "journey": {**journey(), **change}})


def test_load_keeps_the_journey_and_drops_a_broken_file(tmp_path):
    path = tmp_path / "design.json"
    path.write_text(json.dumps({**state(), "journey": journey()}), encoding="utf-8")
    assert ds.load(path)["journey"]["mode"] == "order"
    assert "journey" not in ds.read(CLOSED, path=path)
    path.write_text(json.dumps({**state(), "journey": {"designs": []}}), encoding="utf-8")
    assert ds.load(path) is None
