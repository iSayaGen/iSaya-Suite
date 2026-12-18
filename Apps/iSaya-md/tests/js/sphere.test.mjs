// The Map's maths: where points sit, the turn, colours, names, the unfold.
import assert from "node:assert/strict";
import {test} from "node:test";

const sp = await import("../../static/js/sphere.js");

const file = (id, source, project = null, extra = {}) => ({id, name: `${id}.md`, source, project, where: "repo", ...extra});
const sample = () => [
  file("0003", "project", "zeta"), file("0001", "project", "alpha"), file("0002", "project", "Beta"),
  file("0004", "project", "alpha"), file("0005", "workbench"), file("0006", "library"),
];
const near = (a, b, e = 1e-9) => assert.ok(Math.abs(a - b) < e, `${a} vs ${b}`);

test("caps: projects by name ignoring case, then Workbench, then Library; Workbench and Library always there", () => {
  assert.deepEqual(sp.capsOf(sample()).map(c => c.arm), ["proj:alpha", "proj:Beta", "proj:zeta", "src:workbench", "src:library"]);
  assert.deepEqual(sp.capsOf([]).map(c => c.key), ["s:workbench", "s:library"]);
});

test("placement does not depend on the order the list arrives in", () => {
  const a = sp.place(sample()), b = sp.place(sample().reverse());
  for (const [id, v] of a.pos) assert.deepEqual(b.pos.get(id), v);
  assert.equal(a.pos.size, 6);
});

test("every point sits on the sphere, and apart from its neighbours", () => {
  const files = Array.from({length: 300}, (_, i) => file(String(i).padStart(4, "0"), "project", i % 3 ? "a" : "b"));
  const L = sp.place(files);
  const seen = new Set();
  for (const v of L.pos.values()) {
    near(Math.hypot(...v), 1, 1e-9);
    seen.add(v.map(n => n.toFixed(5)).join());
  }
  assert.equal(seen.size, 300);
});

test("a new file in one project leaves every other cap where it was", () => {
  const before = sp.place(sample());
  const after = sp.place([...sample(), file("0007", "project", "alpha")]);
  for (const f of sample().filter(f => f.project !== "alpha")) assert.deepEqual(after.pos.get(f.id), before.pos.get(f.id));
  assert.deepEqual(after.centers, before.centers);
});

test("a big cap stays inside its reach", () => {
  const files = Array.from({length: 1200}, (_, i) => file(String(i).padStart(5, "0"), "project", "only"));
  const L = sp.place(files);
  const c = L.centers[0];
  const widest = Math.max(...[...L.pos.values()].map(v => Math.acos(Math.min(1, v[0] * c[0] + v[1] * c[1] + v[2] * c[2]))));
  assert.ok(widest <= sp.reach(L.caps.length) + 1e-6, String(widest));
});

test("faceAngles puts the point at the front of the view", () => {
  for (const v of [[0.6, 0.3, 0.74], [-0.8, -0.2, -0.5], [0.1, 0.9, 0.2]]) {
    const u = sp.vnorm(v), {a, b} = sp.faceAngles(u);
    const p = sp.rotate(u, a, b);
    near(p[0], 0, 1e-9);
    assert.ok(p[2] > 0.4);
    if (Math.abs(b) < sp.MAX_PITCH) near(p[1], 0, 1e-9);
  }
});

test("the turn is a slow smoothstep that ends exactly on the target, the short way round", () => {
  const view = {a: 3.0, b: 0, turn: null};
  const target = sp.vnorm([Math.sin(-3.0), 0.2, Math.cos(-3.0)]); // a = -3.0: a short way through pi, not 6 the other way
  sp.startTurn(view, target, 1000);
  assert.equal(view.turn.dur, 1800);
  assert.ok(Math.abs(view.turn.da) < 0.5);
  assert.equal(sp.stepTurn(view, 1000), true);
  near(view.a, 3.0);
  sp.stepTurn(view, 1900); // half way: smoothstep(.5) = .5
  near(view.a, 3.0 + view.turn.da / 2);
  const da = view.turn.da;
  assert.equal(sp.stepTurn(view, 2800), false);
  assert.equal(view.turn, null);
  near(view.a, 3.0 + da);
});

test("reduced motion jumps at once", () => {
  const view = {a: 0, b: 0, turn: null};
  sp.startTurn(view, sp.vnorm([1, 0, 1]), 0, {reduced: true});
  near(view.a, Math.PI / 4);
  assert.equal(view.turn, null);
});

test("nothing turns the view by itself except a started turn and the slow drift", () => {
  const view = {a: 0.4, b: 0.2, turn: null};
  sp.stepTurn(view, 123456);
  assert.equal(view.a, 0.4);
  sp.drift(view, 50, 0.012);
  assert.ok(view.a > 0.4 && view.a < 0.4007);
  sp.drift(view, 100000, 0.012); // a long pause is capped, never a jump
  assert.ok(view.a < 0.402);
});

const BASE = {accent: "#ff5a2c", accent2: "#ff8a4c", blue: "#4aa3ff"};
const caps = sp.capsOf(sample());

test("colours: tokens by kind without a scheme", () => {
  assert.deepEqual(sp.pointColours(caps, BASE, null), ["#ff5a2c", "#ff5a2c", "#ff5a2c", "#ff8a4c", "#4aa3ff"]);
});

test("colours: stops are used by cap in order, round and round", () => {
  const scheme = {id: "aurora", stops: ["#00ffa3", "#00e5ff"]};
  assert.deepEqual(sp.pointColours(caps, BASE, scheme), ["#00ffa3", "#00e5ff", "#00ffa3", "#00e5ff", "#00ffa3"]);
});

test("colours: negative turns each hue half way round", () => {
  const out = sp.pointColours(caps, BASE, {id: "negative", stops: []});
  assert.equal(sp.oppositeHue("#ff0000"), "#00ffff");
  assert.equal(sp.oppositeHue("#00ff00"), "#ff00ff");
  assert.equal(sp.oppositeHue("#808080"), "#808080");
  assert.equal(out[3], sp.oppositeHue(BASE.accent2));
  assert.notEqual(out[0], BASE.accent);
});

test("colours: a morph blends to the target scheme by eased, with a stagger, and holds on it", () => {
  const morph = {to: {scheme: {id: "x", stops: ["#0000ff"]}}};
  assert.deepEqual(sp.sceneColours(caps, BASE, null, morph, 0), sp.pointColours(caps, BASE, null));
  assert.deepEqual(sp.sceneColours(caps, BASE, null, morph, 1), caps.map(() => "#0000ff"));
  const half = sp.sceneColours(caps, BASE, null, morph, 0.5);
  assert.notEqual(half[0], half[4]); // the last cap starts later
  assert.deepEqual(sp.sceneColours(caps, BASE, null, null, 0.7), sp.pointColours(caps, BASE, null));
  // a target without a scheme blends back to the tokens
  const back = sp.sceneColours(caps, BASE, {id: "a", stops: ["#00ffa3"]}, {to: {scheme: null}}, 1);
  assert.deepEqual(back, sp.pointColours(caps, BASE, null));
});

test("pick: the nearest within its radius, a point in front wins a tie", () => {
  const hits = [{x: 10, y: 10, r: 8, d: 0.1, id: "back"}, {x: 14, y: 10, r: 8, d: 1, id: "front"}, {x: 100, y: 100, r: 8, d: 1, id: "far"}];
  assert.equal(sp.pick(hits, {x: 12, y: 10}).id, "front");
  assert.equal(sp.pick(hits, {x: 50, y: 50}), null);
});

test("names: the important ones first, a cap on how many", () => {
  const items = [{prio: 4, d: 0.9}, {prio: 1, d: 0.5}, {prio: 0, d: 0.4}, {prio: 4, d: 0.99}];
  const out = sp.pickNames(items, 3);
  assert.deepEqual(out.map(i => i.prio), [0, 1, 4]);
  assert.equal(out[2].d, 0.99);
});

test("names sit in two columns with leader lines, a line apart, and inside the canvas", () => {
  const items = Array.from({length: 12}, (_, i) => ({px: i % 2 ? 300 : 100, py: 100 + i, t: "x", a: 1}));
  const out = sp.layoutNames(items, 200, 60, 400, 300);
  assert.equal(out.length, 12);
  for (const side of ["left", "right"]) {
    const ys = out.filter(p => p.align === side).map(p => p.y);
    assert.equal(ys.length, 6);
    for (let i = 1; i < ys.length; i++) assert.ok(ys[i] - ys[i - 1] >= 17 - 1e-9);
    assert.ok(Math.max(...ys) <= 300 - 12 + 1e-9);
  }
  assert.ok(out.every(p => p.leader && p.leader.length === 3));
  const narrow = sp.layoutNames(items, 150, 100, 300, 300); // no room beside the sphere: names next to the points
  assert.ok(narrow.every(p => p.leader === null && p.align === "left"));
});

test("the tree: Projects, Workbench, Library, each project, files by name; counts add up", () => {
  const files = sample();
  const L = sp.place(files);
  const T = sp.buildTree(files, L);
  assert.equal(T.files.length, 6);
  assert.deepEqual(T.nodes.filter(n => n.kind === "grp").map(n => n.nm), ["alpha", "Beta", "zeta"]);
  assert.deepEqual(T.nodes.filter(n => n.kind === "src").map(n => n.arm), ["src:projects", "src:workbench", "src:library"]);
  assert.equal(T.nodes[0].cnt, 6);
  const {rows, rh} = sp.layoutTree(T, 600, 400);
  assert.equal(rows, 8); // 6 files, and a gap row before Workbench and before Library
  assert.ok(rh <= 24);
  assert.ok(T.files.every(n => n.ty >= 0 && n.ty <= 400));
  const big = Array.from({length: 1500}, (_, i) => file(String(i).padStart(5, "0"), "project", "p"));
  const many = sp.buildTree(big, sp.place(big));
  sp.layoutTree(many, 600, 400);
  assert.ok(many.files.every(n => n.ty <= 400)); // a long list stays on the canvas
});

test("unfold: eases between 0 and 1, reduced motion jumps", () => {
  const uf = {u: 0, anim: null};
  assert.equal(sp.startUnfold(uf, 1, 0, false), false);
  assert.equal(sp.stepUnfold(uf, 0), true);
  assert.equal(uf.u, 0);
  assert.equal(sp.stepUnfold(uf, 1200), true);
  near(uf.u, 0.5, 0.01);
  assert.equal(sp.stepUnfold(uf, 5000), false);
  assert.equal(uf.u, 1);
  assert.equal(sp.startUnfold(uf, 0, 0, true), true);
  assert.equal(uf.u, 0);
});

test("ripple: progress runs 0 to 1 over 1.6 s and is null without a start; a dot is dim until the ring passes", () => {
  assert.equal(sp.rippleProgress(100, null), null);
  assert.equal(sp.rippleProgress(1000, 1000), 0);
  near(sp.rippleProgress(1800, 1000), 0.5);
  assert.equal(sp.rippleProgress(9000, 1000), 1);
  near(sp.armDotAlpha(1, true), 1);
  near(sp.armDotAlpha(0, true), 0.45);
  near(sp.armDotAlpha(1, false), 0.35);
  assert.equal(sp.ARM_DIM, 0.45);
});


test("Code files no project owns get a cap of their own, only when there are some (decision 0021)", () => {
  assert.deepEqual(sp.capsOf(sample()).map(c => c.key), ["p:alpha", "p:Beta", "p:zeta", "s:workbench", "s:library"]);
  const files = [...sample(), file("0007", "code")];
  const caps = sp.capsOf(files);
  assert.deepEqual(caps.map(c => [c.key, c.arm]).slice(3, 4), [["s:code", "src:code"]]);
  assert.equal(sp.capKeyOf(files.at(-1)), "s:code");
  const L = sp.place(files);
  assert.equal(L.caps[L.capIndex.get("0007")].kind, "code");
  const tree = sp.buildTree(files, L);
  assert.ok(tree.nodes.some(nd => nd.kind === "src" && nd.arm === "src:code"));
  assert.ok(!sp.buildTree(sample(), sp.place(sample())).nodes.some(nd => nd.arm === "src:code"));
});

test("a faint outline for each cluster that holds lit files, around those files", () => {
  const files = sample();
  const L = sp.place(files);
  const flat = v => [v[0] * 100, v[1] * 100, (v[2] + 1) / 2];
  const lit = new Set(["0001", "0004", "0005"]); // two in alpha, one in Workbench
  const rings = sp.litOutlines(files, lit, L, flat, 10);
  assert.equal(rings.length, 2);
  for (const r of rings) assert.ok(r.r >= 10 && r.d >= 0 && r.d <= 1);
  assert.equal(rings.find(r => Math.abs(r.r - 10) < 1e-9) !== undefined, true, "one lit file: just the margin");
  assert.deepEqual(sp.litOutlines(files, new Set(), L, flat), []);
});
