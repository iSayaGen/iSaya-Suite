import assert from "node:assert/strict";
import {test} from "node:test";
import {hoverFile, leftLink} from "../../static/js/hover-logic.js";

const link = (file, inside = []) => {
  const a = {dataset: {file}, contains: n => n === a || inside.includes(n)};
  const mk = o => ({closest: s => (s.includes("a.wl") ? a : null)});
  return {a, child: mk(), inner: inside};
};

test("hoverFile: a link's file, never the open one, never a plain element", () => {
  const {child} = link("x.md");
  assert.equal(hoverFile(child, "y.md"), "x.md");
  assert.equal(hoverFile(child, "x.md"), null);
  assert.equal(hoverFile({closest: () => null}, "y.md"), null);
  assert.equal(hoverFile(null, null), null);
});

test("leftLink: moving inside the link is not leaving", () => {
  const inner = {};
  const {child} = link("x.md", [inner]);
  assert.equal(leftLink(child, inner), false);
  assert.equal(leftLink(child, {}), true);
  assert.equal(leftLink(child, null), true);
  assert.equal(leftLink({closest: () => null}, null), false);
});
