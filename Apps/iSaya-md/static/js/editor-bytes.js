// What the editor may do to a file's bytes (decision 0003). Pure: tests run it in node with real EditorState objects.
//
// A document never holds a line break inside a line: every file is split at CRLF, LF and lone CR, and EditorState.lineSeparator
// is the file's most common ending. Positions therefore count a line break as 1, as Lezer does, while offsets into the file's
// text count CRLF as 2: docPos and textOffset go between the two.
//
// The text sent to the server is not read back from the document. It is the file's own text with the document's changes spliced
// in, so whatever the user did not touch is copied from the original and cannot differ. That is also how a file with mixed line
// endings keeps every line's own ending: no \r ever reaches the document, the DOM or the parser, and an ending only changes
// where the user changed that line break.
//
// openText(text, sep)       the file as the editor holds it: {text, doc, starts, sep, mixed}
// refusal(file)             why this /api/file answer may not be edited, or null
// byteExtensions(base)      the line separator, the base and the filter that keeps inserted line breaks real
// givesBack(state)          the guard: this document gives back the file exactly
// isDirty(state)            something would be written by a save
// textToSave(state)         the text to send, or null when it fails the checks: then nothing may be sent
// baseOf(state)             the current base
// markSent, unmarkSent      effects around a save that is on its way, so typing during a save stays unsaved
// saved(text)               effect: the save went through, this text is the new base
// keptDisk                  effect: the disk holds something else than the base, so even an unchanged document has something to save
// reloadSpec(state, text)   the one transaction that puts this text in the document and makes it the base. Ctrl Z brings back the old text
// docPos(base, offset), textOffset(base, pos)
import {ChangeSet, Compartment, EditorState, StateEffect, StateField, Text, Transaction, isolateHistory} from "../vendor/isaya-vendor.js";

const BREAK = /\r\n|\n|\r/g;
const BREAK_CHAR = /[\r\n]/;

// As files.py names them. A lone CR counts as mixed.
export function eolOf(text) {
  const seen = new Set(text.match(BREAK));
  if (seen.has("\r") || seen.size > 1) return "mixed";
  return seen.has("\r\n") ? "crlf" : seen.has("\n") ? "lf" : "none";
}

function mostCommon(counts) {
  return Object.keys(counts).reduce((best, name) => counts[name] > counts[best] ? name : best);
}

export function openText(text, sep) {
  const lines = [];
  const starts = [0];
  const counts = {"\n": 0, "\r\n": 0, "\r": 0}; // a file without any line break gets LF: there is nothing to follow
  let last = 0;
  for (const m of text.matchAll(BREAK)) {
    lines.push(text.slice(last, m.index));
    last = m.index + m[0].length;
    starts.push(last);
    counts[m[0]]++;
  }
  lines.push(text.slice(last));
  const lineBreak = sep ?? mostCommon(counts);
  return {text, doc: Text.of(lines), starts, sep: lineBreak, mixed: Object.keys(counts).some(name => counts[name] && name !== lineBreak)};
}

export function refusal(file) {
  if (file.readonly) return file.encoding === "other" ? "This file is not valid UTF-8, so it can only be read." : "This file is read-only.";
  if (eolOf(file.text) !== file.eol) return "The line endings of this file could not be read safely.";
  return null;
}

// ---- positions

function lineIndex(base, offset) {
  let low = 0;
  let high = base.starts.length - 1;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (base.starts[mid] <= offset) low = mid;
    else high = mid - 1;
  }
  return low;
}

export function docPos(base, offset) {
  const index = lineIndex(base, offset);
  const line = base.doc.line(index + 1);
  return Math.min(line.from + offset - base.starts[index], line.to);
}

export function textOffset(base, pos) {
  const line = base.doc.lineAt(pos);
  return base.starts[line.number - 1] + pos - line.from;
}

// ---- the base and what happened since

export const markSent = StateEffect.define();
export const unmarkSent = StateEffect.define();
export const saved = StateEffect.define();
export const keptDisk = StateEffect.define();
const reloaded = StateEffect.define();
const separator = new Compartment();

const tracked = StateField.define({
  create: () => { throw new Error("The editor needs byteExtensions(base)."); },
  update(value, tr) {
    let {base, changes, sent, stale} = value;
    if (tr.docChanged) {
      changes = changes.compose(tr.changes);
      sent = sent?.compose(tr.changes) ?? null;
    }
    for (const e of tr.effects) {
      if (e.is(markSent)) sent = ChangeSet.empty(tr.newDoc.length);
      else if (e.is(unmarkSent)) sent = null;
      else if (e.is(keptDisk)) stale = true;
      else if (e.is(saved)) {
        base = {...openText(e.value.text, base.sep), doc: e.value.doc}; // the sent document, so comparing with it stays cheap
        changes = sent ?? ChangeSet.empty(tr.newDoc.length);
        sent = null;
        stale = false;
      } else if (e.is(reloaded)) {
        base = e.value;
        changes = ChangeSet.empty(tr.newDoc.length);
        sent = null;
        stale = false;
      }
    }
    return {base, changes, sent, stale};
  },
});

// Pasted or dropped text comes in as one line when its line breaks are not the file's separator, and it would then go to disk
// with those breaks. So what was inserted is read back as the text it was and split at every kind of break. A CRLF pasted into
// an LF file gets shorter here; the second spec maps the selection through that.
const realLineBreaks = EditorState.transactionFilter.of(tr => {
  if (!tr.docChanged) return tr;
  const fixes = [];
  tr.changes.iterChanges((fromA, toA, fromB, toB, inserted) => {
    for (const lines = inserted.iterLines(); !lines.next().done;) {
      if (!BREAK_CHAR.test(lines.value)) continue;
      fixes.push({from: fromB, to: toB, insert: Text.of(inserted.sliceString(0, inserted.length, tr.startState.lineBreak).split(BREAK))});
      break;
    }
  });
  return fixes.length ? [tr, {changes: fixes, sequential: true}] : tr;
});

export function byteExtensions(base) {
  return [
    separator.of(EditorState.lineSeparator.of(base.sep)),
    tracked.init(() => ({base, changes: ChangeSet.empty(base.doc.length), sent: null, stale: false})),
    realLineBreaks,
  ];
}

export const baseOf = state => state.field(tracked).base;

export function isDirty(state) {
  const {base, stale} = state.field(tracked);
  return stale || !state.doc.eq(base.doc);
}

// ---- back to text

const flat = doc => doc.sliceString(0, doc.length, "\n");
const raw = (base, from, to) => base.text.slice(textOffset(base, from), textOffset(base, to));

function sameEnds(a, b) {
  let head = 0;
  const shorter = Math.min(a.length, b.length);
  while (head < shorter && a[head] === b[head]) head++;
  let tail = 0;
  while (tail < shorter - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
  return {head, tail};
}

// The original text with the changes in it. A change can hold text that came back the same (typed again, or undone): what is
// the same at its two ends stays the original, with its own line endings.
function spliced(base, changes, sep) {
  let out = "";
  let pos = 0;
  changes.iterChanges((fromA, toA, fromB, toB, inserted) => {
    const before = base.doc.sliceString(fromA, toA, "\n");
    const after = inserted.sliceString(0, inserted.length, "\n");
    const {head, tail} = sameEnds(before, after);
    out += raw(base, pos, fromA + head) + after.slice(head, after.length - tail).replaceAll("\n", sep) + raw(base, toA - tail, toA);
    pos = toA;
  });
  return out + raw(base, pos, base.doc.length);
}

// Only the file's own ending, in a file that had only one kind.
const oneEnding = (text, sep) => [...text.matchAll(BREAK)].every(m => m[0] === sep);

export function givesBack(state) {
  const base = baseOf(state);
  if (!base.mixed) return state.sliceDoc() === base.text;
  let out = "";
  let at = 0;
  for (const lines = state.doc.iterLines(); !lines.next().done; at++) {
    const end = at + 1 < base.starts.length ? base.starts[at + 1] : base.text.length;
    const text = base.text.slice(base.starts[at], end);
    if (!text.startsWith(lines.value) || BREAK_CHAR.test(lines.value)) return false;
    out += text;
  }
  return at === base.starts.length && out === base.text;
}

export function textToSave(state) {
  const {base, changes} = state.field(tracked);
  const text = state.doc.eq(base.doc) ? base.text : spliced(base, changes, state.lineBreak);
  if (base.mixed) return text.replace(BREAK, "\n") === flat(state.doc) ? text : null;
  return text === state.sliceDoc() && oneEnding(text, base.sep) ? text : null;
}

export function reloadSpec(state, text) {
  const fresh = openText(text);
  const {head, tail} = sameEnds(flat(state.doc), flat(fresh.doc));
  return {
    changes: {from: head, to: state.doc.length - tail, insert: fresh.doc.slice(head, fresh.doc.length - tail)},
    effects: [reloaded.of(fresh), separator.reconfigure(EditorState.lineSeparator.of(fresh.sep))],
    annotations: [isolateHistory.of("full"), Transaction.userEvent.of("reload")],
  };
}
