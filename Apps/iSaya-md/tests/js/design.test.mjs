// Following a morph: the fake ticks below are what /api/tick sends, and the clock is the test's.
import assert from "node:assert/strict";
import {test} from "node:test";

const {blend, catchUp, follow, look, mix, progress, smooth} = await import("../../static/js/design.js");

const A = {bg: "#000000", panel: "#000000", panel2: "#000000", line: "#000000", line2: "#000000", accent: "#000000", accent2: "#000000"};
const B = Object.fromEntries(Object.keys(A).map(k => [k, "#c80064"]));
const side = (id, tokens, background) => ({design: {id, name: id, group: "orb"}, scheme: null, tokens, background});
const T0 = 1_000_000;
const DURATION = 10_000;

// The server's read at this moment: tokens mixed, progress linear; the first colours are gone.
function tickAt(now, {start = T0} = {}) {
  const k = Math.min(1, Math.max(0, (now - start) / DURATION));
  if (k >= 1) return {...side("b", B, "bg-b"), morph: null, live: true};
  const tokens = Object.fromEntries(Object.keys(A).map(n => [n, mix(A[n], B[n], smooth(k))]));
  return {...side("a", tokens, "bg-a"), morph: {to: side("b", B, "bg-b"), start, duration: DURATION, ease: "smoothstep", progress: k}, live: true};
}

const close = (hexA, hexB, slack = 2) => {
  const n = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  n(hexA).forEach((v, i) => assert.ok(Math.abs(v - n(hexB)[i]) <= slack, `${hexA} vs ${hexB}`));
};

test("smoothstep and progress", () => {
  assert.equal(smooth(0), 0);
  assert.equal(smooth(.5), .5);
  assert.equal(smooth(1), 1);
  assert.equal(progress({start: T0, duration: DURATION}, T0 - 5), 0);
  assert.equal(progress({start: T0, duration: DURATION}, T0 + DURATION * 2), 1);
});

test("between ticks the page lands on the colours the Terminal would show", () => {
  for (const readAt of [0, 1000, 4000, 7000, 9500]) {
    const tick = tickAt(T0 + readAt);
    for (const later of [0, 200, 400, 800]) {
      const now = T0 + readAt + later;
      close(look(tick, now, null, false).tokens.accent, mix(A.accent, B.accent, smooth((now - T0) / DURATION)));
    }
  }
});

test("a morph that starts in the future holds at progress 0", () => {
  const tick = tickAt(T0 - 5000);
  const view = look(tick, T0 - 4000, null, false);
  assert.equal(view.eased, 0);
  assert.equal(view.fade, 0);
  assert.deepEqual(view.tokens, A);
  assert.equal(view.morph, tick.morph);
});

test("the background fades in on top with e", () => {
  const view = look(tickAt(T0 + 5000), T0 + 5000, null, false);
  assert.deepEqual([view.base, view.next, view.fade], ["bg-a", "bg-b", .5]);
});

test("at k = 1 the page holds on the target, also on a stale tick, and guesses nothing", () => {
  const stale = tickAt(T0 + 9900);
  for (const now of [T0 + DURATION, T0 + DURATION * 50]) {
    const view = look(stale, now, null, false);
    assert.deepEqual(view.tokens, B);
    assert.equal(view.side.design.id, "b");
    assert.equal(view.morph, null);
    assert.equal(view.fade, 1);
  }
});

test("the finished tick shows the target with no overlay", () => {
  const view = look(tickAt(T0 + DURATION + 1), T0 + DURATION + 1, null, false);
  assert.deepEqual(view.tokens, B);
  assert.deepEqual([view.base, view.next, view.fade], ["bg-b", null, 0]);
});

test("a tick read at the very end cannot divide by zero", () => {
  assert.deepEqual(blend(A, B, 1, 1), B);
});

test("a late clock never moves the colours backwards past M", () => {
  const tick = tickAt(T0 + 5000);
  assert.deepEqual(look(tick, T0 + 1000, null, false).tokens, tick.tokens);
});

test("reduced motion keeps what is on the page until the end, then switches", () => {
  const now = {...A, accent: "#101010"};
  const middle = look(tickAt(T0 + 5000), T0 + 5000, now, true);
  assert.deepEqual(middle.tokens, now);
  assert.equal(middle.fade, 0);
  assert.deepEqual(look(tickAt(T0 + 5000), T0 + DURATION, now, true).tokens, B);
});

test("reduced motion on a page loaded mid-morph takes the tick's colours once", () => {
  const tick = tickAt(T0 + 5000);
  assert.deepEqual(look(tick, T0 + 5000, null, true).tokens, tick.tokens);
});

test("no morph shows the record as it is", () => {
  const view = look({...side("a", A, "bg-a"), morph: null}, T0, B, false);
  assert.deepEqual(view.tokens, A);
  assert.deepEqual([view.base, view.next, view.fade, view.eased], ["bg-a", null, 0, 0]);
});

test("reduced motion shows a change not started yet in its own colours", () => {
  assert.deepEqual(look(tickAt(T0 - 1000), T0 - 1000, B, true).tokens, A);
});

test("a change first seen under way glides from the colours on the page", () => {
  const onPage = {...A, accent: "#101010"};
  const first = catchUp(tickAt(T0 + 2500), T0 + 2500, onPage, null);
  assert.deepEqual(look(first.rec, T0 + 2500, onPage, false).tokens, onPage);
  const later = catchUp(tickAt(T0 + 5000), T0 + 5000, onPage, first.seen);
  assert.equal(later.rec.tokens, onPage);
  assert.deepEqual(look(later.rec, T0 + DURATION, onPage, false).tokens, B);
  const ahead = catchUp(tickAt(T0 - 1000), T0 - 1000, onPage, null);
  assert.equal(catchUp(tickAt(T0 + 5000), T0 + 5000, onPage, ahead.seen).rec.tokens.accent, tickAt(T0 + 5000).tokens.accent);
});

// Two changes back to back (a queued M): the second arrives while the first one's top layer is still fully visible.
test("a new picture goes on the top layer only while the layer is unseen", () => {
  const seen = []; // [picture, opacity, transition] each time the picture changes
  const style = {transition: "", opacity: 0, set background(v) { seen.push([v, Number(this.opacity), this.transition]); }};
  const before = globalThis.document;
  globalThis.document = {documentElement: {style: {setProperty() {}}}, getElementById: id => (id === "bgNext" ? {style} : {style: {}})};
  const at = (rec, progress) => ({...rec, live: false, morph: {to: rec.to, start: Date.now() - progress * DURATION, duration: DURATION, progress}});
  try {
    follow(at({...side("a", A, "bg-a"), to: side("b", B, "bg-b")}, 1));
    follow(at({...side("b", B, "bg-b"), to: side("c", A, "bg-c")}, .25));
    assert.ok(Number(style.opacity) > 0 && Number(style.opacity) < 1); // then it fades in as far as the change is
  } finally {
    follow({...side("c", A, "bg-c"), morph: null}); // no change left: the page's repaint timer stops
    globalThis.document = before;
  }
  assert.deepEqual(seen.map(s => s[0]), ["bg-b", "bg-c"]);
  for (const [picture, opacity, transition] of seen) assert.deepEqual([picture, opacity, transition], [picture, 0, "none"]);
});
