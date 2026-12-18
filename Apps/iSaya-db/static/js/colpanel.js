// The Column tab of the right panel: what one column is (type, null, default, index, keys) and, loaded lazily, what is in it
// (filled / null / distinct / min / max / avg tiles and the five most common values). Opened by column:pick (a heading name in the
// Rows view, a column in a diagram card).
import {api} from "./api.js";
import {el} from "./dom.js";
import {formatCount, renderCell} from "./format.js";
import {tableMeta} from "./relations.js";

const NUMERIC = /INT|REAL|FLOA|DOUB|NUM|DEC/i;
const BLOB = /BLOB/i;
const STOPPED = "stopped after 2 s";
const EMPTY = "Click a column name, or a column in the diagram.";
const TILES = [["filled", "filled"], ["nulls", "null"], ["distinct", "distinct"], ["min", "min"], ["max", "max"], ["avg", "avg"]];

// A stats value (JSON-encoded like a page's value) as the nodes a cell would show, cut like a cell.
const nodesOf = (v, name) => renderCell(v, name).nodes.filter((n) => n !== null && n !== false && n !== undefined);

// 250123.4567 -> "250 123.46"; other numbers and values as a cell shows them.
function avgNodes(v) {
  const n = typeof v === "number" ? v : v !== null && typeof v === "object" && "$float" in v ? Number(v.$float) : null;
  if (n === null || !Number.isFinite(n)) return nodesOf(v, "");
  const [whole, frac] = (Math.round(n * 100) / 100).toFixed(2).replace(/\.?0+$/, "").split(".");
  return [`${formatCount(Number(whole))}${frac ? `.${frac}` : ""}`];
}

export function install({registerPanel, showPanel, openTable, state}) {
  registerPanel("column", {mount(host, {setMeta, setTitle}) { mount(host, setMeta, setTitle, {showPanel, openTable, state}); }});
}

let unmountPrevious = null;

function mount(host, setMeta, setTitle, {showPanel, openTable, state}) {
  unmountPrevious?.();
  const cur = state.current;
  let generation = 0;
  const listeners = [];
  const listen = (event, fn) => { state.on(event, fn); listeners.push([event, fn]); };
  unmountPrevious = () => { for (const [event, fn] of listeners) state.off(event, fn); };

  function reset() {
    generation++;
    setTitle("");
    setMeta("");
    host.replaceChildren(el("p", {class: "empty"}, EMPTY));
  }

  reset();
  listen("source:open", reset);
  listen("column:pick", ({table, column}) => { showPanel("column"); load(table, column); });

  async function load(table, column) {
    const mine = ++generation;
    setTitle(column);
    setMeta(table.name);
    host.replaceChildren(el("p", {class: "empty"}, "Loading…"));
    let meta;
    try {
      meta = await tableMeta(table);
    } catch {
      if (mine === generation) host.replaceChildren(el("p", {class: "empty"}, "The column could not be loaded."));
      return;
    }
    if (mine !== generation) return;
    const col = meta.columns.find((c) => c.name === column);
    if (!col) {
      host.replaceChildren(el("p", {class: "empty"}, "This column is not in the table any more."));
      return;
    }
    draw(table, meta, col, mine);
  }

  function draw(table, meta, col, mine) {
    const blob = BLOB.test(col.type || "");
    const indexes = meta.indexes.filter((i) => i.columns.includes(col.name)).map((i) => i.name);
    const pk = meta.primary_key.includes(col.name) || !!col.pk;
    const fks = meta.foreign_keys.filter((f) => f.columns.includes(col.name));
    const keys = [
      pk && el("span", {class: "k pk"}, "PK"),
      ...fks.map((f) => {
        const target = f.ref_table;
        const ref = f.ref_columns[f.columns.indexOf(col.name)] ?? f.ref_columns[0];
        return el("button", {
          class: "pill", type: "button", title: `Go to ${target.name}`,
          onclick: () => { state.emit("table:pick", {table: target}); openTable(target); },
        }, `→ ${target.name}.${ref}`);
      }),
    ].filter(Boolean);
    const info = el("dl", {class: "kv"},
      el("dt", {}, "type"), el("dd", {}, col.type || "—"),
      el("dt", {}, "null"), el("dd", {}, col.nullable ? "allowed" : "not null"),
      el("dt", {}, "default"), el("dd", {}, col.default ?? "—"),
      el("dt", {}, "index"), el("dd", {}, indexes.length ? indexes.join(", ") : "none"),
      keys.length ? [el("dt", {}, "key"), el("dd", {class: "keys"}, keys)] : null);

    const tiles = new Map();
    const shown = TILES.filter(([key]) => !(blob && ["min", "max", "avg"].includes(key)) && !(key === "avg" && !NUMERIC.test(col.type || "")));
    const tileBox = el("div", {class: "stats"}, shown.map(([key, label]) => {
      const value = el("b", {title: ""}, "…");
      tiles.set(key, value);
      return el("div", {class: "st"}, value, el("span", {}, label));
    }));
    const top = el("div", {class: "mc"});
    const topSec = el("div", {class: "sec", hidden: true}, "Most common");
    host.replaceChildren(info, el("div", {class: "sec"}, "Values"), tileBox,
      ...(blob ? [el("p", {class: "empty note-line"}, "Values of blob columns are not compared.")] : [topSec, top]),
      el("div", {class: "btns"},
        el("button", {class: "btn", type: "button", onclick: () => filterNotNull(table, col.name)}, "Filter: not null"),
        el("button", {class: "btn", type: "button", onclick: () => sortBy(table, col.name)}, "Sort ↑")));

    api.post(`/api/s/${cur.source.id}/colstats`, {table, column: col.name}).then((st) => {
      if (mine !== generation) return;
      fill(st);
    }).catch(() => {
      if (mine !== generation) return;
      for (const v of tiles.values()) v.textContent = "—";
    });

    function fill(st) {
      for (const [key, value] of tiles) {
        const raw = st[key];
        value.replaceChildren();
        if (raw === null || raw === undefined) {
          value.textContent = "—";
          if (st.stopped.includes(key)) value.title = STOPPED;
        } else if (["filled", "nulls", "distinct"].includes(key)) {
          value.textContent = `${st.exact ? "" : "~"}${formatCount(raw)}`;
        } else {
          value.append(...(key === "avg" ? avgNodes(raw) : nodesOf(raw, "")));
        }
      }
      const rows = st.top || [];
      if (blob || !rows.length) return;
      topSec.hidden = false;
      const most = Math.max(1, rows[0][1]);
      top.replaceChildren(...rows.map(([v, n]) => el("div", {},
        el("span", {class: "tv"}, nodesOf(v, "")), el("span", {class: "tn"}, formatCount(n)),
        el("span", {class: "bar"}, el("i", {style: `width:${Math.max(3, Math.round((n / most) * 100))}%`})))));
    }
  }

  // Both buttons open the table's rows; on the table already shown they keep its other filters and search.
  function sameTable(table) {
    return cur.table && cur.table.schema === table.schema && cur.table.name === table.name;
  }

  function filterNotNull(table, column) {
    const keep = sameTable(table) ? cur.filters.filter(([c]) => c !== column) : [];
    openTable(table, {
      filters: [...keep, [column, "!null"]], sort: sameTable(table) ? cur.sort : [],
      search: sameTable(table) ? cur.search : "", limit: sameTable(table) ? cur.limit : undefined,
    });
  }

  function sortBy(table, column) {
    openTable(table, {
      sort: [{column, direction: "asc"}], filters: sameTable(table) ? cur.filters : [],
      search: sameTable(table) ? cur.search : "", limit: sameTable(table) ? cur.limit : undefined,
    });
  }
}
