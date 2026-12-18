// iSaya Terminal · part 4 of 7. The parts share one global scope and load in order (see index.html).
/* ---------- ring of buttons: tool counts, or one button per iSaya app (switch: tRing in the top bar) ---------- */
// The apps the server knows (GET /apps); until it answers, iSaya-md shows with "found" unknown.
let ringApps = [{id: "isaya-md", name: "iSaya md", found: null}];
const APP_INFO = {"isaya-md": {icon: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 17v-5l2 2.5 2-2.5v5"/>', desc: "Markdown app: read, comment, park ideas"},
  "isaya-db": {icon: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>', desc: "Read-only database viewer"}};
let ringMode = (() => { try { return localStorage.getItem("isaya-ring") === "apps" ? "apps" : "tools"; } catch { return "tools"; } })();
function buildRing(){
  const tb = $("tRing");
  if (tb) { tb.classList.toggle("on", ringMode === "apps");
    tb.title = ringMode === "apps" ? "Ring shows iSaya apps. Click for the tool counts" : "Ring shows tool counts. Click for the iSaya apps"; }
  if (ringMode === "apps") return buildAppRing();
  $("ring").innerHTML = RING.map(k => `<div class="rb" data-k="${k}"><svg viewBox="0 0 24 24">${IC[k]}</svg><span class="n">${kindCount[k] || 0}</span></div>`).join("");
  document.querySelectorAll(".rb").forEach(b => {
    b.onmouseenter = ev => showTip(ev, RING_LABEL[b.dataset.k], `${kindCount[b.dataset.k] || 0} so far`);
    b.onmouseleave = hideTip;
    b.onclick = () => { const last = [...events].reverse().find(e => e.kind === b.dataset.k);
      inspect(RING_LABEL[b.dataset.k], `${kindCount[b.dataset.k] || 0} total`, last ? `Last: ${last.summary} (${base(last.cwd)}, ${hhmm(last.ts)})` : "Nothing yet."); };
  });
}
function buildAppRing(){
  $("ring").innerHTML = ringApps.map(a => `<div class="rb app${a.found === false ? " off" : ""}" data-app="${esc(a.id)}"><svg viewBox="0 0 24 24">${(APP_INFO[a.id] || {}).icon || IC.tool}</svg><span class="lbl">${esc(a.name.replace(/^iSaya[- ]/, ""))}</span></div>`).join("");
  document.querySelectorAll(".rb[data-app]").forEach(b => { const a = ringApps.find(x => x.id === b.dataset.app);
    b.onmouseenter = ev => showTip(ev, a.name, a.found === false ? "Not found on this computer" : ((APP_INFO[a.id] || {}).desc || "") + " · click to open");
    b.onmouseleave = hideTip;
    b.onclick = () => openApp(a.id); });
}
function setRingMode(m){ ringMode = m; try { localStorage.setItem("isaya-ring", m); } catch {} hideTip(); buildRing(); resize(); }
async function loadApps(){
  try { const d = await (await fetch("/apps")).json(); if (Array.isArray(d.apps) && d.apps.length) ringApps = d.apps; } catch { return; }
  if (ringMode === "apps") { buildRing(); resize(); }
}
// Start an iSaya app, or open a listed file in it: the page sends the file's id (pid), never its path.
async function openApp(app, pid){
  const a = ringApps.find(x => x.id === app) || {name: app};
  try {
    const r = await isayaPost("/apps/open", pid ? {app, id: pid} : {app});
    const d = await r.json().catch(() => ({}));
    note(d.msg || (r.ok ? `Opening ${a.name}…` : `${a.name} could not be opened (${r.status})`), r.ok ? 2600 : 5000);
    if (r.status === 409 && a.found !== false) { a.found = false; if (ringMode === "apps") { buildRing(); resize(); } }
  } catch { note(`${a.name}: the dashboard server is not answering`, 5000); }
}
function layoutRing(cx, cy, r){
  const btns = document.querySelectorAll(".rb"), n = btns.length, a0 = 128, a1 = 412;
  // tool buttons: spread around, with the gap at the bottom for the legend. App buttons: evenly over an arc centred at
  // the top that grows by 60° per app (two apps: top left and top right), never wider than the tools' arc
  const span = Math.min(a1 - a0, n * 60);
  const deg = i => ringMode === "apps" ? 270 - span / 2 + span * (i + .5) / n : n < 2 ? 270 : a0 + (a1 - a0) * i / (n - 1);
  btns.forEach((b, i) => { const a = deg(i) * Math.PI / 180;
    b.style.left = cx + r * Math.cos(a) + "px"; b.style.top = cy + r * Math.sin(a) + "px"; });
}
function flashRing(kind){
  const b = document.querySelector(`.rb[data-k="${kind}"]`); if (!b) return;
  b.classList.add("hot"); clearTimeout(b._t); b._t = setTimeout(() => b.classList.remove("hot"), 1400);
}

/* ---------- the vault orb ---------- */
const cv = $("orb"), ctx = cv.getContext("2d");
const N = 2400, GOLD = Math.PI * (3 - Math.sqrt(5));
const P = Array.from({length:N}, (_, i) => { const y = 1 - 2 * (i + .5) / N, r = Math.sqrt(1 - y*y), p = i * GOLD; return [Math.cos(p)*r, y, Math.sin(p)*r]; });
const CORE = Array.from({length:220}, () => { const u = Math.random()*2-1, t = Math.random()*6.283, r = Math.pow(Math.random(), 2.2) * .22;
  const s = Math.sqrt(1-u*u); return [Math.cos(t)*s*r, u*r, Math.sin(t)*s*r]; });
const ORBIT = Array.from({length:90}, (_, i) => ({a: i / 90 * 6.283 + Math.random()*.05, r: .52 + Math.random()*.08, c: Math.random() < .5 ? "#4aa3ff" : "#ff8a4c"}));
let nodes = [], counts = {}, focusType = null, rot = 0, spinning = true, hover = null, pulses = [], W = 0, H = 0, CX = 0, CY = 0, R = 100, sparks = [];

function hash(s){ let h = 2166136261; for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return Math.abs(h); }
// Highlight: a legend chip (one type) or a project from the Projects panel (its files, memories and itself) stays
// bright, everything else dims. One helper, so every design dims the same way.
let focusProj = null, fileDot = 1, filesHidden = 0;
const dotScale = n => n.t === "file" ? fileDot : 1;
const nodeProj = n => n.t === "file" ? n.proj : n.t === "memory" ? n.sub : n.t === "project" ? n.label : null;
const dimNode = n => !!(focusType && focusType !== n.t) || !!(focusProj && nodeProj(n) !== focusProj);
function buildNodes(){
  if (!V) return;
  // The sphere has N seats and the seat search below never ends without a free one, so never hand it more than N items.
  // Files go first in the cut (the server sends them newest first); skills, mods, memories and projects always keep theirs.
  const seats = Math.max(0, N - V.skills.length - V.mods.length - V.memories.length - V.projects.length), shownFiles = V.files.slice(0, seats);
  filesHidden = V.files.length - shownFiles.length;
  const items = [
    ...shownFiles.map(f => ({t:"file", label:f.name, sub:`${f.project || "no project"} · edited ${f.edits}×`, desc:f.path, key:f.path, last:f.last, edits:f.edits, proj:f.project})),
    ...V.skills.map(s => ({t:"skill", label:"/"+s.name, sub:s.source, desc:s.desc, key:"s:"+s.name})),
    ...V.mods.map(m => ({t:"mod", label:m.name, sub:`v${m.version} · ${m.enabled?"enabled":"off"}`, desc:m.desc, key:"m:"+m.id})),
    ...V.memories.map(m => ({t:"memory", label:m.name, sub:m.project, desc:m.desc, key:"mem:"+m.name})),
    ...V.projects.map(p => ({t:"project", label:p.name, sub:`${p.sessions} sessions`, desc:p.path, key:"p:"+(p.id || p.path+p.name)})),
  ].slice(0, N);
  const used = new Set(); counts = {};
  fileDot = Math.max(.45, Math.min(1, Math.sqrt(300 / Math.max(1, shownFiles.length)))); // up to 300 files: full size; more files, smaller dots
  nodes = items.map(it => { const h = hash(it.key); let i = h % N; while (used.has(i)) i = (i + 7) % N; used.add(i); counts[it.t] = (counts[it.t]||0) + 1;
    return {...it, i, h, a0: (h % 3600) / 3600 * 6.283}; });
}

// frame pacing state (see pace() below); declared here because resize() reads it
const RES_STEPS = [1, .85, .72, .62]; // share of full sharpness the canvas draws at
const PACE = {iv: [], period: 1000 / 60, step: 0, half: false, t: 0, lastChange: 0, upWait: 3000, lastUp: -1e9, badSince: 0, tryOpen: false, failSit: null};
const UP_WAIT = [3000, 120000]; // shortest and longest wait (ms) before trying sharper / the full rate again
const HALF_AFTER = 3000;        // fresh misses must last this long (ms) at the lowest resolution before the steady half rate
const TRY_SPAN = 6000;          // a climb that holds this long worked; a step down sooner means it failed: back at once
const TRY_GROW = 3;             // each failed try in the same situation makes the next wait this many times longer (3, 9, 27, 81 s, then 2 min)
const resScale = () => RES_STEPS[PACE.step];
function resize(){
  const st = $("stage").getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1) * resScale(); // full sharpness unless frame pacing needs fewer pixels (PACE)
  W = st.width; H = st.height; cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const o2 = $("orb2"); if (o2) { o2.width = W * dpr; o2.height = H * dpr; }
  // where the picture sits, in window coordinates: normally the centre of the stage; while the side panels glide it is
  // pinned (VIEW.lock), afterwards it settles gently into the new centre (VIEW.ease)
  const nat = {x: st.left + W / 2, y: st.top + H * .47, m: Math.min(W, H)};
  let v = nat;
  if (VIEW.lock) v = VIEW.lock;
  else if (VIEW.ease) { const k = Math.min(1, (performance.now() - VIEW.ease.t0) / 450), e = k * k * (3 - 2 * k), f = VIEW.ease.from;
    v = {x: f.x + (nat.x - f.x) * e, y: f.y + (nat.y - f.y) * e, m: f.m + (nat.m - f.m) * e}; if (k >= 1) VIEW.ease = null; }
  CX = v.x - st.left; CY = v.y - st.top; const M = v.m; R = M * 0.30;
  if (CLOUDY) layoutRing(CX, CY, M * 0.46);
  else layoutRing(CX, CY, Math.min(R * 1.42, M * 0.46));
  if (rendering && !inRender) render(performance.now()); // resizing wipes the canvas: draw again at once instead of waiting for the next frame
}
const VIEW = {lock: null, ease: null};
function viewNow(){ const st = $("stage").getBoundingClientRect(); return {x: st.left + CX, y: st.top + CY, m: R / 0.30}; }
function settleView(){ resize(); if (VIEW.ease) requestAnimationFrame(settleView); }

const TILT = -0.32, cT = Math.cos(TILT), sT = Math.sin(TILT);
/* ---------- the zoom camera (Vault Sphere): scroll flies the camera from far outside into the sphere ---------- */
let zoom = 0, zoomT = 0, zoomVel = 0, tiltOff = 0, anchorT = [0, 0];
const ZC = {e: 0, camD: 12, F: 12, cx: 0, cy: 0, ax: 0, ay: 0, cT, sT};
const ease = z => z * z * (3 - 2 * z);
const PHASES = [[.12, "Orbit"], [.42, "Approach"], [.72, "Entering the vault"], [1.01, "Among your files"]];
// the share of the way a value eases per frame at 60 fps, scaled to this frame's real time: same speed at 30 fps or after missed frames
const easeBy = (share, dt) => 1 - Math.pow(1 - share, dt / 16.7);
function camUpdate(dt = 16.7){
  const prev = zoom; zoom += (zoomT - zoom) * easeBy(.06, dt); if (Math.abs(zoomT - zoom) < .0004) zoom = zoomT; zoomVel = zoom - prev;
  const e = ZC.e = ease(zoom);
  ZC.camD = 12 + (.6 - 12) * e;   // camera distance: far away -> just inside the shell
  ZC.F = 12 + (2 - 12) * e;       // lens: keeps the start view the same size, then magnifies
  const ka = easeBy(.05, dt); ZC.ax += (anchorT[0] - ZC.ax) * ka; ZC.ay += (anchorT[1] - ZC.ay) * ka;
  ZC.cx = CX - ZC.ax * e * .75; ZC.cy = CY - ZC.ay * e * .75; // fly towards where the pointer was
  const tl = TILT + tiltOff; ZC.cT = Math.cos(tl); ZC.sT = Math.sin(tl);
}
function proj([x, y, z], rr, scale){ // -> [screen x, screen y, depth (+ = towards you), size factor] or null when behind the camera
  const c = Math.cos(rr), s = Math.sin(rr);
  const x1 = x*c + z*s, z1 = -x*s + z*c, y1 = y*ZC.cT - z1*ZC.sT, z2 = y*ZC.sT + z1*ZC.cT, den = ZC.camD - z2;
  if (den < .08) return null;
  const k = ZC.F / den; return [ZC.cx + x1 * scale * k, ZC.cy + y1 * scale * k, z2, k];
}
const onScreen = (x, y, m = 40) => x > -m && y > -m && x < W + m && y < H + m;
function zoomHud(){
  const e = ZC.e, hud = $("zoomhud"); if (!hud) return;
  const names = (CLOUD[THEME] || {}).phases, ph = PHASES.findIndex(p => e < p[0]);
  hud.querySelector("i").style.width = (zoom * 100).toFixed(1) + "%";
  hud.querySelector("b").textContent = `${Math.round(zoom * 100)}% · ${names ? names[ph] : PHASES[ph][1]}`;
  hud.classList.toggle("deep", zoom > .02);
  const fade = Math.max(0, 1 - e * 1.6);
  for (const id of ["ring", "legend"]) { $(id).style.opacity = fade; $(id).style.pointerEvents = fade < .4 ? "none" : ""; }
}
function lerpColor(y){ // top: pale grey, bottom: ember orange (like the reference); a colour scheme replaces it with drifting bands
  if (GRAD() && THEME === "sphere") return SCHEMES[SCHEME].rgb[((y + 1) * 24 + performance.now() * .0025) & 63];
  const t = (y + 1) / 2; const r = 230 - t*10, g = 225 - t*150, b = 220 - t*190; return NEG() && THEME === "sphere" ? negRGB([r, g, b]) : [r|0, g|0, b|0];
}


/* ---------- Design journey: stay on a design for a while, then morph slowly into the next one ----------
   Both designs are projected exactly as they would draw themselves; each point then blends its screen position,
   size, colour and brightness (with a small per-point delay, so the shape flows instead of switching at once).
   Background, code rain, core glow and panel colours cross-fade too. */
const J = (() => { try { return {on: false, keys: [], hold: 20, blend: 5, t0: Date.now(), ...JSON.parse(localStorage.getItem("isaya-journey") || "{}")}; } catch { return {on: false, keys: [], hold: 20, blend: 5, t0: Date.now()}; } })();
/* The journey goes by the clock: J.t0 moves only when the user changes something, and which design shows is arithmetic on it
   (journey.js). So a hidden or closed Terminal restarts nothing, and other apps work out the same from design.json. */
const storeJ = () => { try { localStorage.setItem("isaya-journey", JSON.stringify(J)); } catch {} };
const saveJ = () => { jPlan(); storeJ(); publishDesign(); };
J.keys = J.keys.filter(k => k in DESIGNS); // a saved journey may name designs that are archived now
const newSeed = () => Math.random() * 2147483646 | 0;
// restart the journey's stay on design k, from `start`; call it after every change the user makes
function anchorJ(k = THEME, start = Date.now()){ J.at = k; J.t0 = start; J.seed = newSeed(); saveJ(); }
// the designs of the running journey and its clock, or null: the picked ones in order, else the whole group of J.at at random
function jPlan(){
  if (!J.on) return null;
  if (!Number.isInteger(J.seed) || !(J.at in DESIGNS)) { J.at = THEME; J.t0 = Date.now(); J.seed = newSeed(); }
  const picked = J.keys.length >= 2, list = picked ? J.keys : Object.keys(DESIGNS).filter(k => (k in ORBS || k in CLOUD) && styleOf(k) === styleOf(J.at));
  if (JSON.stringify(list) !== JSON.stringify(J.list)) { J.list = [...list]; storeJ(); } // kept for index.html's first paint
  return list.length >= 2 ? journeyOf(J, list) : null;
}
let MORPH = null, lastVarMix = 0;
const colCache = new Map();
function parseCol(c){ let v = colCache.get(c); if (v) return v;
  if (c[0] === "#") { const h = c.length === 4 ? "#" + [...c.slice(1)].map(x => x + x).join("") : c; v = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)).concat(1); }
  else { const m = (c.match(/[\d.]+/g) || [200, 200, 200]).map(Number); v = [m[0], m[1], m[2], m[3] ?? 1]; }
  colCache.set(c, v); return v; }
const mixRGB = (a, b, k) => `rgb(${a[0] + (b[0] - a[0]) * k | 0},${a[1] + (b[1] - a[1]) * k | 0},${a[2] + (b[2] - a[2]) * k | 0})`;
const lerp3 = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
const schemeOf = k => { try { const s = localStorage.getItem(schemeKey(k)); return SCHEMES[s] ? s : null; } catch { return null; } };
const schemeAtlasOf = n => SCHEMES[n].atlas ??= makeAtlas([...SCHEMES[n].css, "#ffffff"]);
function bodyOf(k){ if (k !== "sphere") return (CLOUD[k] || ORBS[k]).body; const b = document.body.style.background; document.body.style.background = ""; const v = getComputedStyle(document.body).background; document.body.style.background = b; return v; }
function varsOf(k){ const out = {}, root = document.documentElement;
  if (k !== "sphere") { for (const n of VAR_NAMES) out[n] = (CLOUD[k] || ORBS[k]).vars?.[n] ?? null; return out; }
  const saved = VAR_NAMES.map(n => root.style.getPropertyValue("--" + n)); VAR_NAMES.forEach(n => root.style.removeProperty("--" + n));
  const cs = getComputedStyle(root); for (const n of VAR_NAMES) out[n] = cs.getPropertyValue("--" + n).trim() || null;
  VAR_NAMES.forEach((n, i) => saved[i] && root.style.setProperty("--" + n, saved[i])); return out; }
// the Vault Sphere described as a 3D point design, so it can take part in a morph (its real renderer fades over it at the ends)
const SPHERE_D = {name: "Vault Sphere", group: "space", tilt: TILT, scale: .30, spin: 1, camNear: .6, lensNear: 2,
  _pts: P.map(p => { const k = (1 - p[1]) / 2; return [...p, `rgb(${230 - k * 10 | 0},${225 - k * 150 | 0},${220 - k * 190 | 0})`, 1]; }),
  pos: n => P[n.i], sess: (i, n, st, t) => orbit(.6, i * 6.283 / Math.max(n, 1) + t * (st === "working" ? .0003 : .00005), .05),
  core: (c, x, y, s) => glowAt(c, x, y, s * .35, "rgba(255,225,190,.8)"), vars: {accent2: "#3ccf8e"}};
const designOf = k => k === "sphere" ? SPHERE_D : CLOUD[k];
const styleOf = k => k in ORBS ? "orb" : CLOUD[k]?.group === "matrix" ? "matrix" : "space"; // a journey stays inside one style

// all points of one side of the morph, in that design's own model space, with colours already resolved
function sidePoints(side, t, moving){
  const D = side.D, sch = side.sch, shift = t * .004 | 0; D._pts ??= D.decor ? D.decor() : [];
  // fixed points pair up for the morph; a dyn list whose length changes from frame to frame (streams) stays "moving"
  const df = dynOf(D), dyn = df ? df(t) : [], src = moving ? (side.stableDyn ? [] : dyn) : side.stableDyn ? D._pts.concat(dyn) : D._pts, out = new Array(src.length);
  for (let i = 0; i < src.length; i++) { const p = src[i], base = typeof p[3] === "number" ? D.grad[(p[3] + shift) & 63] : p[3];
    let g; if (p[5] !== undefined) { let row = p[5] / 40 | 0; if (sch && sch !== "negative") row = row ? schemeIdx(p, t) : 64; g = side.i * 100000 + row * 40 + p[5] % 40; }
    out[i] = [p[0], p[1], p[2], sch === "negative" ? negCol(base) : sch ? SCHEMES[sch].css[schemeIdx(p, t)] : base, p[4] || 1, g]; }
  return out; }
function sideItemCol(side, n, p3, t){ const c = DESIGNS[side.k].type[n.t];
  return side.sch === "negative" ? negCol(c) : side.sch && (side.D.schemeItems || side.k === "sphere") ? SCHEMES[side.sch].css[(schemeIdx(p3, t) + TOFF[n.t]) & 63] : c; }

// the in-between design: every number, point, item and colour of A and B blended by the morph's progress
function makeBlend(M){
  const A = M.A, B = M.B, seedOf = i => (i * 2654435761 % 1000) / 1000;
  const W8 = (i, K) => { const k = Math.min(1, Math.max(0, K * 1.4 - seedOf(i) * .4)); return k * k * (3 - 2 * k); }; // each point starts a little later than the last
  const X = {name: "", group: styleOf(M.a), _pts: [], phases: (A.D.phases || B.D.phases),
    atlasOf: g => { const side = g >= 100000 ? B : A, sch = side.sch; return sch === "negative" ? negAtlas(side.D) : sch ? schemeAtlasOf(sch) : side.D.atlas ??= makeAtlas(side.D.glyphCols); },
    itemCol: n => n._bcol || TYPE[n.t][1], vars: {accent2: "#ffffff"}};
  X.update = (K, t) => {
    for (const f of ["tilt", "scale", "spin", "camNear", "lensNear", "fade", "zoomTilt", "zoomSpin"]) { const a = A.D[f] ?? (f === "camNear" ? .35 : f === "lensNear" ? 1.5 : f === "fade" ? .35 : f === "spin" ? 1 : 0), b = B.D[f] ?? (f === "camNear" ? .35 : f === "lensNear" ? 1.5 : f === "fade" ? .35 : f === "spin" ? 1 : 0); X[f] = a + (b - a) * K; }
    X.links = A.D.links && B.D.links ? mixRGB(parseCol(A.D.links), parseCol(B.D.links), K) : K < .5 ? A.D.links : B.D.links;
    X.vars.accent2 = mixRGB(parseCol(A.D.vars.accent2), parseCol(B.D.vars.accent2), K);
    X.zoomFx = K < .5 ? A.D.zoomFx : B.D.zoomFx; X.K = K; };
  X.dyn = t => { const K = X.K, pa = sidePoints(A, t), pb = sidePoints(B, t), na = pa.length, nb = pb.length, N = Math.max(na, nb), out = new Array(N);
    if (!na || !nb) return [];
    for (let i = 0; i < N; i++) { const ia = Math.floor(i * na / N), ib = Math.floor(i * nb / N), a = pa[ia], b = pb[ib], k = W8(i, K);
      // where one design has fewer points, the extra copies grow from / shrink to nothing, so no point pops at either end
      const dupA = i && ia === Math.floor((i - 1) * na / N), dupB = i && ib === Math.floor((i - 1) * nb / N);
      const sa = dupA ? 0 : a[4], sb = dupB ? 0 : b[4], g = k < .5 ? (dupA ? undefined : a[5]) : (dupB ? undefined : b[5]);
      // a point that changes kind (letter of A -> letter of B, or letter <-> dot) fades out and back in around its midpoint
      const swap = a[5] !== undefined || b[5] !== undefined, al = swap && !(dupA || dupB) ? Math.min(1, Math.abs(1 - 2 * k) * 1.6 + .08) : 1;
      out[i] = [...lerp3(a, b, k), mixRGB(parseCol(a[3]), parseCol(b[3]), k), sa + (sb - sa) * k, g, al]; }
    // moving streams: A's fade out over the first 30 % of the morph, B's fade in over the last 30 %
    const fa = 1 - Math.min(1, K / .3), fb = Math.max(0, (K - .7) / .3);
    if (fa > .01) for (const q of sidePoints(A, t, true)) out.push([q[0], q[1], q[2], q[3], q[4], q[5], fa]);
    if (fb > .01) for (const q of sidePoints(B, t, true)) out.push([q[0], q[1], q[2], q[3], q[4], q[5], fb]);
    return out; };
  X.pos = (n, t) => { const pa = A.D.pos(n, t), pb = B.D.pos(n, t), k = W8(n.h % 997, X.K * .95 + .05 * X.K);
    n._bcol = mixRGB(parseCol(sideItemCol(A, n, pa, t)), parseCol(sideItemCol(B, n, pb, t)), k); return lerp3(pa, pb, k); };
  X.sess = (i, n, st, t) => lerp3(A.D.sess(i, n, st, t), B.D.sess(i, n, st, t), X.K);
  X.bgDraw = (c, w, h, t) => { for (const [s, wt] of [[A, 1 - X.K], [B, X.K]]) if (s.D.bgDraw && rainOn(s.D) && wt > .01) { RAIN_MUL = wt; c.globalAlpha = wt; s.D.bgDraw(c, w, h, t); } RAIN_MUL = 1; c.globalAlpha = 1; };
  X.core = (c, x, y, s, t) => { for (const [sd, wt] of [[A, 1 - X.K], [B, X.K]]) if (sd.D.core && wt > .01) { c.globalAlpha = wt; sd.D.core(c, x, y, s, t); } c.globalAlpha = 1; };
  return X; }
function startMorph(a, b){
  const ov = document.getElementById("bgMorph") || document.body.appendChild(Object.assign(document.createElement("div"), {id: "bgMorph"}));
  ov.style.background = bodyOf(b); ov.style.opacity = 0;
  if (a in ORBS) { const M = {orb: true, a, b, k: 0, schA: SCHEME, schB: schemeOf(b), varsA: varsOf(a), varsB: varsOf(b), seed: Math.random()}; SCHEME = null; return M; }
  const M = {a, b, k: 0, A: {i: 0, k: a, D: designOf(a), sch: SCHEME}, B: {i: 1, k: b, D: designOf(b), sch: schemeOf(b)}, varsA: varsOf(a), varsB: varsOf(b)};
  for (const sd of [M.A, M.B]) { const f = sd.D.dyn, now = performance.now(); // sample a few moments: same length every time = safe to pair
    sd.stableDyn = !!f && [0, 1777, 4111, 9333, 15555].every(d => f(now + d).length === f(now).length); }
  if (a === "sphere") cloudAng = rot; lastRot = rot;   // the blend continues the sphere's current turn
  SCHEME = null;                                        // each side carries its own colour scheme inside the blend
  M.X = makeBlend(M); return M; }
function endMorph(M){ // the caller has already cleared MORPH/QM: applyTheme() redraws at once and must not see the old morph
  MORPH = null; document.getElementById("bgMorph")?.remove(); hideOverlay();
  if (M.orb) { applyTheme(M.b); return; }
  const ang = cloudAng; applyTheme(M.b); if (M.b === "sphere") rot = ang; lastRot = rot; }
function cancelMorph(){ if (!MORPH) return; const a = MORPH.a; document.getElementById("bgMorph")?.remove(); hideOverlay(); MORPH = null; THEME = "__"; applyTheme(a); }
function hideOverlay(){ const o = document.getElementById("orb2"); if (o) { o.style.opacity = 0; o.getContext("2d").clearRect(0, 0, o.width, o.height); } }
let QM = null; // a one-off quick morph started with the M key: {to, start, dur (s)}
// M never goes back to the colours it came from: during an M change one more waits, and a slow journey change that runs is
// finished on M's 4 s scale from where it is.
function startQuick(to, start){
  QM = {to, start, dur: 4};
  if (J.on) anchorJ(to, start + QM.dur * 1000); else publishDesign(); } // the journey goes on from `to`, also if the window closes now
function quickMorph(){
  if (QM) { QM.again = true; return; }
  if (MORPH) { startQuick(MORPH.b, Date.now() - Math.round(MORPH.k * 4000)); return; }
  const style = styleOf(THEME), j = J.on && J.keys.length >= 2;
  const pool = groupPool();
  const to = j ? (J.keys.includes(THEME) ? J.keys[(J.keys.indexOf(THEME) + 1) % J.keys.length] : J.keys[0]) : pool[Math.random() * pool.length | 0];
  if (!to || to === THEME) return;
  startQuick(to, Date.now()); }
/* two Orbs blended: same renderer and camera, so shapes, rings, core, colours and every vault item move between them directly */
function blendOrb(M, K, t){
  const A = orbState(M.a, t, M.schA), B = orbState(M.b, t, M.schB), na = A.shell.length, nb = B.shell.length, N = Math.max(na, nb), shell = new Array(N);
  const W8 = (i, k0) => { const k = Math.min(1, Math.max(0, k0 * 1.4 - (i * 2654435761 % 1000) / 1000 * .4)); return k * k * (3 - 2 * k); };
  const L = (x, y, k) => x + (y - x) * k, LC = (x, y, k) => [L(x[0], y[0], k), L(x[1], y[1], k), L(x[2], y[2], k)];
  // blend direction and distance from the centre separately: points glide over the surface instead of cutting through the sphere
  const SL = (a, b, k) => { const ra = Math.hypot(a[0], a[1], a[2]) || 1e-6, rb = Math.hypot(b[0], b[1], b[2]) || 1e-6, d = LC(a.map(v => v / ra), b.map(v => v / rb), k), dl = Math.hypot(...d) || 1, r = L(ra, rb, k);
    return dl < .05 ? LC(a, b, k) : d.map(v => v / dl * r); };
  for (let i = 0; i < N; i++) { const ia = Math.floor(i * na / N), ib = Math.floor(i * nb / N), a = A.shell[ia], b = B.shell[ib], k = W8(i, K);
    const sa = i && ia === Math.floor((i - 1) * na / N) ? 0 : 1, sb = i && ib === Math.floor((i - 1) * nb / N) ? 0 : 1; // extra copies grow from / shrink to nothing
    shell[i] = [...SL(a, b, k), L(a[3], b[3], k), L(a[4], b[4], k), L(a[5], b[5], k), L(sa, sb, k), L(a[7], b[7], k)]; }
  const rings = [0, 1].map(i => { const ra = A.rings[i], rb = B.rings[i];
    if (ra && rb) return {r: L(ra.r, rb.r, K), tx: L(ra.tx, rb.tx, K), dir: L(ra.dir, rb.dir, K), c1: LC(ra.c1, rb.c1, K), c2: LC(ra.c2, rb.c2, K), w: 1};
    const r = ra || rb; return r ? {...r, w: ra ? 1 - K : K} : null; }).filter(Boolean);
  const itemOf = (st, n, p3) => { const c = DESIGNS[st.k].type[n.t]; return parseCol(st.sch === "negative" ? negCol(c) : st.sch ? SCHEMES[st.sch].css[(schemeIdx(p3, t) + TOFF[n.t]) & 63] : c); };
  return {shell, rings, halo: LC(A.halo, B.halo, K), coreIn: LC(A.coreIn, B.coreIn, K), coreA: LC(A.coreA, B.coreA, K), coreB: LC(A.coreB, B.coreB, K), coreR: L(A.coreR, B.coreR, K),
    link: LC(A.link.split(",").map(Number), B.link.split(",").map(Number), K).map(v => v | 0).join(","), sessR: L(A.sessR, B.sessR, K),
    pos: (n, tt) => { const pa = A.pos(n, tt), pb = B.pos(n, tt), k = W8(n.h % 997, K); n._bcol = mixRGB(itemOf(A, n, pa), itemOf(B, n, pb), k); return SL(pa, pb, k); },
    itemCol: n => n._bcol, glows: [...A.glows.map(g => [...g.slice(0, 6), 1 - K]), ...B.glows.map(g => [...g.slice(0, 6), K])]}; }
function journeyTick(){
  if (QM) { // the quick morph runs on its own clock; a journey was already anchored on its target when it started
    if (!MORPH || MORPH.b !== QM.to) { cancelMorph(); MORPH = startMorph(THEME, QM.to); }
    const el = (Date.now() - QM.start) / 1000; MORPH.k = Math.min(1, el / QM.dur); MORPH.sec = el; MORPH.left = QM.dur - el; MORPH.total = QM.dur;
    if (MORPH.k >= 1) { const M = MORPH, again = QM.again; QM = null; MORPH = null; endMorph(M); if (again) quickMorph(); }
    return; }
  const plan = jPlan();
  if (!plan) { cancelMorph(); return; }
  if (J.keys.length >= 2 && !J.keys.includes(J.at)) { cancelMorph(); applyTheme(J.keys[0]); anchorJ(J.keys[0]); return; } // a design outside the picks
  const now = Date.now(), pos = journeyPosition(plan, now), from = plan.designs[pos.from], to = plan.designs[pos.to], el = now - pos.start;
  if (THEME !== from) { // the clock is further on: finish the change that ran, or go straight to the design it says
    if (MORPH && MORPH.b === from) { const M = MORPH; MORPH = null; endMorph(M); }
    else { if (MORPH) { document.getElementById("bgMorph")?.remove(); hideOverlay(); MORPH = null; } applyTheme(from); }
  }
  if (el < 0) { cancelMorph(); return; }
  if (!MORPH || MORPH.b !== to) { cancelMorph(); MORPH = startMorph(from, to); }
  MORPH.k = Math.min(1, el / plan.blend); MORPH.sec = el / 1000; MORPH.left = (plan.blend - el) / 1000; MORPH.total = plan.blend / 1000;
}
const groupPool = () => Object.keys(DESIGNS).filter(k => (k in ORBS || k in CLOUD) && k !== THEME && styleOf(k) === styleOf(THEME)); // every other design of the active group
function morphFrame(t){
  const M = MORPH, K = (k => k * k * (3 - 2 * k))(clamp01(M.k));
  document.getElementById("bgMorph").style.opacity = K;
  if (t - lastVarMix > 400) { lastVarMix = t; const root = document.documentElement;
    for (const n of VAR_NAMES) { const a = M.varsA[n], b = M.varsB[n]; if (a && b && a[0] === "#" && b[0] === "#") root.style.setProperty("--" + n, mixRGB(parseCol(a), parseCol(b), K)); } }
  if (M.orb) { drawSphere(t, ctx, blendOrb(M, K, t)); return; }
  // the real Vault Sphere fades out over the first 5 s (or in over the last 5 s) on a second canvas, so its halo and glow never pop
  const fl = Math.min(5, (M.total || 300) / 3), o = document.getElementById("orb2"), w = M.a === "sphere" ? 1 - clamp01(M.sec / fl) : M.b === "sphere" ? 1 - clamp01(M.left / fl) : 0;
  if (o && w > .001) { const c2 = o.getContext("2d"); c2.setTransform(o.width / W, 0, 0, o.height / H, 0, 0); c2.clearRect(0, 0, W, H);
    const sv = SCHEME; SCHEME = M.a === "sphere" ? M.A.sch : M.B.sch; drawSphere(t, c2); SCHEME = sv; o.style.opacity = w; } else hideOverlay();
  M.X.update(K, t); drawCloud(t, M.X);
}
const clamp01 = v => v < 0 ? 0 : v > 1 ? 1 : v;
/* ---------- live design state: what other iSaya apps follow (docs/design-state.md) ----------
   A schedule, not frames: published only when something changes, with a morph's start and length, so the server can work out
   progress from the clock even while this window is hidden and the render loop sleeps. Nothing here runs per frame. */
const DESIGN_TOKENS = ["bg", "panel", "panel2", "line", "line2", "accent", "accent2"], designLooks = {};
let designTimer = 0, designBusy = false, designSent = null;
const toHex = c => "#" + parseCol(c).slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
function restBody(){ // the Sphere's background is CSS built on var(--bg): read it without the showing design's colours
  const root = document.documentElement, saved = VAR_NAMES.map(n => root.style.getPropertyValue("--" + n)); VAR_NAMES.forEach(n => root.style.removeProperty("--" + n));
  const v = bodyOf("sphere"); VAR_NAMES.forEach((n, i) => saved[i] && root.style.setProperty("--" + n, saved[i])); return v; }
function lookOf(k){ // all 7 tokens and the background; a design that sets none uses the :root defaults. Cached: this touches the root style
  if (designLooks[k]) return designLooks[k];
  const root = designLooks.$root ??= varsOf("sphere"), v = varsOf(k);
  return designLooks[k] = {tokens: Object.fromEntries(DESIGN_TOKENS.map(n => [n, toHex(v[n] || root[n])])), background: k === "sphere" ? restBody() : bodyOf(k)}; }
const designSide = (k, sch) => ({design: {id: k, name: DESIGNS[k].name, group: styleOf(k)}, scheme: sch ? {id: sch, stops: (SCHEMES[sch].stops || []).map(toHex)} : null, ...lookOf(k)});
function designPlan(){ // the running or next change (other apps with the journey below work it out themselves)
  if (QM) return {to: QM.to, start: QM.start, duration: QM.dur * 1000};
  const plan = jPlan(); if (!plan) return null;
  const pos = journeyPosition(plan, Date.now()), next = plan.designs[pos.to];
  return next !== THEME ? {to: next, start: pos.start, duration: plan.blend} : null; }
function designJourney(){ // the whole journey with every design's finished colours; unchanged until the user changes something
  const plan = jPlan();
  return plan && {...plan, designs: plan.designs.map(k => designSide(k, schemeOf(k)))}; }
function designNow(){ // during a morph SCHEME is null: each side carries its own
  const M = MORPH, plan = designPlan(), sch = M ? (M.orb ? M.schA : M.A.sch) : SCHEME;
  const toSch = plan && (M?.b === plan.to ? (M.orb ? M.schB : M.B.sch) : schemeOf(plan.to));
  return {...designSide(THEME, sch), morph: plan && {...plan, to: designSide(plan.to, toSch)}, journey: designJourney()}; }
// after the current task: a design click resets the journey clock just after applyTheme()
function publishDesign(){ designTimer ||= setTimeout(sendDesign); }
async function sendDesign(){ designTimer = 0;
  if (document.hidden || designBusy) return; // a dashboard open behind the real window must not take over; becoming visible publishes
  const state = designNow(), key = JSON.stringify(state); if (key === designSent) return;
  designBusy = true; designSent = key; let wait = 0;
  try { let r = await isayaPost("/design", state);
    if (r.status === 403 && await newToken()) r = await isayaPost("/design", state); // the server restarted: its new token is in the page it serves now
    if (r.status === 400) isayaPost("/health", {msg: "Design state refused: " + await r.text(), at: "/design"});
    else if (!r.ok) throw r;
  } catch { designSent = null; wait = 5000; } // server offline: try again while this window is visible
  designBusy = false; setTimeout(publishDesign, wait); }
document.addEventListener("visibilitychange", () => { if (!document.hidden) { designSent = null; publishDesign(); } });
addEventListener("load", publishDesign);
/* Matrix letter switches (Designs panel), saved in localStorage isaya-mx:
   rain = the falling code behind the shape (+ the letters raining past you when zooming), fly = the letters moving around the shape */
const MXO = (() => { try { return {rain: true, fly: true, ...JSON.parse(localStorage.getItem("isaya-mx") || "{}")}; } catch { return {rain: true, fly: true}; } })();
const mxSave = () => { try { localStorage.setItem("isaya-mx", JSON.stringify(MXO)); } catch {} };
const rainOn = D => D?.group !== "matrix" || MXO.rain;
const dynOf = D => D?.group === "matrix" && !MXO.fly && !D.update ? null : D.dyn; // a morph's blend (has update) always keeps its points
let lastFrameT = 0;
/* Frame pacing: a picture on every refresh of the screen the window is on (60, 120, 144 Hz…), so motion is as smooth as
   that screen allows. Smoothness comes first, sharpness second: the time between refreshes is measured, and when refreshes
   are missed the canvas draws fewer pixels (PACE.q, down to RES_STEPS' last step); after a clean stretch it climbs back to
   full sharpness. A climb that fails right away waits twice as long next time, so it never see-saws. Only when lowering the
   resolution cannot help (the picture's own JavaScript is too slow, renderMs) or is used up does it fall back to a steady
   half rate, which looks calmer than a broken one, and only when the misses last (HALF_AFTER): a busy GPU for a moment
   must not cost minutes at 30 fps. A retry that fails goes back at once (TRY_SPAN) and makes the next wait TRY_GROW times
   longer (3 s up to 2 min): a machine that cannot do more here stops trying. The wait starts short again when a climb holds,
   the window gets clearly smaller, or the window moves to another screen (failSit). Hidden windows pause completely (no animation frames at all). */
let renderMs = 4; // JavaScript time of one picture, smoothed
function pace(t){ // called on every animation frame, before deciding to draw
  const dt = t - PACE.t; PACE.t = t;
  if (!(dt > 0) || dt > 250) { PACE.iv.length = 0; PACE.lastChange = t; PACE.badSince = 0; return; } // first frame or back from hidden: start measuring afresh
  const iv = PACE.iv; iv.push(dt); if (iv.length > 90) iv.shift();
  if (iv.length < 30) return;
  PACE.period = [...iv].sort((a, b) => a - b)[iv.length >> 2]; // the screen's refresh time: a low quantile, so missed frames don't count
  if (PACE.lastUp !== PACE.lastChange && t - PACE.lastChange < 1500) return; // let a step down settle before judging it; a climb is judged after its first 30 frames, so a failed try is short
  // the situation changed in a way that can help (clearly smaller window, another screen): the learned wait no longer applies
  const fs = PACE.failSit;
  if (fs && (W * H < fs.area * .8 || Math.abs(PACE.period - fs.period) > 2 || devicePixelRatio !== fs.dpr)) { PACE.upWait = UP_WAIT[0]; PACE.failSit = null; }
  if (PACE.tryOpen && t - PACE.lastUp > TRY_SPAN) { PACE.tryOpen = false; PACE.upWait = UP_WAIT[0]; PACE.failSit = null; } // the last climb held
  const recent = iv.slice(-45), missed = recent.filter(d => d > PACE.period * 1.5).length / recent.length;
  if (missed > .08) { // missing refreshes: first fewer pixels, then a steady half rate
    const jsBound = renderMs > PACE.period * .6;
    if (!jsBound && PACE.step < RES_STEPS.length - 1) { PACE.step++; resize(); }
    else if (PACE.half) return;
    else if (!PACE.tryOpen) { PACE.badSince ||= t; if (t - PACE.badSince < HALF_AFTER) return; PACE.half = true; } // a short burst (a busy GPU for a moment) never halves the rate
    else PACE.half = true;                     // a retry of the full rate that fails goes back at once, so it costs about half a second
    if (PACE.tryOpen) { // the climb did not hold: this machine cannot do it here, so wait much longer before the next try
      PACE.tryOpen = false; PACE.upWait = Math.min(UP_WAIT[1], PACE.upWait * TRY_GROW);
      PACE.failSit = {area: W * H, period: PACE.period, dpr: devicePixelRatio}; }
    PACE.lastChange = t; PACE.badSince = 0; iv.length = 0; return; }
  PACE.badSince = 0;
  if (missed < .03 && t - PACE.lastChange > PACE.upWait) { // a clean stretch: climb one step back
    if (PACE.half) PACE.half = false; else if (PACE.step > 0) { PACE.step--; resize(); } else return;
    PACE.lastChange = PACE.lastUp = t; PACE.tryOpen = true; iv.length = 0; }
}
/* the Vault Sphere; `ctx` is a parameter so it can also draw on the overlay canvas while a morph fades it in or out */
/* ---------- music visualizer: band levels from the server (/audio), smoothed so the design breathes instead of flickering ---------- */
const MUS = (() => { let st = {}; try { st = JSON.parse(localStorage.getItem("isaya-music") || "{}"); } catch {} return {on: !!st.on, strength: st.strength ?? .8, glitter: !!st.glitter, es: null, raw: new Array(24).fill(0), sm: new Array(24).fill(0),
  bass: 0, mid: 0, high: 0, level: 0, last: 0, status: ""}; })();
let AUDIO_SCALE = 1, AW = null; // AW = warp for a point while music plays (null = off)
function musicSave(){ try { localStorage.setItem("isaya-music", JSON.stringify({on: MUS.on, strength: MUS.strength, glitter: MUS.glitter})); } catch {} }
function musicConnect(on){
  MUS.on = on; musicSave(); if (MUS.es) { MUS.es.close(); MUS.es = null; }
  MUS.status = on ? "Listening… play some music" : "";
  if (on) { MUS.es = new EventSource("/audio");
    MUS.es.onmessage = ev => { const d = JSON.parse(ev.data); if (d.err) { MUS.status = "Audio helper not installed (see README: music visualizer)"; MUS.es.close(); MUS.es = null; return; }
      MUS.raw = d.b; MUS.level = d.l; MUS.last = performance.now(); MUS.status = d.l > .01 ? "Reacting to your music" : "Listening… play some music"; }; }
  $("tMusic")?.classList.toggle("on", on); if ($("musicPop")?.classList.contains("on")) renderMusicPop();
}
// smooth 3D gradient noise (Perlin's "improved noise"): neighbouring positions get neighbouring values, so whole regions move together
const PERM = (() => { const p = Array.from({length: 256}, (_, i) => i), r = rng(1234); for (let i = 255; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [p[i], p[j]] = [p[j], p[i]]; } return p.concat(p); })();
function noise3(x, y, z){
  const X = Math.floor(x) & 255, Y = Math.floor(y) & 255, Z = Math.floor(z) & 255; x -= Math.floor(x); y -= Math.floor(y); z -= Math.floor(z);
  const fd = t => t * t * t * (t * (t * 6 - 15) + 10), u = fd(x), v = fd(y), w = fd(z), L = (t, a, b) => a + t * (b - a);
  const g = (h, x, y, z) => { h &= 15; const a = h < 8 ? x : y, b = h < 4 ? y : h === 12 || h === 14 ? x : z; return ((h & 1) ? -a : a) + ((h & 2) ? -b : b); };
  const A = PERM[X] + Y, AA = PERM[A] + Z, AB = PERM[A + 1] + Z, B = PERM[X + 1] + Y, BA = PERM[B] + Z, BB = PERM[B + 1] + Z;
  return L(w, L(v, L(u, g(PERM[AA], x, y, z), g(PERM[BA], x - 1, y, z)), L(u, g(PERM[AB], x, y - 1, z), g(PERM[BB], x - 1, y - 1, z))),
              L(v, L(u, g(PERM[AA + 1], x, y, z - 1), g(PERM[BA + 1], x - 1, y, z - 1)), L(u, g(PERM[AB + 1], x, y - 1, z - 1), g(PERM[BB + 1], x - 1, y - 1, z - 1)))); }
const MUS_NOTE = "The shape turns into slowly flowing liquid: bass makes it bulge, mids make it flow faster, treble adds glow.";
let musLastT = 0;
const spring = (st, key, target, dt, k = 36, d = 7) => { st[key + "v"] = (st[key + "v"] || 0) + (target - (st[key] || 0)) * k * dt; st[key + "v"] *= Math.exp(-dt * d); st[key] = (st[key] || 0) + st[key + "v"] * dt; return st[key]; };
function musicTick(){
  const now = performance.now(), dt = Math.min(.1, (now - (musLastT || now - 16)) / 1000); musLastT = now;
  const live = MUS.on && now - MUS.last < 1500, S = MUS.strength;
  // band envelopes: rise moderately, fall slowly
  for (let i = 0; i < 24; i++) { const v = live ? MUS.raw[i] || 0 : 0, k = 1 - Math.exp(-dt * (v > MUS.sm[i] ? 16 : 9)); MUS.sm[i] += (v - MUS.sm[i]) * k; }
  const avg = (a, b) => { let x = 0; for (let i = a; i < b; i++) x += MUS.sm[i]; return x / (b - a); };
  MUS.bass = avg(0, 6); MUS.mid = avg(6, 16); MUS.high = avg(16, 24);
  // kick / bass pulse against the bass's own recent average, spring-smoothed
  MUS.base = (MUS.base || 0) + (MUS.bass - (MUS.base || 0)) * (1 - Math.exp(-dt * .6));
  const kick = live ? Math.max(0, MUS.bass - MUS.base * .8) * 1.6 + MUS.bass * .1 : 0;
  const E = Math.max(0, spring(MUS, "E", kick, dt, 52, 10)); // stiffer + better damped: back to rest in about a third of a second
  const Lq = Math.max(0, spring(MUS, "Lq", live ? MUS.bass * .6 + MUS.mid * .4 : 0, dt, 14, 6));   // overall body of the music, slower
  MUS.flow = (MUS.flow || 0) + dt * (.25 + MUS.mid * 1.4);                                          // how fast the liquid flows
  MUS.glow = Math.max(0, spring(MUS, "glow", live ? MUS.high * .8 + E * .3 : 0, dt, 20, 7));
  const active = MUS.on && (E > .003 || Lq > .01);
  AUDIO_SCALE = 1; const fl = MUS.flow;
  if (!active) { AW = null; return false; }
  const unit = p => { const l = Math.hypot(p[0], p[1], p[2]) || 1; return [p[0] / l, p[1] / l, p[2] / l]; }, out = (p, f) => [p[0] * f, p[1] * f, p[2] * f];
  // flowing noise field: bulges grow with the bass, flow speed with the mids
  AW = p => { const [x, y, z] = unit(p), n = noise3(x * 1.7 + fl, y * 1.7 - fl * .6, z * 1.7 + fl * .3); return out(p, 1 + (E * .07 + Lq * (.08 + n * .3)) * S); };
  return true;
}
// Glitter (optional): many small, soft sparkles just around the surface; how many shine and how bright follows the mids + highs.
// Each sparkle has its own place, size and slow twinkle, and drifts very slowly, so it reads as glitter dust, not noise.
const GLITTER = (() => { const r = rng(4242); return Array.from({length: 420}, () => { const d = G3.dir(Math.floor(r() * 1e9)); return {d, r: 1.02 + r() * .22, ph: r() * 6.283, sp: .6 + r() * 1.4, th: r(), s: .6 + r() * .9}; }); })();
function drawGlitter(t){
  if (!MUS.on || !MUS.glitter) return;
  const amt = Math.min(1, (MUS.mid * .5 + MUS.high * .9) * 1.4 * MUS.strength); MUS.gl = (MUS.gl || 0) + (amt - (MUS.gl || 0)) * .08; // soft envelope
  if (MUS.gl < .02) return; const ts = t / 1000;
  for (const g of GLITTER) { if (g.th > MUS.gl * 1.15) continue;                              // louder mids/highs -> more sparkles join in
    const tw = .5 + .5 * Math.sin(ts * g.sp * 2.2 + g.ph); if (tw < .35) continue;             // each one twinkles at its own pace
    const a = g.ph + ts * .03 * g.sp, p = rotYp(g.d.map(v => v * g.r), a * .2), q = proj(p, rot, R); if (!q || q[2] < -.35) continue;
    const al = Math.min(.75, MUS.gl * tw * (.35 + .65 * (q[2] + 1) / 2)), sz = g.s * Math.min(1.8, Math.sqrt(q[3]));
    glowAt(ctx, q[0], q[1], sz * 3.2, `rgba(255,250,235,${al * .35})`); ctx.fillStyle = `rgba(255,255,250,${al})`; ctx.fillRect(q[0] - sz / 2, q[1] - sz / 2, sz, sz); } }
/* ---------- the Orb renderer (Vault Sphere and the other Orb designs) ----------
   `O` describes one Orb (orbState) or a blend of two (blendOrb); `ctx` is a parameter so it can draw on any canvas. */
const rotYp = (p, a) => { const c = Math.cos(a), s = Math.sin(a); return [p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c]; };
const inFrame = (p, a) => rotYp(p, a - rot); // a point that turns with angle a, expressed in the shell's frame (which turns with rot)
const FILE_SLOT = {for: null};
function fileSlot(n){ // n-th file of its project (stable order) and the project's file count
  if (FILE_SLOT.for !== nodes) { FILE_SLOT.for = nodes; FILE_SLOT.m = new Map(); const by = {};
    for (const f of nodes) if (f.t === "file") (by[f.proj || "?"] ??= []).push(f);
    for (const l of Object.values(by)) { l.sort((x, y) => x.h - y.h); l.forEach((f, i) => FILE_SLOT.m.set(f, [i, l.length])); } }
  return FILE_SLOT.m.get(n) || [0, 1]; }
function layerPos(n, t, L = ORB_LAYERS){ // layered placement: skills on ring 1, mods on tilted ring 2, memories in the core
  assignCloud();
  if (n.t === "file" || n.t === "project") { const c = G3.dir(hash(n.t === "project" ? n.label : n.proj || "?"));
    if (n.t === "project") return c.map(v => v * 1.12);
    const [k, cnt] = fileSlot(n), d = .05 + Math.sqrt((k + .5) / cnt) * Math.min(.95, .22 + cnt * .004), a = k * 2.39996;
    const u = G3.norm(Math.abs(c[1]) < .9 ? [c[2], 0, -c[0]] : [1, 0, 0]), v = [c[1] * u[2] - c[2] * u[1], c[2] * u[0] - c[0] * u[2], c[0] * u[1] - c[1] * u[0]];
    return G3.norm([0, 1, 2].map(i => c[i] * Math.cos(d) + (u[i] * Math.cos(a) + v[i] * Math.sin(a)) * Math.sin(d))); }
  if (n.t === "skill") { const a = n.gi / Math.max(1, n.gn) * 6.283 + rot * 3; return inFrame([Math.cos(a) * L.ring1, 0, Math.sin(a) * L.ring1], .6); }
  if (n.t === "mod") { const a = n.gi / Math.max(1, n.gn) * 6.283 - rot * 2; return inFrame(G3.rot([Math.cos(a) * L.ring2, 0, Math.sin(a) * L.ring2], L.tilt2, 0), .6); }
  return inFrame(G3.dir(n.h).map(v => v * .14), rot * 6); } // memories in the core
const ORB_BUILT = {};
function orbState(k, t, sch = SCHEME){ // one Orb with its colour scheme applied, ready to draw
  const D = ORBS[k], grad = sch && sch !== "negative" ? SCHEMES[sch] : null, neg = sch === "negative";
  let base = ORB_BUILT[k]; if (!base || (D.perVault && base.for !== nodes)) base = ORB_BUILT[k] = {...D.build(), for: nodes};
  // shell points [x,y,z,r,g,b,(own spin)] + moving parts, turned into draw-ready points.
  // The still shell in its own colours never changes, so it is converted once and reused (no new arrays every frame);
  // only the moving parts, and shells under a colour scheme (colours drift with time), are converted per frame.
  const conv = p => { const c = grad ? grad.rgb[((-p[1] + 1) * 24 + t * .0025) & 63] : neg ? negRGB([p[3], p[4], p[5]]) : [p[3], p[4], p[5]]; return [p[0], p[1], p[2], c[0], c[1], c[2], 1, p[6] ?? 1]; };
  const still = sch ? base.shell.map(conv) : base.plain ??= base.shell.map(conv);
  const shell = D.dyn ? still.concat(D.dyn(t).map(conv)) : still;
  const col = c => neg ? negRGB(c) : c;
  return {k, shell, halo: grad ? grad.rgb[(t * .0025) & 63] : col(D.halo), coreIn: col(D.coreIn), coreA: col(D.coreA), coreB: col(D.coreB), coreR: D.coreR, link: D.link, sessR: D.sessR,
    rings: D.rings.map(r => ({...r, c1: col(r.c1), c2: col(r.c2), w: 1})), pos: D.pos, sch,
    glows: (D.glows ? D.glows(t) : []).map(g => [g[0], g[1], g[2], g[3], grad ? grad.rgb[(t * .0025 + g[1] * 20) & 63] : col(g[4]), g[5] ?? 1, 1])}; }
const NEAR_L = Math.log(13 / .5); // Orb shell: distance range for "closer = brighter"
// colour text per colour, made once: points then only change the alpha (no new "rgba(...)" string per point per frame)
const RGBC = new Map(), rgbStr = (r, g, b) => { const k = (r << 16) | (g << 8) | b; let s = RGBC.get(k); if (!s) { if (RGBC.size > 4096) RGBC.clear(); s = `rgb(${r},${g},${b})`; RGBC.set(k, s); } return s; };
function drawSphere(t, ctx, Oin){
  const O = Oin || orbState(THEME in ORBS ? THEME : "sphere", t), e = ZC.e, OX = ZC.cx, OY = ZC.cy;
  const kc = ZC.F / ZC.camD; // how much the centre is magnified right now
  // outer halo, growing as we approach
  const hr = Math.min(R * 1.25 * kc, Math.max(W, H) * 1.2), g = ctx.createRadialGradient(OX, OY, hr * .16, OX, OY, hr), hc = O.halo.map(v => v | 0);
  g.addColorStop(0, `rgba(${hc},${.10 + e * .12})`); g.addColorStop(1, `rgba(${hc},0)`); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  // shell
  let lastFs = "";
  for (const p of O.shell) { if (!p[6]) continue;
    const q = proj(AW ? AW(p) : p, rot * (p[7] ?? 1), R); if (!q || !onScreen(q[0], q[1])) continue;
    // brightness: front/back of the shell as before, but a point also brightens smoothly as the camera gets close to it
    // (distance ZC.camD - z, on a log scale from 13 = far to .5 = right in front), so dim points fade up evenly while you fly in
    const [px, py, z, k] = q, near = Math.min(1, Math.max(0, 1 - Math.log(Math.max(.5, ZC.camD - z) / .5) / NEAR_L)), a = Math.max((.1 + .8 * Math.pow((z + 1) / 2, 1.4)) * (1 - .5 * e), .85 * near), sz = (1 + .9 * (z + 1) / 2) * Math.min(3.2, Math.sqrt(k)) * p[6];
    const fs = rgbStr(p[3] | 0, p[4] | 0, p[5] | 0); if (fs !== lastFs) { ctx.fillStyle = fs; lastFs = fs; } ctx.globalAlpha = a; ctx.fillRect(px, py, sz, sz); }
  ctx.globalAlpha = 1;
  // extra glow centres (moons, bubbles, a comet head…)
  for (const g of O.glows || []) { if (g[6] < .01) continue; const q = proj(g, rot * g[5], R); if (!q) continue; glowAt(ctx, q[0], q[1], R * g[3] * Math.min(3, Math.sqrt(q[3])), `rgba(${g[4].map(v => v | 0)},${.32 * g[6]})`); }
  // core: becomes a huge soft light once we are inside
  const cr = Math.min(R * .32 * O.coreR * kc, Math.max(W, H) * .8), ci = O.coreIn.map(v => v | 0);
  if (O.coreR > .01) {
  const cg = ctx.createRadialGradient(OX, OY, 0, OX, OY, cr);
  cg.addColorStop(0, `rgba(255,255,255,${.95 - e * .55})`); cg.addColorStop(.25, `rgba(${ci},${.35 - e * .15})`); cg.addColorStop(1, `rgba(${hc},0)`);
  ctx.fillStyle = cg; ctx.beginPath(); ctx.arc(OX, OY, cr, 0, 6.283); ctx.fill();
  for (const p of CORE) { const q = proj(p.map(v => v * O.coreR), rot * 6, R); if (!q) continue; const z = q[2], f = (z + 1) / 2;
    ctx.fillStyle = rgbStr(O.coreA[0] + (O.coreB[0] - O.coreA[0]) * f | 0, O.coreA[1] + (O.coreB[1] - O.coreA[1]) * f | 0, O.coreA[2] + (O.coreB[2] - O.coreA[2]) * f | 0);
    ctx.globalAlpha = Math.max(0, Math.min(1, .4 + z * .4)); const s = 1.4 * Math.min(3, Math.sqrt(q[3])); ctx.fillRect(q[0], q[1], s, s); }
    ctx.globalAlpha = 1; }
  // orbit rings + session satellites
  const sess = Object.values(S).filter(s => !s.old).sort((a,b) => b.last - a.last).slice(0, 8);
  for (const rd of O.rings) { if (rd.w < .01) continue;
    for (const o of ORBIT) { const a = o.a + rot * 3 * rd.dir, q = proj(G3.rot([Math.cos(a) * o.r * rd.r, 0.02 * Math.sin(a * 3), Math.sin(a) * o.r * rd.r], rd.tx, 0), 0.6, R); if (!q) continue;
      const c = o.c === "#4aa3ff" ? rd.c1 : rd.c2; ctx.fillStyle = `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`; ctx.globalAlpha = (.35 + .65 * (q[2] + 1) / 2) * rd.w;
      const s = 2.2 * Math.min(3, Math.sqrt(q[3])); ctx.fillRect(q[0], q[1], s, s); } }
  ctx.globalAlpha = 1;
  sess.forEach((s, i) => { const st = status(s), speed = st === "working" ? 9 : 1.5; const a = i * 6.283 / Math.max(sess.length, 1) + rot * speed;
    const q = proj([Math.cos(a) * O.sessR, 0, Math.sin(a) * O.sessR], 0.6, R); if (!q) { s._sx = -999; return; }
    const [px, py, z, k] = q, col = st === "working" ? "#3ccf8e" : st === "waiting" ? "#ffc93c" : "#8b8a86", m = Math.min(4, Math.sqrt(k));
    ctx.fillStyle = col; ctx.globalAlpha = .5 + .5 * (z + 1) / 2; ctx.beginPath(); ctx.arc(px, py, (selected === s.id ? 5 : 3.5) * m, 0, 6.283); ctx.fill();
    if (st === "working") { ctx.strokeStyle = col; ctx.globalAlpha = .35 * (1 + Math.sin(t / 200)) / 2 + .1; ctx.beginPath(); ctx.arc(px, py, 8 * m, 0, 6.283); ctx.stroke(); }
    if (e > .3) { ctx.globalAlpha = Math.min(1, (e - .3) / .3); ctx.fillStyle = col; ctx.font = "600 11px JetBrains Mono"; ctx.fillText(topic(s.cwd), px + 9 * m, py + 4); }
    s._sx = px; s._sy = py; });
  ctx.globalAlpha = 1;
  // vault nodes
  hover = null; let best = 10 + e * 8; const near = [];
  for (const n of nodes) {
    const P3 = O.pos(n, t), q = proj(AW ? AW(P3) : P3, rot, R); if (!q || !onScreen(q[0], q[1])) { n.sx = -999; continue; }
    const [px, py, z, k] = q; n.sx = px; n.sy = py; n.z = z;
    // how much an item counts as "in front": blends smoothly with its depth (no pop at one angle), with the zoom
    // (25-60 %, the old hard switch at 50 %) and with closeness to the camera, so back items fade up while you fly in
    const sm = v => { v = v < 0 ? 0 : v > 1 ? 1 : v; return v * v * (3 - 2 * v); };
    const fr = Math.max(sm((z + .35) / .4), sm((e - .25) / .35), 1 - Math.log(Math.max(.5, ZC.camD - z) / .5) / NEAR_L);
    const front = fr > .5, dim = dimNode(n), m = Math.min(5, Math.pow(k, .85));
    const col = O.itemCol ? O.itemCol(n) : itemCol(n, SCHEME ? schemeIdx(P3, t) : 0, SPHERE_ITEMS);
    const a = dim ? .08 : .18 + (Math.min(1, .55 + .45 * Math.max(z, 0) + e * .3) - .18) * Math.min(1, fr);
    ctx.globalAlpha = a * .35; ctx.fillStyle = col; ctx.beginPath(); ctx.arc(px, py, 5.5 * m * dotScale(n), 0, 6.283); ctx.fill();
    ctx.globalAlpha = a; ctx.beginPath(); ctx.arc(px, py, (n.t === "project" ? 3.2 : 2.3) * m * dotScale(n), 0, 6.283); ctx.fill();
    if (front && !dim && mouse) { const d = Math.hypot(mouse[0] - px, mouse[1] - py); if (d < best) { best = d; hover = n; } }
    if (e > .28 && !dim && k > 1.3) near.push([k, n, m]);
  }
  ctx.globalAlpha = 1;
  // deep inside: files of the same project are linked like constellations
  // (a project picked in the Projects panel links its own files at any zoom)
  if (e > .55 || focusProj) { const byProj = {}; for (const n of nodes) if (n.t === "file" && n.sx > -999 && (!focusProj || n.proj === focusProj)) (byProj[n.sub.split(" · ")[0]] ??= []).push(n);
    ctx.strokeStyle = `rgba(${O.link},1)`; ctx.globalAlpha = focusProj ? .35 : Math.min(.22, (e - .55) * .7); ctx.beginPath();
    for (const list of Object.values(byProj)) { list.sort((a, b) => a.i - b.i); for (let i = 1; i < list.length; i++) { ctx.moveTo(list[i-1].sx, list[i-1].sy); ctx.lineTo(list[i].sx, list[i].sy); } }
    ctx.stroke(); ctx.globalAlpha = 1; }
  // close up, the nearest items show their names
  near.sort((a, b) => b[0] - a[0]);
  for (const [k, n, m] of near.slice(0, 26)) { const al = Math.min(1, (e - .28) / .3) * Math.min(1, (k - 1.3) / 1.5); if (al <= .02) continue;
    const x = n.sx + 6 + 2.3 * m * 1.6, fs = Math.round(10 + Math.min(5, k));
    ctx.globalAlpha = al; ctx.fillStyle = "#ecebe8"; ctx.font = `600 ${fs}px JetBrains Mono`; ctx.fillText(n.label, x, n.sy + 3);
    ctx.globalAlpha = al * .7; ctx.fillStyle = TYPE[n.t][1]; ctx.font = `${fs - 2}px JetBrains Mono`; ctx.fillText(`${TYPE[n.t][0].slice(0, -1).toUpperCase()} · ${n.sub}`, x, n.sy + fs + 3); }
  ctx.globalAlpha = 1;
  if (hover) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(hover.sx, hover.sy, 8 + e * 6, 0, 6.283); ctx.stroke();
    ctx.setLineDash([2, 3]); ctx.strokeStyle = "rgba(255,255,255,.35)"; ctx.beginPath(); ctx.moveTo(OX, OY); ctx.lineTo(hover.sx, hover.sy); ctx.stroke(); ctx.setLineDash([]); }
  // pulses (event hits a vault node) and sparks (event without node)
  pulses = pulses.filter(p => t - p.t0 < 1600);
  for (const p of pulses) { const k = (t - p.t0) / 1600; const n = p.node; if (n.sx === -999) continue;
    ctx.strokeStyle = p.c; ctx.globalAlpha = 1 - k; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(n.sx, n.sy, 4 + k * 30 * (1 + e), 0, 6.283); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(OX, OY); ctx.lineTo(OX + (n.sx - OX) * Math.min(1, k * 3), OY + (n.sy - OY) * Math.min(1, k * 3)); ctx.stroke(); }
  sparks = sparks.filter(s => t - s.t0 < 1400);
  for (const s of sparks) { const k = (t - s.t0) / 1400; ctx.fillStyle = s.c; ctx.globalAlpha = 1 - k;
    for (let j = 0; j < 14; j++) { const a = s.a + j * .45; const d = k * R * kc * (.4 + (j % 4) * .18); ctx.fillRect(OX + Math.cos(a) * d, OY + Math.sin(a) * d * .8, 2, 2); } }
  ctx.globalAlpha = 1; ctx.lineWidth = 1;
}
function frame(t){
  pace(t);
  if (!PACE.half || t - lastFrameT >= PACE.period * 1.5) render(t);
  requestAnimationFrame(frame);
}
let rendering = false, inRender = false;
function render(t){ // draws one picture; also called straight after a resize so the canvas is never shown empty
  if (inRender) return; rendering = inRender = true; const t0 = performance.now();
  try {
    const dt = Math.min(100, Math.max(0, t - (lastFrameT || t - 16.7))); lastFrameT = t;
    camUpdate(dt); zoomHud(); journeyTick();
    const e = ZC.e;
    const musicOn = musicTick();
    if (spinning) rot += 0.0016 * (1 - .75 * e) * dt / 16.7 * (1 + (musicOn ? MUS.E * .6 * MUS.strength : 0));
    ctx.clearRect(0, 0, W, H);
    if (MORPH) morphFrame(t);
    else if (THEME in ORBS) { const R0 = R; R = R0 * AUDIO_SCALE; try { drawSphere(t, ctx); } finally { R = R0; } }
    else drawCloud(t);
    drawGlitter(t);
    const mg = MUS.glow;
    if (musicOn && mg > .02) { const a = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#ff5a2c", c = parseCol(a);
      glowAt(ctx, ZC.cx, ZC.cy, R * 1.7, `rgba(${c[0]},${c[1]},${c[2]},${Math.min(.24, mg * .25 * MUS.strength)})`); }
    updateTip(); if (hover) cv.style.cursor = "pointer";
  } finally { inRender = false; renderMs += (performance.now() - t0 - renderMs) * .05; } // an error in one picture must never stop all later ones
}
function orbEvent(e){
  if (CLOUDY) return cloudEvent(e);
  const c = KC[e.kind] || "#ff5a2c";
  const n = e.file && nodes.find(n => n.desc === e.file);
  if (n) pulses.push({node:n, c, t0:performance.now()}); else sparks.push({c, a:Math.random()*6.283, t0:performance.now()});
}

/* ---------- shared drawing helpers ---------- */
function rng(seed){ return () => (seed = seed * 16807 % 2147483647) / 2147483647; }
function glowOrb(x, y, r, col, a = 1){
  ctx.globalAlpha = a * .16; ctx.fillStyle = col; ctx.beginPath(); ctx.arc(x, y, r * 2.6, 0, 6.283); ctx.fill();
  ctx.globalAlpha = a * .35; ctx.beginPath(); ctx.arc(x, y, r * 1.5, 0, 6.283); ctx.fill();
  ctx.globalAlpha = a; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fill(); ctx.globalAlpha = 1;
}
function pickHover(n, x, y, dim){ n.sx = x; n.sy = y; n.z = 1;
  if (!dim && mouse) { const d = Math.hypot(mouse[0] - x, mouse[1] - y); if (d < hoverBest) { hoverBest = d; hover = n; } } }
let hoverBest = 11;
function burst(x, y, k, col){ ctx.strokeStyle = col; ctx.globalAlpha = Math.max(0, 1 - k); ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.arc(x, y, 4 + k * 26, 0, 6.283); ctx.stroke(); ctx.globalAlpha = 1; ctx.lineWidth = 1; }

const blobs = {}; // soft foliage sprites, rendered once
function blob(col){
  if (blobs[col]) return blobs[col];
  const c = document.createElement("canvas"); c.width = c.height = 128; const x = c.getContext("2d");
  const g = x.createRadialGradient(64, 64, 0, 64, 64, 64); g.addColorStop(0, col); g.addColorStop(1, "rgba(0,0,0,0)");
  x.fillStyle = g; x.fillRect(0, 0, 128, 128); return blobs[col] = c;
}

/* ---------- shared renderer for the 3D point designs ---------- */
let cloudFor = null, cpulses = [];
function assignCloud(){
  if (cloudFor === nodes) return; cloudFor = nodes;
  const groups = {}, slots = new Set();
  for (const n of nodes) (groups[n.t] ??= []).push(n);
  for (const list of Object.values(groups)) list.forEach((n, i) => { n.gi = i; n.gn = list.length; });
  for (const n of nodes) { n.u = (n.h % 1000) / 1000; n.v = ((n.h / 1000 | 0) % 1000) / 1000;
    if (n.t === "file") n.proj = n.sub.split(" · ")[0];
    let s = n.h % 220; while (slots.has(s) && slots.size < 220) s = (s + 1) % 220; slots.add(s); n.slot = s; }
}
/* ---------- zoom-flight helpers shared by every design ---------- */
const FLOWS = {};
function flow(key, e, t, o){ // particles drifting outward from the focus as we fly in (round dots, never streaks)
  const list = FLOWS[key] ??= Array.from({length: o.n || 120}, () => ({a: Math.random() * 6.283, d: Math.random(), s: .5 + Math.random(), c: Math.random()}));
  const Rr = Math.hypot(W, H) * .6, sp = (.0008 + .007 * e) * (o.speed || 1), ox = o.ox ?? CX, oy = o.oy ?? CY;
  for (const p of list) { p.d += sp * p.s; if (p.d > 1) { p.d = .02; p.a = Math.random() * 6.283; }
    const r = Math.pow(p.d, 1.7) * Rr, x = ox + Math.cos(p.a) * r, y = oy + Math.sin(p.a) * r * (o.squash || 1) - (o.rise ? p.d * o.rise : 0);
    const al = (o.alpha || .8) * e * Math.min(1, p.d * 5) * (o.mid ? Math.min(1, 4 * e * (1 - e) + .15) : 1); if (al < .01) continue;
    const col = typeof o.cols === "function" ? o.cols(p, t) : o.cols[(p.c * o.cols.length) | 0], sz = (o.size || 2) * (.35 + p.d * 2.4);
    ctx.globalAlpha = al;
    if (o.sprite) ctx.drawImage(blob(col), x - sz * 4, y - sz * 4, sz * 8, sz * 8);
    else { ctx.fillStyle = col; ctx.beginPath(); ctx.arc(x, y, sz, 0, 6.283); ctx.fill(); } }
  ctx.globalAlpha = 1;
}
function vignette(col, a, inner = .3){ // col like "rgba(120,10,0,A)"; A is replaced by the strength
  const g = ctx.createRadialGradient(CX, CY, Math.min(W, H) * inner, CX, CY, Math.hypot(W, H) * .62);
  g.addColorStop(0, col.replace("A", 0)); g.addColorStop(1, col.replace("A", a)); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
}
function nearLabels(cands, e, ink = "#ecebe8"){ // cands: [node, x, y, nearness]; the nearest get their names
  if (e < .3) return;
  cands.sort((a, b) => b[3] - a[3]);
  const placed = []; let shown = 0;
  for (const [n, x, y, k] of cands) { if (shown >= 22) break; const al = Math.min(1, (e - .3) / .3) * Math.min(1, Math.max(0, k)); if (al < .03) continue;
    const fs = Math.round(10 + Math.min(4, k * 2)), w = Math.max(n.label.length, 14) * fs * .62, box = [x + 8, y - fs, x + 12 + w, y + fs * 1.6];
    if (placed.some(b => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue; // never stack names on top of each other
    placed.push(box); shown++; ctx.globalAlpha = al; ctx.fillStyle = ink; ctx.font = `600 ${fs}px JetBrains Mono`; ctx.fillText(n.label, x + 10, y + 3);
    ctx.globalAlpha = al * .75; ctx.fillStyle = TYPE[n.t][1]; ctx.font = `${fs - 2}px JetBrains Mono`; ctx.fillText(`${TYPE[n.t][0].slice(0, -1).toUpperCase()} · ${n.sub}`, x + 10, y + fs + 3); }
  ctx.globalAlpha = 1;
}
function projectLinks(pts, e){ // pts: [node, x, y]; deep inside, files of one project link up like constellations
  if (e < .55) return; const by = {};
  for (const [n, x, y] of pts) if (n.t === "file") (by[n.sub.split(" · ")[0]] ??= []).push([n.h, x, y]);
  ctx.strokeStyle = TYPE.file[1]; ctx.globalAlpha = Math.min(.25, (e - .55) * .8); ctx.lineWidth = 1; ctx.beginPath();
  for (const l of Object.values(by)) { l.sort((a, b) => a[0] - b[0]); for (let i = 1; i < l.length; i++) { ctx.moveTo(l[i-1][1], l[i-1][2]); ctx.lineTo(l[i][1], l[i][2]); } }
  ctx.stroke(); ctx.globalAlpha = 1;
}
function glyphRain(e, t){ // big Matrix glyphs falling past the camera
  const cols = 30, fs = 12 + e * 18; ctx.font = `${fs | 0}px monospace`; ctx.fillStyle = "#00ff9c";
  for (let i = 0; i < cols; i++) { const sp = 40 + (i * 37 % 60) + e * 160, y = (t * sp / 1000 + i * 173) % (H + 200) - 100;
    for (let j = 0; j < 4; j++) { ctx.globalAlpha = e * (.55 - j * .12); ctx.fillText(String.fromCharCode(0x30a0 + ((i * 7 + j * 13 + (t / 300 | 0)) % 90)), i * W / cols + 6, y - j * fs * 1.1); } }
  ctx.globalAlpha = 1;
}

const VG = {for: null};
function vgroups(){ // files grouped by project, cached until the vault changes
  if (VG.for === nodes) return VG; VG.for = nodes;
  VG.files = nodes.filter(n => n.t === "file"); VG.projs = [...new Set([...nodes.filter(n => n.t === "project").map(n => n.label), ...VG.files.map(f => f.proj)])].filter(Boolean);
  VG.byP = Object.fromEntries(VG.projs.map(p => [p, VG.files.filter(f => f.proj === p)])); VG.tools = nodes.filter(n => n.t === "skill" || n.t === "mod"); VG.mems = nodes.filter(n => n.t === "memory");
  VG.pIdx = n => { const p = n.t === "project" ? n.label : n.proj; const i = VG.projs.indexOf(p); return i < 0 ? VG.projs.length : i; };
  return VG;
}

/* per-design camera and flight effect for the 3D point designs */
Object.assign(CLOUD.planet, {camNear: 1.9, lensNear: 2.4, phases: ["Orbit", "Approach", "Into the ring", "Among the ice"],
  zoomFx: (e, t, v) => flow("planet", e, t, {ox: v.ox, oy: v.oy, cols: ["#f4ead6", "#9fc8e8", "#e8b46a"], size: 1.5, alpha: .9, squash: .55})});
Object.assign(CLOUD.helix, {camNear: .3, lensNear: 1.4, zoomTilt: 1.2, phases: ["Strand", "Approach", "Entering the helix", "Inside the code"],
  zoomFx: (e, t, v) => { vignette("rgba(1,18,12,A)", e * .6, .18); flow("helix", e, t, {ox: v.ox, oy: v.oy, cols: ["#2de2a6", "#9dff57", "#e6fff4"], size: 1.2, alpha: .7}); }});
Object.assign(CLOUD.earth, {camNear: 1.1, lensNear: 2.3, phases: ["Space", "Orbit", "Atmosphere", "City lights"],
  zoomFx: (e, t, v) => { vignette("rgba(40,110,220,A)", e * .22, .35); flow("earth", e, t, {ox: v.ox, oy: v.oy, cols: ["rgba(235,242,255,.55)"], size: 3, alpha: .5, sprite: true, mid: true, n: 60, speed: .7}); }});
Object.assign(CLOUD.horizon, {camNear: 1.0, lensNear: 1.9, zoomSpin: 1.2, phases: ["Distance", "Pull", "Accretion disc", "Event horizon"],
  zoomFx: (e, t, v) => { vignette("rgba(110,12,0,A)", e * .6, .2); glowAt(ctx, v.ox, v.oy, v.sc * v.kc * .75, `rgba(255,190,110,${e * .25})`); }});
Object.assign(CLOUD.crystal, {camNear: .25, lensNear: 1.5, phases: ["Crystal", "Approach", "Through the face", "Inside the prism"],
  zoomFx: (e, t, v) => { const g = ctx.createConicGradient(t * .0002, v.ox, v.oy); ["#ff9bd2", "#c49bff", "#7ef9ff", "#9dffb0", "#fff9c4", "#ff9bd2"].forEach((c, i, a) => g.addColorStop(i / (a.length - 1), c));
    ctx.globalCompositeOperation = "lighter"; ctx.globalAlpha = e * .12; ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    flow("crystal", e, t, {ox: v.ox, oy: v.oy, cols: p => `hsl(${(p.c * 360 + t * .05) % 360},90%,75%)`, size: 1.3, alpha: .8}); }});
Object.assign(CLOUD.nebula, {camNear: .2, lensNear: 1.4, fade: .2, phases: ["Distance", "Drift", "Into the gas", "Star nursery"],
  zoomFx: (e, t, v) => flow("nebula", e, t, {ox: v.ox, oy: v.oy, cols: p => CLOUD.nebula.grad[((p.c * 64) + (t * .004 | 0)) & 63].replace("rgb", "rgba").replace(")", ",.35)"), size: 4, alpha: .55, sprite: true, n: 70, speed: .5})});
Object.assign(CLOUD.armillary, {camNear: .3, lensNear: 1.4, phases: ["Instrument", "Approach", "Through the rings", "The sun"],
  zoomFx: (e, t, v) => { glowAt(ctx, v.ox, v.oy, Math.min(v.sc * v.kc * .9, Math.max(W, H)), `rgba(255,225,140,${e * .3})`); flow("armillary", e, t, {ox: v.ox, oy: v.oy, cols: ["#f1d68b", "#c9a24a", "#fff1b8"], size: 1.2, alpha: .7}); }});
Object.assign(CLOUD.tesseract, {camNear: .35, lensNear: 1.4, phases: ["Outside", "Approach", "Folding in", "Fourth dimension"],
  zoomFx: (e, t) => { glyphRain(e, t); vignette("rgba(0,40,20,A)", e * .4); }});
Object.assign(CLOUD.dandelion, {camNear: .25, lensNear: 1.4, phases: ["Dusk", "Approach", "Among the seeds", "Drifting"],
  zoomFx: (e, t, v) => { vignette("rgba(60,40,90,A)", e * .45); flow("dandelion", e, t, {ox: v.ox, oy: v.oy, cols: ["rgba(255,250,240,.8)", "rgba(255,217,168,.7)"], size: 1.6, alpha: .7, sprite: true, n: 90, speed: .45, rise: 60}); }});

let cloudAng = 0, lastRot = 0;
function drawCloud(t, Dov){
  const D = Dov || CLOUD[THEME]; D._pts ??= D.decor ? D.decor() : [];
  const e = ZC.e;
  if (D.bgDraw && (D.update || rainOn(D))) D.bgDraw(ctx, W, H, t); // a morph's bgDraw checks each side itself
  assignCloud();
  cloudAng += (rot - lastRot) * D.spin * (1 + (D.zoomSpin || 0) * e); lastRot = rot;
  const tl = D.tilt + tiltOff + (D.zoomTilt || 0) * e, cR = Math.cos(cloudAng), sR = Math.sin(cloudAng), cT = Math.cos(tl), sT = Math.sin(tl), sc = Math.min(W, H) * D.scale * AUDIO_SCALE;
  const camD = 3.2 + ((D.camNear ?? .35) - 3.2) * e, F = 3.2 + ((D.lensNear ?? 1.5) - 3.2) * e, kc = F / camD;  // the camera flies in as e grows
  const ox = CX - ZC.ax * e * .75, oy = CY - ZC.ay * e * .75, fy = D.group === "matrix" ? -1 : 1; // Matrix shapes are modelled with y pointing up
  const pj = p => { const py = fy * p[1], x1 = p[0] * cR + p[2] * sR, z1 = -p[0] * sR + p[2] * cR, y1 = py * cT - z1 * sT, z2 = py * sT + z1 * cT, den = camD + z2;
    if (den < .06) return null; const k = F / den; return [ox + x1 * sc * k, oy + y1 * sc * k, z2, k]; };
  const back = [], front = [], fade = 1 - (D.fade ?? .35) * e;
  const dyf = dynOf(D);
  for (const p of dyf ? D._pts.concat(dyf(t)) : D._pts) { const q = pj(AW ? AW(p) : p); if (!q || !onScreen(q[0], q[1], 10)) continue; q.push(p[3], p[4], p[5], SCHEME ? schemeIdx(p, t) : 0, p[6] ?? 1); (q[2] > 0 ? back : front).push(q); }
  const shift = t * .004 | 0; // gradient designs drift one colour step every 250 ms
  const glyphDot = q => { ctx.globalAlpha = Math.max(.07, Math.min(1, .6 - q[2] * .5)) * fade * q[8]; const s = 7.5 * q[5] * Math.min(q[3], 4), g = q[6];
    if (D.atlasOf) { const gg = g % 100000; ctx.drawImage(D.atlasOf(g), ((gg + (t / 900 + gg * .61 | 0)) % 40) * 32, (gg / 40 | 0) * 32, 32, 32, q[0] - s / 2, q[1] - s / 2, s, s); return; }
    const row = g / 40 | 0, A = NEG() ? negAtlas(D) : GRAD() ? schemeAtlas() : D.atlas ??= makeAtlas(D.glyphCols);
    ctx.drawImage(A, ((g + (t / 900 + g * .61 | 0)) % 40) * 32, (GRAD() ? (row ? q[7] : 64) : row) * 32, 32, 32, q[0] - s / 2, q[1] - s / 2, s, s); };
  const dot = q => { if (q[6] !== undefined) return glyphDot(q); ctx.globalAlpha = Math.max(.07, Math.min(1, .55 - q[2] * .45)) * fade * q[8]; const base = typeof q[4] === "number" ? D.grad[(q[4] + shift) & 63] : q[4]; ctx.fillStyle = NEG() ? negCol(base) : GRAD() ? SCHEMES[SCHEME].css[q[7]] : base;
    const s = 1.4 * q[5] * Math.min(q[3], 3.5); if (s > 2.2) { ctx.beginPath(); ctx.arc(q[0], q[1], s / 2, 0, 6.283); ctx.fill(); } else ctx.fillRect(q[0] - s / 2, q[1] - s / 2, s, s); };
  hover = null; hoverBest = 11 + e * 8;
  const items = [], near = [];
  for (const n of nodes) { const P3 = D.pos(n, t), q = pj(AW ? AW(P3) : P3); if (!q || !onScreen(q[0], q[1])) { n.sx = -999; continue; } q.ci = SCHEME ? schemeIdx(P3, t) : 0; n.sx = q[0]; n.sy = q[1]; n.z = q[2]; items.push([n, q]); }
  const item = ([n, q]) => { const dim = dimNode(n), a = dim ? .1 : Math.max(.18, Math.min(1, .75 - q[2] * .5 + e * .3));
    glowOrb(q[0], q[1], (n.t === "project" ? 3.4 : 2.3) * Math.min(q[3], 4.5) * dotScale(n), D.itemCol ? D.itemCol(n) : itemCol(n, q.ci, D), a);
    if (q[2] < .35 || e > .5) pickHover(n, q[0], q[1], dim); if (!dim && q[3] > 1.2) near.push([n, q[0], q[1], (q[3] - 1.2) / 1.6]); };
  if (D.links) codeLinks(items, e, D.links);
  back.forEach(dot); ctx.globalAlpha = 1; items.filter(([, q]) => q[2] > 0).forEach(item);
  if (D.core) D.core(ctx, ox, oy, sc * Math.min(kc, 6), t);
  front.forEach(dot); ctx.globalAlpha = 1; items.filter(([, q]) => q[2] <= 0).forEach(item);
  // sessions
  const sess = Object.values(S).filter(s => !s.old).sort((a, b) => b.last - a.last).slice(0, 8);
  sess.forEach((s, i) => { const st = status(s), q = pj(D.sess(i, sess.length, st, t)), col = st === "working" ? D.vars.accent2 : st === "waiting" ? "#ffc93c" : "#6b6b70";
    if (!q) { s._sx = -999; return; }
    glowOrb(q[0], q[1], (st === "working" ? 3.4 : 2.6) * Math.min(q[3], 4), col, st === "idle" ? .55 : .75 + .25 * Math.sin(t / 220 + i));
    if (selected === s.id) { ctx.strokeStyle = col; ctx.beginPath(); ctx.arc(q[0], q[1], 11, 0, 6.283); ctx.stroke(); } s._sx = q[0]; s._sy = q[1]; });
  // the design's own flight effect, then names and constellations once we are close
  if (D.zoomFx && e > .005) D.zoomFx(e, t, {ox, oy, sc, kc});
  projectLinks(items.map(([n, q]) => [n, q[0], q[1]]), e);
  nearLabels(near, e, D.vars.accent2 === "#d6ffe9" ? "#d6ffe9" : "#ecebe8");
  // pulses: a ring on the item that changed, or a wave from the centre
  cpulses = cpulses.filter(p => t - p.t0 < 1400);
  for (const p of cpulses) { const k = Math.max(0, (t - p.t0) / 1400); // t0 is performance.now(), t the frame start, which can be older: never draw a ring "before" it starts
    if (p.node) { if (p.node.sx !== -999) burst(p.node.sx, p.node.sy, k, p.c); }
    else { ctx.strokeStyle = p.c; ctx.globalAlpha = (1 - k) * .6; ctx.beginPath(); ctx.arc(ox, oy, sc * Math.min(kc, 4) * (.3 + k * .9), 0, 6.283); ctx.stroke(); ctx.globalAlpha = 1; } }
  if (hover) { ctx.strokeStyle = "#ffffff"; ctx.beginPath(); ctx.arc(hover.sx, hover.sy, 9 + e * 5, 0, 6.283); ctx.stroke(); }
}
function cloudEvent(e){
  const n = e.file && nodes.find(n => n.desc === e.file);
  cpulses.push({node: n || null, t0: performance.now(), c: KC[e.kind] || CLOUD[THEME].vars.accent});
}

