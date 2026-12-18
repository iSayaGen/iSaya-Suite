// Foreign keys: the cached /table answer, filters for a jump, and the FK click-through (fk:follow opens the referenced table
// filtered to the values and selects its first row).
import {api} from "./api.js";
import {parseFilter} from "./grid.js";
import {state} from "./state.js";
import {valueText} from "./format.js";

const metas = new Map(); // "<source>|<schema>|<name>" -> Promise of the /table answer

// The /table answer of a table (columns, keys, foreign_keys, referenced_by). Cached per source; a failed call is not kept.
export function tableMeta(table) {
  const key = `${state.current.source?.id}|${table.schema}|${table.name}`;
  if (!metas.has(key)) {
    const call = api.get(`/api/s/${state.current.source.id}/table`, {schema: table.schema, name: table.name});
    call.catch(() => metas.delete(key));
    metas.set(key, call);
  }
  return metas.get(key);
}

// state.current.filters ([[column, text]]) -> API filters, as the grid does it. meta gives the column types.
export function apiFilters(filters, meta) {
  const types = new Map((meta?.columns || []).map((c) => [c.name, c.type || ""]));
  const out = [];
  for (const [column, text] of filters) {
    const f = parseFilter(column, text, types.get(column) || "");
    if (f) out.push(f);
  }
  return out;
}

// Typed filters ([column, "=value"]) that make a view show exactly the rows with these values.
export function eqPairs(columns, values) {
  return columns.map((column, i) => [column, `=${valueText(values[i])}`]);
}

// An API filter list for the same, with the values as they are (for /count).
export function eqFilters(columns, values) {
  return columns.map((column, i) => {
    const v = values[i];
    const value = v !== null && typeof v === "object" && ("$int" in v || "$float" in v) ? valueText(v) : v;
    return {column, op: "eq", value};
  });
}

export function install({state: bus, openTable}) {
  let armed = null;
  let timer = null;

  function disarm() {
    armed = null;
    clearTimeout(timer);
  }

  bus.on("fk:follow", ({fk, values}) => {
    disarm();
    armed = {name: fk.ref_table.name, schema: fk.ref_table.schema};
    timer = setTimeout(disarm, 10000);
    openTable(fk.ref_table, {filters: eqPairs(fk.ref_columns, values)});
  });

  // The first page of the target table is on screen: press its first row, so the grid selects it and the Row panel fills.
  bus.on("page:loaded", () => {
    const t = bus.current.table;
    if (!armed || !t || t.name !== armed.name || t.schema !== armed.schema) return;
    disarm();
    document.querySelector('table.g tbody tr[data-index="0"]')?.click();
  });

  bus.on("nav:back", disarm);
  bus.on("source:open", () => { disarm(); metas.clear(); });
}
