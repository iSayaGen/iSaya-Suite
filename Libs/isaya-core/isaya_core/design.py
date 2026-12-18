"""The live design state: which design, colours and morph iSaya Terminal shows, for other iSaya apps to follow.

The format is formats/design.md. The Terminal publishes a schedule only when something changes ("morph from A to B,
starts then, lasts this long"); progress and the mixed tokens are worked out from the clock at each read. With a journey
it publishes the whole journey, and which design shows is worked out from the clock too.

  validate(body)          a clean record (only known fields), or ValueError
  current(record, now)    the state at that moment (ms since 1970): tokens mixed with smoothstep during a morph
  position(journey, now)  which two designs of a journey that moment is between, and when the change starts
  load(path)              the record saved in a design.json, or None
  read(url, timeout, path)   the Terminal's live state, else the saved one at `path` with live false, else None
  DEFAULT                 the built-in design an app shows when there is no state at all

Reads only: publishing (POST /design) and writing design.json stay in the Terminal. Nothing is read at import.
"""
import http.client
import json
import math
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

VERSION = 1
URL = "http://127.0.0.1:8765"
CONNECT = 0.05  # seconds: a local port that listens answers at once; a closed Terminal is the normal case and must not cost time
TOKENS = ("bg", "panel", "panel2", "line", "line2", "accent", "accent2")
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
HEX = re.compile(r"#[0-9a-f]{6}")
NAME_BAD = re.compile(r"[\x00-\x1f\x7f<>]")
BACKGROUND = re.compile(r"[A-Za-z0-9 #%.,()/_-]{1,1000}")  # no ; : { } < > or quotes: other apps put this into CSS
MAX_STOPS = 16
MAX_MS = 24 * 3600 * 1000  # a morph lasts at most a day
MAX_HOLD_MS = 7 * MAX_MS  # a journey stays on a design at most a week
MAX_DESIGNS = 64  # in one journey
MODES = ("order", "random")
# the shuffle's generator (Park-Miller): every product stays below 2^53, so JavaScript gets the same numbers
MODULUS, FACTOR, ROUND_STEP = 2147483647, 48271, 1000003

# iSaya-db's built-in design for now (its static/css/theme.css). `default: true` tells a page to keep its own look.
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


def _slug(v):
    if not isinstance(v, str) or not SLUG.fullmatch(v):
        raise ValueError("bad id")
    return v


def _colour(v):
    if not isinstance(v, str) or not HEX.fullmatch(v):
        raise ValueError("bad colour")
    return v


def _number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not -1e15 < v < 1e15:  # also refuses nan and inf
        raise ValueError("bad number")
    return v


def _whole(v, low, high):
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise ValueError("bad number")
    return v


def _side(x):
    """One design with its colours: the current one, or where a morph goes."""
    if not isinstance(x, dict) or not isinstance(x.get("design"), dict) or not isinstance(x.get("tokens"), dict):
        raise ValueError("bad design")
    d, s = x["design"], x.get("scheme")
    name = d.get("name")
    if not isinstance(name, str) or not 0 < len(name) <= 64 or NAME_BAD.search(name):
        raise ValueError("bad name")
    if s is not None:
        if not isinstance(s, dict) or not isinstance(s.get("stops"), list) or len(s["stops"]) > MAX_STOPS:
            raise ValueError("bad scheme")
        s = {"id": _slug(s.get("id")), "stops": [_colour(c) for c in s["stops"]]}
    bg = x.get("background")
    if not isinstance(bg, str) or not BACKGROUND.fullmatch(bg) or "url" in bg.lower():
        raise ValueError("bad background")
    if set(x["tokens"]) != set(TOKENS):
        raise ValueError("bad tokens")
    return {"design": {"id": _slug(d.get("id")), "name": name, "group": _slug(d.get("group"))}, "scheme": s,
            "tokens": {n: _colour(x["tokens"][n]) for n in TOKENS}, "background": bg}


def _journey(j):
    if not isinstance(j, dict) or not isinstance(j.get("designs"), list) or not 2 <= len(j["designs"]) <= MAX_DESIGNS:
        raise ValueError("bad journey")
    designs = [_side(x) for x in j["designs"]]
    if len({x["design"]["id"] for x in designs}) != len(designs):  # a design twice could follow itself
        raise ValueError("bad journey designs")
    hold, blend, start = _number(j.get("hold")), _number(j.get("blend")), _number(j.get("start"))
    if not 0 < hold <= MAX_HOLD_MS or not 0 < blend <= MAX_MS or start <= 0:
        raise ValueError("bad journey time")
    if j.get("mode") not in MODES:
        raise ValueError("bad journey mode")
    return {"designs": designs, "at": _whole(j.get("at"), 0, len(designs) - 1), "hold": hold, "blend": blend, "start": start,
            "mode": j["mode"], "seed": _whole(j.get("seed"), 0, MODULUS - 2)}


def validate(body):
    """A clean record from a published (or saved) state; raises ValueError. Only known fields survive."""
    record = {"v": VERSION, **_side(body), "morph": None}
    m = body.get("morph")
    if m is not None:
        if not isinstance(m, dict):
            raise ValueError("bad morph")
        start, duration = _number(m.get("start")), _number(m.get("duration"))
        if start <= 0 or not 0 < duration <= MAX_MS:
            raise ValueError("bad morph time")
        record["morph"] = {"to": _side(m.get("to")), "start": start, "duration": duration, "ease": "smoothstep"}
    if body.get("journey") is not None:
        record["journey"] = _journey(body["journey"])
    if body.get("updated") is not None:
        record["updated"] = _number(body["updated"])
    return record


def _mix(a, b, k):
    """Two #rrggbb colours mixed, cut down to whole numbers like the page's mixRGB."""
    ca, cb = (bytes.fromhex(c[1:]) for c in (a, b))
    return "#" + "".join(f"{int(x + (y - x) * k):02x}" for x, y in zip(ca, cb))


def _shuffle(seed, round_number, count):
    """The places 0..count-1 in the order of one round: the same for the same three numbers, here and in JavaScript."""
    x = 1 + (seed + round_number % (MODULUS - 1) * ROUND_STEP) % (MODULUS - 1)
    for _ in range(4):
        x = x * FACTOR % MODULUS
    places = list(range(count))
    for i in range(count - 1, 0, -1):
        x = x * FACTOR % MODULUS
        j = x % (i + 1)
        places[i], places[j] = places[j], places[i]
    return places


def _round(journey, r):
    """One round's order. Round 0 starts with the design at `at`; no round starts with the design the one before ended on.
    Only for 3 designs or more: swapping the first two then never moves a round's last, so no earlier round is needed."""
    count, seed = len(journey["designs"]), journey["seed"]
    order = _shuffle(seed, r, count)
    if r == 0:
        first = order.index(journey["at"])
        order[0], order[first] = order[first], order[0]
    elif order[0] == (_round(journey, 0) if r == 1 else _shuffle(seed, r - 1, count))[-1]:
        order[0], order[1] = order[1], order[0]
    return order


def position(journey, now):
    """(from, to, start) at this moment: the journey shows designs[from], and the change to designs[to] starts at `start`
    (ms since 1970; in the past while it runs). Arithmetic only, however long ago the journey began. Before its start:
    the first stay."""
    count, period = len(journey["designs"]), journey["hold"] + journey["blend"]
    n = max(0, math.floor((now - journey["start"]) / period))

    def place(step):
        if journey["mode"] == "order" or count == 2:  # two designs can only take turns
            return (journey["at"] + step) % count
        return _round(journey, step // count)[step % count]

    return place(n), place(n + 1), journey["start"] + n * period + journey["hold"]


def current(record, now=None):
    """The state at this moment (ms since 1970, default now). With a journey the design and the next change come from the
    clock, and the journey itself is left out. Without one, a finished morph holds on its target until the next publish."""
    journey = record.get("journey")
    if journey is None and not record.get("morph"):
        return record
    now = time.time() * 1000 if now is None else now
    if journey is not None:
        record = {k: v for k, v in record.items() if k != "journey"}
        m = record["morph"]
        # a change that ends where the journey begins (the M key) still counts until then
        if not (m and now < journey["start"] and m["start"] + m["duration"] <= journey["start"]):
            here, there, start = position(journey, now)
            record.update(journey["designs"][here])
            record["morph"] = {"to": journey["designs"][there], "start": start, "duration": journey["blend"], "ease": "smoothstep"}
    m = record["morph"]
    k = min(1.0, max(0.0, (now - m["start"]) / m["duration"]))
    if k >= 1:
        return {**record, **m["to"], "morph": None}
    eased = k * k * (3 - 2 * k)
    tokens = {n: _mix(record["tokens"][n], m["to"]["tokens"][n], eased) for n in TOKENS}
    return {**record, "tokens": tokens, "morph": {**m, "progress": k}}


def load(path):
    """The record saved in this design.json, or None if there is none or it cannot be used. Never raises for a bad file."""
    try:
        return validate(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        return None


def read(url=URL, timeout=0.3, path=None):
    """The state now, for other apps: from the running Terminal, else the saved state at `path` (the Terminal's
    design.json) with live false. None if neither is there, or no path is given. Never raises."""
    try:
        where = urlsplit(url)
        conn = http.client.HTTPConnection(where.hostname, where.port or 80, timeout=min(timeout, CONNECT))  # never through a system proxy
        try:
            conn.connect()
            conn.sock.settimeout(timeout)
            conn.request("GET", "/design")
            answer = conn.getresponse()
            if answer.status != 200:
                raise ValueError(answer.status)
            return json.loads(answer.read())
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        record = load(path) if path is not None else None
        return {**current(record), "live": False} if record else None
