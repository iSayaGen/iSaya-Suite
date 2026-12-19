// The Tree's four views as DOM. Every view only builds nodes; clicks and marks are handled by tree.js through data attributes:
//   data-file     a file id             data-arm      an arm id            data-fold    a fold key
//   data-csrc / data-cmid  a cascade column choice   data-sort a table column   data-scope a table scope
// Text always goes in as text, never as HTML.
import {
  BUCKETS, LANE_MODES, TABLE_COLUMNS, cascadeColumns, cellValue, chipText, dirHints, dirOf, formatChanged, laneBy, laneRows, isOpen, noteText,
  sortFiles, sourceArmOf, tableFiles, whereLabel,
} from "./tree-logic.js";

const SVG = "http://www.w3.org/2000/svg";

export function el(tag, cls, text, attrs) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
  return node;
}

export const line = text => el("div", "empty", text);

const dot = source => el("i", `dot s-${source}`);

function chip(file) {
  if (file.source !== "project") return null;
  return el("span", `src ${file.where}`, chipText(file.where), file.repo ? {title: `repo · ${file.repo}`} : {});
}

function nameWithHint(file, hints) {
  const parts = [el("span", "nm", file.name)];
  if (hints.has(file.id)) parts.push(el("span", "dir", dirOf(file.rel)));
  return parts;
}

const fileTitle = file => `${whereLabel(file)} · ${file.rel}`;

// ---- Simple ----

function fold(key, open) {
  return el("button", "car", open ? "▾" : "▸", {"data-fold": key, "aria-expanded": String(open), "aria-label": open ? "Fold" : "Unfold", type: "button"});
}

// A file git ignores is dimmed and marked: it is not in the public repo.
function ignoredMark(file) {
  return file.ignored ? el("span", "ign", "ignored", {title: "git ignores this file: it is not in the repo"}) : null;
}

function fileRow(file, hints, showChip) {
  const row = el("button", file.ignored ? "tn file ignored" : "tn file", null, {"data-file": file.id, title: fileTitle(file), type: "button"});
  row.append(el("span", "car"), ...nameWithHint(file, hints));
  const c = showChip && chip(file);
  if (c) row.append(c);
  const ig = ignoredMark(file);
  if (ig) row.append(ig);
  return row;
}

// "→ code" on a workspace, "→ workspace" on a project's code folder: lights the other place of the same project.
function placeLink(node) {
  if (!node.link) return null;
  const toCode = node.type === "proj";
  return el("button", "tlink", toCode ? "→ code" : "→ workspace", {"data-arm": node.link, "data-reveal": node.link, type: "button",
    title: toCode ? `${node.label}'s code folder, in Code` : `${node.project}'s workspace, in Workspaces`});
}

function simpleNode(node, open, shut, out) {
  if (node.type === "group") {
    const hints = dirHints(node.files);
    const shown = isOpen(node, open, shut);
    if (node.head) {
      const head = el("div", "tgrp", null, {"data-arm": node.arm});
      head.append(fold(node.key, shown), el("button", "nm", node.label, {type: "button"}), el("span", "ct", String(node.files.length)));
      out.append(head);
    }
    if (!shown) return;
    for (const file of node.files) out.append(fileRow(file, hints, node.chips));
    return;
  }
  const shown = isOpen(node, open, shut) && node.children.length > 0;
  const head = el("div", node.type === "src" ? "tsec" : node.type === "dir" || node.type === "repo" ? "tn tdir" : "tn", null, node.arm ? {"data-arm": node.arm} : {});
  head.append(node.children.length ? fold(node.key, shown) : el("span", "car"));
  if (node.type === "src") head.append(dot(node.source));
  head.append(node.arm ? el("button", "nm", node.label, {type: "button"}) : el("span", "nm", node.label));
  if ((node.type === "dir" && node.repo) || node.type === "repo") head.append(el("span", "src repo", "repo"));
  const link = placeLink(node);
  if (link) head.append(link);
  head.append(el("span", "ct", String(node.count)));
  out.append(head);
  if (node.note) out.append(el("div", "empty tnote", noteText(node.source, node.note)));
  if (node.hint) out.append(el("div", "empty tnote", node.hint));
  if (shown) {
    const kids = el("div", node.type === "src" ? "tkids tsk" : "tkids");
    for (const child of node.children) simpleNode(child, open, shut, kids);
    out.append(kids);
  }
}

// ctx: {nodes, open, shut, filter, code (a Code folder is set), other (there are other folders), hiddenCount, showHidden}
export function simpleView(ctx) {
  const frag = document.createDocumentFragment();
  const chips = el("div", "fchips");
  for (const [value, label] of [["all", "All"], ["code", "Code"], ["workspaces", "Workspaces"], ["workbench", "Workbench"], ["library", "Library"], ["other", "Other folders"]]) {
    if (value === "code" && !ctx.code || value === "other" && !ctx.other) continue;
    chips.append(el("button", ctx.filter === value ? "fchip on" : "fchip", label, {"data-filter": value, type: "button"}));
  }
  if (ctx.hiddenCount) {
    chips.append(el("button", ctx.showHidden ? "fchip on" : "fchip", `Hidden ${ctx.hiddenCount}`, {"data-hidden": "toggle", "aria-pressed": String(ctx.showHidden), title: "Pointer-only files: just @ imports", type: "button"}));
  }
  const tree = el("div", "tree");
  for (const node of ctx.nodes) simpleNode(node, ctx.open, ctx.shut, tree);
  frag.append(chips, tree);
  return frag;
}

// ---- Cascade ----

function box(label, count, attrs, cls = "") {
  const b = el("button", `cbox ${cls}`.trim(), null, {type: "button", ...attrs});
  b.append(el("span", "nm", label));
  if (count !== undefined && count !== null) b.append(el("span", "ct", String(count)));
  return b;
}

export function cascadeView(ctx) {
  const {sel, c1, items, third, note} = cascadeColumns(ctx.files, ctx.sources, ctx.want);
  const wrap = el("div", "casc");
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "wires");
  svg.setAttribute("aria-hidden", "true");
  const col1 = el("div", "ccol", null, {"data-col": "1"});
  const col2 = el("div", "ccol", null, {"data-col": "2"});
  const col3 = el("div", "ccol", null, {"data-col": "3"});
  col1.append(el("div", "ch", "Sections"));
  for (const s of c1) {
    const b = box(s.label, s.count, {"data-csrc": s.source, "data-arm": s.arm}, s.source === sel.src ? "on" : "");
    b.prepend(dot(s.source));
    col1.append(b);
  }
  col2.append(el("div", "ch", sel.src === "workspaces" ? "Projects" : sel.src === "code" || sel.src === "other" ? "Folders" : "Groups"));
  for (const item of items) {
    const attrs = {"data-cmid": item.key};
    if (item.arm) attrs["data-arm"] = item.arm;
    if (item.title) attrs.title = item.title;
    col2.append(box(item.label, item.count, attrs, item.key === sel.mid ? "on" : ""));
  }
  if (note && !items.length) col2.append(el("div", "empty", noteText(sel.src, note)));
  col3.append(el("div", "ch", "Files"));
  for (const {group, files} of third) {
    if (group) col3.append(el("div", "cgrp", group));
    const hints = dirHints(files);
    for (const file of files) {
      const b = el("button", file.ignored ? "cbox ignored" : "cbox", null, {"data-file": file.id, title: fileTitle(file), type: "button"});
      b.append(...nameWithHint(file, hints));
      const c = chip(file);
      if (c) b.append(c);
      const ig = ignoredMark(file);
      if (ig) b.append(ig);
      col3.append(b);
    }
  }
  wrap.append(svg, col1, col2, col3);
  return wrap;
}

// Wires between the chosen box of a column and every box of the next. Positions are relative to .casc, so scrolling needs no redraw.
export function drawWires(wrap) {
  const svg = wrap.querySelector(".wires");
  if (!svg) return;
  const base = wrap.getBoundingClientRect();
  if (!base.width) return;
  const rel = node => {
    const r = node.getBoundingClientRect();
    return {l: r.left - base.left, r: r.right - base.left, y: r.top - base.top + r.height / 2};
  };
  let grey = "";
  let lit = "";
  const link = (from, nextCol) => {
    const start = wrap.querySelector(from);
    const kids = [...wrap.querySelectorAll(`${nextCol} .cbox`)].map(rel);
    if (!start || !kids.length) return;
    const a = rel(start);
    const mid = (a.r + kids[0].l) / 2;
    const ys = kids.map(k => k.y);
    lit += `M${a.r} ${a.y}H${mid}`;
    grey += `M${mid} ${Math.min(a.y, ...ys)}V${Math.max(a.y, ...ys)}`;
    for (const k of kids) grey += `M${mid} ${k.y}H${k.l}`;
  };
  link('[data-col="1"] .cbox.on', '[data-col="2"]');
  link('[data-col="2"] .cbox.on', '[data-col="3"]');
  const make = (d, cls) => {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", d);
    path.setAttribute("class", cls);
    return path;
  };
  svg.replaceChildren(make(grey, "wire"), make(lit, "wire lit"));
}

// ---- Lanes ----

// ctx: {files (already filtered by the chip), sources, now, mode, marks, changes (changes.js's object)}
export function lanesView(ctx) {
  const frag = document.createDocumentFragment();
  const tools = el("div", "ltools");
  const chips = el("div", "fchips");
  for (const [value, label] of LANE_MODES) chips.append(el("button", ctx.mode === value ? "fchip on" : "fchip", label, {"data-lmode": value, type: "button"}));
  const toggle = el("button", ctx.marks ? "tog on" : "tog", null, {"data-lmarks": "toggle", "aria-pressed": String(ctx.marks), type: "button", title: "Mark the files that changed since your last visit"});
  toggle.append(el("i"));
  tools.append(el("span", "lbl", "Show"), chips, el("span", "lbl right", "Since my last visit"), toggle);
  frag.append(tools);
  const noAgents = ctx.mode === "agent" && !ctx.changes.agents;
  if (noAgents) frag.append(line("No agent activity found, so everything counts as yours."));
  const wrap = el("div", "lanes");
  const head = el("div", "lhead");
  head.append(el("div"));
  for (const [key, label] of BUCKETS) head.append(el("div", key === "today" ? "nowcol" : "", label));
  wrap.append(head);
  const rows = laneRows(ctx.files, ctx.sources, ctx.now, ctx.mode !== "all");
  if (!rows.length && !noAgents) frag.append(line(ctx.mode === "all" ? "No files to show yet." : `No files changed ${ctx.mode === "agent" ? "by an agent" : "by you"}.`));
  for (const row of rows) {
    const lane = el("div", "lane");
    const name = el("div", "lname", null, {"data-arm": row.arm});
    const label = el("span", "nm");
    label.append(dot(row.source), document.createTextNode(row.label));
    name.append(label);
    lane.append(name);
    if (row.note) {
      lane.append(el("div", "empty lnote", noteText(row.source, row.note)));
    } else {
      const hints = dirHints(row.files);
      for (const cell of row.cells) {
        const col = el("div", "lcell");
        for (const file of cell) {
          const isNew = ctx.changes.byId.has(file.id);
          const card = el("button", isNew && ctx.marks ? "lcard new" : "lcard", null, {"data-file": file.id, title: fileTitle(file), type: "button"});
          const top = el("div", "top");
          top.append(...nameWithHint(file, hints));
          const where = file.source === "project" ? ` · ${chipText(file.where)}` : ""; // on the time line: a lane is narrow, the name needs the width
          const by = el("div", "by", formatChanged(file.mtime, ctx.now, true) + where);
          const who = laneBy(file.id, ctx.changes);
          by.append(" · ", el("b", who, who === "agent" ? "agent" : "you"));
          card.append(top, by);
          col.append(card);
        }
        lane.append(col);
      }
    }
    wrap.append(lane);
  }
  if (rows.length) frag.append(wrap);
  return frag;
}

// ---- Table ----

// ctx: {files, scope, sort: {key, dir}, now}
export function tableView(ctx) {
  const frag = document.createDocumentFragment();
  const tools = el("div", "ltools");
  const chips = el("div", "fchips");
  for (const [value, label] of [["library", "Library"], ["all", "All files"]]) {
    chips.append(el("button", ctx.scope === value ? "fchip on" : "fchip", label, {"data-scope": value, type: "button"}));
  }
  tools.append(el("span", "lbl", "Show"), chips, el("span", "lbl right", "Click a column to sort"));
  const rows = sortFiles(tableFiles(ctx.files, ctx.scope), ctx.sort.key, ctx.sort.dir);
  const hints = dirHints(rows, whereLabel);
  const table = el("table", "ttab");
  const tr = el("tr");
  for (const [key, label] of TABLE_COLUMNS) {
    const on = ctx.sort.key === key;
    const th = el("th", on ? "on" : "", null, {"aria-sort": on ? (ctx.sort.dir > 0 ? "ascending" : "descending") : "none"});
    th.append(el("button", "thb", label + (on ? (ctx.sort.dir > 0 ? " ↑" : " ↓") : ""), {"data-sort": key, type: "button"}));
    tr.append(th);
  }
  const thead = el("thead");
  thead.append(tr);
  table.append(thead);
  const body = el("tbody");
  for (const file of rows) {
    const row = el("tr", "", null, {"data-file": file.id, tabindex: "0", title: file.rel});
    for (const [key] of TABLE_COLUMNS) {
      const td = el("td");
      if (key === "name") {
        td.append(...nameWithHint(file, hints));
      } else if (key === "source") {
        td.className = "tarm";
        td.dataset.arm = sourceArmOf(file);
        td.title = "Light this source";
        td.textContent = whereLabel(file);
      } else if (key === "mtime") {
        td.textContent = formatChanged(file.mtime, ctx.now);
      } else {
        const text = cellValue(file, key);
        td.textContent = text || "—";
        if (!text) td.className = "dimv";
      }
      row.append(td);
    }
    body.append(row);
  }
  if (!rows.length) {
    const cell = el("td", "empty", ctx.scope === "library" ? noteText("library", ctx.libraryNote || "empty") : "No files to show.", {colspan: String(TABLE_COLUMNS.length)});
    const none = el("tr");
    none.append(cell);
    body.append(none);
  }
  table.append(body);
  const scroll = el("div", "tscroll");
  scroll.append(table);
  frag.append(tools, scroll);
  return frag;
}
