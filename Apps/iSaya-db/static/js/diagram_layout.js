// The schema diagram's pure math: card sizes, the ranked layout, the elbow lines, fit and zoom. No DOM here, so the result is the
// same every time for the same schema (no physics, no randomness).
export const HEAD_H = 22; // the card's header band
export const ROWS_TOP = 4; // space between the header and the first column row
export const ROW_H = 16;
export const PAD_B = 6;
export const MIN_W = 150;
export const MAX_W = 300;
export const GAP_X = 90; // between columns of cards (room for lines)
export const GAP_Y = 26;
export const COMPACT_OVER = 30; // more tables than this: a wrapped grid instead of one column per rank
export const FOLD_OVER = 100; // more tables than this: cards start folded
export const MIN_K = 0.2;
export const MAX_K = 2.5;
const CHAR_W = 6.6; // an estimate for the 11 px mono text: the font is bundled, so this is close
const HEAD_CHAR_W = 6.9;
const TYPE_CHAR_W = 6;
const TYPE_MAX = 12;

export const keyOf = (t) => `${t.schema}\u0000${t.name}`;

// Text cut to at most `max` characters, with an ellipsis.
export function clip(text, max) {
  return text.length <= max ? text : `${text.slice(0, Math.max(1, max - 1))}…`;
}

// The names of the columns that count as keys: part of the primary key or of a foreign key.
export function keyColumns(table) {
  const names = new Set(table.columns.filter((c) => c.pk).map((c) => c.name));
  for (const fk of table.foreign_keys) for (const name of fk.columns) names.add(name);
  return names;
}

// The columns a card shows. Folded: key columns only, and how many are left out.
export function visibleColumns(table, folded) {
  if (!folded) return {shown: table.columns, more: 0};
  const keys = keyColumns(table);
  const shown = table.columns.filter((c) => keys.has(c.name));
  return {shown, more: table.columns.length - shown.length};
}

// A card can fold when it has columns beyond its keys.
export const canFold = (table) => visibleColumns(table, true).more > 0;

// The card's width does not depend on folding, so folding never reflows a row of cards.
export function cardWidth(table) {
  let wide = table.name.length * HEAD_CHAR_W + 14 + 22;
  for (const c of table.columns) {
    wide = Math.max(wide, (c.name.length + 2) * CHAR_W + 14 + Math.min(c.type.length, TYPE_MAX) * TYPE_CHAR_W);
  }
  return Math.round(Math.min(MAX_W, Math.max(MIN_W, wide + 20)));
}

// table.link (set by the page for a link table) adds one row for the "LINK · N:M" tag.
export function cardHeight(table, folded) {
  const {shown, more} = visibleColumns(table, folded);
  return HEAD_H + ROWS_TOP + (shown.length + (more ? 1 : 0) + (table.link ? 1 : 0)) * ROW_H + PAD_B;
}

// ---- relation kinds, from the schema only

const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

// The column sets of a table that hold unique values: the primary key and each unique index ({columns[].pk} and unique_sets).
export function uniqueSets(table) {
  const pk = table.columns.filter((c) => c.pk).map((c) => c.name);
  return [...(pk.length ? [pk] : []), ...(table.unique_sets || [])];
}

// The kind of one foreign key of `table`: {one: true when its columns are unique (one-to-one, else many-to-one),
// optional: true when any of its columns may be NULL (the "one" end is then "zero or one")}.
export function relationOf(table, fk) {
  const nullable = new Map(table.columns.map((c) => [c.name, c.nullable !== false]));
  return {
    one: uniqueSets(table).some((set) => sameSet(set, fk.columns)),
    optional: fk.columns.some((c) => nullable.get(c) === true),
  };
}

// A link table: its primary key is exactly the columns of two of its foreign keys. Returns [fkA, fkB] or null.
export function linkOf(table) {
  const pk = table.columns.filter((c) => c.pk).map((c) => c.name);
  if (!pk.length) return null;
  const fks = table.foreign_keys;
  for (let i = 0; i < fks.length; i++) {
    for (let j = i + 1; j < fks.length; j++) {
      if (sameSet([...new Set([...fks[i].columns, ...fks[j].columns])], pk)) return [fks[i], fks[j]];
    }
  }
  return null;
}

// The words at the two ends of a line, as [from, to]: "many"/"one" and "zero or one".
export function endWords(rel) {
  return [rel.one ? "one" : "many", rel.optional ? "zero or one" : "one"];
}

// What a table points to and is pointed at by, for the Table tab. `tables` is the diagram's list.
// Returns {points: [{table, columns, kind}], pointed: [{table, columns, kind, via?}]}; kind is the words ("many → one").
export function neighbours(tables, table) {
  const byKey = new Map(tables.map((t) => [keyOf(t), t]));
  const self = byKey.get(keyOf(table));
  const out = {points: [], pointed: []};
  if (!self) return out;
  for (const fk of self.foreign_keys) {
    const [a, b] = endWords(relationOf(self, fk));
    out.points.push({table: fk.ref_table, columns: fk.columns, kind: `${a} → ${b}`});
  }
  for (const other of tables) {
    for (const fk of other.foreign_keys) {
      if (keyOf(fk.ref_table) !== keyOf(self)) continue;
      out.pointed.push({table: {schema: other.schema, name: other.name}, columns: fk.columns, kind: relationOf(other, fk).one ? "one → one" : "one → many"});
    }
    const link = linkOf(other);
    if (!link || keyOf(other) === keyOf(self)) continue;
    const [fa, fb] = link;
    const mine = keyOf(fa.ref_table) === keyOf(self) ? fb : keyOf(fb.ref_table) === keyOf(self) ? fa : null;
    if (mine) out.pointed.push({table: mine.ref_table, columns: [], kind: "many ↔ many", via: other.name});
  }
  return out;
}

// Referenced tables get the lower rank (the left): rank = 1 + the highest rank among the tables it points to. A loop is cut
// where it is first met, in name order, so the result is stable.
export function ranks(tables) {
  const byKey = new Map(tables.map((t) => [keyOf(t), t]));
  const memo = new Map();
  const visiting = new Set();
  const rank = (t) => {
    const k = keyOf(t);
    if (memo.has(k)) return memo.get(k);
    if (visiting.has(k)) return 0;
    visiting.add(k);
    let r = 0;
    for (const fk of t.foreign_keys) {
      const target = byKey.get(keyOf(fk.ref_table));
      if (target && target !== t) r = Math.max(r, rank(target) + 1);
    }
    visiting.delete(k);
    memo.set(k, r);
    return r;
  };
  for (const t of [...tables].sort(byName)) rank(t);
  return memo;
}

const byName = (a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : a.schema < b.schema ? -1 : a.schema > b.schema ? 1 : 0);

// Where each card goes: Map key -> {x, y}. sizeOf(table) -> {w, h}.
// Up to COMPACT_OVER tables: one column of cards per rank, name order, even gaps. More: the same order (rank, then name)
// wrapped into rows of equal cells.
export function layout(tables, sizeOf) {
  const rank = ranks(tables);
  const order = [...tables].sort((a, b) => rank.get(keyOf(a)) - rank.get(keyOf(b)) || byName(a, b));
  const out = new Map();
  if (tables.length <= COMPACT_OVER) {
    let x = 0;
    for (const r of [...new Set(order.map((t) => rank.get(keyOf(t))))]) {
      let y = 0;
      let wide = 0;
      for (const t of order.filter((u) => rank.get(keyOf(u)) === r)) {
        const {w, h} = sizeOf(t);
        out.set(keyOf(t), {x, y});
        y += h + GAP_Y;
        wide = Math.max(wide, w);
      }
      x += wide + GAP_X;
    }
    return out;
  }
  const sizes = order.map(sizeOf);
  const cellW = Math.max(...sizes.map((s) => s.w));
  const meanH = sizes.reduce((sum, s) => sum + s.h, 0) / sizes.length;
  const gapX = GAP_X * 0.6;
  const gapY = GAP_Y * 1.4;
  const cols = Math.min(order.length, Math.max(3, Math.round(Math.sqrt((order.length * 1.6 * (meanH + gapY)) / (cellW + gapX)))));
  let y = 0;
  for (let i = 0; i < order.length; i += cols) {
    const row = order.slice(i, i + cols);
    row.forEach((t, j) => out.set(keyOf(t), {x: j * (cellW + gapX), y}));
    y += Math.max(...sizes.slice(i, i + cols).map((s) => s.h)) + gapY;
  }
  return out;
}

// A small stable shift per line so lines that share a channel do not lie on top of each other: -8 .. +8.
export function jitter(id) {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) % 9973;
  return ((h % 5) - 2) * 4;
}

// The elbow from a column row of card `a` (edges a.x, a.y, a.w, h) to a row of card `b`; ya, yb are the rows' heights.
// Returns {d, p1, p2, s1, s2}: the path text, its two end points, and for each end the side of the card it sits on
// (-1 left edge: the line runs away to the left, +1 right edge), where the relation ends go.
export function route(a, ya, b, yb, id, self = false) {
  const j = jitter(id);
  const f = (n) => Math.round(n * 10) / 10;
  if (self) {
    const x = a.x + a.w;
    const y2 = Math.abs(ya - yb) < 6 ? ya + 10 : yb;
    const out = x + 18 + Math.abs(j) / 2;
    return {d: `M${f(x)} ${f(ya)}H${f(out)}V${f(y2)}H${f(x)}`, p1: {x, y: ya}, p2: {x, y: y2}, s1: 1, s2: 1};
  }
  let x1;
  let x2;
  let xm;
  let s1 = 1;
  let s2 = 1;
  if (a.x >= b.x + b.w + 10) { // the target lies to the left: leave by the left edge, arrive at its right edge
    x1 = a.x;
    x2 = b.x + b.w;
    xm = x1 - x2 > 44 ? x2 + 22 + j : (x1 + x2) / 2;
    s1 = -1;
  } else if (a.x + a.w <= b.x - 10) { // to the right
    x1 = a.x + a.w;
    x2 = b.x;
    xm = x2 - x1 > 44 ? x2 - 22 + j : (x1 + x2) / 2;
    s2 = -1;
  } else { // they overlap in x (a wrapped grid): both on the right side, out and back
    x1 = a.x + a.w;
    x2 = b.x + b.w;
    xm = Math.max(x1, x2) + 22 + j;
  }
  return {d: `M${f(x1)} ${f(ya)}H${f(xm)}V${f(yb)}H${f(x2)}`, p1: {x: x1, y: ya}, p2: {x: x2, y: yb}, s1, s2};
}

// The box around some rects {x, y, w, h}, or null.
export function bounds(rects) {
  if (!rects.length) return null;
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const r of rects) {
    x0 = Math.min(x0, r.x);
    y0 = Math.min(y0, r.y);
    x1 = Math.max(x1, r.x + r.w);
    y1 = Math.max(y1, r.y + r.h);
  }
  return {x: x0, y: y0, w: x1 - x0, h: y1 - y0};
}

export const clampK = (k) => Math.min(MAX_K, Math.max(MIN_K, k));

// The view {x, y, k} (screen = world * k + x, y) that shows `box` centred in a w by h area.
export function fitView(box, w, h, pad = 40) {
  const k = clampK(Math.min((w - 2 * pad) / Math.max(1, box.w), (h - 2 * pad) / Math.max(1, box.h), 1.25));
  return {x: (w - box.w * k) / 2 - box.x * k, y: (h - box.h * k) / 2 - box.y * k, k};
}

// The view after zooming by `factor` so the world point under the screen point (px, py) stays under it.
export function zoomAt(view, px, py, factor) {
  const k = clampK(view.k * factor);
  const wx = (px - view.x) / view.k;
  const wy = (py - view.y) / view.k;
  return {x: px - wx * k, y: py - wy * k, k};
}
