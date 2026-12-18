// Copying: a cell (right-click), a row as JSON (the Row panel), the rows on screen as CSV and all matching rows as CSV (pager).
// Also the small "Copied" note. The pure helpers (plain, jsonValue, csvCell, toCsv) take values as the API sends them.
import {api} from "./api.js";
import {el} from "./dom.js";
import {apiFilters, tableMeta} from "./relations.js";
import {formatCount} from "./format.js";

const FORMULA_START = /^[=+\-@\t\r]/;
const NOTE_MS = 2600;
const CUT_TITLE = "Long text is cut; use Copy all for full text";

// ---- pure helpers

const blobText = (v) => `<blob ${v.$blob} bytes>`;

// A value as plain text for the clipboard: NULL is empty, a blob says its size, a cut text is its head.
export function plain(v) {
  if (v === null || v === undefined) return "";
  if (typeof v === "object") {
    if ("$blob" in v) return blobText(v);
    if ("$text" in v) return v.$text;
    if ("$int" in v) return v.$int;
    if ("$float" in v) return v.$float;
  }
  return String(v);
}

// A value for the JSON of a row: blobs as a size sentence, big integers and special floats as their text.
export function jsonValue(v) {
  if (v === null || v === undefined) return null;
  if (typeof v === "object") return plain(v);
  return v;
}

// One CSV field. Text a spreadsheet would run as a formula (starts with = + - @, tab or CR) gets a leading '.
export function csvCell(v) {
  let text = plain(v);
  if (v !== null && typeof v === "object" && "$text" in v) text += "…";
  if (typeof v === "string" || (v !== null && typeof v === "object" && "$text" in v)) {
    if (FORMULA_START.test(text)) text = `'${text}`;
  }
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

// columns + rows -> CSV text, CRLF after every line.
export function toCsv(columns, rows) {
  const line = (cells) => `${cells.join(",")}\r\n`;
  return line(columns.map((c) => csvCell(c))) + rows.map((r) => line(r.map(csvCell))).join("");
}

// ---- the note

let note = null;
let noteTimer = null;

// kind "bad" shows in rose.
export function showNote(text, kind = "") {
  note?.remove();
  clearTimeout(noteTimer);
  note = el("div", {class: `note${kind ? ` ${kind}` : ""}`, role: "status"}, text);
  document.body.append(note);
  noteTimer = setTimeout(() => { note?.remove(); note = null; }, NOTE_MS);
}

// Puts text on the clipboard and says so. message: what the note says on success.
export async function copyText(text, message = "Copied") {
  try {
    await navigator.clipboard.writeText(text);
    showNote(message);
    return true;
  } catch {
    showNote("Copy failed", "bad");
    return false;
  }
}

// ---- export

async function exportCsv(body) {
  const token = () => document.querySelector('meta[name="isaya-db-token"]').content;
  const send = () => fetch(`/api/s/${body.source}/export`, {
    method: "POST", headers: {"Content-Type": "application/json", "X-Isaya-Db-Token": token()},
    body: JSON.stringify(body.request),
  });
  let response;
  try {
    response = await send();
    if (response.status === 403 && await api.renewToken()) response = await send();
  } catch {
    throw new Error("unreachable");
  }
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return {text: await response.text(), truncated: response.headers.get("X-Isaya-Truncated") === "1"};
}

// ---- install

export function install({state, gridRoot}) {
  const cur = state.current;
  let page = null; // the last page:loaded
  const slot = gridRoot?.querySelector('[data-slot="copy"]');

  const csvButton = el("button", {class: "btn", type: "button", disabled: true, title: CUT_TITLE, onclick: () => copyView()}, "Copy CSV");
  const allButton = el("button", {class: "btn", type: "button", disabled: true, title: "All rows that match, up to 10 000", onclick: () => copyAll()}, "Copy all");
  slot?.append(csvButton, allButton);

  const enable = (on) => { csvButton.disabled = !on; allButton.disabled = !on; };
  state.on("page:loaded", (p) => { page = p; enable(p.rows.length > 0); });
  state.on("table:open", () => { page = null; enable(false); });

  async function copyView() {
    if (!page) return;
    const shown = page; // the answer may change while the table meta loads
    let columns = shown.columns;
    let rows = shown.rows;
    try {
      const names = new Set((await tableMeta(cur.table)).columns.map((c) => c.name));
      const keep = columns.map((c, i) => (names.has(c) || !shown.key_columns.includes(c) ? i : -1)).filter((i) => i >= 0);
      columns = keep.map((i) => columns[i]);
      rows = rows.map((r) => keep.map((i) => r[i]));
    } catch { /* without the meta the leading row id stays in */ }
    await copyText(toCsv(columns, rows));
  }

  async function copyAll() {
    if (!cur.table || !cur.source) return;
    allButton.disabled = true;
    try {
      const meta = await tableMeta(cur.table).catch(() => null);
      const {text, truncated} = await exportCsv({
        source: cur.source.id,
        request: {table: cur.table, sort: cur.sort, filters: apiFilters(cur.filters, meta), search: cur.search || null},
      });
      await copyText(text, truncated ? `Copied the first ${formatCount(10000)} rows` : "Copied");
    } catch {
      showNote("Copy failed", "bad");
    } finally {
      allButton.disabled = !page?.rows.length;
    }
  }

  // Right-click a grid cell: its value as plain text. A cut text is fetched whole first.
  gridRoot?.addEventListener("contextmenu", async (e) => {
    const td = e.target.closest?.("tbody td");
    const tr = td?.parentElement;
    if (!td || !tr || tr.dataset.index === undefined || !page) return;
    const column = page.columns[td.cellIndex];
    const row = page.rows[Number(tr.dataset.index)];
    if (column === undefined || !row) return;
    e.preventDefault();
    let v = row[td.cellIndex];
    if (v !== null && typeof v === "object" && "$text" in v) {
      try {
        const key = Object.fromEntries(page.key_columns.map((c) => [c, row[page.columns.indexOf(c)]]));
        const answer = await api.post(`/api/s/${cur.source.id}/row`, {table: cur.table, key});
        v = answer.row[column] ?? v;
      } catch { /* the head is better than nothing */ }
    }
    await copyText(plain(v));
  });
}
