// The Row panel (A1): all values of the selected row, long text and blobs below, "referenced by" with lazy counts, Copy JSON.
// A clicked query result row (query:select) shows here too, without keys or relations.
import {api} from "./api.js";
import {el} from "./dom.js";
import {copyText, jsonValue, plain} from "./copy.js";
import {formatCount, humanSize, unixDate, valueText} from "./format.js";
import {eqFilters, eqPairs, tableMeta} from "./relations.js";

const LONG = 120; // characters from which a text goes below the list
const HEX_FIRST = 256; // bytes of a blob shown at first
const PER_LINE = 16;

const isObj = (v) => v !== null && typeof v === "object";
const isBlob = (v) => isObj(v) && "$blob" in v;
const isCutText = (v) => isObj(v) && "$text" in v;
const isLong = (v) => isCutText(v) || (typeof v === "string" && (v.length > LONG || v.includes("\n")));

// "6 140 chars"
const chars = (n) => `${formatCount(n)} chars`;

function hexLines(hex, bytes) {
  const lines = [];
  for (let at = 0; at < bytes; at += PER_LINE) {
    const part = hex.slice(at * 2, Math.min(at + PER_LINE, bytes) * 2).match(/../g) || [];
    lines.push(`${at.toString(16).padStart(4, "0")}  ${part.join(" ")}`);
  }
  return lines.join("\n");
}

export function install({registerPanel, showPanel, openTable, state}) {
  registerPanel("row", {mount(host, {setMeta}) { mountPanel(host, setMeta, openTable, state, showPanel); }});
}

let unmountPrevious = null; // main.js may mount the panel twice; the first one stops listening

function mountPanel(host, setMeta, openTable, state, showPanel) {
  unmountPrevious?.();
  const listeners = [];
  const listen = (event, fn) => { state.on(event, fn); listeners.push([event, fn]); };
  unmountPrevious = () => { for (const [event, fn] of listeners) state.off(event, fn); };
  const cur = state.current;
  let generation = 0;
  let shown = null; // the row on screen: {values: {data-name: value}, pairs: [[json name, value]], query?: true}

  function say(text) {
    host.replaceChildren(el("p", {class: "empty"}, text));
  }

  function reset() {
    generation++;
    shown = null;
    setMeta("");
    say("Select a row to see all its values.");
  }

  reset();
  listen("table:open", reset);
  listen("source:open", reset);

  listen("row:select", async ({table, key, columns, quiet}) => {
    if (quiet && shown?.query) return; // a refresh of the rows tab leaves a query row on screen alone
    const mine = ++generation;
    if (!quiet) showPanel("row"); // a clicked row: the Row tab (a refresh of the shown row leaves the tab alone)
    try {
      const [answer, meta] = await Promise.all([api.post(`/api/s/${cur.source.id}/row`, {table, key}), tableMeta(table).catch(() => null)]);
      if (mine !== generation) return;
      const keyText = Object.entries(key).map(([c, v]) => `${c} ${valueText(v)}`).join(", ");
      setMeta(`${table.name} · ${keyText}`);
      draw(table, meta, answer.row, columns);
    } catch (e) {
      if (mine !== generation) return;
      setMeta("");
      say(e.status === 404 ? "This row no longer exists." : "The row could not be loaded.");
    }
  });

  // A clicked query result row: its values as the query sent them. No table, so no key, marks or "referenced by".
  // Names may repeat (SELECT a.id, b.id), so the values go by position; Copy JSON names a repeat "id (2)".
  listen("query:select", ({columns, row, index}) => {
    generation++;
    showPanel("row");
    setMeta(`Query · row ${formatCount(index + 1)}`);
    const values = {};
    const pairs = [];
    const seen = new Map();
    const list = el("dl", {class: "kv"});
    const blocks = [];
    columns.forEach((name, i) => {
      const v = row[i];
      const n = (seen.get(name) || 0) + 1;
      seen.set(name, n);
      values[i] = v;
      pairs.push([n === 1 ? name : `${name} (${n})`, v]);
      const at = String(i);
      if (isLong(v)) blocks.push(longBlock(at, [], name, v));
      else {
        if (isBlob(v)) blocks.push(blob(at, [], v, name));
        list.append(el("dt", {}, name), el("dd", {data: {name: at}}, value(name, v, null, [], () => undefined)));
      }
    });
    shown = {values, pairs, query: true};
    paint(list, blocks);
  });
  listen("query:result", () => { if (shown?.query) reset(); });

  function paint(list, blocks, refs) {
    list.addEventListener("contextmenu", (e) => copyOf(e, "dd"));
    for (const b of blocks) b.addEventListener("contextmenu", (e) => copyOf(e, ".blk"));
    host.replaceChildren(list, ...blocks, ...(refs ? [refs] : []), el("div", {class: "actions"},
      el("button", {class: "btn", type: "button", onclick: () => copyJson()}, "Copy JSON")));
  }

  function longBlock(at, marks, name, v) {
    const text = isCutText(v) ? v.$text : v;
    const count = isCutText(v) ? `${chars(v.len)}, cut` : chars(text.length);
    return el("div", {class: "blk", data: {name: at}},
      el("div", {class: "meta"}, marks, `${name} · ${count}`),
      el("div", {class: "longtext"}, isCutText(v) ? `${text}…` : text));
  }

  function draw(table, meta, obj, selectColumns) {
    const names = [...selectColumns.filter((c) => c in obj), ...Object.keys(obj).filter((c) => !selectColumns.includes(c))];
    shown = {values: obj, pairs: names.map((n) => [n, obj[n]])};
    const pk = new Set(meta?.primary_key || []);
    const foreign = meta?.foreign_keys || [];
    const fkCols = new Set(foreign.flatMap((f) => f.columns));
    const lead = (name) => foreign.find((f) => f.columns[0] === name);

    const list = el("dl", {class: "kv"});
    const blocks = [];
    for (const name of names) {
      const v = obj[name];
      const marks = [pk.has(name) && el("span", {class: "k pk"}, "PK"), fkCols.has(name) && el("span", {class: "k fk"}, "FK")];
      if (isLong(v)) {
        blocks.push(longBlock(name, marks, name, v));
        continue;
      }
      if (isBlob(v)) blocks.push(blob(name, marks, v));
      list.append(el("dt", {}, marks, name), el("dd", {data: {name}}, value(name, v, obj, foreign, lead)));
    }
    const refs = el("div", {class: "refby"});
    paint(list, blocks, refs);
    drawRefs(refs, meta, obj, table);
  }

  function copyOf(e, selector) {
    const node = e.target.closest?.(selector);
    if (!node || !shown) return;
    e.preventDefault();
    copyText(plain(shown.values[node.dataset.name]));
  }

  function copyJson() {
    if (!shown) return;
    const out = {};
    for (const [name, v] of shown.pairs) out[name] = jsonValue(v);
    copyText(JSON.stringify(out, null, 2));
  }

  function value(name, v, obj, foreign, lead) {
    const fk = lead(name);
    if (fk) {
      const values = fk.columns.map((c) => obj[c]);
      if (values.every((x) => x !== undefined && x !== null)) {
        return el("button", {
          class: "pill", type: "button", title: `Go to ${fk.ref_table.name}`,
          onclick: () => state.emit("fk:follow", {table: cur.table, fk, values}),
        }, `${fk.ref_table.name} · ${values.map(valueText).join(", ")}`);
      }
    }
    if (v === null) return el("span", {class: "null1"}, "NULL");
    if (v === "") return el("span", {class: "tag t-empty"}, "EMPTY");
    if (typeof v === "number") {
      const date = unixDate(name, v);
      return el("span", {class: "num"}, String(v), date && el("span", {class: "meta"}, date));
    }
    if (isObj(v) && ("$int" in v || "$float" in v)) return el("span", {class: "num"}, plain(v));
    if (isBlob(v)) return el("span", {class: "tag t-blob"}, `BLOB ${humanSize(v.$blob)}`);
    return String(v);
  }

  // A blob: the hex of its first bytes, 16 per line with an offset, and "show more" up to what the server sent.
  function blob(name, marks, v, label = name) { // name: the block's data-name; label: the column name shown
    const have = v.hex.length / 2;
    let upTo = Math.min(HEX_FIRST, have);
    const pre = el("pre", {class: "hex"});
    const more = el("button", {class: "btn", type: "button", onclick: () => { upTo = have; paint(); }}, "Show more");
    const note = el("div", {class: "meta"});
    function paint() {
      pre.textContent = hexLines(v.hex, upTo);
      more.hidden = upTo >= have;
      note.textContent = have < v.$blob ? `first ${formatCount(upTo)} of ${formatCount(v.$blob)} bytes` : `${formatCount(upTo)} of ${formatCount(v.$blob)} bytes`;
    }
    paint();
    return el("div", {class: "blk", data: {name}}, el("div", {class: "meta"}, marks, `${label} · hex`), pre, note, more);
  }

  function drawRefs(refs, meta, obj, table) {
    const incoming = meta?.referenced_by || [];
    if (!incoming.length) return refs.remove();
    refs.append(el("div", {class: "meta"}, "REFERENCED BY"));
    for (const ref of incoming) {
      const values = ref.ref_columns.map((c) => obj[c]);
      const count = el("b", {}, "…");
      const line = el("button", {class: "r", type: "button", disabled: true},
        el("span", {class: "rn"}, `${ref.table.name}.${ref.columns.join(", ")}`), count);
      refs.append(line);
      const go = () => openTable(ref.table, {filters: eqPairs(ref.columns, values)});
      if (values.some((x) => x === null || x === undefined)) { settle(line, count, 0, true, go); continue; }
      api.post(`/api/s/${cur.source.id}/count`, {table: ref.table, filters: eqFilters(ref.columns, values), search: null})
        .then((c) => { if (shown?.values === obj) settle(line, count, c.n, c.exact, go); })
        .catch(() => { if (shown?.values === obj) { count.textContent = "?"; line.classList.add("zero"); } });
    }
  }

  function settle(line, count, n, exact, go) {
    if (n === 0) {
      line.classList.add("zero");
      count.textContent = "0";
      return;
    }
    count.textContent = `${formatCount(n, exact)} →`;
    if (!exact) count.classList.add("est");
    line.disabled = false;
    line.onclick = go;
  }
}
