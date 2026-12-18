// The small pure rules of Live Preview: no DOM, so tests run them in node.
//
// frontEnd(doc)              where the front matter ends, or -1. The same rule as split() in markdown.js.
// touched(state, from, to)   a selection range touches this stretch, ends included: the signs here show.
// rowPipes(text)             the | of one table line, and which are the table's outer edge. Shared by tablePads and the column lines.
// tablePads(rows)            how much room each cell needs so the | of a table line up. Only for the eye: nothing is inserted.
// taskToggle(state, pos)     the one character a click on a task box changes.
export function frontEnd(doc) {
  if (doc.line(1).text.trimEnd() !== "---") return -1;
  for (let n = 2; n <= doc.lines; n++) {
    const line = doc.line(n);
    if (line.text.trimEnd() === "---") return line.to;
  }
  return -1;
}

export const touched = (state, from, to) => state.selection.ranges.some(range => range.from <= to && range.to >= from);

// What may stand in front of a row's first |: space, quote signs, a list marker.
const BEFORE = /^[\s>]*(?:(?:[-*+]|\d+[.)])\s+)?\s*$/;

// The | of one table line, as [{i, outer}] (i: index in `text`). A \| is text in a cell. `outer`: the edge of the table, with nothing but
// space (or a quote or list prefix) in front of it, or nothing but space after it. The one rule for tablePads and the column lines.
export function rowPipes(text) {
  const pipes = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "\\") i++;
    else if (text[i] === "|") pipes.push({i, outer: BEFORE.test(text.slice(0, i)) || !text.slice(i + 1).trim()});
  }
  return pipes;
}

// rows: [{from, text}]. Answers [{at, pad}]: `pad` characters of room in front of the | at `at`. A \| is text in a cell.
export function tablePads(rows) {
  const lines = rows.map(row => {
    let start = 0;
    return rowPipes(row.text).map(({i}) => {
      const cell = {at: row.from + i, length: i - start};
      start = i + 1;
      return cell;
    });
  });
  const widest = [];
  for (const cells of lines) cells.forEach((cell, i) => { widest[i] = Math.max(widest[i] ?? 0, cell.length); });
  return lines.flatMap(cells => cells.map((cell, i) => ({at: cell.at, pad: widest[i] - cell.length}))).filter(cell => cell.pad > 0);
}

export function taskToggle(state, pos) {
  const marker = state.sliceDoc(pos, pos + 3);
  if (!/^\[[ xX]\]$/.test(marker)) return null;
  return {changes: {from: pos + 1, to: pos + 2, insert: marker[1] === " " ? "x" : " "}, userEvent: "input.toggle"};
}
