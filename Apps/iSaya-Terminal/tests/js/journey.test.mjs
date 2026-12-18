// static/journey.js must give the answers of isaya_core.design.position: the core's shared examples (run by test_design_state.py).
import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";

const {journeyPosition, journeyOf} = createRequire(import.meta.url)("../../static/journey.js");
const VECTORS = JSON.parse(readFileSync(process.env.ISAYA_JOURNEY_VECTORS, "utf8"));

test("the shared examples", () => {
  for (const c of VECTORS) {
    const got = journeyPosition({...c.journey, designs: Array(c.journey.count).fill(null)}, c.now);
    assert.deepEqual([got.from, got.to, got.start], c.expect, c.name);
  }
});

test("saved settings become the clock: minutes to ms, fewer than two picks is random", () => {
  const J = {on: true, keys: ["b"], hold: 2, blend: 7 / 60, t0: 5, seed: 9, at: "b"};
  assert.deepEqual(journeyOf(J, ["a", "b", "c"]), {designs: ["a", "b", "c"], at: 1, hold: 120000, blend: 7000, start: 5, mode: "random", seed: 9});
  assert.equal(journeyOf({...J, keys: ["a", "b"]}, ["a", "b"]).mode, "order");
});
