// The Table tab of the right panel: one table's columns, what it points to and what points at it (with the kind of each link),
// its indexes, and two buttons. Opened by table:pick (the table list, a diagram card, a line in this tab).
import {api} from "./api.js";
import {copyText, showNote} from "./copy.js";
import {loadSchema} from "./diagram.js";
import {neighbours} from "./diagram_layout.js";
import {el} from "./dom.js";
import {formatCount} from "./format.js";
import {tableMeta} from "./relations.js";

const COLUMNS_SHOWN = 8;
const EMPTY = "Click a table in the list or the diagram.";

export function install({registerPanel, showPanel, openTable, state}) {
  registerPanel("table", {mount(host, {setMeta, setTitle}) { mount(host, setMeta, setTitle, {showPanel, openTable, state}); }});
}

let unmountPrevious = null;

function mount(host, setMeta, setTitle, {showPanel, openTable, state}) {
  unmountPrevious?.();
  const cur = state.current;
  let generation = 0;
  const listeners = [];
  const listen = (event, fn) => { state.on(event, fn); listeners.push([event, fn]); };
  unmountPrevious = () => { for (const [event, fn] of listeners) state.off(event, fn); };

  const say = (text) => host.replaceChildren(el("p", {class: "empty"}, text));

  function reset() {
    generation++;
    setTitle("");
    setMeta("");
    say(EMPTY);
  }

  reset();
  listen("source:open", reset);
  listen("table:pick", ({table}) => { showPanel("table"); load(table); });

  const go = (table) => { state.emit("table:pick", {table}); openTable(table); };
  const label = (t) => (t.schema && t.schema !== "main" ? `${t.schema}.${t.name}` : t.name);

  async function load(table) {
    const mine = ++generation;
    const kind = cur.source.tables.find((t) => t.schema === table.schema && t.name === table.name)?.kind || "table";
    setTitle(label(table));
    setMeta(kind);
    say("Loading…");
    let meta;
    let tables;
    try {
      [meta, tables] = await Promise.all([tableMeta(table), loadSchema(cur.source)]);
    } catch {
      if (mine === generation) say("The table could not be loaded.");
      return;
    }
    if (mine !== generation) return;
    draw(table, kind, meta, tables, mine);
  }

  function draw(table, kind, meta, tables, mine) {
    const pk = new Set(meta.primary_key);
    const fkCols = new Set(meta.foreign_keys.flatMap((f) => f.columns));
    const near = neighbours(tables, table);

    // Columns: PK / FK marks, name, type · not null. Folded to 8 with "+ n more".
    const list = el("div", {class: "tp-cols"});
    const paint = (all) => {
      const shown = all ? meta.columns : meta.columns.slice(0, COLUMNS_SHOWN);
      list.replaceChildren(...shown.map((c) => el("div", {},
        (pk.has(c.name) || !!c.pk) && el("span", {class: "k pk"}, "PK"), fkCols.has(c.name) && el("span", {class: "k fk"}, "FK"),
        el("span", {class: "cn"}, c.name), el("i", {}, `${c.type || "—"}${c.nullable ? "" : " · not null"}`))));
      if (meta.columns.length > shown.length) {
        list.append(el("button", {class: "tp-more", type: "button", onclick: () => paint(true)}, `+ ${meta.columns.length - shown.length} more`));
      }
    };
    paint(false);

    const line = (item) => el("button", {class: "tp-line", type: "button", title: `Open ${item.table.name}`, onclick: () => go(item.table)},
      el("span", {class: "tn"}, label(item.table)),
      el("span", {class: "w"}, `${item.kind}${item.via ? ` · via ${item.via}` : ""}${item.columns.length ? ` · ${item.columns.join(", ")}` : ""}`),
      el("b", {}, "→"));
    const section = (title, items) => items.length ? [el("div", {class: "sec"}, title), ...items.map(line)] : [];

    const indexes = meta.indexes.length
      ? [el("div", {class: "sec"}, `Indexes · ${meta.indexes.length}`),
        el("div", {class: "tp-cols"}, meta.indexes.map((i) => el("div", {},
          el("span", {class: "cn"}, i.name), el("i", {}, `${i.unique ? "unique · " : ""}${i.columns.map((c) => c ?? "expr").join(", ")}`))))]
      : [];

    host.replaceChildren(
      el("div", {class: "sec"}, `Columns · ${meta.columns.length}`), list,
      ...section("Points to", near.points),
      ...section("Pointed at by", near.pointed),
      ...indexes,
      el("div", {class: "btns"},
        el("button", {class: "btn", type: "button", onclick: () => openTable(table)}, "Open rows ›"),
        el("button", {class: "btn", type: "button", onclick: () => copyCreate(table)}, "Copy CREATE")));

    // The row count in the heading line: "table · 858 rows" (~ when estimated).
    api.post(`/api/s/${cur.source.id}/count`, {table}).then((c) => {
      if (mine === generation) setMeta(`${kind} · ${formatCount(c.n, c.exact)} ${c.n === 1 && c.exact ? "row" : "rows"}`);
    }).catch(() => {});
  }

  async function copyCreate(table) {
    try {
      const {sql} = await api.get(`/api/s/${cur.source.id}/ddl`, {schema: table.schema, name: table.name});
      if (sql) await copyText(sql, "Copied CREATE");
      else showNote("No CREATE statement", "bad");
    } catch {
      showNote("Could not read the CREATE statement", "bad");
    }
  }
}
