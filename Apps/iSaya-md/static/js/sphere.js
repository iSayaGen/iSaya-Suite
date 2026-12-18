// The Map's sphere, pure maths: no DOM, no canvas, so tests can run it.
//
// place(files)         where every file sits: a cap per project, plus Workbench and Library, files spiralling inside a cap.
//                      Caps are sorted by name, files by id, so a reload looks the same.
// startTurn / stepTurn the slow smoothstep turn to face a point. rotate() turns a point by the view.
// sceneColours()       one colour per cap, from the tokens, the scheme and a morph.
// layoutNames()        where the names go: two calm columns beside the sphere, each with a leader line.
// buildTree / layoutTree / startUnfold / stepUnfold   the same points as a tree.
export const GOLDEN = 2.39996;
export const TURN_MS = 1800; // the mockup's turn: slow
export const UNFOLD_MS = 2400;
export const DRIFT_RATE = 0.012; // rad/s, half the mockup's, and about 8.7 min for one round
export const MAX_PITCH = 1.3;

export const clamp01 = k => Math.max(0, Math.min(1, k));
export const smooth = k => k * k * (3 - 2 * k);
export const vnorm = v => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
export const vscale = (v, k) => [v[0] * k, v[1] * k, v[2] * k];

// The ripple when a group is marked: one ring from its centre, once. Progress 0..1 over RIPPLE_MS, or null when there is none.
export const RIPPLE_MS = 1600;
export const RIPPLE_REACH = 0.75; // of the sphere radius
export const rippleProgress = (now, t0, ms = RIPPLE_MS) => (t0 == null ? null : clamp01((now - t0) / ms));
// A marked group's dot: 0.45 + 0.55 depth when lit; before the ring has passed it, 35 % of that.
export const armDotAlpha = (depth, passed = true) => (0.45 + 0.55 * depth) * (passed ? 1 : 0.35);
// The dim for every other file while a group is marked.
export const ARM_DIM = 0.45;
export const vsum = vs => vs.reduce((s, v) => [s[0] + v[0], s[1] + v[1], s[2] + v[2]], [0, 0, 0]);
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// ---------- caps and points ----------

// The arm id a cap lights (the ids select.js understands).
export const capArm = cap => (cap.kind === "project" ? `proj:${cap.name}` : `src:${cap.kind}`);

// Caps in a fixed order: projects by name, then Code (only when the Code folder has files no project owns), then Workbench,
// then Library. Workbench and Library always have a cap.
export function capsOf(files) {
  const names = [...new Set(files.filter(f => f.source === "project").map(f => f.project ?? ""))];
  names.sort((a, b) => byText(a.toLowerCase(), b.toLowerCase()) || byText(a, b));
  const caps = names.map(name => ({kind: "project", name, key: `p:${name}`}));
  if (files.some(f => f.source === "code")) caps.push({kind: "code", name: "Code", key: "s:code"});
  caps.push({kind: "workbench", name: "Workbench", key: "s:workbench"}, {kind: "library", name: "Library", key: "s:library"});
  for (const cap of caps) cap.arm = capArm(cap);
  return caps;
}

export const capKeyOf = file => (file.source === "project" ? `p:${file.project ?? ""}` : file.source === "workbench" || file.source === "code" ? `s:${file.source}` : "s:library");

// How far (radians) a cap may reach: its share of the sphere, so a big project cannot wrap around the whole globe.
export const reach = capCount => Math.max(0.16, Math.min(0.9, Math.acos(1 - 2 / Math.max(1, capCount)) * 0.8));

// -> {caps, centers: [vec], pos: Map id -> vec, capIndex: Map id -> cap number, counts: [n]}
export function place(files) {
  const caps = capsOf(files);
  const at = new Map(caps.map((c, i) => [c.key, i]));
  const lists = caps.map(() => []);
  const capIndex = new Map();
  for (const f of files) {
    const i = at.get(capKeyOf(f));
    if (i === undefined) continue; // a project file without a project name still has a cap (""), so this is only a guard
    lists[i].push(f);
    capIndex.set(f.id, i);
  }
  const maxAn = reach(caps.length);
  const centers = [];
  const pos = new Map();
  caps.forEach((_, i) => {
    const y = 1 - 2 * (i + 0.5) / caps.length;
    const r = Math.sqrt(1 - y * y);
    const ph = i * GOLDEN + 0.4;
    const c = [Math.cos(ph) * r, y, Math.sin(ph) * r];
    centers.push(c);
    const u = vnorm([-c[2], 0, c[0]]);
    const w = [c[1] * u[2] - c[2] * u[1], c[2] * u[0] - c[0] * u[2], c[0] * u[1] - c[1] * u[0]];
    const list = lists[i].sort((p, q) => byText(p.id, q.id));
    const step = Math.min(0.12, (maxAn - 0.1) / Math.sqrt(Math.max(1, list.length - 1)));
    list.forEach((f, j) => {
      const an = 0.1 + step * Math.sqrt(j);
      const th = j * GOLDEN;
      const s = Math.sin(an);
      const co = Math.cos(an);
      pos.set(f.id, vnorm([0, 1, 2].map(q => c[q] * co + (u[q] * Math.cos(th) + w[q] * Math.sin(th)) * s)));
    });
  });
  return {caps, centers, pos, capIndex, counts: lists.map(l => l.length)};
}

// One faint outline per cluster that holds lit files: {x, y, r, d} on the screen, centred on those files, reaching the
// farthest of them plus a margin. `toScreen(v)` gives [x, y, depth 0..1]. A folder can light files in several clusters.
export function litOutlines(files, ids, layout, toScreen, margin = 10) {
  const byCap = new Map();
  for (const f of files) {
    if (!ids.has(f.id) || !layout.pos.has(f.id)) continue;
    const i = layout.capIndex.get(f.id);
    if (!byCap.has(i)) byCap.set(i, []);
    byCap.get(i).push(layout.pos.get(f.id));
  }
  return [...byCap.values()].map(vs => {
    const [x, y, d] = toScreen(vnorm(vsum(vs)));
    const r = Math.max(...vs.map(v => { const p = toScreen(v); return Math.hypot(p[0] - x, p[1] - y); })) + margin;
    return {x, y, r, d};
  });
}

// ---------- the turn ----------

// The view that shows a point at the front.
export function faceAngles(v) {
  return {a: Math.atan2(v[0], v[2]), b: Math.max(-MAX_PITCH, Math.min(MAX_PITCH, Math.atan2(v[1], Math.hypot(v[0], v[2]))))};
}

// Starts the turn (view.turn), or jumps there at once for reduced motion. Returns nothing.
export function startTurn(view, v, now, {reduced = false, dur = TURN_MS} = {}) {
  const t = faceAngles(v);
  if (reduced) { view.a = t.a; view.b = t.b; view.turn = null; return; }
  const da = Math.atan2(Math.sin(t.a - view.a), Math.cos(t.a - view.a)); // the short way round
  view.turn = {a0: view.a, b0: view.b, da, db: t.b - view.b, t0: now, dur};
}

// Moves the view along its turn. Returns true while a turn is still going.
export function stepTurn(view, now) {
  const T = view.turn;
  if (!T) return false;
  const k = clamp01((now - T.t0) / T.dur);
  const K = smooth(k);
  view.a = T.a0 + T.da * K;
  view.b = T.b0 + T.db * K;
  if (k >= 1) view.turn = null;
  return k < 1;
}

// A slow ambient drift. dt in ms, capped so a long pause is not a jump.
export function drift(view, dt, rate = DRIFT_RATE) {
  view.a += rate * Math.min(dt, 100) / 1000;
}

export function rotate(v, a, b) {
  const ca = Math.cos(a), sa = Math.sin(a), cb = Math.cos(b), sb = Math.sin(b), z1 = v[0] * sa + v[2] * ca;
  return [v[0] * ca - v[2] * sa, v[1] * cb - z1 * sb, v[1] * sb + z1 * cb];
}

// ---------- colour ----------

export function parseHex(h) {
  const m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec((h || "").trim());
  if (!m) return null;
  const s = m[1].length === 3 ? [...m[1]].map(c => c + c).join("") : m[1];
  return [0, 2, 4].map(i => parseInt(s.slice(i, i + 2), 16));
}

const toHex = rgb => "#" + rgb.map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");

export function mixHex(a, b, t) {
  const p = parseHex(a), q = parseHex(b);
  if (!p || !q) return t < 0.5 ? a : b;
  return toHex(p.map((v, i) => v + (q[i] - v) * t));
}

export function alphaHex(hex, alpha) {
  const p = parseHex(hex) || [0, 0, 0];
  return `rgba(${p[0]},${p[1]},${p[2]},${alpha})`;
}

// The same colour with its hue turned half way round.
export function oppositeHue(hex) {
  const p = parseHex(hex);
  if (!p) return hex;
  const [r, g, b] = p.map(v => v / 255);
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
  if (!d) return hex; // a grey has no hue
  const s = d / (1 - Math.abs(2 * l - 1));
  let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = ((h * 60 + 180) % 360 + 360) % 360;
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = l - c / 2;
  const [r1, g1, b1] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return toHex([r1 + m, g1 + m, b1 + m].map(v => v * 255));
}

// One colour per cap. base: the tokens {accent, accent2, blue}. scheme: {id, stops} or null.
// No scheme: a project is the accent, Workbench the second voice, Library blue. Stops: used by cap, in order, round and round.
// Negative has no stops: each colour turns to its opposite hue.
export function pointColours(caps, base, scheme) {
  const stops = Array.isArray(scheme?.stops) ? scheme.stops.filter(s => parseHex(s)) : [];
  return caps.map((cap, i) => {
    if (stops.length) return stops[i % stops.length];
    const own = cap.kind === "project" ? base.accent : cap.kind === "workbench" ? base.accent2 : base.blue;
    return scheme?.id === "negative" ? oppositeHue(own) : own;
  });
}

// The colours for this moment. During a morph they blend to the target scheme by `eased`; each cap starts a little later
// than the one before it (a 40 % stagger), so the change ripples.
export function sceneColours(caps, base, scheme, morph, eased) {
  const from = pointColours(caps, base, scheme);
  if (!morph || !(eased > 0)) return from;
  const to = pointColours(caps, base, morph.to?.scheme ?? null);
  const n = Math.max(1, caps.length - 1);
  return from.map((c, i) => {
    const st = 0.4 * i / n;
    return mixHex(c, to[i], smooth(clamp01((eased - st) / (1 - st))));
  });
}

// ---------- hits and names ----------

// hits: [{x, y, r, d, ...}]. The nearest within its radius wins; a point at the front beats one behind it.
export function pick(hits, p) {
  let best = null, bd = 1e9;
  for (const h of hits) {
    const dist = Math.hypot(h.x - p.x, h.y - p.y), sc = dist - (h.d || 0) * 3;
    if (dist < h.r && sc < bd) { bd = sc; best = h; }
  }
  return best;
}

// The most important names first, at most `max`. items: {prio (small = important), d (depth), ...}
export function pickNames(items, max) {
  return [...items].sort((p, q) => p.prio - q.prio || q.d - p.d).slice(0, max);
}

// Two columns beside the sphere (left and right half), the names in point order from the top, each with a leader line;
// in a narrow canvas the names sit beside their points instead. Returns [{it, x, y, align, maxW, leader}].
export function layoutNames(items, cx, R, W, H) {
  const side = W / 2 - R - 30;
  const out = [];
  if (side < 80) {
    const used = [];
    for (const it of [...items].sort((p, q) => p.py - q.py)) {
      let y = it.py;
      while (used.some(v => Math.abs(v - y) < 15)) y += 15;
      used.push(y);
      out.push({it, x: it.px + 9, y, align: "left", maxW: Math.max(40, W - it.px - 16), leader: null});
    }
    return out;
  }
  for (const right of [false, true]) {
    const L = items.filter(it => (it.px >= cx) === right).sort((p, q) => p.py - q.py);
    let prev = -1e9;
    const ys = L.map(it => (prev = Math.max(it.py, prev + 17)));
    const over = ys.length ? ys[ys.length - 1] - (H - 12) : 0;
    if (over > 0) ys.forEach((y, i) => { ys[i] = y - over; });
    const lx = right ? cx + R + 24 : cx - R - 24;
    L.forEach((it, i) => out.push({
      it, x: right ? lx + 4 : lx - 4, y: ys[i], align: right ? "left" : "right", maxW: side,
      leader: [[it.px, it.py], [right ? lx - 10 : lx + 10, ys[i]], [lx, ys[i]]],
    }));
  }
  return out;
}

// The little tag after a project file's name, as in the mockup.
export const suffixOf = f => (f.source === "project" ? (f.where === "workspace" ? " · ws" : f.where === "repo" ? " · repo" : "") : "");

// ---------- the same points as a tree ----------

// Root, then Projects / Workbench / Library, then each project, then its files. Workbench and Library hold their files directly.
// Files sit by name. Every node has `arm` (null for the root) so a click can light it.
export function buildTree(files, layout) {
  const nodes = [], edges = [];
  const root = {kind: "root", nm: "Files", depth: 0, arm: null, parent: null, kids: []};
  nodes.push(root);
  const add = (n, par) => { n.parent = par; n.kids = []; par.kids.push(n); nodes.push(n); edges.push([par, n]); return n; };
  const byName = (a, b) => byText(a.name.toLowerCase(), b.name.toLowerCase()) || byText(a.id, b.id);
  const fileNode = (f, par, src) => add({kind: "file", f, nm: f.name, depth: 3, src, vs: layout.pos.get(f.id)}, par);
  const projects = add({kind: "src", nm: "Projects", depth: 1, arm: "src:projects", src: "project"}, root);
  layout.caps.forEach((cap, i) => {
    if (cap.kind !== "project") return;
    const mine = files.filter(f => layout.capIndex.get(f.id) === i).sort(byName);
    const pn = add({kind: "grp", nm: cap.name, depth: 2, arm: cap.arm, src: "project", cap: i}, projects);
    for (const f of mine) fileNode(f, pn, "project");
  });
  for (const kind of ["code", "workbench", "library"]) {
    const i = layout.caps.findIndex(c => c.kind === kind);
    if (i < 0) continue; // no Code cap without Code files
    const sn = add({kind: "src", nm: layout.caps[i].name, depth: 1, arm: `src:${kind}`, src: kind, cap: i}, root);
    for (const f of files.filter(f2 => layout.capIndex.get(f2.id) === i).sort(byName)) fileNode(f, sn, kind);
  }
  // sums, children before parents
  for (const n of [...nodes].reverse()) {
    if (n.kind === "file") { n.cnt = 1; continue; }
    n.cnt = n.kids.reduce((s, m) => s + m.cnt, 0);
    n.vs = vsum(n.kids.filter(m => m.vs).map(m => m.vs));
  }
  return {nodes, edges, files: nodes.filter(n => n.kind === "file")};
}

// Rows for files (a gap between sources), each parent at the middle of its children. Sets tx, ty. Returns the row height.
export function layoutTree(tree, W, H) {
  let row = 0, last = null;
  for (const n of tree.files) { if (last && n.src !== last) row++; last = n.src; n.row = row++; }
  const rows = Math.max(row, 1);
  const rh = Math.min(24, (H - 44) / rows); // no floor: a very long list becomes a dense strip rather than running off the canvas
  const top = Math.max(22, (H - rows * rh) / 2 + rh / 2);
  const COLX = [22, W * 0.12, W * 0.27, W * 0.43];
  for (const n of [...tree.nodes].reverse()) {
    if (n.kind === "file") { n.tx = COLX[3]; n.ty = top + n.row * rh; continue; }
    n.tx = COLX[n.depth];
    n.ty = n.kids.length ? n.kids.reduce((s, m) => s + m.ty, 0) / n.kids.length : top + rows * rh;
  }
  return {rows, rh};
}

// uf: {u, anim}. Starts an unfold or a fold; reduced motion jumps. Returns true when it jumped.
export function startUnfold(uf, to, now, reduced) {
  if (reduced) { uf.u = to; uf.anim = null; return true; }
  uf.anim = {u0: uf.u, u1: to, t0: now, dur: UNFOLD_MS * Math.abs(to - uf.u) + 1};
  return false;
}

// Returns true while it is still moving.
export function stepUnfold(uf, now) {
  const A = uf.anim;
  if (!A) return false;
  const k = clamp01((now - A.t0) / A.dur);
  uf.u = A.u0 + (A.u1 - A.u0) * k;
  if (k >= 1) uf.anim = null;
  return k < 1;
}
