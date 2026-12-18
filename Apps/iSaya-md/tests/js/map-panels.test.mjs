// The words and rows under the sphere.
import assert from "node:assert/strict";
import {test} from "node:test";

class Channel { postMessage() {} }
globalThis.BroadcastChannel = Channel;
const {hintParts, linkRows, outlineRows, placeOf, syncState} = await import("../../static/js/map-panels.js");

const text = parts => parts.map(p => p.t).join("");

test("hint: names the arm, counts files, tells about the back and how to let go", () => {
  assert.match(text(hintParts({name: "", count: 0})), /^Hover a tree arm/);
  assert.match(text(hintParts({name: "", count: 0, unfolded: true})), /^Hover a branch/);
  const one = hintParts({name: "Workbench", count: 1, held: true});
  assert.equal(text(one), "Arm Workbench · 1 file lit · click again to let go");
  assert.equal(one[1].b, true);
  assert.equal(text(hintParts({name: "Workbench", count: 4, back: 2})), "Arm Workbench · 4 files lit · 2 on the back, drag to turn");
  assert.equal(text(hintParts({name: "Workbench", count: 4, back: 2, unfolded: true})), "Arm Workbench · 4 files lit");
});

test("sync line: live, window closed, away, never seen, and no Terminal folder", () => {
  const status = {terminal: {found: true, start: "python launch.py", reason: ""}};
  assert.deepEqual(syncState(status, {live: true, isDefault: false, name: "Night Earth"}), {off: false, text: "Follows iSaya Terminal · Night Earth", how: ""});
  assert.deepEqual(syncState(status, {live: false, isDefault: false, name: "x"}), {off: true, text: "iSaya Terminal is closed · last design kept", how: "Open it from the Start menu"});
  assert.equal(syncState(status, {live: false, isDefault: false, name: "x", onward: true}).text, "iSaya Terminal is closed · journey goes on");
  assert.deepEqual(syncState(status, {live: false, isDefault: true, name: "x"}), {off: true, text: "iSaya Terminal not seen yet · default design", how: "Open it from the Start menu"});
  const lost = {terminal: {found: false, start: "", reason: "Terminal folder not found."}};
  assert.deepEqual(syncState(lost, {live: true, name: "x"}), {off: true, text: "Terminal folder not found.", how: ""});
  assert.equal(syncState(null, null).text, "Follows iSaya Terminal");
});

test("outline: indented by level below the highest", () => {
  const rows = outlineRows({headings: [{level: 2, text: "A", line: 3}, {level: 3, text: "B", line: 9}, {level: 4, text: "C", line: 12}]});
  assert.deepEqual(rows.map(r => r.indent), [0, 1, 2]);
  assert.deepEqual(outlineRows(null), []);
});

test("links: resolved, missing and ambiguous (with places), and backlinks", () => {
  const rows = [
    {id: "a", name: "a.md", source: "project", project: "alpha", links: [
      {status: "ok", to: "b", target: "b"}, {status: "ok", to: "b", target: "b"},
      {status: "missing", to: null, target: "ghost"},
      {status: "ambiguous", to: null, target: "README", candidates: ["c", "d"]},
    ], backlinks: ["e", "h"]},
    {id: "b", name: "b.md", source: "workbench", project: null},
    {id: "c", name: "README.md", source: "project", project: "alpha"},
    {id: "d", name: "README.md", source: "library", project: null},
    {id: "e", name: "e.md", source: "project", project: "beta"},
    {id: "h", name: "h.md", source: "project", project: "beta", hidden: true},
  ];
  const byId = new Map(rows.map(r => [r.id, r]));
  const out = linkRows(byId.get("a"), byId);
  assert.deepEqual(out.map(r => [r.dir, r.state, r.label]), [["out", "ok", "b.md"], ["out", "missing", "ghost"], ["out", "ambiguous", "README"], ["back", "ok", "e.md"]]);
  assert.deepEqual(out[2].candidates.map(c => c.place), ["alpha", "Library"]);
  assert.equal(out[0].place, "Workbench");
  assert.equal(linkRows(byId.get("a"), byId, true).length, 5);
  assert.deepEqual(linkRows(null, byId), []);
  assert.equal(placeOf(byId.get("d")), "Library");
});
