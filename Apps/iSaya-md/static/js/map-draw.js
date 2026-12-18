// The Map's drawing: the sphere and its unfolded tree, on a 2D canvas. Ported from the design mockup.
//
// Each draw gets one scene object `S` (made by map.js) and returns what it drew, so the pointer can find it again:
//   S: {W, H, view, layout, colours, files, tree, uf, C (theme colours), cur (open file id), refsOut, refsIn (id sets),
//       mentOut, mentIn (id sets: files the open one names in inline code, files naming it),
//       lit (id set: arm or hovered arm), armIds (id set: the marked arm only), ripple (0..1 while the ring runs, else null), arm, armHover, hits (id set: query/lens),
//       peek, searching, hoverPt, dragging, maxNames, density}
//   returns {hits: [{x, y, r, d, f | arm}], back, backName}
// Colours come in through S.C (the tokens, read from CSS when drawing) and S.colours (one per cap), never as literals.
import {alphaHex, ARM_DIM, armDotAlpha, clamp01, layoutNames, layoutTree, litOutlines, pick, pickNames, RIPPLE_REACH, rotate, smooth, suffixOf, vnorm, vscale, vsum} from "./sphere.js";

const TAU = 6.283;
const FONT = "600 11px 'JetBrains Mono', Consolas, monospace";
const DEC = []; // the dotted sphere under the points
for (let i = 0; i < 700; i++) {
  const y = 1 - 2 * (i + 0.5) / 700, r = Math.sqrt(1 - y * y), p = i * 2.39996;
  DEC.push([Math.cos(p) * r, y, Math.sin(p) * r]);
}

// A readable label on a dark plate. `boxes`, when given, keeps labels from landing on each other. Returns true if drawn.
export function ctag(x, s, px, py, col, a, align, maxW, C, boxes) {
  if (a <= 0.02) return false;
  x.font = FONT;
  let t = s;
  if (x.measureText(t).width > maxW) {
    while (t.length > 3 && x.measureText(t + "…").width > maxW) t = t.slice(0, -1);
    t += "…";
  }
  const w = x.measureText(t).width, x0 = align === "right" ? px - w : align === "center" ? px - w / 2 : px;
  if (boxes) {
    if (boxes.some(b => x0 - 3 < b[2] && x0 + w + 3 > b[0] && py - 8 < b[3] && py + 8 > b[1])) return false;
    boxes.push([x0 - 3, py - 8, x0 + w + 3, py + 8]);
  }
  x.globalAlpha = a * 0.78; x.fillStyle = C.bg; x.fillRect(x0 - 3, py - 8, w + 6, 16);
  x.globalAlpha = a; x.fillStyle = col; x.textBaseline = "middle"; x.textAlign = "left"; x.fillText(t, x0, py);
  x.globalAlpha = 1;
  return true;
}

// Soft core glow and the dotted sphere. fade 0 hides it.
function drawBase(x, S, cx, cy, R, fade) {
  if (fade <= 0.01) return;
  const {W, H, C, view} = S;
  const g = x.createRadialGradient(cx, cy, 0, cx, cy, R * 0.62);
  g.addColorStop(0, C.accent2); g.addColorStop(1, alphaHex(C.accent2, 0));
  x.globalAlpha = 0.14 * fade; x.fillStyle = g; x.fillRect(0, 0, W, H);
  for (const v of DEC) {
    const p = rotate(v, view.a, view.b), d = (p[2] + 1) / 2;
    x.globalAlpha = (0.05 + 0.26 * d * d) * fade; x.fillStyle = v[1] > 0.3 ? C.ink : C.accent;
    x.beginPath(); x.arc(cx + p[0] * R, cy + p[1] * R, 0.5 + d * 0.9, 0, TAU); x.fill();
  }
  x.globalAlpha = 1;
}

// annotate(): the names in columns beside the sphere, with leader lines.
function annotate(x, items, cx, R, S) {
  const {W, H, C} = S;
  for (const p of layoutNames(items, cx, R, W, H)) {
    if (p.leader) {
      x.globalAlpha = p.it.a * 0.5; x.strokeStyle = p.it.col; x.lineWidth = 1;
      x.beginPath(); x.moveTo(...p.leader[0]); x.lineTo(...p.leader[1]); x.lineTo(...p.leader[2]); x.stroke();
    }
    ctag(x, p.it.t, p.x, p.y, p.it.col, p.it.a, p.align, p.maxW, C);
  }
  x.globalAlpha = 1;
}

const fileColour = (S, f) => S.colours[S.layout.capIndex.get(f.id)] || S.C.accent;
const nameOf = f => f.name + suffixOf(f);

// PICK UP: a later task draws its layer here (the points to light, their rings and names). It gets the context, the scene and a
// function that turns a file id into its screen place {x, y, d}, or null when that file has no point. Nothing is drawn for it now.
// eslint-disable-next-line no-unused-vars
function drawPickLayer(x, S, where) {}

// ---------- the sphere ----------
export function drawGlobe(x, S) {
  const {W, H, C, view, layout: L, files} = S;
  const cx = W / 2, cy = H / 2, small = W < 420;
  const R = small ? Math.min(W, H) * 0.34 : Math.min(W * 0.27, H * 0.38);
  const S2 = v => { const p = rotate(v, view.a, view.b); return [cx + p[0] * R, cy + p[1] * R, (p[2] + 1) / 2]; };
  const hits = [];
  x.clearRect(0, 0, W, H);
  drawBase(x, S, cx, cy, R, 1);

  // cap names on the front half, a few, never on top of each other; a click lights the arm
  const boxes = [];
  const caps = [];
  L.caps.forEach((cap, i) => {
    const [px, py, d] = S2(vscale(L.centers[i], small ? 1.24 : 1.5));
    if (d >= 0.45) caps.push({cap, i, px, py, d});
  });
  caps.sort((p, q) => q.d - p.d);
  let shown = 0;
  for (const c of caps) {
    const lit = S.armHover === c.cap.arm || S.arm === c.cap.arm;
    const drawn = shown < S.maxCaps && ctag(x, c.cap.name + (L.counts[c.i] ? "" : " · empty"), c.px, c.py, lit ? C.accent : C.muted, clamp01((c.d - 0.45) * 2.4), "center", 170, C, boxes);
    if (drawn) shown++;
    if (drawn || lit) hits.push({x: c.px, y: c.py, r: 30, d: c.d, arm: c.cap.arm});
  }

  // the marked group (focus.arm): its dots are lit and the others dimmed (below), one ring ripples out from its centre
  const marked = !!S.arm && S.armIds.size > 0;
  let back = 0, ring = null;
  if (marked) {
    const [gx, gy] = S2(vnorm(vsum(files.filter(f => S.armIds.has(f.id)).map(f => L.pos.get(f.id)).filter(Boolean))));
    if (S.ripple != null) ring = {x: gx, y: gy, r: S.ripple * RIPPLE_REACH * R, k: S.ripple};
    // a faint outline around each cluster that holds lit files: a folder can light files in several clusters (decision 0021)
    for (const o of litOutlines(files, S.armIds, L, S2)) {
      x.globalAlpha = 0.22 * clamp01((o.d - 0.4) * 2.4); x.strokeStyle = C.accent; x.lineWidth = 1;
      x.beginPath(); x.arc(o.x, o.y, o.r, 0, TAU); x.stroke();
    }
    x.globalAlpha = 1;
  }

  // the open file's links: dashed arcs lifted off the surface; the ones pointing at it are dotted
  const cp = S.cur && L.pos.get(S.cur);
  if (cp) {
    // mention lines: a hairline under the link arcs
    const mention = (id, names) => { // names: true when the open file names the other
      const rp = L.pos.get(id);
      if (!rp) return;
      const [ax, ay, ad] = S2(cp), [bx, by, bd] = S2(rp), depth = Math.min(ad, bd), k = names ? 1 : 0.6;
      const [qx, qy] = S2(vscale(vnorm(vsum([cp, rp])), 1.16));
      x.globalAlpha = (0.14 + 0.3 * depth) * k; x.strokeStyle = C.ink; x.lineWidth = 0.7;
      x.setLineDash([]);
      x.beginPath(); x.moveTo(ax, ay); x.quadraticCurveTo(2 * qx - (ax + bx) / 2, 2 * qy - (ay + by) / 2, bx, by); x.stroke();
    };
    for (const id of S.mentOut) mention(id, true);
    for (const id of S.mentIn) mention(id, false);
    const arc = (id, dash, col) => {
      const rp = L.pos.get(id);
      if (!rp) return;
      const [ax, ay, ad] = S2(cp), [bx, by, bd] = S2(rp), [qx, qy] = S2(vscale(vnorm(vsum([cp, rp])), 1.32));
      x.globalAlpha = 0.15 + 0.6 * Math.min(ad, bd); x.strokeStyle = col; x.lineWidth = 1.2; x.setLineDash(dash);
      x.beginPath(); x.moveTo(ax, ay); x.quadraticCurveTo(2 * qx - (ax + bx) / 2, 2 * qy - (ay + by) / 2, bx, by); x.stroke();
    };
    for (const id of S.refsOut) arc(id, [4, 4], C.accent2);
    for (const id of S.refsIn) if (!S.refsOut.has(id)) arc(id, [2, 5], C.muted);
    x.setLineDash([]);
  }

  // points, back to front
  const pts = files.map(f => { const [px, py, d] = S2(L.pos.get(f.id)); return {f, px, py, d}; }).sort((p, q) => p.d - q.d);
  const notes = [];
  let backName = null, glow = 60; // a glow costs a lot: only the first few
  for (const p of pts) {
    const f = p.f, on = S.lit.has(f.id), cur = f.id === S.cur, q = S.hits.has(f.id), pk = f.id === S.peek;
    const ref = S.refsOut.has(f.id) || S.refsIn.has(f.id), hot = on || cur || ref || q || pk, col = fileColour(S, f);
    const inArm = marked && S.armIds.has(f.id), tied = ref || S.mentOut.has(f.id) || S.mentIn.has(f.id);
    if (inArm && p.d < 0.42) back++;
    const strong = cur || ref || q || pk || (on && !inArm); // lit for a reason other than the marked group
    const r = (2 + p.d * 2.2) * S.density * (inArm ? 1.25 : 1) + (strong ? 1.8 : 0) + (pk ? 2 : 0);
    let al = hot ? 0.55 + 0.45 * p.d : (0.22 + 0.6 * p.d) * (S.searching ? 0.5 : 1);
    if (inArm) al = Math.max(strong ? al : 0, armDotAlpha(p.d, !ring || Math.hypot(p.px - ring.x, p.py - ring.y) <= ring.r));
    else if (marked && !(cur || tied || q || pk || on)) al *= ARM_DIM;
    x.globalAlpha = al;
    x.fillStyle = col;
    const armGlow = inArm && !strong && S.armIds.size <= 80;
    const glows = (armGlow || ((on && !inArm) || cur || q)) && glow > 0;
    if (glows) { glow--; x.shadowColor = armGlow ? C.accent : col; x.shadowBlur = armGlow ? 8 : 14; }
    x.beginPath(); x.arc(p.px, p.py, r, 0, TAU); x.fill();
    if (glows) x.shadowBlur = 0;
    if (cur) { x.globalAlpha = 0.1 + 0.9 * p.d; x.strokeStyle = C.accent2; x.lineWidth = 1.2; x.beginPath(); x.arc(p.px, p.py, r + 4, 0, TAU); x.stroke(); }
    if (pk) {
      x.globalAlpha = 0.35 + 0.65 * p.d; x.strokeStyle = C.accent; x.lineWidth = 1.6; x.shadowColor = C.accent; x.shadowBlur = 10;
      x.beginPath(); x.arc(p.px, p.py, r + 6, 0, TAU); x.stroke(); x.shadowBlur = 0;
    }
    hits.push({x: p.px, y: p.py, r: Math.max(7, r + 4), d: p.d, f});
    const prio = pk ? 0 : cur ? 1 : ref ? 2 : q ? 3 : on && !small ? 4 : -1;
    if (prio >= 0 && p.d > 0.42) {
      notes.push({prio, d: p.d, px: p.px, py: p.py, t: nameOf(f), col: pk ? C.accent : cur ? C.accent2 : on || q ? col : C.ink, a: pk ? 1 : clamp01((p.d - 0.42) * 3)});
    }
    if (pk && p.d <= 0.42) backName = f.name;
  }
  x.globalAlpha = 1;
  if (ring) { // the ripple: one ring, fading as it goes
    x.globalAlpha = 0.5 * (1 - ring.k); x.strokeStyle = C.accent; x.lineWidth = 1.2;
    x.beginPath(); x.arc(ring.x, ring.y, ring.r, 0, TAU); x.stroke();
    x.globalAlpha = 1;
  }
  const named = pickNames(notes, S.maxNames);
  annotate(x, named, cx, R, S);
  if (backName) ctag(x, backName + " · on the back, drag to turn", cx, H - 14, C.accent, 1, "center", W - 24, C);

  drawPickLayer(x, S, id => { const v = L.pos.get(id); if (!v) return null; const [px, py, d] = S2(v); return {x: px, y: py, d}; });

  const h = S.hoverPt && !S.dragging && pick(hits, S.hoverPt);
  if (h && h.f && !named.some(n => n.t === nameOf(h.f))) ctag(x, nameOf(h.f), h.x + 10, h.y - 14, C.ink, 1, "left", Math.max(60, W - h.x - 16), C);
  x.globalAlpha = 1;
  return {hits, back, backName, hover: h || null};
}

// ---------- the unfold: the same points are the sphere and the tree ----------
export function drawUnfold(x, S) {
  const {W, H, C, view, layout: L, tree: T, uf} = S;
  const cx = W / 2, cy = H / 2, R = Math.min(W * 0.3, H * 0.36), u = uf.u;
  const hits = [];
  x.clearRect(0, 0, W, H);
  drawBase(x, S, cx, cy, R, 1 - smooth(clamp01(u * 1.6)));
  const {rows, rh} = layoutTree(T, W, H);
  for (const n of T.nodes) {
    const v = n.kind === "file" ? n.vs : n.kind === "root" ? [0, 0, 0]
      : n.cnt ? vscale(vnorm(n.vs), n.kind === "grp" || n.src === "workbench" ? 1.16 : 1.36) : vscale(L.centers[n.cap] || [0, 0, 1], 1.2);
    const p = rotate(v, view.a, view.b), sx = cx + p[0] * R, sy = cy + p[1] * R, d = n.kind === "root" ? 0.5 : (p[2] + 1) / 2;
    const st = n.kind === "file" ? n.row / rows * 0.35 : n.depth * 0.06; // a calm wave: parents peel off first, files follow row by row
    const K = smooth(clamp01((u - st) / 0.65));
    n.K = K; n.x = sx + (n.tx - sx) * K; n.y = sy + (n.ty - sy) * K; n.d = d + (1 - d) * K;
  }
  const lit = new Set(), curP = new Set();
  for (const n of T.files) {
    if (S.lit.has(n.f.id)) for (let m = n; m; m = m.parent) lit.add(m);
    if (n.f.id === S.cur) for (let m = n; m; m = m.parent) curP.add(m);
  }
  // branches: straight on the sphere, soft elbows in the tree
  for (const [p, ch] of T.edges) {
    const fileE = ch.kind === "file", on = lit.has(ch), cu = curP.has(ch), md = Math.min(p.d, ch.d);
    const a = (fileE ? 1 : ch.K) * (on ? 0.3 + 0.7 * md : cu ? 0.25 + 0.6 * md : fileE ? (1 - ch.K) * (0.08 + 0.25 * md * md) + ch.K * 0.7 : 0.7);
    if (a < 0.02) continue;
    const mid = p.x + (ch.x - p.x) * 0.5, k2 = ch.K;
    x.globalAlpha = a; x.strokeStyle = on ? C.accent : cu ? C.accent2 : C.dim; x.lineWidth = on || cu ? 1.5 : 1;
    x.beginPath(); x.moveTo(p.x, p.y); x.bezierCurveTo(p.x + (mid - p.x) * k2, p.y, ch.x + (mid - ch.x) * k2, ch.y, ch.x, ch.y); x.stroke();
  }
  const notes = [];
  let glow = 60;
  const tags = [];
  for (const n of [...T.nodes].sort((p, q) => p.d - q.d)) {
    if (n.kind === "file") {
      const f = n.f, on = lit.has(n), cur = f.id === S.cur, ref = S.refsOut.has(f.id) || S.refsIn.has(f.id), q = S.hits.has(f.id), pk = f.id === S.peek;
      const hot = on || cur || ref || q || pk, col = fileColour(S, f);
      const r = Math.max(0.8, Math.min((2 + n.d * 2) * S.density, rh * 0.5 + 0.3)) + (hot ? 1.6 : 0);
      x.globalAlpha = hot ? 0.55 + 0.45 * n.d : (0.22 + 0.6 * n.d) * (S.searching ? 0.5 : 1);
      x.fillStyle = col;
      const glows = (on || cur || q) && glow > 0;
      if (glows) { glow--; x.shadowColor = col; x.shadowBlur = 12; }
      x.beginPath(); x.arc(n.x, n.y, r, 0, TAU); x.fill();
      if (glows) x.shadowBlur = 0;
      if (cur) { x.globalAlpha = 0.3 + 0.7 * n.d; x.strokeStyle = C.accent2; x.lineWidth = 1.2; x.beginPath(); x.arc(n.x, n.y, r + 4, 0, TAU); x.stroke(); }
      if (pk) { x.globalAlpha = 0.35 + 0.65 * n.d; x.strokeStyle = C.accent; x.lineWidth = 1.6; x.beginPath(); x.arc(n.x, n.y, r + 6, 0, TAU); x.stroke(); }
      hits.push({x: n.x, y: n.y, r: Math.max(rh < 8 ? 3 : 8, r + 4), d: n.d, f});
      const tcol = cur ? C.accent2 : on || q ? col : ref ? C.ink : C.muted;
      if (n.K > 0.05) { // in the tree: every name when the rows are tall enough, else only the ones that matter (placed below)
        if (rh >= 11 || hot) tags.push({n, t: nameOf(f), col: tcol, prio: cur ? 0 : pk ? 1 : on || q ? 2 : ref ? 3 : 4});
      } else if (hot && n.d > 0.42) {
        notes.push({prio: pk ? 0 : cur ? 1 : ref ? 2 : q ? 3 : 4, d: n.d, px: n.x, py: n.y, t: nameOf(f), col: tcol, a: clamp01((n.d - 0.42) * 3)});
      }
      continue;
    }
    const hubNode = n.kind === "grp" || n.src === "workbench", a = hubNode ? Math.max(n.K, (1 - n.K) * clamp01((n.d - 0.45) * 2.4)) : n.K;
    if (a < 0.02) continue;
    const on = lit.has(n);
    x.globalAlpha = a; x.fillStyle = on || n.kind === "root" ? C.accent : C.bg; x.strokeStyle = on || n.kind === "root" ? C.accent : C.ink; x.lineWidth = 1.4;
    x.beginPath(); x.arc(n.x, n.y, n.kind === "root" ? 6 : n.kind === "src" ? 4.5 : 3.6, 0, TAU); x.fill(); x.stroke();
    ctag(x, n.nm + (n.cnt ? "" : " · empty"), n.x + 8, n.y - 12 * n.K, on ? C.accent : n.kind === "grp" ? C.muted : C.ink, a, "left", Math.max(60, W - n.x - 16), C);
    if (n.arm) hits.push({x: n.x, y: n.y, r: 12, d: n.d, arm: n.arm});
  }
  // tree names, most important first, a line apart (when the rows are short, a name that would sit on another is left out)
  const ys = [];
  for (const g of tags.sort((p, q) => p.prio - q.prio).slice(0, 90)) {
    if (rh < 11 && ys.some(y => Math.abs(y - g.n.y) < 11)) continue;
    if (ctag(x, g.t, g.n.x + 9, g.n.y, g.col, g.n.K, "left", Math.max(40, W - g.n.x - 16), C)) ys.push(g.n.y);
  }
  x.globalAlpha = 1;
  const named = pickNames(notes, S.maxNames);
  if (named.length) annotate(x, named, cx, R, S);
  drawPickLayer(x, S, id => { const n = T.files.find(m => m.f.id === id); return n ? {x: n.x, y: n.y, d: n.d} : null; });
  const h = S.hoverPt && !S.dragging && pick(hits, S.hoverPt);
  if (h && h.f && u < 0.1 && !named.some(n => n.t === nameOf(h.f))) ctag(x, nameOf(h.f), h.x + 10, h.y - 14, C.ink, 1, "left", Math.max(60, W - h.x - 16), C);
  x.globalAlpha = 1;
  return {hits, back: 0, backName: null, hover: h || null};
}
