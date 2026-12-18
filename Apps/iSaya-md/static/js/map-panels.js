// What sits under the sphere: the arm hint, the Terminal sync line, the two choosers, and Outline / Links / Comments.
// Text always goes in as text, never as HTML. The words and the rows are made by plain functions (testable); the DOM comes after.
import {setFocus} from "./focus.js";
import {createComments} from "./map-comments.js";

const FOLD_KEY = "isaya-md-map-sections";
const SECTIONS = [["outline", "Outline"], ["links", "Links"], ["comments", "Comments"]];

// ---------- words and rows ----------

// The line under the sphere. parts: [{t, b}], b = the arm's name (drawn in the accent).
export function hintParts({name, count, back = 0, held = false, unfolded = false}) {
  if (!name) return [{t: unfolded ? "Hover a branch: its files light up · click keeps it lit" : "Hover a tree arm: its files light up · click keeps it lit"}];
  return [
    {t: "Arm "}, {t: name, b: true},
    {t: ` · ${count} file${count === 1 ? "" : "s"} lit` + (!unfolded && back > 0 ? ` · ${back} on the back, drag to turn` : "") + (held ? " · click again to let go" : "")},
  ];
}

const OPEN_IT = "Open it from the Start menu";

// What the sync line says. status: /api/status. design: what onDesign gave, or null before any. -> {off, text, how}
export function syncState(status, design) {
  const term = status?.terminal;
  if (term && term.found === false) return {off: true, text: term.reason || "iSaya Terminal was not found", how: ""};
  if (!design) return {off: false, text: "Follows iSaya Terminal", how: ""};
  if (design.isDefault) return {off: true, text: "iSaya Terminal not seen yet · default design", how: OPEN_IT};
  // onward: a change is scheduled, so the colours go on changing without the Terminal (its journey is in the saved state)
  if (!design.live) return {off: true, text: `iSaya Terminal is closed · ${design.onward ? "journey goes on" : "last design kept"}`, how: OPEN_IT};
  return {off: false, text: `Follows iSaya Terminal · ${design.name}`, how: ""};
}

const PLACES = {workbench: "Workbench", library: "Library", code: "Code"};
export const placeOf = file => (file.source === "project" ? file.project || "Project" : PLACES[file.source] || file.source);

// Outline rows: the headings, indented by how far below the highest level they sit.
export function outlineRows(file) {
  const heads = file?.headings || [];
  const top = heads.reduce((m, h) => Math.min(m, h.level), 6);
  return heads.map(h => ({text: h.text, line: h.line, indent: h.level - top}));
}

// Link rows of the open file. out: its resolved, missing and ambiguous links; back: files linking to it.
// -> [{dir: "out"|"back", state: "ok"|"missing"|"ambiguous", label, id, place, candidates: [{id, label, place}]}]
export function linkRows(file, byId, showHidden = false) {
  if (!file) return [];
  const ok = f => f && (showHidden || !f.hidden);
  const rows = [], seen = new Set();
  for (const link of file.links || []) {
    const key = `${link.status}|${link.to ?? ""}|${link.target}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (link.status === "ok") {
      const to = byId.get(link.to);
      if (to) rows.push({dir: "out", state: "ok", label: to.name, id: to.id, place: placeOf(to), candidates: []});
    } else if (link.status === "ambiguous") {
      const candidates = (link.candidates || []).map(id => byId.get(id)).filter(Boolean).map(c => ({id: c.id, label: c.name, place: placeOf(c)}));
      rows.push({dir: "out", state: "ambiguous", label: link.target, id: null, place: "", candidates});
    } else {
      rows.push({dir: "out", state: "missing", label: link.target, id: null, place: "", candidates: []});
    }
  }
  for (const id of file.backlinks || []) {
    const from = byId.get(id);
    if (ok(from) && from.id !== file.id) rows.push({dir: "back", state: "ok", label: from.name, id: from.id, place: placeOf(from), candidates: []});
  }
  return rows;
}

// ---------- DOM ----------

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function loadFolds() {
  try { return new Set(JSON.parse(localStorage.getItem(FOLD_KEY) || "[]").filter(k => SECTIONS.some(s => s[0] === k))); } catch { return new Set(); }
}

function saveFolds(closed) {
  try { localStorage.setItem(FOLD_KEY, JSON.stringify([...closed])); } catch { /* the folds are just not remembered */ }
}

export function createPanels() {
  // arm hint
  const hint = el("div", "armhint");
  hint.setAttribute("role", "status");

  // sync line, and how to get the Terminal back when it is away
  const sync = el("div", "sync");
  const dot = el("i");
  const words = el("span");
  sync.append(dot, words);
  const off = el("div", "armhint");
  off.hidden = true;

  // chooser row: only the first of each is live
  const where = el("div", "where");
  const choose = (label, name, options) => {
    const select = el("select");
    select.setAttribute("aria-label", name);
    for (const [text, disabled] of options) {
      const o = el("option", "", text);
      o.disabled = disabled;
      select.append(o);
    }
    where.append(el("span", "lbl", label), select);
  };
  choose("Sphere shows", "Where the sphere shows", [["Here", false], ["On the Terminal · later", true], ["Both · later", true]]);
  choose("Shape", "Sphere shape", [["Own sphere", false], ["Same as the Terminal · later", true]]);

  // sections
  const closed = loadFolds();
  const sections = el("div", "msecs");
  const body = {};
  const meta = {};
  for (const [key, title] of SECTIONS) {
    const sec = el("div", "msec");
    sec.dataset.sec = key;
    const head = el("button", "msh", title + (key === "comments" ? " " : ""));
    head.type = "button";
    if (key === "comments") { meta.comments = el("span", "meta", "0"); head.append(meta.comments); }
    head.setAttribute("aria-expanded", String(!closed.has(key)));
    sec.classList.toggle("closed", closed.has(key));
    head.addEventListener("click", () => {
      const shut = sec.classList.toggle("closed");
      head.setAttribute("aria-expanded", String(!shut));
      shut ? closed.add(key) : closed.delete(key);
      saveFolds(closed);
    });
    body[key] = el("div", key === "outline" ? "olist" : "");
    sec.append(head, body[key]);
    sections.append(sec);
  }
  // Comments: map-comments.js fills #mapComments. It hides when no file is open; lost pins are reachable all the same.
  const comments = el("div", "", "");
  comments.id = "mapComments";
  const noFile = el("div", "empty", "Comments on the open file show here.");
  const lost = el("div", "pinlostrow");
  body.comments.append(comments, noFile, lost);
  const pinned = createComments({list: comments, lost, count: meta.comments});

  const api = {
    hint, sync, off, where, sections,
    setHint(parts) {
      hint.replaceChildren(...parts.map(p => (p.b ? el("b", "", p.t) : document.createTextNode(p.t))));
    },
    setSync({off: away, text, how}) {
      sync.classList.toggle("off", away);
      words.textContent = text;
      off.hidden = !how;
      off.textContent = how;
    },
    // file: the open row, or null. byId: store.byId.
    setFile(file, byId, showHidden) {
      const rows = outlineRows(file);
      body.outline.replaceChildren(...(rows.length
        ? rows.map(r => {
          const a = el("button", "oline", r.text);
          a.type = "button";
          a.style.paddingLeft = `${r.indent * 12}px`;
          a.addEventListener("click", () => window.dispatchEvent(new CustomEvent("isaya-md:heading", {detail: {line: r.line}})));
          return a;
        })
        : [el("div", "empty", file ? "This file has no headings." : "Headings of the open file show here.")]));

      const links = linkRows(file, byId, showHidden);
      const go = id => setFocus({file: id});
      body.links.replaceChildren(...(links.length
        ? links.flatMap(r => {
          const arrow = r.dir === "out" ? "→" : "←";
          const row = el(r.state === "ok" ? "button" : "div", "mlink" + (r.state === "missing" ? " dim" : ""));
          row.append(el("span", "arrow", arrow), el("span", "nm", r.label));
          if (r.place) row.append(el("span", "src", r.place));
          if (r.state === "ok") { row.type = "button"; row.addEventListener("click", () => go(r.id)); }
          if (r.state === "missing") row.title = "No such file";
          if (r.state === "ambiguous") {
            row.title = "More than one file has this name";
            row.append(el("span", "src", "ambiguous"));
          }
          return [row, ...r.candidates.map(c => {
            const b = el("button", "mlink cand");
            b.type = "button";
            b.append(el("span", "nm", c.label), el("span", "src", c.place));
            b.addEventListener("click", () => go(c.id));
            return b;
          })];
        })
        : [el("div", "empty", file ? "No links yet. Write [[file name]] in the text to link two files." : "Links and backlinks of the open file show here.")]));

      comments.hidden = !file;
      noFile.hidden = !!file;
      pinned.setFile(file);
    },
  };
  api.setHint(hintParts({name: "", count: 0}));
  api.setSync(syncState(null, null));
  api.setFile(null, new Map(), false);
  return api;
}
