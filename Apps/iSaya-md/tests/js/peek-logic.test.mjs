import assert from "node:assert/strict";
import test from "node:test";
import {cardBox, createLatest, peekTarget, wantsPeek} from "../../static/js/peek-logic.js";

const el = (tagName, cls, dataset) => ({tagName, classList: {contains: c => c === cls}, dataset});

test("a link or mention that names one file is peekable", () => {
  assert.deepEqual(peekTarget(el("A", "wl", {file: "f1"})), {file: "f1", heading: null});
  assert.deepEqual(peekTarget(el("A", "wl", {file: "f1", heading: "intro"})), {file: "f1", heading: "intro"});
  assert.deepEqual(peekTarget(el("CODE", "lp", {file: "f2"})), {file: "f2", heading: null});
});

test("ambiguous, same-file, external and plain elements are not peekable", () => {
  assert.equal(peekTarget(el("A", "wl", {cand: "a b"})), null);
  assert.equal(peekTarget(el("A", "wl", {file: "f1", cand: "a b"})), null);
  assert.equal(peekTarget(el("A", "wl", {jump: "intro"})), null);
  assert.equal(peekTarget(el("A", "wl", {jump: ""})), null);
  assert.equal(peekTarget(el("A", "", {file: "f1"})), null);
  assert.equal(peekTarget(el("CODE", "wl", {file: "f1"})), null);
  assert.equal(peekTarget(el("A", "wl", {})), null);
  assert.equal(peekTarget(null), null);
});

test("only a plain Ctrl or Cmd left click peeks", () => {
  assert.equal(wantsPeek({button: 0, ctrlKey: true}), true);
  assert.equal(wantsPeek({button: 0, metaKey: true}), true);
  assert.equal(wantsPeek({button: 0}), false);
  assert.equal(wantsPeek({button: 1, ctrlKey: true}), false);
  assert.equal(wantsPeek({button: 0, ctrlKey: true, shiftKey: true}), false);
});

test("the card sits at the bottom of the panel: 74 % high and 560 wide at most, or full width and 82 % high when narrow", () => {
  const wide = cardBox({left: 100, top: 50, width: 900, height: 500}, false);
  assert.deepEqual([wide.width, wide.height, wide.left, wide.top], [560, 370, 270, 180]);
  const small = cardBox({left: 0, top: 0, width: 400, height: 700}, false);
  assert.equal(small.width, 376);
  const narrow = cardBox({left: 0, top: 0, width: 380, height: 800}, true);
  assert.deepEqual([narrow.left, narrow.width, narrow.height, narrow.top], [0, 380, 656, 144]);
  assert.deepEqual(narrow.veil, {left: 0, top: 0, width: 380, height: 800});
});

test("only the newest request may show its answer", () => {
  const latest = createLatest();
  const a = latest.next();
  const b = latest.next();
  assert.equal(latest.is(a), false);
  assert.equal(latest.is(b), true);
  latest.cancel();
  assert.equal(latest.is(b), false);
});
