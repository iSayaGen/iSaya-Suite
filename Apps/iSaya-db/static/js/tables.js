// The left column: the source's tables in groups (Tables, Views, Other), a find box, and counts that load lazily.
import {api} from "./api.js";
import {loadSchema} from "./diagram.js";
import {el} from "./dom.js";
import {formatCount} from "./format.js";
import {state} from "./state.js";
import {nameText} from "./sqlhl.js";

const CONCURRENCY = 3;
const keyOf = (t) => `${t.schema}\u0000${t.name}`;
const GROUPS = [
  {title: "Tables", kinds: ["table"]},
  {title: "Views", kinds: ["view"]},
  {title: "Other", kinds: ["virtual", "shadow", "system"], fold: true},
];

// A row: a click (or Space) calls onPick({schema, name}); a double click or Enter calls onOpen; Alt+click calls onInsert. Dragging a
// row carries the quoted name as text. The ▸ / ▾ at its left unfolds the columns under it and is not a click on the row.
export function mountTables(host, {onPick, onOpen, onInsert}) {
  const meta = el("span", {class: "meta"});
  const find = el("input", {class: "in", type: "search", placeholder: "Find a table…", "aria-label": "Find a table", autocomplete: "off"});
  const list = el("ul", {class: "tl"});
  host.append(el("div", {class: "ph"}, el("h2", {}, "Tables"), meta), el("div", {class: "find"}, find), list);

  let tables = [];
  let sourceId = null;
  let otherOpen = false;
  let selected = null;
  let currentSource = null;
  let generation = 0;
  const unfolded = new Map(); // source id -> Set of table keys whose columns are shown (in memory only)
  let order = new Map(); // table -> its place in `tables`
  let columnsOf = null; // key -> the /diagram table (columns, foreign keys) once loaded
  const counts = new Map(); // key -> {n, exact} or "failed"
  const spans = new Map(); // key -> the count element on screen
  const queue = [];
  let running = 0;

  function paintCount(key) {
    const span = spans.get(key);
    const c = counts.get(key);
    if (!span || !c) return;
    span.textContent = c === "failed" ? "?" : formatCount(c.n, c.exact);
    span.className = c !== "failed" && !c.exact ? "c est" : "c";
    if (c !== "failed" && !c.exact) span.title = "estimate";
    else span.removeAttribute("title");
  }

  function pump(mine) {
    while (running < CONCURRENCY && queue.length && mine === generation) {
      const t = queue.shift();
      running++;
      api.post(`/api/s/${sourceId}/count`, {table: {schema: t.schema, name: t.name}})
        .then((c) => counts.set(keyOf(t), {n: c.n, exact: c.exact}), () => counts.set(keyOf(t), "failed"))
        .finally(() => { running--; paintCount(keyOf(t)); pump(mine); });
    }
  }

  // again: count tables already counted once more (the database changed); their old numbers stay until the new arrive.
  function enqueue(items, again = false) {
    for (const t of items) {
      if ((!again && counts.has(keyOf(t))) || queue.includes(t)) continue;
      queue.push(t);
    }
    pump(generation);
  }

  state.tableCounts = {
    // The row count as the list shows it, or "" when it is not known (yet).
    text(t) {
      const c = counts.get(keyOf(t));
      return c && c !== "failed" ? formatCount(c.n, c.exact) : "";
    },
  };

  const label = (t) => (t.schema && t.schema !== "main" ? `${t.schema}.${t.name}` : t.name);

  const isOpen = (t) => !!unfolded.get(sourceId)?.has(keyOf(t));

  function toggleColumns(t) {
    const set = unfolded.get(sourceId) ?? new Set();
    unfolded.set(sourceId, set);
    if (!set.delete(keyOf(t))) set.add(keyOf(t));
    render();
    ensureColumns();
  }

  // The columns come from the /diagram answer the page asks for anyway (once per source); the rows appear when it has arrived.
  function ensureColumns() {
    if (columnsOf || !currentSource || !unfolded.get(sourceId)?.size) return;
    const mine = generation;
    const source = currentSource;
    loadSchema(source).then((list) => {
      if (mine !== generation) return;
      columnsOf = new Map(list.map((x) => [keyOf(x), x]));
      render();
    }, () => {});
  }

  function columnRows(t) {
    const info = columnsOf?.get(keyOf(t));
    if (!info) return [];
    const fk = new Set((info.foreign_keys ?? []).flatMap((f) => f.columns));
    return info.columns.map((c) => el("li", {class: "tcol", title: `${c.name} · ${c.type || "no type"}`},
      el("span", {class: `ck${c.pk ? " pk" : fk.has(c.name) ? " fk" : ""}`}, c.pk ? "⚿" : fk.has(c.name) ? "↗" : ""),
      el("span", {class: "n"}, c.name), el("span", {class: "ty"}, c.type || "")));
  }

  // Up and Down move between the rows that can be focused.
  function moveFocus(from, step) {
    const rows = [...list.querySelectorAll("li[tabindex]")];
    rows[rows.indexOf(from) + step]?.focus();
  }

  function item(t, showKind) {
    const count = el("span", {class: "c"});
    spans.set(keyOf(t), count);
    const ref = {schema: t.schema, name: t.name};
    const open = isOpen(t);
    const li = el("li", {
      class: keyOf(t) === selected ? "sel" : "", tabindex: "0", role: "button", title: label(t), draggable: "true", "aria-expanded": String(open),
      onclick: (e) => {
        if (e.target.closest(".tog")) return;
        if (e.altKey) onInsert?.(ref);
        else onPick(ref);
      },
      ondblclick: (e) => { if (!e.target.closest(".tog") && !e.altKey) onOpen?.(ref); },
      ondragstart: (e) => {
        e.dataTransfer.setData("text/plain", nameText(t.schema, t.name));
        e.dataTransfer.effectAllowed = "copy";
      },
      onkeydown: (e) => {
        if (e.key === "Enter") { e.preventDefault(); onOpen?.(ref); }
        else if (e.key === " ") { e.preventDefault(); onPick(ref); }
        else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); moveFocus(li, e.key === "ArrowDown" ? 1 : -1); }
        else if ((e.key === "ArrowRight" && !isOpen(t)) || (e.key === "ArrowLeft" && isOpen(t))) { e.preventDefault(); toggleColumns(t); }
      },
    }, el("span", {class: "tog", title: open ? "Hide columns" : "Show columns", onclick: () => toggleColumns(t)}, open ? "▾" : "▸"),
    el("span", {class: "n"}, label(t)), showKind && el("span", {class: "kind"}, t.kind), count);
    li.dataset.i = String(order.get(t));
    queueMicrotask(() => paintCount(keyOf(t)));
    return li;
  }

  function render() {
    spans.clear();
    const focused = list.contains(document.activeElement) ? document.activeElement.dataset?.i : undefined;
    const needle = find.value.trim().toLowerCase();
    const shown = tables.filter((t) => !needle || label(t).toLowerCase().includes(needle));
    const rows = [];
    for (const g of GROUPS) {
      const members = shown.filter((t) => g.kinds.includes(t.kind));
      if (!members.length) continue;
      const open = !g.fold || otherOpen || needle !== "";
      if (g.fold) {
        rows.push(el("li", {
          class: "grp fold", tabindex: "0", role: "button", "aria-expanded": String(open),
          onclick: toggleOther, onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleOther(); } },
        }, `${g.title} ${open ? "▾" : "▸"} ${members.length}`));
      } else rows.push(el("li", {class: "grp"}, g.title));
      if (open) for (const t of members) rows.push(item(t, g.fold), ...(isOpen(t) ? columnRows(t) : []));
    }
    if (!rows.length) rows.push(el("li", {class: "none"}, tables.length ? "No table matches." : "No tables in this file."));
    list.replaceChildren(...rows);
    if (focused !== undefined) list.querySelector(`li[data-i="${focused}"]`)?.focus();
    if (needle || otherOpen) enqueue(shown.filter((t) => GROUPS[2].kinds.includes(t.kind) && (otherOpen || needle)));
  }

  function toggleOther() {
    otherOpen = !otherOpen;
    render();
  }

  function load(source) {
    generation++;
    queue.length = 0;
    counts.clear();
    sourceId = source?.id ?? null;
    currentSource = source ?? null;
    columnsOf = null;
    tables = source?.tables ?? [];
    order = new Map(tables.map((t, i) => [t, i]));
    selected = null;
    meta.textContent = source ? String(tables.length) : "";
    find.value = "";
    render();
    ensureColumns();
    // Tables first, then views; the folded group waits until it is opened.
    enqueue(tables.filter((t) => t.kind === "table"));
    enqueue(tables.filter((t) => t.kind === "view"));
  }

  find.addEventListener("input", render);
  state.on("tables:recount", () => enqueue(tables.filter((t) => counts.has(keyOf(t))), true));
  state.on("source:open", ({source}) => load(source));
  // The row of the picked or opened table is marked (no redraw: a focused row stays focused).
  const mark = ({table}) => {
    selected = table ? keyOf(table) : null;
    for (const li of list.children) if (li.dataset.i !== undefined) li.classList.toggle("sel", keyOf(tables[Number(li.dataset.i)]) === selected);
  };
  state.on("table:open", mark);
  state.on("table:pick", mark);
  load(state.current.source);
}
