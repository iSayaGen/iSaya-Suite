// The editing helpers, pure: no DOM. Each function goes from a state to a transaction spec (`state.update(spec)`), and every spec is ONE
// transaction with a userEvent that starts with "input", cut off from the typing around it in the undo history, so one Ctrl Z takes it back
// and the document is then byte-identical. Inserts only: nothing that is already there is reformatted, realigned or rewritten.
// Multi-line text is built with Text.of(lines), so a CRLF file gets CRLF.
//
// CODE_LANGS, CALLOUTS            the choices of Code ▾ and Callout ▾
// snippet(kind, arg)              {lines, select: [line, from, to] | null, below}: the text of a block insert and the word to select
// blockInsert(state, snip)        a block below the current block, or on an empty line outside any block. Spec, or null
// boldSpec(state)                 {spec} | {note}: ** around each selected range
// linkSpec(state)                 {spec} | {note}: [[file-name]] at the cursor with the name selected, or [[ ]] around the selection
// addRow(state), addColumn(state) tables, by Lezer's table nodes. Spec, or null outside a table
// slashAllowed(state)             the "/" menu may open here
// slashItems(), codeItems(), calloutItems()   menu rows: {id, label, sign, kind, arg}
// menuOpen(items, slash), menuKey(menu, key)  the menu as a plain value: filter, selection and what a key does to it
import {EditorSelection, Text, isolateHistory} from "../vendor/isaya-vendor.js";
import {blockAt} from "./editor.js";
import {frontEnd} from "./live-model.js";
import {columnAt, fullTree, tableAt} from "./structure.js";

export const CODE_LANGS = ["powershell", "python", "bash", "json", "text"];
export const CALLOUTS = [["NOTE", "useful to know"], ["TIP", "a better way"], ["IMPORTANT", "needed to succeed"], ["WARNING", "needs attention now"], ["CAUTION", "risk of a bad outcome"]]; // GitHub's five, so they render there too
export const nice = name => name[0] + name.slice(1).toLowerCase();

const CODE_BODY = {powershell: "# your command", python: "# your code", json: "{ }"};
const BLOCKS = {
  h2: {lines: ["## Heading"], select: [0, 3, 10]},
  h3: {lines: ["### Heading"], select: [0, 4, 11]},
  list: {lines: ["- First item", "- Second item"], select: [0, 2, 12]},
  check: {lines: ["- [ ] First task", "- [ ] Second task"], select: [0, 6, 16]},
  table: {lines: ["| Column | Column | Column |", "|---|---|---|", "|  |  |  |", "|  |  |  |"], select: [0, 2, 8]},
  hr: {lines: ["---"], select: null, below: true},
};

export function snippet(kind, arg) {
  if (kind === "code") {
    const body = CODE_BODY[arg] ?? "...";
    return {lines: ["```" + arg, body, "```"], select: [1, 0, body.length]};
  }
  if (kind === "callout") {
    const words = `Write the ${arg.toLowerCase()} here.`;
    return {lines: [`> [!${arg}]`, `> ${words}`], select: [1, 2, 2 + words.length]};
  }
  return BLOCKS[kind] ?? null;
}

const blank = line => !line.text.trim();
const textOf = string => Text.of(string.split("\n"));
const edit = (state, changes, selection) => state.update({changes, selection, scrollIntoView: true, userEvent: "input.insert", annotations: isolateHistory.of("full")});

// ---- blocks

// Where the new block goes, and the line breaks it needs around it so that exactly one blank line separates it from text above and below.
function place(state) {
  const {doc} = state;
  const head = state.selection.main.head;
  const line = doc.lineAt(head);
  const {end, inside} = blockAt(state, head);
  if (!line.text && !inside) {
    const above = line.number > 1 ? doc.line(line.number - 1) : null;
    const below = line.number < doc.lines ? doc.line(line.number + 1) : null;
    // the last line of a file that ends with a line break is empty: the file keeps ending with one
    return {at: line.from, pre: above && !blank(above) ? "\n" : "", post: below ? !blank(below) : doc.lines > 1, hasBelow: !!below};
  }
  const last = doc.lineAt(end);
  const next = last.number < doc.lines ? doc.line(last.number + 1) : null;
  return {at: end, pre: blank(last) ? "\n" : "\n\n", post: next ? !blank(next) : false, hasBelow: !!next};
}

export function blockInsert(state, snip) {
  if (!snip) return null;
  const {at, pre, post, hasBelow} = place(state);
  const body = snip.lines.join("\n");
  // after a Divider the cursor needs an empty line below it: there is one, or it is made
  const after = post || (snip.below && !hasBelow) ? "\n" : "";
  const insert = pre + body + after;
  const start = at + pre.length;
  let selection;
  if (snip.select) {
    const [row, from, to] = snip.select;
    const lineStart = start + snip.lines.slice(0, row).reduce((sum, text) => sum + text.length + 1, 0);
    selection = EditorSelection.single(lineStart + from, lineStart + to);
  } else selection = EditorSelection.cursor(start + body.length + 1);
  return edit(state, {from: at, insert: textOf(insert)}, selection);
}

// ---- inline

function oneLine(state, ranges) {
  return ranges.every(range => state.doc.lineAt(range.from).number === state.doc.lineAt(range.to).number);
}

// Wraps every non-empty range. The wrapped text stays selected.
function wrap(state, open, close) {
  const ranges = state.selection.ranges.filter(range => !range.empty);
  const changes = [];
  const selected = [];
  let shift = 0;
  for (const range of ranges) {
    changes.push({from: range.from, insert: open}, {from: range.to, insert: close});
    selected.push(EditorSelection.range(range.from + shift + open.length, range.to + shift + open.length));
    shift += open.length + close.length;
  }
  return edit(state, changes, EditorSelection.create(selected, selected.length - 1));
}

export function boldSpec(state) {
  const ranges = state.selection.ranges.filter(range => !range.empty);
  if (!ranges.length) return {note: "Select some words first: Bold wraps them in **…**"};
  if (!oneLine(state, ranges)) return {note: "Select words inside one line"};
  return {spec: wrap(state, "**", "**")};
}

export function linkSpec(state) {
  const ranges = state.selection.ranges.filter(range => !range.empty);
  if (ranges.length) {
    if (!oneLine(state, ranges)) return {note: "Select words inside one line"};
    return {spec: wrap(state, "[[", "]]")};
  }
  const {head} = state.selection.main;
  return {spec: edit(state, {from: head, insert: textOf("[[file-name]]")}, EditorSelection.single(head + 2, head + 11))};
}

// ---- tables

const row = (cells, trail) => `|${"  |".repeat(cells)}${trail}`;

export function addRow(state) {
  const head = state.selection.main.head;
  const table = tableAt(state, head);
  if (!table) return null;
  const header = table.rows.find(r => r.kind === "head");
  const dash = table.rows.find(r => r.kind === "delim") ?? header;
  const number = state.doc.lineAt(head).number;
  const here = table.rows.findLast(r => r.line.number <= number);
  const after = here?.kind === "row" ? here : dash;
  const prefix = state.sliceDoc(after.line.from, after.from);
  const at = after.line.to;
  const text = `\n${prefix}${row(header.cells.length, "")}`;
  return edit(state, {from: at, insert: textOf(text)}, EditorSelection.cursor(at + 1 + prefix.length + 2));
}

// Where one row gets its new cell, right after `column`, and the text that goes there. Only ever adds: what is in the row stays as it is.
function newCell(r, column, word) {
  const last = r.cells.length - 1;
  const closed = word ? ` ${word} |` : "  |";
  if (column < last || (column === last && r.trail)) return {at: r.from + r.cells[column].to + 1, insert: closed};
  const room = "  |".repeat(column - last); // a short row is padded first, or the new cell would land in the wrong column
  const at = r.line.from + r.line.text.trimEnd().length;
  if (r.trail) return {at, insert: room + closed};
  return {at, insert: ` |${room}${word ? ` ${word}` : "  |"}`}; // a row with no trailing | stays that way, where it can
}

export function addColumn(state) {
  const head = state.selection.main.head;
  const table = tableAt(state, head);
  if (!table) return null;
  const header = table.rows.find(r => r.kind === "head");
  const number = state.doc.lineAt(head).number;
  const here = table.rows.findLast(r => r.line.number <= number) ?? header;
  const column = Math.min(columnAt(here, head), header.cells.length - 1);
  const changes = [];
  let selection = null;
  for (const r of table.rows) {
    const {at, insert} = newCell(r, column, r.kind === "head" ? "Column" : r.kind === "delim" ? "---" : "");
    changes.push({from: at, insert: textOf(insert)});
    if (r.kind === "head") selection = EditorSelection.single(at + insert.indexOf("Column"), at + insert.indexOf("Column") + 6); // the header comes first, so nothing before it moves
  }
  return edit(state, changes, selection);
}

// ---- the "/" menu

// Only whitespace before the cursor on its line, one empty selection, and not in code, front matter or a table.
export function slashAllowed(state) {
  if (state.selection.ranges.length !== 1 || !state.selection.main.empty) return false;
  const head = state.selection.main.head;
  const line = state.doc.lineAt(head);
  if (state.sliceDoc(line.from, head).trim()) return false;
  if (head <= frontEnd(state.doc)) return false;
  const tree = fullTree(state);
  for (const side of [-1, 1]) {
    for (let node = tree.resolveInner(head, side); node; node = node.parent) {
      if (node.name === "FencedCode" || node.name === "CodeBlock" || node.name === "Table") return false;
    }
  }
  return true;
}

export const slashItems = () => [
  {id: "h2", label: "Heading 2", sign: "##", kind: "h2"},
  {id: "h3", label: "Heading 3", sign: "###", kind: "h3"},
  {id: "list", label: "List", sign: "-", kind: "list"},
  {id: "check", label: "Checklist", sign: "- [ ]", kind: "check"},
  {id: "link", label: "Link", sign: "[[ ]]", kind: "link"},
  {id: "table", label: "Table", sign: "| |", kind: "table"},
  ...CODE_LANGS.map(lang => ({id: `code:${lang}`, label: `Code · ${lang}`, sign: "```", kind: "code", arg: lang})),
  ...CALLOUTS.map(([name]) => ({id: `callout:${name}`, label: `Callout · ${nice(name)}`, sign: `> [!${name}]`, kind: "callout", arg: name})),
  {id: "hr", label: "Divider", sign: "---", kind: "hr"},
];

export const codeItems = () => CODE_LANGS.map(lang => ({id: `code:${lang}`, label: lang, sign: "```" + lang, kind: "code", arg: lang}));
export const calloutItems = () => CALLOUTS.map(([name, meaning]) => ({id: `callout:${name}`, label: `${nice(name)} · ${meaning}`, sign: `> [!${name}]`, kind: "callout", arg: name}));

// The menu is a plain value. Nothing goes into the document while it is open: the filter lives here, and a close hands back what was typed.
//   menu     {base, filter, items, sel, slash}
//   key      {key, ctrl, alt} with ctrl and alt already false for AltGr
// menuKey answers {menu, run?: item, close?: text}: `close` is what to put into the document as text ("" for a menu that was not typed).
export function menuOpen(base, slash) {
  return {base, filter: "", items: base, sel: 0, slash};
}

const matches = (base, filter) => base.filter(item => `${item.label} ${item.id}`.toLowerCase().includes(filter.toLowerCase()));
const typed = menu => menu.slash ? `/${menu.filter}` : "";

export function menuKey(menu, {key, ctrl = false, alt = false}) {
  if (key === "Shift" || key === "Control" || key === "Alt" || key === "AltGraph" || key === "Meta" || key === "CapsLock") return {menu};
  if (key === "Escape") return {menu, close: typed(menu)};
  if (ctrl || alt) return {menu, close: typed(menu), pass: true};
  if (key === "Backspace") {
    if (!menu.filter) return {menu, close: ""};
    const filter = menu.filter.slice(0, -1);
    return {menu: {...menu, filter, items: matches(menu.base, filter), sel: 0}};
  }
  if (key === "ArrowDown" || key === "ArrowUp") {
    const n = menu.items.length;
    return {menu: n ? {...menu, sel: (menu.sel + (key === "ArrowDown" ? 1 : -1) + n) % n} : menu};
  }
  if (key === "Enter") return menu.items.length ? {menu, run: menu.items[menu.sel]} : {menu, close: typed(menu)};
  if (key.length === 1) {
    const filter = menu.filter + key;
    return {menu: {...menu, filter, items: matches(menu.base, filter), sel: 0}};
  }
  return {menu, close: typed(menu), pass: true}; // Tab, Home, an arrow sideways...: the menu ends, the key goes on
}

// What a close puts into the document: the typed text at the place the menu was opened. A spec, or null for nothing.
export function typedSpec(state, at, text) {
  if (!text) return null;
  const pos = Math.min(at, state.doc.length);
  return edit(state, {from: pos, insert: textOf(text)}, EditorSelection.cursor(pos + text.length));
}
