"""The page following the Terminal's design: the morph maths of design_math.js under Node (ported from iSaya-md's own tests),
and the wiring (design.js polls /api/design from page load, the two background layers sit under the frame, no falling letters)."""
import re
import shutil
import subprocess
import json
from pathlib import Path

import pytest

from isaya_db import server

STATIC = Path(server.STATIC)
JS = STATIC / "js"
NODE = shutil.which("node")

# Fake answers of /api/design at a moment: tokens already mixed, progress linear; the first colours are gone. The clock is the test's.
SCRIPT = """
import assert from "node:assert/strict";
const {blend, catchUp, look, mix, progress, smooth, TOKENS} = await import(%(math)s);

const A = {bg: "#000000", panel: "#000000", panel2: "#000000", line: "#000000", line2: "#000000", accent: "#000000", accent2: "#000000"};
const B = Object.fromEntries(Object.keys(A).map((k) => [k, "#c80064"]));
const side = (id, tokens, background) => ({design: {id, name: id, group: "orb"}, scheme: null, tokens, background});
const T0 = 1_000_000;
const DURATION = 10_000;

function answerAt(now, {start = T0} = {}) {
  const k = Math.min(1, Math.max(0, (now - start) / DURATION));
  if (k >= 1) return {...side("b", B, "bg-b"), morph: null, live: true};
  const tokens = Object.fromEntries(Object.keys(A).map((n) => [n, mix(A[n], B[n], smooth(k))]));
  return {...side("a", tokens, "bg-a"), morph: {to: side("b", B, "bg-b"), start, duration: DURATION, ease: "smoothstep", progress: k}, live: true};
}
const close = (hexA, hexB, slack = 2) => {
  const n = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  n(hexA).forEach((v, i) => assert.ok(Math.abs(v - n(hexB)[i]) <= slack, `${hexA} vs ${hexB}`));
};
const done = [];
const test = (name, fn) => { fn(); done.push(name); };

test("the seven tokens of the contract", () => assert.deepEqual(TOKENS, Object.keys(A)));

test("smoothstep and progress", () => {
  assert.equal(smooth(0), 0); assert.equal(smooth(.5), .5); assert.equal(smooth(1), 1);
  assert.equal(progress({start: T0, duration: DURATION}, T0 - 5), 0);
  assert.equal(progress({start: T0, duration: DURATION}, T0 + DURATION * 2), 1);
});

test("mix rounds per channel", () => {
  assert.equal(mix("#000000", "#ffffff", .5), "#808080");
  assert.equal(mix("#ff5a2c", "#2de2a6", 0), "#ff5a2c");
  assert.equal(mix("#ff5a2c", "#2de2a6", 1), "#2de2a6");
});

test("between answers the page lands on the colours the Terminal would show", () => {
  for (const readAt of [0, 1000, 4000, 7000, 9500]) {
    const answer = answerAt(T0 + readAt);
    for (const later of [0, 200, 400, 800]) {
      const now = T0 + readAt + later;
      close(look(answer, now, null, false).tokens.accent, mix(A.accent, B.accent, smooth((now - T0) / DURATION)));
    }
  }
});

test("a morph that starts in the future holds at progress 0", () => {
  const answer = answerAt(T0 - 5000);
  const view = look(answer, T0 - 4000, null, false);
  assert.equal(view.eased, 0); assert.equal(view.fade, 0); assert.deepEqual(view.tokens, A); assert.equal(view.morph, answer.morph);
});

test("the background fades in on top with e", () => {
  const view = look(answerAt(T0 + 5000), T0 + 5000, null, false);
  assert.deepEqual([view.base, view.next, view.fade], ["bg-a", "bg-b", .5]);
});

test("at k = 1 the page holds on the target, also on a stale answer, and guesses nothing", () => {
  const stale = answerAt(T0 + 9900);
  for (const now of [T0 + DURATION, T0 + DURATION * 50]) {
    const view = look(stale, now, null, false);
    assert.deepEqual(view.tokens, B); assert.equal(view.side.design.id, "b"); assert.equal(view.morph, null); assert.equal(view.fade, 1);
  }
});

test("the finished answer shows the target with no overlay", () => {
  const view = look(answerAt(T0 + DURATION + 1), T0 + DURATION + 1, null, false);
  assert.deepEqual(view.tokens, B);
  assert.deepEqual([view.base, view.next, view.fade], ["bg-b", null, 0]);
});

test("an answer read at the very end cannot divide by zero", () => assert.deepEqual(blend(A, B, 1, 1), B));

test("a late clock never moves the colours backwards past M", () => {
  const answer = answerAt(T0 + 5000);
  assert.deepEqual(look(answer, T0 + 1000, null, false).tokens, answer.tokens);
});

test("reduced motion keeps what is on the page until the end, then switches", () => {
  const now = {...A, accent: "#101010"};
  const middle = look(answerAt(T0 + 5000), T0 + 5000, now, true);
  assert.deepEqual(middle.tokens, now); assert.equal(middle.fade, 0);
  assert.deepEqual(look(answerAt(T0 + 5000), T0 + DURATION, now, true).tokens, B);
});

test("reduced motion on a page loaded mid-morph takes the answer's colours once", () => {
  const answer = answerAt(T0 + 5000);
  assert.deepEqual(look(answer, T0 + 5000, null, true).tokens, answer.tokens);
});

test("reduced motion shows a change not started yet in its own colours", () => {
  assert.deepEqual(look(answerAt(T0 - 1000), T0 - 1000, B, true).tokens, A);
});

test("a change first seen under way glides from the colours on the page", () => {
  const onPage = {...A, accent: "#101010"};
  const first = catchUp(answerAt(T0 + 2500), T0 + 2500, onPage, null);
  assert.deepEqual(look(first.rec, T0 + 2500, onPage, false).tokens, onPage);
  const later = catchUp(answerAt(T0 + 5000), T0 + 5000, onPage, first.seen);
  assert.equal(later.rec.tokens, onPage);
  assert.deepEqual(look(later.rec, T0 + DURATION, onPage, false).tokens, B);
  const ahead = catchUp(answerAt(T0 - 1000), T0 - 1000, onPage, null);
  assert.equal(catchUp(answerAt(T0 + 5000), T0 + 5000, onPage, ahead.seen).rec.tokens.accent, answerAt(T0 + 5000).tokens.accent);
});

test("no morph shows the record as it is", () => {
  const view = look({...side("a", A, "bg-a"), morph: null}, T0, B, false);
  assert.deepEqual(view.tokens, A);
  assert.deepEqual([view.base, view.next, view.fade, view.eased], ["bg-a", null, 0, 0]);
});

console.log(JSON.stringify(done));
"""


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_morph_maths():
    script = SCRIPT % {"math": json.dumps((JS / "design_math.js").as_uri())}
    run = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert run.returncode == 0, run.stderr
    assert len(json.loads(run.stdout)) == 15


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_design_js_polls_the_route_and_paints_tokens_and_layers():
    code = read("js/design.js")
    assert '"/api/design"' in code and "setTimeout(poll" in code and "setInterval(poll" not in code  # never two calls at once
    assert "STEP_MS = 400" in code and "POLL_MS = 1000" in code
    assert "documentElement.style" in code and '"bgNow"' in code and '"bgNext"' in code
    assert "prefers-reduced-motion" in code and "record.default" in code
    assert "canvas" not in code and "requestAnimationFrame" not in code  # no falling letters: kept off, as in iSaya-md


def test_main_starts_the_design_at_page_load():
    code = read("js/main.js")
    assert 'import * as design from "./design.js";' in code and re.search(r"^design\.start\(\);", code, re.M)


def test_the_background_layers_sit_under_the_frame():
    page = read("index.html")
    assert page.index('id="bgNow"') < page.index('id="bgNext"') < page.index('class="shell"')
    css = read("css/shell.css")
    assert re.search(r"\.bg \{[^}]*position: fixed;[^}]*z-index: 0;[^}]*pointer-events: none;", css)
    assert re.search(r"\.shell \{[^}]*position: relative; z-index: 1;", css)
    assert "#bgNext { transition: none; }" in css


def test_the_design_tokens_are_all_on_root():
    from isaya_db import design, corelink
    from pathlib import Path
    from isaya_db.settings import Settings
    core = corelink.load(Settings(home=Path("unused")))[0]
    root = re.search(r":root\s*\{(.*?)\}", design.tokens_file(core).read_text(encoding="utf-8"), re.S)[1]  # the core's tokens.css
    for name in ("bg", "panel", "panel2", "line", "line2", "accent", "accent2"):
        assert re.search(rf"--{name}:\s*#[0-9a-f]{{6}};", root), name
