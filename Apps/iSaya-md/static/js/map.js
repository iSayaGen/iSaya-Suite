// The Map: a slow 3D sphere where every file is a point. Owns #mapBody.
//
// Views never call each other: this listens with onFocus and changes things with setFocus (decision 0004).
// The sphere turns ONLY when focus.file changes or focus.arm becomes set, or when the person drags it. Hover, query, lens, peek
// and pick never turn it. The maths is in sphere.js, the drawing in map-draw.js, the part under the sphere in map-panels.js.
//
// Draw only when something changed, and never while the Map is folded or the page is hidden. The one thing that keeps drawing
// is a very slow drift (half the mockup's speed), at about 15 frames a second; it stops for reduced motion, while the
// columns glide, while the person drags, and in the unfolded tree.
import {changes, onChanges, pickState} from "./changes.js";
import {onDesign, progress as morphProgress, smooth} from "./design.js";
import {getFocus, onFocus, setFocus} from "./focus.js";
import {layout} from "./layout.js";
import {drawGlobe, drawUnfold} from "./map-draw.js";
import {createPanels, hintParts, syncState} from "./map-panels.js";
import {listedIds, sections} from "./pickup-logic.js";
import {needs, onPins, unfinished} from "./pins.js";
import {armFiles, armName, matches} from "./select.js";
import {buildTree, drift, MAX_PITCH, pick, place, rippleProgress, sceneColours, startTurn, startUnfold, stepTurn, stepUnfold, vnorm, vsum} from "./sphere.js";
import {store} from "./store.js";

const DRIFT_FRAME_MS = 66;

// Draw time of the last frame, a count, and the view (its angles and any turn going), for whoever wants to measure (the console, a test).
export const stats = {ms: 0, frames: 0, view: null};

const TOKENS = ["bg", "ink", "muted", "dim", "line2", "accent", "accent2", "blue"];
const readColours = () => {
  const cs = getComputedStyle(document.documentElement); // every draw, so a morph of the Terminal's design comes through
  return Object.fromEntries(TOKENS.map(n => [n, cs.getPropertyValue(`--${n}`).trim()]));
};

function make(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

export function mount(el) {
  const pMap = document.getElementById("pMap");
  const panels = createPanels();

  // ---- the parts of #mapBody, in the mockup's order
  const ufBtn = make("button", "btn", "Unfold to tree");
  ufBtn.type = "button";
  const slider = make("input");
  slider.type = "range"; slider.min = "0"; slider.max = "100"; slider.value = "0";
  slider.setAttribute("aria-label", "Sphere to tree");
  const ufLabel = make("label", "unf");
  ufLabel.append(make("span", "lbl", "Sphere"), slider, make("span", "lbl", "Tree"));
  const ufRow = make("div", "ufrow");
  ufRow.append(ufBtn, ufLabel);

  const canvas = make("canvas", "mapc");
  canvas.setAttribute("aria-label", "Every file is a point, grouped by project. The open file is named, with dashed arcs to its links. Drag to turn.");
  const none = make("div", "empty mapnone");
  none.hidden = true;
  el.replaceChildren(ufRow, canvas, none, panels.hint, panels.sync, panels.off, panels.where, panels.sections);
  const x = canvas.getContext("2d");

  // ---- state
  const view = {a: 0, b: 0.25, turn: null, drag: null};
  stats.view = view;
  const uf = {u: 0, anim: null};
  const size = {w: 0, h: 0, dpr: 1};
  let L = place([]); // layout of the points
  let files = [];
  let tree = buildTree([], L);
  let design = null;
  let reduced = matchMedia("(prefers-reduced-motion:reduce)").matches;
  let glide = layout.state().gliding;
  let wide = layout.state().mapWide;
  let empty = true;
  let pending = null; // an open file whose place was not known yet: the view jumps to it when the list arrives
  let hits = [];
  let hoverPt = null, hoverKey = null, ownHover = false;
  let back = 0, hintKey = "";
  let raf = 0, timer = 0, lastT = 0, rippleT0 = null; // rippleT0: when the ring was started (one per click)

  const S = { // the scene handed to the drawing
    W: 0, H: 0, view, uf, C: null, colours: [], layout: L, files, tree, cur: null, refsOut: new Set(), refsIn: new Set(), mentOut: new Set(), mentIn: new Set(), lit: new Set(),
    armIds: new Set(), ripple: null, arm: null, armHover: null, hits: new Set(), peek: null, searching: false, hoverPt: null, dragging: false,
    maxNames: 12, maxCaps: 8, density: 1,
  };

  // ---- derived from the focus and the list
  const trimmed = s => (s || "").trim();

  function deriveRefs() {
    const f = getFocus(), row = f.file && store.byId.get(f.file);
    S.cur = f.file;
    S.refsOut = new Set((row?.links || []).filter(l => l.status === "ok" && L.pos.has(l.to)).map(l => l.to));
    S.refsIn = new Set((row?.backlinks || []).filter(id => L.pos.has(id)));
    S.refsOut.delete(f.file); S.refsIn.delete(f.file);
    // mentions (paths in inline code): files the open one names, and files naming it; a link to the same file wins
    S.mentOut = new Set((row?.mentions || []).map(m => m.to).filter(id => L.pos.has(id) && !S.refsOut.has(id) && id !== f.file));
    S.mentIn = new Set((row?.mentioned_by || []).filter(id => L.pos.has(id) && !S.refsIn.has(id) && id !== f.file));
  }

  function deriveArm() {
    const f = getFocus(), key = f.armHover || f.arm;
    const lit = key ? armFiles(key, files) : [];
    S.lit = new Set(lit.map(r => r.id));
    if (f.pick) for (const id of pickGlow()) if (L.pos.has(id)) S.lit.add(id); // Pick up is open: its files glow
    S.arm = f.arm; S.armHover = f.armHover;
    S.armIds = new Set(f.arm ? armFiles(f.arm, files).map(r => r.id) : []);
    updateHint();
  }

  function deriveHits() {
    const f = getFocus();
    S.hits = new Set();
    if (trimmed(f.query) || trimmed(f.lens)) for (const r of files) if (matches(r, f.query) || matches(r, f.lens)) S.hits.add(r.id);
    S.peek = f.peek && L.pos.has(f.peek) ? f.peek : null;
    S.searching = !!(trimmed(f.query) || trimmed(f.lens) || S.peek);
    if (!S.peek && f.pick && f.pick !== "all" && L.pos.has(f.pick)) S.peek = f.pick; // pointing at a Pick up row: a ring and its name, nothing dims, nothing turns
    if (!S.peek && f.hover && L.pos.has(f.hover)) S.peek = f.hover; // hover from the Tree or a Page link: the same light mark; Ctrl K and Pick up win
  }

  // The files Pick up lists. The same rule as its page, so the Map glows exactly those.
  let glowKey = "", glow = new Set();
  function pickGlow() {
    const needed = needs();
    const open = unfinished();
    const key = `${pickState.mode}|${store.rev}|${changes.list.length}|${changes.list[0]?.id}|${changes.list.at(-1)?.id}|${needed.map(n => n.id).join()}|${open.map(u => u.id).join()}`;
    if (key !== glowKey) { glowKey = key; glow = listedIds(sections({files, changes, needs: needed, unfinished: open, mode: pickState.mode})); }
    return glow;
  }

  function updateHint() {
    const f = getFocus(), key = f.armHover || f.arm;
    const parts = hintParts({name: key ? armName(key) : "", count: S.lit.size, back, held: !!f.arm && key === f.arm, unfolded: uf.u > 0.5});
    const text = JSON.stringify(parts);
    if (text === hintKey) return;
    hintKey = text;
    panels.setHint(parts);
  }

  function updateSync() { panels.setSync(syncState(store.status, design)); }

  function updateFile() { panels.setFile(getFocus().file && store.byId.get(getFocus().file), store.byId, store.showHidden); }

  function rebuild() {
    files = store.visible();
    L = place(files);
    tree = buildTree(files, L);
    Object.assign(S, {layout: L, files, tree, density: Math.min(1, Math.max(0.45, Math.sqrt(160 / Math.max(1, files.length))))});
    empty = !files.length;
    canvas.hidden = empty;
    none.hidden = !empty;
    none.textContent = store.loaded ? "No files to show yet." : "Reading your files…";
    ufRow.classList.toggle("none", empty);
    deriveRefs(); deriveArm(); deriveHits(); updateFile();
    if (pending && L.pos.has(pending) && !(uf.u > 0.5)) { startTurn(view, L.pos.get(pending), 0, {reduced: true}); pending = null; }
    request();
  }

  // ---- turning
  function faceFile(id) {
    if (uf.u > 0.5) return;
    const v = L.pos.get(id);
    if (v) { pending = null; startTurn(view, v, performance.now(), {reduced}); } else pending = id;
  }

  function faceArm(arm) {
    const vs = armFiles(arm, files).map(r => L.pos.get(r.id)).filter(Boolean);
    const sum = vsum(vs);
    if (vs.length && Math.hypot(...sum) > 1e-3) startTurn(view, vnorm(sum), performance.now(), {reduced});
  }

  // ---- unfold
  function unfoldLabel(to) {
    ufBtn.textContent = to > 0.5 ? "Fold to sphere" : "Unfold to tree";
    ufBtn.classList.toggle("on", to > 0.5);
  }

  function setUnfold(to) {
    if (startUnfold(uf, to, performance.now(), reduced)) slider.value = String(Math.round(to * 100));
    unfoldLabel(to);
    updateHint();
    request();
  }

  function resetUnfold() {
    uf.u = 0; uf.anim = null; slider.value = "0";
    unfoldLabel(0);
    updateHint();
  }

  ufBtn.addEventListener("click", () => setUnfold((uf.anim ? uf.anim.u1 : uf.u) > 0.5 ? 0 : 1));
  slider.addEventListener("input", () => {
    uf.anim = null; uf.u = slider.value / 100;
    unfoldLabel(uf.u); updateHint(); request();
  });

  // ---- size: the canvas keeps its aspect (object-fit) and is only re-sized when the columns have stopped gliding
  function syncSize() {
    const r = canvas.getBoundingClientRect();
    const dpr = Math.min(2, devicePixelRatio || 1);
    if (r.width < 1 || r.height < 1) { size.w = 0; size.h = 0; return; }
    const w = Math.round(r.width * dpr), h = Math.round(r.height * dpr);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    size.w = r.width; size.h = r.height; size.dpr = dpr;
    request();
  }

  new ResizeObserver(() => { if (!glide) syncSize(); }).observe(canvas);
  addEventListener("resize", () => { if (!glide) syncSize(); });

  // ---- the frame loop
  const runnable = () => !document.hidden && !pMap.classList.contains("folded") && size.w > 1 && size.h > 1 && !empty;

  function request() {
    if (raf || !runnable()) return;
    clearTimeout(timer); timer = 0;
    raf = requestAnimationFrame(frame);
  }

  function morphEased() {
    const m = design?.morph;
    if (!m) return 0;
    const k = morphProgress(m, Date.now());
    return reduced ? (k >= 1 ? 1 : 0) : smooth(k);
  }

  function draw() {
    const began = performance.now();
    x.setTransform(size.dpr, 0, 0, size.dpr, 0, 0);
    S.W = size.w; S.H = size.h;
    S.C = readColours();
    S.colours = sceneColours(L.caps, S.C, design?.scheme || null, design?.morph || null, morphEased());
    S.maxNames = wide ? 18 : size.w < 420 ? 8 : 12;
    S.maxCaps = size.w < 420 ? 5 : 8;
    S.hoverPt = hoverPt; S.dragging = !!view.drag;
    S.ripple = rippleProgress(performance.now(), rippleT0);
    if (S.ripple === 1) { rippleT0 = null; S.ripple = null; }
    const out = uf.u > 0.001 || uf.anim ? drawUnfold(x, S) : drawGlobe(x, S);
    hits = out.hits;
    canvas.style.cursor = view.drag ? "" : out.hover ? "pointer" : "";
    if (out.back !== back) { back = out.back; updateHint(); }
    stats.ms = performance.now() - began; stats.frames++;
  }

  function frame(now) {
    raf = 0;
    if (!runnable()) { lastT = 0; return; }
    const dt = lastT ? now - lastT : 0;
    lastT = now;
    const turning = stepTurn(view, now);
    const unfolding = stepUnfold(uf, now);
    if (unfolding) { slider.value = String(Math.round(uf.u * 100)); updateHint(); }
    const idle = !turning && !unfolding && !view.drag;
    const drifting = idle && !reduced && !glide && uf.u < 0.95 && !view.turn;
    if (drifting) drift(view, dt);
    draw();
    const m = design?.morph;
    const morphing = !!m && !reduced && morphProgress(m, Date.now()) < 1;
    if (turning || unfolding || rippleT0 != null) raf = requestAnimationFrame(frame);
    else if (drifting || morphing) timer = setTimeout(() => { timer = 0; request(); }, DRIFT_FRAME_MS);
    else lastT = 0;
  }

  // ---- the pointer: drag turns, a click opens a file or lights an arm
  const hitKey = h => (h ? (h.f ? `f:${h.f.id}` : `a:${h.arm}`) : null);

  canvas.addEventListener("pointermove", e => {
    const p = {x: e.offsetX, y: e.offsetY};
    hoverPt = p;
    if (view.drag) {
      const dx = e.clientX - view.drag.x, dy = e.clientY - view.drag.y;
      view.drag.moved += Math.abs(dx) + Math.abs(dy);
      view.a -= dx * 0.008;
      view.b = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, view.b - dy * 0.008));
      view.drag.x = e.clientX; view.drag.y = e.clientY;
      request();
      return;
    }
    const h = pick(hits, p), key = hitKey(h);
    if (key !== hoverKey) { hoverKey = key; request(); }
    if (uf.u > 0.05) { // in the tree a hovered branch glows its files (and the Tree with them)
      const arm = h?.arm || null;
      if (arm !== getFocus().armHover && (arm || ownHover)) { ownHover = !!arm; setFocus({armHover: arm}); }
    }
  });
  const leave = () => {
    hoverPt = null; hoverKey = null;
    if (ownHover) { ownHover = false; setFocus({armHover: null}); }
    request();
  };
  canvas.addEventListener("pointerleave", leave);
  canvas.addEventListener("pointerdown", e => {
    view.drag = {x: e.clientX, y: e.clientY, moved: 0};
    view.turn = null;
    canvas.classList.add("drag");
    try { canvas.setPointerCapture(e.pointerId); } catch { /* a synthetic pointer cannot be captured */ }
  });
  const release = e => {
    const d = view.drag;
    view.drag = null;
    canvas.classList.remove("drag");
    if (d && e.type === "pointerup" && d.moved < 5) {
      const h = pick(hits, {x: e.offsetX, y: e.offsetY});
      if (h?.f) setFocus({file: h.f.id});
      else if (h?.arm) setFocus({arm: getFocus().arm === h.arm ? null : h.arm});
    }
    request();
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);

  // ---- listening
  onFocus((state, keys) => {
    if (keys.includes("file")) { deriveRefs(); updateFile(); if (state.file) faceFile(state.file); }
    if (keys.includes("arm") || keys.includes("armHover") || keys.includes("pick")) deriveArm();
    if (keys.includes("arm")) rippleT0 = state.arm && !reduced ? performance.now() : null; // once per click, never on hover
    if (keys.includes("arm") && state.arm) faceArm(state.arm);
    if (keys.some(k => k === "query" || k === "lens" || k === "peek" || k === "pick" || k === "hover")) deriveHits();
    request();
  });
  store.on("files", rebuild);
  store.on("status", updateSync);
  onChanges(() => { glowKey = ""; deriveArm(); deriveHits(); request(); });
  onPins(() => { glowKey = ""; deriveArm(); deriveHits(); request(); });
  onDesign(d => { design = d; updateSync(); request(); });

  layout.onChange(s => {
    const wasGliding = glide;
    glide = s.gliding;
    if (wide && !s.mapWide) resetUnfold(); // leaving Wide puts the points back on the sphere
    wide = s.mapWide;
    if (wasGliding && !glide) syncSize(); // the columns stopped: now the canvas takes its new size
    request();
  });

  document.addEventListener("visibilitychange", () => { if (!document.hidden) request(); });
  const motion = matchMedia("(prefers-reduced-motion:reduce)");
  motion.addEventListener("change", e => {
    reduced = e.matches;
    if (reduced) { view.turn = null; if (uf.anim) { uf.u = uf.anim.u1; uf.anim = null; slider.value = String(Math.round(uf.u * 100)); updateHint(); } }
    request();
  });

  // the file that is already open (a link with ?open=), and the list so far
  const first = getFocus().file;
  if (first) pending = first;
  rebuild();
  updateSync();
  syncSize();
}
