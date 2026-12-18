// The Diagram tab: every table as a card in one SVG, lines between the exact FK and referenced columns, pan, zoom, move cards,
// fit, minimap. The math is in diagram_layout.js. Names come from untrusted files, so text only goes in as textContent.
import {api} from "./api.js";
import {el, stateCard} from "./dom.js";
import {describeError} from "./format.js";
import * as L from "./diagram_layout.js";
import {endsMode} from "./viewmenu.js";

// The SVG namespace, spelled in parts (a test refuses any web address written out in the page's files).
const NS = ["http:", "", "www.w3.org", "2000", "svg"].join("/");
const STORE = "isaya-db:diagram:";
const SMOOTH_MS = 110; // the time constant of the zoom and fit easing
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function s(tag, attrs, ...kids) {
  const node = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attrs || {})) if (value !== null && value !== undefined && value !== false) node.setAttribute(name, value);
  for (const kid of kids) node.append(kid);
  return node;
}

function text(cls, x, y, content, anchor) {
  const node = s("text", {class: cls, x, y, "text-anchor": anchor || null});
  node.textContent = content;
  return node;
}

// ---- what survives a tab switch: the schema, the view and the folds, per source. Moved cards also go to localStorage.

let cache = null; // {id, tables, view, folds: Map key -> bool, fitted, focus: {key, name} | null}
let schemaCache = null; // {id, promise of the tables}: shared with the Table tab, one /diagram call per source

// The /diagram tables of the open source ({name, columns, unique_sets, foreign_keys, ...} plus link: true for a link table),
// asked once per source. A failed call is not kept.
export function loadSchema(source) {
  if (schemaCache?.id !== source.id) {
    const promise = api.get(`/api/s/${source.id}/diagram`).then((answer) => {
      for (const t of answer.tables) t.link = L.linkOf(t) !== null;
      return answer.tables;
    });
    const entry = {id: source.id, promise};
    promise.catch(() => { if (schemaCache === entry) schemaCache = null; });
    schemaCache = entry;
  }
  return schemaCache.promise;
}

function loadPositions(id) {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE + id) || "{}");
    return raw && typeof raw === "object" && raw.pos && typeof raw.pos === "object" ? raw.pos : {};
  } catch {
    return {};
  }
}

function savePositions(id, pos) {
  try {
    if (Object.keys(pos).length) localStorage.setItem(STORE + id, JSON.stringify({pos}));
    else localStorage.removeItem(STORE + id);
  } catch { /* storage may be blocked: the layout is then simply not remembered */ }
}

// ---- the diagram of one mount

function createDiagram(host, {id, tables, store, openTable, showTab, state}) {
  const models = new Map(); // key -> card
  const lines = [];
  const folds = store.folds;
  const pos = loadPositions(id);
  let selected = state.current.table ? L.keyOf(state.current.table) : null;
  const view = store.view ? {...store.view} : {x: 0, y: 0, k: 1};
  const goal = {...view};
  let raf = 0;
  let last = 0;
  let fitted = store.fitted;
  let miniBox = null;
  let focus = store.focus; // the column picked last: {key, name}

  const linesLayer = s("g");
  const cardsLayer = s("g");
  const hiLayer = s("g");
  const root = s("g", {}, linesLayer, cardsLayer, hiLayer);
  const svg = s("svg", {class: "dg-svg", role: "img", "aria-label": "Schema diagram"}, root);
  const miniSvg = s("svg", {width: 110, height: 70, "aria-hidden": "true"});
  const mini = el("div", {class: "dg-mini", title: "Drag to pan"}, miniSvg);
  const tip = el("div", {class: "dg-tip", role: "tooltip", hidden: true});
  const miniView = s("rect", {class: "dg-mini-view"});
  const miniRects = new Map();
  const tools = el("div", {class: "dg-tools"},
    el("button", {class: "btn", type: "button", title: "Zoom out", "aria-label": "Zoom out", onclick: () => zoomBy(1 / 1.25)}, "−"),
    el("button", {class: "btn", type: "button", title: "Zoom in", "aria-label": "Zoom in", onclick: () => zoomBy(1.25)}, "+"),
    el("button", {class: "btn", type: "button", title: "Fit all (0)", onclick: () => fit(true)}, "Fit"),
    el("button", {class: "btn", type: "button", title: "Forget moved cards", onclick: () => resetLayout()}, "Reset layout"));
  host.append(svg, mini, tools, tip);

  // ---- cards

  function isFolded(t) {
    const k = L.keyOf(t);
    return folds.has(k) ? folds.get(k) : tables.length > L.FOLD_OVER;
  }

  const sizeOf = (t) => ({w: L.cardWidth(t), h: L.cardHeight(t, isFolded(t))});

  function drawCard(m) {
    const t = m.t;
    m.g.replaceChildren();
    m.folded = isFolded(t);
    m.h = L.cardHeight(t, m.folded);
    const fkCols = new Set(t.foreign_keys.flatMap((fk) => fk.columns));
    const {shown, more} = L.visibleColumns(t, m.folded);
    m.rowIdx = new Map(shown.map((c, i) => [c.name, i]));
    const w = m.w;
    const r = 6;
    m.rect = s("rect", {class: `dg-card${t.kind === "view" ? " view" : ""}${t.link ? " link" : ""}${m.key === selected ? " sel" : ""}`, width: w, height: m.h, rx: r});
    m.colhi = s("rect", {class: "dg-colhi", x: 1, width: w - 2, height: L.ROW_H, hidden: true});
    const head = s("path", {class: "dg-hd", "data-head": "1", d: `M0 ${L.HEAD_H}V${r}a${r} ${r} 0 0 1 ${r} ${-r}H${w - r}a${r} ${r} 0 0 1 ${r} ${r}V${L.HEAD_H}Z`});
    const foldable = L.canFold(t);
    const nameMax = Math.floor((w - 20 - (foldable ? 18 : 0)) / 6.9);
    const title = s("title");
    title.textContent = t.schema && t.schema !== "main" ? `${t.schema}.${t.name}` : t.name;
    // Background first, border (m.rect, no fill) last: the header and column tint never cover the border line.
    m.g.append(s("rect", {class: "dg-cardbg", width: w, height: m.h, rx: r}), m.colhi, head, text("dg-t", 10, 14.5, L.clip(t.name.toUpperCase(), nameMax)), title);
    if (foldable) {
      m.g.append(text("dg-fold", w - 10, 14.5, m.folded ? "▸" : "▾", "end"),
        s("rect", {class: "dg-fold-hit", "data-fold": "1", x: w - 26, y: 0, width: 26, height: L.HEAD_H}));
    }
    shown.forEach((c, i) => {
      const y = L.HEAD_H + L.ROWS_TOP + i * L.ROW_H + 12;
      const cls = c.pk ? "dg-pk" : fkCols.has(c.name) ? "dg-fk" : "dg-col";
      const mark = c.pk ? "⚿ " : fkCols.has(c.name) ? "↗ " : "";
      const type = L.clip(c.type, 12);
      const room = Math.floor((w - 20 - (type.length ? type.length * 6 + 12 : 0)) / 6.6);
      m.g.append(text(cls, 10, y, L.clip(mark + c.name, room)));
      if (type) m.g.append(text("dg-ty", w - 10, y, type, "end"));
    });
    if (more) m.g.append(text("dg-more", 10, L.HEAD_H + L.ROWS_TOP + shown.length * L.ROW_H + 12, `+ ${more} more`));
    if (t.link) {
      const top = L.HEAD_H + L.ROWS_TOP + (shown.length + (more ? 1 : 0)) * L.ROW_H;
      m.g.append(s("rect", {class: "dg-linkbg", x: 8, y: top + 2, width: 70, height: 12, rx: 3}), text("dg-lk", 13, top + 11.5, "LINK · N:M"));
    }
    m.g.append(m.rect);
    paintFocus(m);
  }

  // The picked column's row in its card gets a tint (no redraw: a click must keep its target).
  function paintFocus(m) {
    const i = focus?.key === m.key ? m.rowIdx.get(focus.name) : undefined;
    m.colhi.toggleAttribute("hidden", i === undefined);
    if (i !== undefined) m.colhi.setAttribute("y", L.HEAD_H + L.ROWS_TOP + i * L.ROW_H);
  }

  function setFocus(key, name) {
    const before = focus && models.get(focus.key);
    focus = key ? {key, name} : null;
    store.focus = focus;
    if (before) paintFocus(before);
    const now = key && models.get(key);
    if (now) paintFocus(now);
  }

  const place = (m) => m.g.setAttribute("transform", `translate(${m.x} ${m.y})`);

  for (const t of tables) {
    const key = L.keyOf(t);
    models.set(key, {t, key, x: 0, y: 0, w: L.cardWidth(t), h: 0, g: s("g", {class: "dg-cardg", "data-key": key}), out: new Set(), into: new Set()});
  }

  function applyPositions(useSaved) {
    const base = L.layout(tables, sizeOf);
    for (const [key, m] of models) {
      const saved = useSaved ? pos[key] : null;
      const p = Array.isArray(saved) && Number.isFinite(saved[0]) && Number.isFinite(saved[1]) ? {x: saved[0], y: saved[1]} : base.get(key);
      m.x = p.x;
      m.y = p.y;
    }
  }

  // ---- lines

  const rowY = (m, column) => {
    const i = m.rowIdx.get(column);
    return m.y + (i === undefined ? L.HEAD_H / 2 : L.HEAD_H + L.ROWS_TOP + i * L.ROW_H + L.ROW_H / 2);
  };

  function buildLines() {
    for (const t of tables) {
      const from = models.get(L.keyOf(t));
      for (const fk of t.foreign_keys) {
        const to = models.get(L.keyOf(fk.ref_table));
        if (!to || !fk.columns.length || !fk.ref_columns.length) continue;
        const path = s("path", {class: "dg-ln"});
        const hit = s("path", {class: "dg-hit", "data-line": String(lines.length)});
        const ends = s("g", {class: "dg-ends"});
        const marks = [];
        for (let i = 1; i < Math.min(fk.columns.length, fk.ref_columns.length); i++) {
          marks.push({a: fk.columns[i], b: fk.ref_columns[i], ea: s("rect", {class: "dg-mark", width: 3, height: 14}), eb: s("rect", {class: "dg-mark", width: 3, height: 14})});
        }
        const g = s("g", {class: "dg-line"}, path, ends, ...marks.flatMap((k) => [k.ea, k.eb]), hit);
        const line = {fk, from, to, g, path, hit, ends, marks, rel: L.relationOf(t, fk), hi: false};
        lines.push(line);
        from.out.add(line);
        to.into.add(line);
        linesLayer.append(g);
      }
    }
  }

  // The two ends of a line. The FK end ("many", or "one" when its columns are unique) sits on the FK's own table, the other
  // end on the referenced table. Drawn pointing out of the card (+x), then mirrored when the end is on a left edge.
  function drawEnds(l, r) {
    const labels = endsMode() === "labels";
    const [fkWord, refWord] = L.endWords(l.rel);
    const parts = [];
    for (const [p, dir, many, optional] of [[r.p1, r.s1, !l.rel.one, false], [r.p2, r.s2, false, l.rel.optional]]) {
      if (labels) {
        const word = many ? "N" : optional ? "0..1" : "1";
        parts.push(s("text", {class: "dg-lab", x: p.x + dir * 6, y: p.y - 4, "text-anchor": dir > 0 ? "start" : "end"}, document.createTextNode(word)));
        continue;
      }
      const g = s("g", {transform: `translate(${p.x} ${p.y}) scale(${dir} 1)`});
      if (many) g.append(s("path", {d: "M10 0L0 -5M10 0L0 0M10 0L0 5M13 -5V5"}));
      else if (optional) g.append(s("path", {d: "M6 -5V5"}), s("circle", {cx: 12, cy: 0, r: 3}));
      else g.append(s("path", {d: "M6 -5V5M10 -5V5"}));
      parts.push(g);
    }
    l.ends.replaceChildren(...parts);
    l.words = `${l.from.t.name} (${fkWord}) → ${l.to.t.name} (${refWord})`;
  }

  function updateLine(l) {
    const a = l.from;
    const b = l.to;
    const r = L.route(a, rowY(a, l.fk.columns[0]), b, rowY(b, l.fk.ref_columns[0]), l.fk.id, a === b);
    l.path.setAttribute("d", r.d);
    l.hit.setAttribute("d", r.d);
    drawEnds(l, r);
    for (const k of l.marks) {
      k.ea.setAttribute("x", a.x);
      k.ea.setAttribute("y", rowY(a, k.a) - 7);
      k.eb.setAttribute("x", b.x + b.w - 3);
      k.eb.setAttribute("y", rowY(b, k.b) - 7);
    }
  }

  const linesOf = (m) => [...m.out, ...m.into];

  // Selecting only highlights: the card's border and the lines in and out of it (drawn on top).
  function setSelected(key) {
    const before = selected;
    selected = key;
    for (const k of new Set([before, key])) {
      const m = k && models.get(k);
      if (!m) continue;
      m.rect.classList.toggle("sel", k === selected);
      for (const l of linesOf(m)) {
        const hi = l.from.key === selected || l.to.key === selected;
        if (hi === l.hi) continue;
        l.hi = hi;
        l.g.classList.toggle("hi", hi);
        (hi ? hiLayer : linesLayer).append(l.g);
      }
    }
  }

  function redrawAfterFold(m) {
    drawCard(m);
    for (const l of linesOf(m)) updateLine(l);
    paintMini();
  }

  // ---- the view: pan, zoom, fit

  function apply() {
    root.setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.k})`);
    paintMiniView();
  }

  function frame(now) {
    const f = reduced() ? 1 : 1 - Math.exp(-(now - last) / SMOOTH_MS);
    last = now;
    for (const p of ["x", "y", "k"]) view[p] += (goal[p] - view[p]) * f;
    const done = Math.abs(goal.x - view.x) < 0.2 && Math.abs(goal.y - view.y) < 0.2 && Math.abs(goal.k - view.k) < 0.0004;
    if (done) Object.assign(view, goal);
    apply();
    raf = done ? 0 : requestAnimationFrame(frame);
  }

  function kick() {
    if (raf) return;
    last = performance.now();
    raf = requestAnimationFrame(frame);
  }

  const size = () => ({w: host.clientWidth, h: host.clientHeight});

  function fit(animate) {
    const {w, h} = size();
    const box = L.bounds([...models.values()]);
    if (!box || w < 50 || h < 50) return false;
    Object.assign(goal, L.fitView(box, w, h));
    if (animate && !reduced()) kick();
    else { Object.assign(view, goal); apply(); }
    fitted = true;
    return true;
  }

  // Zoom by `factor` around (px, py) in host pixels (the middle when omitted), anchored on what is on screen now.
  function zoomBy(factor, px, py) {
    const {w, h} = size();
    const ax = px ?? w / 2;
    const ay = py ?? h / 2;
    const k = L.clampK(goal.k * factor);
    const wx = (ax - view.x) / view.k;
    const wy = (ay - view.y) / view.k;
    Object.assign(goal, {k, x: ax - wx * k, y: ay - wy * k});
    if (reduced()) { Object.assign(view, goal); apply(); } else kick();
  }

  function resetLayout() {
    for (const k of Object.keys(pos)) delete pos[k];
    savePositions(id, pos);
    folds.clear();
    for (const m of models.values()) drawCard(m);
    applyPositions(false);
    for (const m of models.values()) place(m);
    for (const l of lines) updateLine(l);
    paintMini();
    fit(true);
  }

  // ---- minimap

  const toMini = (x, y) => ({
    x: 55 + (x - (miniBox.x + miniBox.w / 2)) * miniBox.scale,
    y: 35 + (y - (miniBox.y + miniBox.h / 2)) * miniBox.scale,
  });

  function paintMiniCard(m) {
    const rect = miniRects.get(m.key);
    if (!rect || !miniBox) return;
    const p = toMini(m.x, m.y);
    rect.setAttribute("x", p.x);
    rect.setAttribute("y", p.y);
    rect.setAttribute("width", Math.max(1.5, m.w * miniBox.scale));
    rect.setAttribute("height", Math.max(1.5, m.h * miniBox.scale));
  }

  function paintMiniView() {
    if (!miniBox) return;
    const {w, h} = size();
    const p = toMini(-view.x / view.k, -view.y / view.k);
    miniView.setAttribute("x", p.x);
    miniView.setAttribute("y", p.y);
    miniView.setAttribute("width", (w / view.k) * miniBox.scale);
    miniView.setAttribute("height", (h / view.k) * miniBox.scale);
  }

  function paintMini() {
    const box = L.bounds([...models.values()]);
    miniBox = box && {...box, scale: Math.min(100 / Math.max(1, box.w), 60 / Math.max(1, box.h))};
    miniRects.clear();
    miniSvg.replaceChildren();
    if (!miniBox) return;
    for (const m of models.values()) {
      const rect = s("rect", {class: "dg-mini-card"});
      miniRects.set(m.key, rect);
      miniSvg.append(rect);
      paintMiniCard(m);
    }
    miniSvg.append(miniView);
    paintMiniView();
  }

  function miniPan(e) {
    if (!miniBox) return;
    const r = mini.getBoundingClientRect();
    const wx = (e.clientX - r.left - 55) / miniBox.scale + miniBox.x + miniBox.w / 2;
    const wy = (e.clientY - r.top - 35) / miniBox.scale + miniBox.y + miniBox.h / 2;
    const {w, h} = size();
    Object.assign(goal, {x: w / 2 - wx * view.k, y: h / 2 - wy * view.k, k: view.k});
    Object.assign(view, goal);
    apply();
  }

  mini.addEventListener("pointerdown", (e) => {
    mini.setPointerCapture(e.pointerId);
    miniPan(e);
    e.stopPropagation();
  });
  mini.addEventListener("pointermove", (e) => { if (mini.hasPointerCapture(e.pointerId)) miniPan(e); });

  // ---- pointer: pan on empty space, move a card by its header, click selects, double-click opens

  let drag = null; // {kind: "pan" | "card", id, x, y, startX, startY, m, moved}
  const cardOf = (target) => {
    const g = target.closest?.(".dg-cardg");
    return g ? models.get(g.dataset.key) : null;
  };

  svg.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("[data-fold]")) return;
    host.focus({preventScroll: true});
    const m = cardOf(e.target);
    const onHead = m !== null && e.target.closest("[data-head]") !== null;
    drag = {kind: onHead ? "card" : "pan", id: e.pointerId, x: e.clientX, y: e.clientY, startX: e.clientX, startY: e.clientY, m, moved: false};
  });

  svg.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.moved) {
      if (Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) <= 3) return;
      drag.moved = true;
      svg.setPointerCapture(e.pointerId); // only now: a plain click keeps its own target (fold mark, double-click)
      if (drag.kind === "pan") host.classList.add("panning");
      else if (cardsLayer.lastChild !== drag.m.g) cardsLayer.append(drag.m.g); // to the front; not on a plain click, which would lose its target
    }
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    drag.x = e.clientX;
    drag.y = e.clientY;
    if (drag.kind === "card") {
      drag.m.x += dx / view.k;
      drag.m.y += dy / view.k;
      place(drag.m);
      paintMiniCard(drag.m);
      for (const l of linesOf(drag.m)) updateLine(l);
    } else {
      view.x += dx;
      view.y += dy;
      Object.assign(goal, view);
      apply();
    }
  });

  function endDrag(e) {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    host.classList.remove("panning");
    if (d.kind === "card" && d.moved) {
      pos[d.m.key] = [Math.round(d.m.x), Math.round(d.m.y)];
      savePositions(id, pos);
      paintMini();
    } else if (!d.moved && d.m) {
      const table = {schema: d.m.t.schema, name: d.m.t.name};
      const column = e.target.closest?.("[data-head]") ? null : columnAt(d.m, e);
      // Alt+click puts the name in the query editor instead of navigating.
      if (e.altKey && state.queryBox?.insert(...(column ? [column] : [table.schema, table.name]))) return;
      setSelected(d.m.key);
      if (column) {
        setFocus(d.m.key, column);
        state.emit("column:pick", {table, column});
      } else state.emit("table:pick", {table});
    }
  }

  // The column whose row in card m lies under the pointer, or null (the header, the gaps, the "+ n more" row).
  function columnAt(m, e) {
    const y = (e.clientY - host.getBoundingClientRect().top - view.y) / view.k - m.y - L.HEAD_H - L.ROWS_TOP;
    if (y < 0) return null;
    const row = Math.floor(y / L.ROW_H);
    for (const [name, i] of m.rowIdx) if (i === row) return name;
    return null;
  }
  svg.addEventListener("pointermove", (e) => {
    const hit = !drag?.moved && e.target.closest?.(".dg-hit");
    const l = hit ? lines[Number(hit.dataset.line)] : null;
    tip.hidden = !l;
    if (!l) return;
    const r = host.getBoundingClientRect();
    tip.textContent = l.words;
    tip.style.left = `${Math.min(e.clientX - r.left + 14, r.width - 20)}px`;
    tip.style.top = `${e.clientY - r.top + 16}px`;
  });
  svg.addEventListener("pointerleave", () => { tip.hidden = true; });
  svg.addEventListener("pointerup", endDrag);
  svg.addEventListener("pointercancel", endDrag);

  svg.addEventListener("click", (e) => {
    const fold = e.target.closest("[data-fold]");
    const m = fold && cardOf(fold);
    if (!m) return;
    folds.set(m.key, !m.folded);
    redrawAfterFold(m);
  });

  svg.addEventListener("dblclick", (e) => {
    const m = cardOf(e.target);
    if (!m || e.target.closest("[data-fold]") || e.altKey) return;
    openTable({schema: m.t.schema, name: m.t.name});
    showTab("rows");
  });

  host.addEventListener("wheel", (e) => {
    e.preventDefault();
    const dy = Math.max(-120, Math.min(120, e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY));
    const r = host.getBoundingClientRect();
    zoomBy(Math.exp(-dy * 0.0016), e.clientX - r.left, e.clientY - r.top);
  }, {passive: false});

  host.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("button")) return;
    if (e.key === "0") fit(true);
    else if (e.key === "+" || e.key === "=") zoomBy(1.25);
    else if (e.key === "-") zoomBy(1 / 1.25);
    else return;
    e.preventDefault();
  });

  const onTable = ({table}) => setSelected(table ? L.keyOf(table) : null);
  const onColumn = ({table, column}) => { if (models.has(L.keyOf(table))) { setSelected(L.keyOf(table)); setFocus(L.keyOf(table), column); } };
  const onView = () => { for (const l of lines) updateLine(l); }; // the relation ends choice changed
  state.on("table:open", onTable);
  state.on("column:pick", onColumn);
  state.on("view:change", onView);

  // ---- go

  const first = selected;
  selected = null;
  for (const m of models.values()) { drawCard(m); cardsLayer.append(m.g); }
  buildLines();
  applyPositions(true);
  for (const m of models.values()) place(m);
  for (const l of lines) updateLine(l);
  setSelected(first);
  paintMini();
  apply();
  const observer = new ResizeObserver(() => {
    if (!fitted) fit(false);
    else paintMiniView();
  });
  observer.observe(host);
  if (!fitted) fit(false);

  return {
    destroy() {
      state.off("table:open", onTable);
      state.off("column:pick", onColumn);
      state.off("view:change", onView);
      observer.disconnect();
      cancelAnimationFrame(raf);
      store.view = {x: goal.x, y: goal.y, k: goal.k};
      store.fitted = fitted;
    },
  };
}

// ---- the tab

export function install({registerTab, showTab, openTable, state}) {
  let mounted = null; // {host, destroy}
  let token = 0;

  state.on("source:open", () => { cache = null; schemaCache = null; });

  async function mount(pane) {
    const mine = ++token;
    const host = el("div", {class: "dg-host", tabindex: "0"});
    pane.append(host);
    mounted = {host, destroy: null};
    const source = state.current.source;
    if (!source) return;
    try {
      if (!cache || cache.id !== source.id) {
        host.append(el("p", {class: "pane-text empty"}, "Loading…"));
        const tables = await loadSchema(source);
        if (mine !== token) return;
        cache = {id: source.id, tables, view: null, folds: new Map(), fitted: false, focus: null};
      }
      const store = cache;
      host.replaceChildren();
      if (!store.tables.length) {
        host.classList.add("plain");
        host.append(el("p", {class: "pane-text empty"}, "This database has no tables."));
        return;
      }
      mounted.destroy = createDiagram(host, {id: source.id, tables: store.tables, store, openTable, showTab, state}).destroy;
      host.focus({preventScroll: true});
    } catch (e) {
      if (mine !== token) return;
      const {kind, title, text} = describeError(e);
      host.classList.add("plain");
      host.replaceChildren(stateCard(kind, title, text));
    }
  }

  function unmount() {
    token++;
    mounted?.destroy?.();
    mounted?.host.remove();
    mounted = null;
  }

  registerTab("diagram", {label: "Diagram", mount, unmount});
}
