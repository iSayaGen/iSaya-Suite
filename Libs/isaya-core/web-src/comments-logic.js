// Comments, the logic with no DOM (moved here from iSaya-md's pins-logic.js): how a block is compared, and where a pin is now.
// Tested in tests/js/blocks.test.mjs. Every app that shows comments places them with this, so they sit on the same blocks.
//
// A pin keeps the block as it was when it was pinned (its anchor). Where it is now is worked out from the saved text every time
// and never written back: so an anchor never changes by itself, and a block whose text comes back has its pin back.
// normalise must stay the same as normalise in isaya_core/comments.py: tests/pins-vectors.json holds both to the same answers.
//
// blockRows(text)         the file's blocks with norm and heading (the nearest heading above). Same numbers as data-block.
// withHashes(rows)        the same rows with hash. Async, because the browser's sha256 is.
// resolve(pins, rows)     Map from pin id to {index, how}, how: "exact" or "changed". A pin that is not in it is detached.
// pinList(pins, where)    the Map panel's order, with numbers: [{pin, n, at, how, detached}]. where null: not known yet.
// needsOf(files)          what Pick up's "Needs you" lists: [{id, reason}], with file ids.
// openOf(files)           what Pick up's "Open comments" lists: [{id, open, sent, review}], one per file with such a comment.
import {blocks} from "./blocks.js";

const SPACE = /[ \t\n\r\f\v]+/g; // ASCII only, spelled out: \s means something else in JavaScript and in Python
const SAMPLE = 2000; // comments.SAMPLE
const MAX_HEADING = 200; // comments.MAX_HEADING

// When is a changed block still the same block? All of this must hold, or the pin is detached, which is safe: it stays visible.
// SIMILAR: at least 60 % of the words stand as they were, in the same order. A fixed typo, a changed word or an added sentence stays
// above it; a paragraph with half of it rewritten falls below it. MARGIN: two blocks that are about as close to it are a guess.
// MIN_WORDS: in a block of three words, one word says too little. And always under the same heading, and the same kind of block.
export const SIMILAR = 0.6;
export const MARGIN = 0.1;
export const MIN_WORDS = 4;

export const STATE_WORDS = {open: "open", sent: "sent", done: "done", needs: "needs you", review: "to review"};
const KIND_WORDS = {code: "code box", callout: "callout", table: "table", list: "list", heading: "heading", quote: "quote"};
export const kindWords = kind => KIND_WORDS[kind] ?? "paragraph";

export const normalise = text => text.replace(SPACE, " ").replace(/^ | $/g, "");

const cut = (text, size) => (text.length > size ? [...text].slice(0, size).join("") : text); // Python counts code points

export async function digest(norm) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(norm));
  return [...new Uint8Array(hash)].slice(0, 16).map(b => b.toString(16).padStart(2, "0")).join("");
}

export function blockRows(text) {
  let heading = "";
  return blocks(text).map(block => {
    const norm = normalise(block.text);
    const row = {index: block.index, kind: block.kind, line: block.line, text: block.text, norm, heading};
    if (block.kind === "heading") heading = cut(norm, MAX_HEADING);
    return row;
  });
}

export const withHashes = rows => Promise.all(rows.map(async row => ({...row, hash: await digest(row.norm)})));

// How much of two texts is the same, word by word and in order: 1 is equal, 0 has nothing in common.
export function similarity(a, b) {
  const x = a.split(" ");
  const y = b.split(" ");
  let row = y.map((_, j) => j + 1); // edit distance by words, one row at a time
  x.forEach((word, i) => {
    let corner = i;
    const next = [];
    y.forEach((other, j) => {
      next.push(Math.min(row[j] + 1, (j ? next[j - 1] : i + 1) + 1, corner + (word === other ? 0 : 1)));
      corner = row[j];
    });
    row = next;
  });
  return 1 - row.at(-1) / Math.max(x.length, y.length);
}

// Several equal blocks: the one under the same heading, then the nearest. Rows are in order, so a tie goes to the first.
function nearest(rows, anchor) {
  const under = rows.filter(r => r.heading === anchor.heading);
  return (under.length ? under : rows).reduce((best, r) => (Math.abs(r.index - anchor.pos) < Math.abs(best.index - anchor.pos) ? r : best));
}

function changed(pin, rows, claimed) {
  const {anchor} = pin;
  if (anchor.sample.split(" ").length < MIN_WORDS) return null;
  const scored = rows.filter(r => !claimed.has(r.index) && r.kind === pin.el && r.heading === anchor.heading)
    .map(row => ({row, score: similarity(anchor.sample, cut(row.norm, SAMPLE))}))
    .sort((a, b) => b.score - a.score);
  const [best, next] = scored;
  if (!best || best.score < SIMILAR || (next && best.score - next.score < MARGIN)) return null;
  return best.row;
}

export function resolve(pins, rows) {
  const byHash = new Map();
  for (const row of rows) byHash.set(row.hash, [...(byHash.get(row.hash) ?? []), row]);
  const found = new Map();
  const claimed = new Set(); // a block a pin found word for word is that pin's, and no other pin's changed block
  for (const pin of pins) {
    const same = byHash.get(pin.anchor.hash);
    if (!same) continue;
    const row = nearest(same, pin.anchor);
    found.set(pin.id, {index: row.index, how: "exact"});
    claimed.add(row.index);
  }
  for (const pin of pins) {
    if (found.has(pin.id)) continue;
    const row = changed(pin, rows, claimed);
    if (row) found.set(pin.id, {index: row.index, how: "changed"});
  }
  return found;
}

export function pinList(pins, where) {
  const rows = pins.map(pin => {
    const at = where?.get(pin.id);
    return {pin, at: at?.index ?? null, how: at?.how ?? null, detached: !!where && !at};
  });
  rows.sort((a, b) => (a.at ?? Infinity) - (b.at ?? Infinity) || a.pin.ts - b.pin.ts);
  return rows.map((row, k) => ({...row, n: k + 1}));
}

const UNFINISHED = ["open", "sent", "review"]; // needs-you pins are Needs you; done ones are finished

export function openOf(files) {
  const rows = [];
  for (const [id, list] of files) {
    const row = {id, open: 0, sent: 0, review: 0};
    for (const p of list) if (UNFINISHED.includes(p.state)) row[p.state] += 1;
    if (row.open + row.sent + row.review) rows.push(row);
  }
  return rows;
}

export function needsOf(files) {
  return [...files].flatMap(([id, pins]) => pins.filter(p => p.state === "needs").map(p => ({id, reason: p.reason || p.report || p.anchor.excerpt})));
}
