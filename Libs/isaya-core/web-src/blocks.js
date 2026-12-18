// The one Markdown block parser of the iSaya apps (moved here from iSaya-md's markdown.js). Pure functions: no DOM.
// Built into isaya_core/web/isaya-blocks.js with Lezer itself (entry.js), so every app's page holds one instance of Lezer.
//
// blockParser            Lezer's CommonMark parser with GFM and [[WikiLink]]: what every app parses Markdown with.
// WikiLink               the [[...]] extension, for an editor that builds its own language from the same rules.
// split(text)            {front, from, line, body}: the YAML block, and where the body starts.
// openDoc(text)          {text, src, orig, starts, tree}: the body with LF line ends (src), its tree, and orig(pos) back to `text`.
// scanDoc(doc)           the top-level blocks with their nodes: [{node, block}], block as in blocks().
// blocks(text)           the top-level blocks of the body in order: {index, kind, from, to, line, text}. Offsets are into `text`.
//                        kinds: heading, paragraph, list, quote, callout, code, table, rule, html, comment, reference, other.
// lineStarts(text), lineOf(starts, pos)   1-based line numbers.
// calloutOf(src, node), CALLOUT, CALLOUT_STYLE   a quote that is a [!NOTE] callout.
//
// Lezer's own versions are pinned exactly in package.json: a bump can move block borders, and every comment's block number
// depends on them. CRLF and lone CR become LF before parsing, because Lezer sees only LF as a line end and misses tables otherwise.
import {GFM, parser as commonMark} from "@lezer/markdown";

const LINE_BREAK = /\r\n|\n|\r/g;

function parseWikiLink(cx, next, pos) {
  if (next === 33) return cx.char(pos + 1) === 91 && cx.char(pos + 2) === 91 ? pos + 1 : -1; // ![[x]]: a link after a plain "!"
  if (next !== 91 || cx.char(pos + 1) !== 91) return -1;
  for (let i = pos + 2; i < cx.end; i++) {
    const c = cx.char(i);
    if (c === 10 || c === 91) return -1;
    if (c !== 93) continue;
    if (i === pos + 2 || cx.char(i + 1) !== 93) return -1;
    return cx.addElement(cx.elt("WikiLink", pos, i + 2));
  }
  return -1;
}

export const WikiLink = {defineNodes: ["WikiLink"], parseInline: [{name: "WikiLink", parse: parseWikiLink, before: "Link"}]};
export const blockParser = commonMark.configure([GFM, WikiLink]);

// ---- front matter and offsets

export function lineStarts(text) {
  const starts = [0];
  for (const m of text.matchAll(LINE_BREAK)) starts.push(m.index + m[0].length);
  return starts;
}

export function lineOf(starts, pos) {
  let low = 0;
  let high = starts.length - 1;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (starts[mid] <= pos) low = mid;
    else high = mid - 1;
  }
  return low + 1;
}

export function split(text) {
  const plain = {front: null, from: 0, line: 1, body: text};
  const starts = lineStarts(text);
  const lineAt = n => text.slice(starts[n], n + 1 < starts.length ? starts[n + 1] : text.length);
  if (lineAt(0).trimEnd() !== "---") return plain;
  for (let n = 1; n < starts.length; n++) {
    if (lineAt(n).trimEnd() !== "---") continue;
    const from = n + 1 < starts.length ? starts[n + 1] : text.length;
    return {front: {from: 0, to: from, text: text.slice(0, from)}, from, line: n + 2, body: text.slice(from)};
  }
  return plain;
}

// The body with LF only, and a function from positions there to positions in the full text.
function lfOnly(body, base) {
  const removed = [];
  let shift = 0;
  const src = body.replace(LINE_BREAK, (m, at) => {
    if (m.length === 2) removed.push(at - shift++); // where the LF lands
    return "\n";
  });
  return {src, orig(pos) {
    let low = 0;
    let high = removed.length;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (removed[mid] < pos) low = mid + 1;
      else high = mid;
    }
    return base + pos + low;
  }};
}

export function openDoc(text) {
  const parts = split(text);
  const {src, orig} = lfOnly(parts.body, parts.from);
  return {text, src, orig, starts: lineStarts(text), tree: blockParser.parse(src)};
}

// ---- blocks

export const CALLOUT = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*(.*)$/i;
export const CALLOUT_STYLE = {NOTE: "", TIP: "tip", IMPORTANT: "important", WARNING: "warn", CAUTION: "caution"};
const KINDS = {Paragraph: "paragraph", BulletList: "list", OrderedList: "list", FencedCode: "code", CodeBlock: "code", Table: "table", HorizontalRule: "rule",
  HTMLBlock: "html", CommentBlock: "comment", ProcessingInstructionBlock: "comment", LinkReference: "reference"};

const children = node => {
  const found = [];
  for (let c = node.firstChild; c; c = c.nextSibling) found.push(c);
  return found;
};
const isHeading = node => /^(ATX|Setext)Heading\d$/.test(node.name);

export function calloutOf(src, node) {
  const first = children(node).find(c => c.name !== "QuoteMark");
  if (first?.name !== "Paragraph") return null;
  const end = src.indexOf("\n", first.from);
  const lineEnd = end < 0 || end > first.to ? first.to : end;
  const m = CALLOUT.exec(src.slice(first.from, lineEnd));
  if (!m) return null;
  const type = m[1].toUpperCase();
  return {para: first, type, titleFrom: lineEnd - m[2].length, lineEnd};
}

function kindOf(src, node) {
  if (isHeading(node)) return "heading";
  if (node.name === "Blockquote") return calloutOf(src, node) ? "callout" : "quote";
  return KINDS[node.name] ?? "other";
}

export function scanDoc(doc) {
  return children(doc.tree.topNode).map((node, index) => {
    const from = doc.orig(node.from);
    const to = doc.orig(node.to);
    return {node, block: {index, kind: kindOf(doc.src, node), from, to, line: lineOf(doc.starts, from), text: doc.text.slice(from, to)}};
  });
}

export function blocks(text) {
  return scanDoc(openDoc(text)).map(found => found.block);
}
