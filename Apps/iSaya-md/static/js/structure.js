// The structure of the document, and moving through it. Pure: tests run it in node with real EditorState objects. Nothing here changes the document.
//
// fullTree(state)                the syntax tree, parsed to the end (the view only parses what is in sight)
// blockStarts(state)             where each top-level block starts: front matter is one block, a list or a quote is one block
// prevBlock, nextBlock           commands: cursor to the start of the previous or next block (the own start first, going up)
// scanRow(text)                  the cells of one table row: {lead, trail, cells: [{from, to}]}. Only `\|` is no border: a | in a code span is one, as in the parser and on GitHub
// tableAt(state, pos)            the table around pos: {node, rows: [{kind, from, line, lead, trail, cells}]}, or null. kind: head, delim, row
// inTable(state, pos)            pos lies in a table. Reads only what is parsed, so it is cheap enough for every keystroke
// cellPos(state, row, index)     where the text of a cell of this row starts, after "| ". An empty cell: right after its first space
// columnAt(row, pos)             the column of a place in this row. A border belongs to the cell on its left
// snapToCell(state, pos)         where a click at pos belongs: in a cell's text, the same place; in its empty part, the nearest end of the text
import {EditorSelection, ensureSyntaxTree, syntaxTree} from "../vendor/isaya-vendor.js";
import {frontEnd} from "./live-model.js";

export const fullTree = state => ensureSyntaxTree(state, state.doc.length, 200) ?? syntaxTree(state);

export function blockStarts(state) {
  const front = frontEnd(state.doc);
  const starts = front >= 0 ? [0] : [];
  for (let node = fullTree(state).topNode.firstChild; node; node = node.nextSibling) if (node.from > front) starts.push(node.from);
  return starts;
}

function moveTo(state, dispatch, pos) {
  if (pos !== null && pos !== state.selection.main.head) dispatch(state.update({selection: EditorSelection.cursor(pos), scrollIntoView: true, userEvent: "select"}));
  return true;
}

export function prevBlock({state, dispatch}) {
  const head = state.selection.main.head;
  return moveTo(state, dispatch, blockStarts(state).filter(start => start < head).at(-1) ?? null);
}

export function nextBlock({state, dispatch}) {
  const head = state.selection.main.head;
  return moveTo(state, dispatch, blockStarts(state).find(start => start > head) ?? null);
}

// ---- tables

export function scanRow(text) {
  const borders = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "\\") i++;
    else if (text[i] === "|") borders.push(i);
  }
  const lead = borders.length > 0 && !text.slice(0, borders[0]).trim();
  const trail = borders.length > 0 && !text.slice(borders.at(-1) + 1).trim();
  const cells = [];
  let from = 0;
  for (const border of borders) {
    cells.push({from, to: border});
    from = border + 1;
  }
  cells.push({from, to: text.length});
  if (lead) cells.shift();
  if (trail) cells.pop();
  return {lead, trail, cells};
}

const KINDS = {TableHeader: "head", TableDelimiter: "delim", TableRow: "row"};

function tableNode(tree, pos) {
  for (const side of [-1, 1]) {
    for (let node = tree.resolveInner(pos, side); node; node = node.parent) if (node.name === "Table") return node;
  }
  return null;
}

export function cellPos(state, row, index) {
  const cell = row.cells[Math.min(index, row.cells.length - 1)];
  if (!cell) return row.from;
  const text = state.sliceDoc(row.from + cell.from, row.from + cell.to);
  const space = text.length - text.trimStart().length;
  return row.from + cell.from + (space < text.length ? space : Math.min(1, text.length));
}

export function columnAt(row, pos) {
  const found = row.cells.findIndex(cell => pos - row.from <= cell.to);
  return found < 0 ? row.cells.length - 1 : found;
}

export function snapToCell(state, pos) {
  const table = tableAt(state, pos);
  const number = state.doc.lineAt(pos).number;
  const row = table?.rows.find(r => r.line.number === number);
  if (!row || row.kind === "delim" || !row.cells.length) return pos;
  const index = columnAt(row, pos);
  const cell = row.cells[index];
  const text = state.sliceDoc(row.from + cell.from, row.from + cell.to);
  if (!text.trim()) return cellPos(state, row, index);
  const from = row.from + cell.from + text.length - text.trimStart().length;
  const to = row.from + cell.from + text.trimEnd().length;
  return Math.min(Math.max(pos, from), to);
}

export const inTable = (state, pos) => !!tableNode(syntaxTree(state), pos); // the view keeps the tree parsed around the cursor

export function tableAt(state, pos) {
  const table = tableNode(fullTree(state), pos);
  if (!table) return null;
  const {doc} = state;
  const rows = [];
  for (let child = table.firstChild; child; child = child.nextSibling) {
    const kind = KINDS[child.name];
    if (!kind) continue;
    const line = doc.lineAt(child.from);
    rows.push({kind, from: child.from, line, ...scanRow(doc.sliceString(child.from, line.from + line.text.trimEnd().length))});
  }
  return rows.length ? {node: table, rows} : null;
}
