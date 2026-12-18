// The rows tab: headings with sort, a filter row, one search box, keyset paging, row selection. Everything the user does
// changes state.current, the address (replaced, not pushed) and then asks the server again.
import {api} from "./api.js";
import {debounce, el} from "./dom.js";
import {describeError, formatCount, renderCell, valueText} from "./format.js";
import * as router from "./router.js";
import {state} from "./state.js";
import {filterMode} from "./viewmenu.js";

const MAX_SORT = 4;
const RETRIES = 3;
const RETRY_MS = 2000;
const NUMERIC = /INT|REAL|FLOA|DOUB|NUM|DEC/i;

// Text typed in a filter box -> an API filter, or null. Plain text is "contains"; ^ (starts with), = ≠ != < > and
// null / !null are operators.
export function parseFilter(column, text, type = "") {
  const t = text.trim();
  if (t === "") return null;
  if (t.toLowerCase() === "null") return {column, op: "is_null"};
  if (t.toLowerCase() === "!null") return {column, op: "not_null"};
  if (t.startsWith("^")) {
    const value = t.slice(1).trim();
    return value === "" ? null : {column, op: "starts", value};
  }
  const operators = [["!=", "ne"], ["≠", "ne"], ["=", "eq"], ["<", "lt"], [">", "gt"]];
  for (const [prefix, op] of operators) {
    if (!t.startsWith(prefix)) continue;
    const raw = t.slice(prefix.length).trim();
    if (raw === "") return null;
    const number = NUMERIC.test(type) && /^-?\d+(\.\d+)?$/.test(raw) ? Number(raw) : null;
    return {column, op, value: number !== null && Number.isFinite(number) && Math.abs(number) < Number.MAX_SAFE_INTEGER ? number : raw};
  }
  return {column, op: "contains", value: t};
}

// ctx: {setMeta(text), notice(kind, title, text, ...nodes), clearNotice(), setGone(bool), busy(bool)} from main.js.
export function createGrid(ctx) {
  const cur = state.current;
  const root = el("div", {class: "gridwrap"});
  const search = el("input", {class: "in", type: "search", placeholder: "Search all text columns…", "aria-label": "Search all text columns", autocomplete: "off"});
  const chipHost = el("div", {class: "chiphost", hidden: true});
  const scroll = el("div", {class: "scroll"});
  const prev = el("button", {class: "btn", type: "button", onclick: () => go(-1)}, "‹ Prev");
  const next = el("button", {class: "btn", type: "button", onclick: () => go(1)}, "Next ›");
  const label = el("span", {});
  const size = el("select", {"aria-label": "Rows per page", onchange: () => { cur.limit = Number(size.value); resetPaging(); sync(); loadPage(); }},
    ...router.LIMITS.map((n) => el("option", {value: n}, String(n))));
  const pager = el("div", {class: "pager"}, prev, label, next, size, el("span", {class: "sp"}), el("div", {"data-slot": "copy"}));
  root.append(el("div", {class: "searchbox"}, search), chipHost, scroll, pager);

  let meta = null; // /table answer of the shown table
  let metaCols = new Map();
  let page = null;
  let cols = [];
  let total = null; // {n, exact} for the current filters and search
  let totalFor = "";
  let generation = 0;
  let controller = null;
  let cleanupChips = null;
  let tbody = null;
  let focus = null; // {key, column}: the column picked last, for the table with that key
  const tableKey = () => (cur.table ? `${cur.table.schema}.${cur.table.name}` : "");
  let resetNote = false; // the quiet "back to page 1" note of a refresh is on screen
  const idOf = () => cur.source?.id;

  // ---- state and address

  function sync() {
    router.replace({source: idOf(), table: cur.table, sort: cur.sort, filters: cur.filters, search: cur.search, limit: cur.limit});
  }

  function resetPaging() {
    cur.cursor = null;
    cur.cursorStack = [];
  }

  function apiFilters() {
    const out = [];
    for (const [column, text] of cur.filters) {
      const f = parseFilter(column, text, metaCols.get(column)?.type || "");
      if (f) out.push(f);
    }
    return out;
  }

  const filtered = () => apiFilters().length > 0 || cur.search !== "";

  function setFilter(column, text) {
    const rest = cur.filters.filter(([c]) => c !== column);
    cur.filters = text.trim() === "" ? rest : [...rest, [column, text]];
    cur.filters.sort((a, b) => cols.indexOf(a[0]) - cols.indexOf(b[0]));
  }

  const changed = debounce(() => { resetPaging(); sync(); loadPage(); }, 300);

  search.addEventListener("input", () => { cur.search = search.value.slice(0, 200); changed(); });

  function clearFilters() {
    cur.filters = [];
    cur.search = "";
    search.value = "";
    resetPaging();
    sync();
    renderHead();
    loadPage();
  }

  // ---- sorting

  function sortBy(column, add) {
    const at = cur.sort.findIndex((s) => s.column === column);
    const now = at >= 0 ? cur.sort[at].direction : null;
    const nextDir = now === null ? "asc" : now === "asc" ? "desc" : null; // asc -> desc -> off
    if (add) {
      if (at >= 0) {
        if (nextDir) cur.sort[at] = {column, direction: nextDir};
        else cur.sort.splice(at, 1);
      } else if (cur.sort.length < MAX_SORT) cur.sort.push({column, direction: "asc"});
    } else cur.sort = nextDir ? [{column, direction: nextDir}] : [];
    resetPaging();
    sync();
    renderHead();
    loadPage();
  }

  // ---- table and page loading

  async function load() {
    const mine = ++generation;
    controller?.abort();
    controller = new AbortController();
    meta = null; page = null; cols = []; total = null; totalFor = ""; headKey = ""; tbody = null;
    cur.selected = null;
    resetPaging();
    ctx.clearNotice();
    ctx.setMeta("");
    scroll.replaceChildren();
    cleanupChips?.();
    cleanupChips = null;
    chipHost.hidden = true;
    search.value = cur.search;
    size.value = String(cur.limit);
    updatePager();
    ctx.busy(true);
    try {
      meta = await api.get(`/api/s/${idOf()}/table`, {schema: cur.table.schema, name: cur.table.name}, {signal: controller.signal});
    } catch (e) {
      if (mine === generation) { ctx.busy(false); fail(e, RETRIES); }
      return;
    }
    if (mine !== generation) return;
    metaCols = new Map(meta.columns.map((c) => [c.name, c]));
    const visible = new Set(meta.columns.filter((c) => !c.hidden).map((c) => c.name));
    cur.sort = cur.sort.filter((s) => visible.has(s.column));
    cur.filters = cur.filters.filter(([c]) => visible.has(c));
    loadPage();
  }

  async function loadPage(attempt = 0) {
    if (!meta) return;
    const mine = ++generation;
    controller?.abort();
    controller = new AbortController();
    ctx.busy(true);
    const body = {table: cur.table, sort: cur.sort, filters: apiFilters(), search: cur.search || null, limit: cur.limit, cursor: cur.cursor};
    let answer;
    try {
      answer = await api.post(`/api/s/${idOf()}/page`, body, {signal: controller.signal});
    } catch (e) {
      if (mine !== generation) return;
      ctx.busy(false);
      return fail(e, attempt);
    }
    if (mine !== generation) return;
    ctx.busy(false);
    ctx.clearNotice();
    ctx.setGone(false);
    resetNote = false;
    page = answer;
    render();
    state.emit("page:loaded", {columns: page.columns, key_columns: page.key_columns, rows: page.rows});
    countRows();
  }

  // The database changed on disk (reload.js): the shown page again, in place, with the same sort, filters, search, cursor
  // stack and selection, and a fresh count. Quiet: no loading bar, no Busy card, no retries. Resolves to
  // "ok", "locked" (busy, too slow or unreachable: the old view stays, the caller tries again), "gone" (the grid's gone
  // state is shown), "reset" (the cursor no longer fits the data: page 1 with a quiet note), "stale" (a newer request
  // took over), "idle" (no table shown) or "error" (the old view stays).
  async function refresh() {
    if (!meta || !page || !cur.table) return "idle";
    const mine = ++generation;
    controller?.abort();
    controller = new AbortController();
    const filters = apiFilters();
    const body = {table: cur.table, sort: cur.sort, filters, search: cur.search || null, limit: cur.limit, cursor: cur.cursor};
    let answer;
    try {
      answer = await api.post(`/api/s/${idOf()}/page`, body, {signal: controller.signal});
    } catch (e) {
      if (mine !== generation || e.name === "AbortError") return "stale";
      ctx.busy(false); // this refresh may have taken over a user's request, whose loading bar it now owns
      const code = e.body?.error;
      if (code === "gone" || code === "unknown_source") { fail(e, RETRIES); return "gone"; }
      if (e.status === 423 || e.status === 504 || e.status === 0) return "locked";
      if (e.status === 400 && cur.cursor) { // an offset cursor (views) is refused once the data changed
        resetPaging();
        sync();
        const again = await refresh();
        if (again === "ok") {
          resetNote = true;
          ctx.notice("", "Back to page 1", "The data changed on disk, so paging starts again from the first page.");
          return "reset";
        }
        return again;
      }
      return "error";
    }
    if (mine !== generation) return "stale";
    ctx.busy(false);
    if (!resetNote) ctx.clearNotice();
    ctx.setGone(false);
    page = answer;
    render();
    state.emit("page:loaded", {columns: page.columns, key_columns: page.key_columns, rows: page.rows});
    const signature = JSON.stringify([cur.table, filters, cur.search]);
    totalFor = signature; // the old count stays on screen until the new one arrives
    api.post(`/api/s/${idOf()}/count`, {table: cur.table, filters, search: cur.search || null})
      .then((c) => { if (totalFor === signature) { total = c; metaText(); } }, () => {});
    if (cur.selected) { // the row panel asks again; a row that is gone says "This row no longer exists."
      const row = page.rows.find((r) => JSON.stringify(keyOf(r)) === JSON.stringify(cur.selected)) ?? null;
      state.emit("row:select", {table: cur.table, key: cur.selected, row, columns: cols, quiet: true}); // quiet: the tab stays
    }
    return "ok";
  }

  function fail(e, attempt) {
    if (e.name === "AbortError") return;
    const info = describeError(e);
    const code = e.body?.error;
    if (code === "gone" || code === "unknown_source") {
      ctx.setGone(true);
      return ctx.notice(info.kind, info.title, e.body?.reason || `${cur.source?.name ?? "The file"} was moved or deleted. The last view stays visible, greyed.`);
    }
    if (e.status === 423) {
      if (attempt >= RETRIES) {
        return ctx.notice("wait", "Busy", "The app that owns this database is still writing.",
          el("button", {class: "btn", type: "button", onclick: () => { ctx.clearNotice(); if (meta) loadPage(); else load(); }}, "Try again"));
      }
      ctx.notice("wait", "Busy", "The app that owns this database is writing. Trying again in 2 s…");
      const g = generation;
      setTimeout(() => { if (g === generation) loadPage(attempt + 1); }, RETRY_MS);
      return;
    }
    if (e.status === 504) {
      const indexed = [...new Set([...(meta?.primary_key || []), ...(meta?.indexes || []).flatMap((i) => i.columns || [])])].filter(Boolean);
      return ctx.notice("wait", "Took too long", "This took longer than 2 s and was stopped. Showing the previous page.",
        indexed.length ? el("code", {class: "hint"}, `Sort by an indexed column: ${indexed.join(", ")}`) : null);
    }
    ctx.notice(info.kind, info.title, info.text);
  }

  async function countRows() {
    const signature = JSON.stringify([cur.table, apiFilters(), cur.search]);
    if (signature === totalFor && total) return metaText();
    totalFor = signature;
    total = null;
    metaText();
    try {
      const c = await api.post(`/api/s/${idOf()}/count`, {table: cur.table, filters: apiFilters(), search: cur.search || null});
      if (totalFor !== signature) return;
      total = c;
    } catch { return; } // a missing count is not worth a message
    metaText();
  }

  function metaText() {
    const parts = [];
    if (total) parts.push(`${formatCount(total.n, total.exact)} ${total.n === 1 && total.exact ? "row" : "rows"}`);
    if (cur.sort.length) parts.push(`sorted by ${cur.sort.map((s) => `${s.column} ${s.direction === "asc" ? "↑" : "↓"}`).join(", ")}`);
    ctx.setMeta(parts.join(" · "));
  }

  // ---- drawing

  function renderHead() {
    cleanupChips?.();
    cleanupChips = null;
    metaText();
    if (!page) return;
    const pk = new Set(meta.primary_key || []);
    const fkCols = new Set((meta.foreign_keys || []).flatMap((f) => f.columns));
    const synthetic = (name) => !metaCols.has(name) && page.key_columns.includes(name); // the rowid the adapter put in front
    const chips = filterMode() === "chips";
    const heads = cols.map((name) => {
      if (synthetic(name)) return el("th", {class: "key"}, el("span", {class: "hbtn fixed", title: "Row id"}, name));
      const at = cur.sort.findIndex((s) => s.column === name);
      const glyph = at < 0 ? "⇅" : `${cur.sort[at].direction === "asc" ? "↑" : "↓"}${cur.sort.length > 1 ? at + 1 : ""}`;
      return el("th", {class: at >= 0 ? "sorted" : "", "aria-sort": at < 0 ? "none" : cur.sort[at].direction === "asc" ? "ascending" : "descending"},
        el("div", {class: "hcell"},
          (pk.has(name) || !!metaCols.get(name)?.pk) && el("span", {class: "k pk"}, "PK"),
          fkCols.has(name) && el("span", {class: "k fk"}, "FK"),
          // The name opens the Column tab; the small box sorts (shift adds a sort).
          el("button", {class: "hname", type: "button", title: `Details of ${name}`, onclick: () => state.emit("column:pick", {table: cur.table, column: name})}, name),
          el("button", {
            class: `sbox${at >= 0 ? " on" : ""}`, type: "button", title: "Sort (shift adds a sort)", "aria-label": `Sort by ${name}`,
            onclick: (e) => sortBy(name, e.shiftKey),
          }, glyph)));
    });
    const filters = cols.map((name) => {
      if (synthetic(name)) return el("th", {});
      const input = el("input", {
        type: "text", "aria-label": `Filter ${name}`, placeholder: "…", autocomplete: "off",
        value: cur.filters.find(([c]) => c === name)?.[1] ?? "",
        oninput: () => { setFilter(name, input.value); changed(); },
      });
      return el("th", {}, input);
    });
    const thead = el("thead", {}, el("tr", {}, heads), !chips && el("tr", {class: "flt"}, filters));
    tbody = el("tbody", {});
    scroll.replaceChildren(el("table", {class: "g"}, thead, tbody));
    fillBody();
    paintFocus();
    chipHost.hidden = !chips;
    chipHost.replaceChildren();
    if (chips) {
      cleanupChips = state.filterUI.chips(chipHost, {
        columns: cols.filter((c) => !synthetic(c)),
        filters: cur.filters,
        onChange: (list) => { cur.filters = list; resetPaging(); sync(); loadPage(); },
      }) || null;
    }
  }

  function message(text, withClear) {
    return el("tr", {class: "msgrow"}, el("td", {class: "msg", colspan: Math.max(cols.length, 1)}, text,
      withClear && el("button", {class: "btn", type: "button", onclick: clearFilters}, "Clear filters")));
  }

  function cell(row, i) {
    const name = cols[i];
    const v = row[i];
    const fk = (meta.foreign_keys || []).find((f) => f.columns[0] === name);
    if (fk) {
      const values = fk.columns.map((c) => row[cols.indexOf(c)]);
      if (values.every((x) => x !== undefined && x !== null)) {
        const pill = el("button", {
          class: "pill", type: "button", title: `Go to ${fk.ref_table.name}`,
          onclick: (e) => { e.stopPropagation(); state.emit("fk:follow", {table: cur.table, fk, values}); },
        }, `${fk.ref_table.name} · ${values.map(valueText).join(", ")}`);
        return el("td", {}, pill);
      }
    }
    if (!metaCols.has(name)) {
      return el("td", {class: "key"}, valueText(v)); // the rowid: muted
    }
    const out = renderCell(v, name);
    return el("td", {class: out.cls}, out.nodes);
  }

  const keyOf = (row) => Object.fromEntries(page.key_columns.map((c) => [c, row[cols.indexOf(c)]]));

  let headKey = "";

  function render() {
    // The headings (and the filter boxes the user may be typing in) are only rebuilt when the columns change.
    const key = `${cur.table.schema}.${cur.table.name}:${JSON.stringify(page.columns)}`;
    if (key !== headKey || !tbody) { headKey = key; cols = page.columns; renderHead(); return updatePager(); }
    fillBody();
    paintFocus();
    updatePager();
  }

  // The picked column (a heading name or a card column): an accent underline on its heading, a faint tint down its cells.
  function paintFocus() {
    const i = focus && focus.key === tableKey() ? cols.indexOf(focus.column) : -1;
    for (const tr of root.querySelectorAll("table.g tr:not(.msgrow):not(.flt)")) {
      [...tr.children].forEach((c, j) => c.classList.toggle("focus", j === i));
    }
  }

  function fillBody() {
    const rows = page.rows;
    if (!rows.length) {
      const text = filtered() ? "No rows match the filters." : `${cur.table.name} has no rows yet.`;
      tbody.replaceChildren(message(text, filtered()));
    } else {
      tbody.replaceChildren(...rows.map((row, index) => {
        const tr = el("tr", {data: {index: String(index)}, onclick: () => select(index)}, cols.map((_, i) => cell(row, i)));
        if (cur.selected && JSON.stringify(keyOf(row)) === JSON.stringify(cur.selected)) tr.className = "sel";
        return tr;
      }));
    }
  }

  function updatePager() {
    const n = page?.rows.length ?? 0;
    const start = cur.cursorStack.length * cur.limit + 1;
    label.textContent = n ? `rows ${formatCount(start)}–${formatCount(start + n - 1)}` : page ? "no rows" : "";
    prev.disabled = cur.cursorStack.length === 0;
    next.disabled = !page?.next_cursor;
  }

  function go(direction) {
    if (direction > 0 && page?.next_cursor) {
      cur.cursorStack = [...cur.cursorStack, cur.cursor];
      cur.cursor = page.next_cursor;
    } else if (direction < 0 && cur.cursorStack.length) {
      cur.cursor = cur.cursorStack[cur.cursorStack.length - 1];
      cur.cursorStack = cur.cursorStack.slice(0, -1);
    } else return;
    scroll.scrollTop = 0;
    loadPage();
  }

  // ---- selection

  function select(index, scrollTo = false) {
    const row = page?.rows[index];
    if (!row) return;
    cur.selected = keyOf(row);
    for (const tr of tbody.children) tr.classList.toggle("sel", tr.dataset.index === String(index));
    if (scrollTo) tbody.children[index]?.scrollIntoView({block: "nearest"});
    state.emit("row:select", {table: cur.table, key: cur.selected, row, columns: cols});
  }

  document.addEventListener("keydown", (e) => {
    if (!root.isConnected || !page?.rows.length || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName || "") || document.querySelector(".pop")) return;
    e.preventDefault();
    const at = [...tbody.children].findIndex((tr) => tr.classList.contains("sel"));
    const to = e.key === "ArrowDown" ? Math.min(at + 1, page.rows.length - 1) : Math.max(at - 1, 0);
    select(at < 0 ? 0 : to, true);
  });

  state.on("table:open", () => { if (cur.table) load(); });
  state.on("view:change", () => renderHead());
  state.on("column:pick", ({table, column}) => { focus = {key: `${table.schema}.${table.name}`, column}; paintFocus(); });

  return {
    root,
    refresh,
    // Drops what is shown, e.g. when the source changes.
    reset() { generation++; controller?.abort(); meta = null; page = null; tbody = null; scroll.replaceChildren(); updatePager(); },
  };
}
