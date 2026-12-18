// The Markdown renderer for the read view and the editor. Pure functions: no DOM, so tests run in node.
// The parser itself is isaya-core's, the one every iSaya app uses (/core/isaya-blocks.js): split, blocks, the WikiLink rule and
// the callout rule come from there and are passed on here, so a block's number is the same in every app and in every comment.
//
// split(text)            {front, from, line, body}: the YAML block, and where the body starts (the core's; follows frontmatter.py).
// blocks(text)           the top-level blocks of the body in order (the core's): {index, kind, from, to, line, text}.
//                        comment and reference show nothing. Front matter is not a block.
// toHTML(text, ctx)      the body as HTML. Each block has data-block, data-from, data-to; a heading also data-line and data-slug,
//                        a task box data-task: where its [ ] starts in `text`. The boxes are marks; page.js makes the Page's own clickable.
// inlineHTML(text, ctx), tableHTML(text, ctx)                 one piece of source on its own.
// wikiFor(wiki, ctx), CALLOUT, CALLOUT_STYLE   for the editor, which draws the same things from the same rules.
// renderInline(node, text, ctx), renderTable(node, text, ctx)  the same from a node of a tree parsed with this `parser`.
//
// ctx is optional, and without it nothing can do harm:
//   link({kind, target})  {status: "ok", to} | {status: "ambiguous", candidates} | {status: "missing"}. kind: wiki, md, or path (the
//                         text of a code span, trimmed: a mention). An ok path makes <code class="lp" data-file>, except inside a link's label.
//   image(src)            {src} for a route of this app, else {href?}: not shown, with an address to link to.
//   sanitize(html)        raw HTML, cleaned. Without it raw HTML shows as text; DOMPurify needs a DOM, and this module has none.
//
// Safety: every text piece goes through esc() as it is written, so no source text can become markup. The two
// exceptions are named: entities (a fixed pattern, which can only ever be text) and what ctx.sanitize gives back.
// CRLF and lone CR become LF before parsing (the core's openDoc), because Lezer sees only LF as a line end and misses tables otherwise.
import {CALLOUT, CALLOUT_STYLE, WikiLink, blockParser as parser, blocks, calloutOf, lineOf, openDoc, scanDoc, split} from "/core/isaya-blocks.js";
import {hlParts} from "./highlight.js";

export {CALLOUT, CALLOUT_STYLE, WikiLink, blocks, parser, split};

const LINE_BREAK = /\r\n|\n|\r/g;

// ---- [[links]]

const inlineParser = parser.configure({remove: ["Blockquote", "HorizontalRule", "BulletList", "OrderedList", "ATXHeading", "HTMLBlock",
  "LinkReference", "SetextHeading", "FencedCode", "IndentedCode", "Table"]});

// One [[...]] as the server reads it (markdown.py): the name, the heading, and the words to show.
export function parseWiki(inner) {
  const bar = inner.indexOf("|");
  const target = (bar < 0 ? inner : inner.slice(0, bar)).replace(/\\+$/, ""); // in a table the pipe is written \|
  const hash = target.indexOf("#");
  return {name: (hash < 0 ? target : target.slice(0, hash)).trim(), heading: hash < 0 ? "" : target.slice(hash + 1).trim(),
    label: (bar < 0 ? "" : inner.slice(bar + 1).trim()) || target.trim()};
}

// ---- what raw HTML and the renderer may use: the only lists; page-safe.js builds its filters from them

// h1-h6: a README's centred title (decision 0023). Raw headings carry no data-slug, so they stay out of the outline.
export const RAW_TAGS = ["details", "summary", "kbd", "sub", "sup", "br", "img", "a", "p", "div", "span", "table", "thead", "tbody", "tr", "th", "td",
  "h1", "h2", "h3", "h4", "h5", "h6"];
// clear: <br clear="right"> ends a README's floated image, as on GitHub.
export const RAW_ATTRS = ["href", "src", "alt", "title", "align", "width", "height", "clear"];
export const OWN_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote", "pre", "code", "em", "strong", "del", "hr"];
export const OWN_ATTRS = ["class", "target", "rel", "start", "role", "aria-checked", "aria-disabled", "aria-label", "data-block", "data-from", "data-to",
  "data-line", "data-slug", "data-task", "data-jump", "data-file", "data-heading", "data-cand", "data-lang", "loading", "decoding"];
export const OWN_CLASSES = ["blk", "raw", "code", "lang", "cm", "st", "kw", "fn", "vr", "nu", "tw", "call", "tip", "important", "warn", "caution", "ct", "wl", "miss", "chk", "on", "imgoff", "lp"];
const INLINE_RAW = new Set(["a", "br", "img", "kbd", "span", "sub", "sup"]); // a tag in running text; the others start an HTML block
const VOID = new Set(["br", "img"]);

// ---- text

const ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"};
export const esc = s => String(s).replace(/[&<>"']/g, c => ESCAPES[c]);
const attrs = pairs => Object.entries(pairs).map(([k, v]) => ` ${k}="${esc(v)}"`).join("");

const NAMED = {amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: String.fromCharCode(160)};

function decodeEntities(s) {
  return s.replace(/&(?:#(\d{1,7})|#x([\da-f]{1,6})|(\w+));/gi, (all, dec, hex, name) => {
    if (name) return NAMED[name] ?? all;
    const code = dec ? Number(dec) : parseInt(hex, 16);
    return String.fromCodePoint(code > 0 && code <= 0x10ffff ? code : 0xfffd);
  });
}

const decodeUrl = s => decodeEntities(s.replace(/\\([!-/:-@[-`{-~])/g, "$1"));

export function percentDecode(s) {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

// GitHub's rule: lower case, only letters, digits, space, - and _, spaces become -.
export const slug = s => s.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");

// ---- the rules for addresses: an allowlist on the decoded value, for Markdown and raw HTML alike

const INVISIBLE = /[\p{Cc}\p{Cf}\p{Z}]/gu; // browsers skip some of these inside a scheme
const SCHEME = /^[a-z][a-z0-9+.-]*:/i;

// web, mail, heading, md, or null for all else: other schemes, absolute paths, //host, relative files that are not .md.
export function classifyUrl(raw) {
  const decoded = decodeUrl(String(raw)).trim();
  const flat = decoded.replace(INVISIBLE, "");
  if (/^https?:/i.test(flat)) return {type: "web", href: flat};
  if (/^mailto:/i.test(flat)) return {type: "mail", href: flat};
  if (!flat || SCHEME.test(flat) || /^[/\\]/.test(flat)) return null;
  if (flat[0] === "#") return flat.length > 1 ? {type: "heading", heading: percentDecode(decoded.slice(1))} : null;
  const hash = decoded.indexOf("#");
  const target = percentDecode(hash < 0 ? decoded : decoded.slice(0, hash));
  return /\.md$/i.test(target) ? {type: "md", target, heading: hash < 0 ? "" : percentDecode(decoded.slice(hash + 1))} : null;
}

function fileLink(found, heading) {
  const jump = heading ? {"data-heading": slug(heading)} : {};
  if (found?.status === "ok") return {tag: "a", attrs: {class: "wl", href: "#", "data-file": found.to, ...jump}};
  if (found?.status === "ambiguous") return {tag: "a", attrs: {class: "wl", href: "#", "data-cand": found.candidates.join(" "), ...jump}};
  return {tag: "span", attrs: {class: "wl miss"}};
}

// {tag, attrs} for a link in a file, or null: it then shows as plain text.
export function linkFor(raw, ctx = {}) {
  const url = classifyUrl(raw);
  if (url?.type === "web") return {tag: "a", attrs: {href: url.href, target: "_blank", rel: "noopener noreferrer"}};
  if (url?.type === "mail") return {tag: "a", attrs: {href: url.href}};
  if (url?.type === "heading") return {tag: "a", attrs: {href: "#", "data-jump": slug(url.heading)}};
  if (url?.type === "md") return fileLink(ctx.link?.({kind: "md", target: url.target}), url.heading);
  return null;
}

export function wikiFor(wiki, ctx) {
  if (!wiki.name) return wiki.heading ? {tag: "a", attrs: {class: "wl", href: "#", "data-jump": slug(wiki.heading)}} : null;
  return fileLink(ctx.link?.({kind: "wiki", target: wiki.name}), wiki.heading);
}

const wrap = (link, html, title = "") => link ? `<${link.tag}${attrs({...link.attrs, ...(title ? {title} : {})})}>${html}</${link.tag}>` : html;

// What the renderer adds to an image from another server: it waits until it is near, and never holds up the page. Local images get none.
export const remoteImageAttrs = src => src.startsWith("https://") ? {loading: "lazy", decoding: "async"} : {};

// An image that may load, or a small dim line with its words and a link to its address. A remote image held until the reader's click
// (decision 0020) names its host as plain text: badges usually sit inside a link, and a link inside a link breaks apart.
export function imageHTML(alt, url, title, ctx = {}) {
  const found = ctx.image?.(url) ?? {};
  if (found.src) return `<img${attrs({src: found.src, alt, ...(title ? {title} : {}), ...remoteImageAttrs(found.src)})}>`;
  let away = "";
  if (found.held) away = esc(hostOf(found.href));
  else if (found.href) {
    const link = linkFor(found.href);
    if (link) away = wrap(link, esc(hostOf(found.href)), found.href);
  }
  return `<span class="imgoff">${esc(alt || (away ? "" : "Image"))}${alt && away ? " " : ""}${away}</span>`;
}

function hostOf(href) {
  try {
    return new URL(href).host || href;
  } catch {
    return href;
  }
}

// ---- code boxes: highlight.js says what to colour, this writes it as spans

export function hl(code, lang) {
  let out = "";
  let last = 0;
  for (const {from, to, cls} of hlParts(code, lang)) {
    out += `${esc(code.slice(last, from))}<span class="${cls}">${esc(code.slice(from, to))}</span>`;
    last = to;
  }
  return out + esc(code.slice(last));
}

// ---- the renderer

function references(tree, src) {
  const found = new Map();
  tree.iterate({enter(ref) {
    if (ref.name !== "LinkReference") return;
    const label = ref.node.getChild("LinkLabel");
    const url = ref.node.getChild("URL");
    const key = label && labelKey(src.slice(label.from + 1, label.to - 1));
    if (key && url && !found.has(key)) found.set(key, {url: urlText(src, url), title: titleText(src, ref.node.getChild("LinkTitle"))});
    return false;
  }});
  return found;
}

const labelKey = s => s.trim().replace(/\s+/g, " ").toLowerCase();

function urlText(src, node) {
  const raw = src.slice(node.from, node.to);
  return raw.startsWith("<") && raw.endsWith(">") ? raw.slice(1, -1) : raw;
}

const titleText = (src, node) => node ? decodeUrl(src.slice(node.from + 1, node.to - 1)) : "";

function renderer(src, tree, ctx, line = () => null, orig = null) {
  return {src, ctx, line, orig, refs: tree ? references(tree, src) : new Map(), slugs: new Map(), inTable: false, inLink: false};
}

const child = (node, name) => node.getChild(name);
const children = node => {
  const found = [];
  for (let c = node.firstChild; c; c = c.nextSibling) found.push(c);
  return found;
};
const isHeading = node => /^(ATX|Setext)Heading\d$/.test(node.name);

const isMark = name => name.endsWith("Mark") || name === "TaskMarker";

// The inline content of `parent` between two positions. `opened` keeps raw tags balanced inside this one range, so a tag in a
// file can never close an element of the renderer.
function inlineRange(r, parent, from, to) {
  const opened = [];
  let out = "";
  let pos = from;
  for (const c of children(parent)) {
    if (c.from < pos || c.to > to) continue;
    out += esc(r.src.slice(pos, c.from)) + inlineNode(r, c, opened);
    pos = c.to;
  }
  return out + esc(r.src.slice(pos, to)) + opened.reverse().map(tag => `</${tag.out}>`).join("");
}

const inlineAll = (r, node) => inlineRange(r, node, node.from, node.to);

function inlineNode(r, node, opened) {
  const source = r.src.slice(node.from, node.to);
  switch (node.name) {
    case "Emphasis": return `<em>${inlineAll(r, node)}</em>`;
    case "StrongEmphasis": return `<strong>${inlineAll(r, node)}</strong>`;
    case "Strikethrough": return `<del>${inlineAll(r, node)}</del>`;
    case "InlineCode": return codeHTML(r, codeSpan(r, node));
    case "Link": return link(r, node);
    case "Image": return image(r, node);
    case "Autolink": return autolink(r, urlText(r.src, child(node, "URL")));
    case "URL": return autolink(r, source);
    case "WikiLink": return wikiLink(r, source);
    case "HTMLTag": return rawTag(r, source, opened);
    case "Comment": case "ProcessingInstruction": return "";
    case "Entity": return /^&(#\d+|#x[\da-f]+|\w+);$/i.test(source) ? source : esc(source);
    case "Escape": return esc(source.slice(1));
    case "HardBreak": return "<br>\n";
    default: return isMark(node.name) ? "" : esc(source);
  }
}

function codeSpan(r, node) {
  const marks = node.getChildren("CodeMark");
  let code = r.src.slice(marks[0].to, marks.at(-1).from).replace(/\n[ \t>]*/g, " ");
  if (r.inTable) code = code.replace(/\\\|/g, "|");
  return code.startsWith(" ") && code.endsWith(" ") && code.trim() ? code.slice(1, -1) : code;
}

// A code span that names a file the server found (a mention) can be followed, like a link. Not inside a link's label: the link wins.
function codeHTML(r, code) {
  const found = r.inLink ? null : r.ctx.link?.({kind: "path", target: code.trim()});
  const own = found?.status === "ok" && typeof found.to === "string" && found.to ? attrs({class: "lp", "data-file": found.to}) : "";
  return `<code${own}>${esc(code)}</code>`;
}

// What a [label](url) or ![label](url) holds: the label's range, and its address, written there or from a [ref]: definition.
function target(r, node) {
  const marks = node.getChildren("LinkMark");
  const from = marks[0].to;
  const to = marks[1].from;
  const url = child(node, "URL");
  if (url) return {from, to, url: urlText(r.src, url), title: titleText(r.src, child(node, "LinkTitle"))};
  const label = child(node, "LinkLabel");
  const written = label && label.to - label.from > 2 ? r.src.slice(label.from + 1, label.to - 1) : r.src.slice(from, to);
  const ref = r.refs.get(labelKey(written));
  return {from, to, url: ref?.url ?? null, title: ref?.title ?? "", empty: marks.length > 2 && !label};
}

function link(r, node) {
  const found = target(r, node);
  const outer = r.inLink;
  r.inLink = true;
  const label = inlineRange(r, node, found.from, found.to);
  r.inLink = outer;
  if (found.url === null && !found.empty) return `[${label}]${esc(r.src.slice(found.to + 1, node.to))}`; // no such reference: just text in brackets
  return wrap(linkFor(found.url ?? "", r.ctx), label, found.title);
}

function plain(r, node, from = node.from, to = node.to) {
  let out = "";
  let pos = from;
  for (const c of children(node)) {
    if (c.from < pos || c.to > to) continue;
    out += r.src.slice(pos, c.from);
    if (c.name === "Entity") out += decodeEntities(r.src.slice(c.from, c.to));
    else if (c.name === "Escape") out += r.src.slice(c.from + 1, c.to);
    else if (c.name === "InlineCode") out += codeSpan(r, c);
    else if (c.name === "Image" || c.name === "Link") out += plain(r, c, target(r, c).from, target(r, c).to);
    else if (c.name === "WikiLink") out += parseWiki(r.src.slice(c.from + 2, c.to - 2)).label;
    else if (!isMark(c.name) && !c.name.startsWith("HTML") && c.name !== "Comment" && c.name !== "ProcessingInstruction") out += plain(r, c);
    pos = c.to;
  }
  return out + r.src.slice(pos, to);
}

function image(r, node) {
  const found = target(r, node);
  if (found.url === null && !found.empty) return esc(r.src.slice(node.from, node.to)); // no such reference: just text
  return imageHTML(plain(r, node, found.from, found.to), found.url ?? "", found.title, r.ctx);
}

function autolink(r, text) {
  const href = SCHEME.test(text) ? text : /^www\./i.test(text) ? `https://${text}` : text.includes("@") ? `mailto:${text}` : text;
  return wrap(linkFor(href, r.ctx), esc(text));
}

function wikiLink(r, source) {
  const wiki = parseWiki(source.slice(2, -2));
  return wrap(wikiFor(wiki, r.ctx), esc(wiki.label));
}

// A tag in running text arrives alone. It is cleaned on its own, and its closer comes from here, never from the file.
function rawTag(r, source, opened) {
  if (!r.ctx.sanitize) return esc(source);
  const closing = /^<\/\s*([a-z][\w-]*)\s*>$/i.exec(source);
  if (closing) {
    const at = opened.findLastIndex(tag => tag.name === closing[1].toLowerCase());
    return at < 0 ? "" : opened.splice(at).reverse().map(tag => `</${tag.out}>`).join("");
  }
  const name = /^<\s*([a-z][\w-]*)/i.exec(source)?.[1].toLowerCase();
  if (!INLINE_RAW.has(name)) return "";
  const clean = r.ctx.sanitize(source);
  if (VOID.has(name)) return clean;
  const out = /^<([a-z][a-z0-9]*)/.exec(clean)?.[1];
  if (!out || !clean.endsWith(`</${out}>`)) return "";
  opened.push({name, out});
  return clean.slice(0, -`</${out}>`.length);
}

function rawBlock(r, node, tags) {
  const source = between(r, node);
  return r.ctx.sanitize ? `<div class="${tags.cls("raw")}"${tags.data}>${r.ctx.sanitize(source)}</div>` : `<p${tags.only}>${esc(source)}</p>`;
}

// A block's own text, without the signs of the quote or list around it.
function between(r, node) {
  let out = "";
  let pos = node.from;
  for (const c of children(node)) {
    out += r.src.slice(pos, c.from);
    pos = c.to;
  }
  return out + r.src.slice(pos, node.to);
}

function uniqueSlug(r, text) {
  const base = slug(text);
  const seen = r.slugs.get(base) ?? 0;
  r.slugs.set(base, seen + 1);
  return seen ? `${base}-${seen}` : base;
}

function heading(r, node, tags) {
  const level = node.name.at(-1);
  const facts = attrs({"data-line": r.line(node.from), "data-slug": uniqueSlug(r, plain(r, node).trim())});
  return `<h${level}${tags.only}${facts}>${inlineAll(r, node).trim()}</h${level}>`;
}

function codeBox(r, node, tags) {
  const lang = node.name === "FencedCode" ? r.src.slice(child(node, "CodeInfo")?.from ?? 0, child(node, "CodeInfo")?.to ?? 0).split(/\s/)[0] : "";
  const code = node.getChildren("CodeText").map(c => r.src.slice(c.from, c.to)).join("");
  const label = lang ? `<span class="lang">${esc(lang)}</span>` : "";
  return `<div class="${tags.cls("code")}"${tags.data}${lang ? attrs({"data-lang": lang}) : ""}>${label}<pre><code>${hl(code, lang)}</code></pre></div>`;
}

function cellsOf(row) {
  const cells = [];
  let afterBar = false;
  for (const c of children(row)) {
    if (c.name === "TableCell") {
      cells.push(c);
      afterBar = false;
    } else if (c.name === "TableDelimiter") {
      if (afterBar) cells.push(null);
      afterBar = true;
    }
  }
  return cells;
}

function alignments(r, node) {
  const line = child(node, "TableDelimiter");
  if (!line) return [];
  return r.src.slice(line.from, line.to).trim().replace(/^\||\|$/g, "").split("|").map(cell => {
    const spec = cell.trim();
    return spec.startsWith(":") ? (spec.endsWith(":") ? "center" : "left") : spec.endsWith(":") ? "right" : "";
  });
}

function tableRow(r, row, tag, aligns) {
  const cells = cellsOf(row);
  const html = aligns.map((align, i) => {
    const cell = cells[i];
    return `<${tag}${align ? attrs({align}) : ""}>${cell ? inlineAll(r, cell).trim() : ""}</${tag}>`;
  });
  return `<tr>${html.join("")}</tr>`;
}

function table(r, node, tags) {
  const aligns = alignments(r, node);
  r.inTable = true;
  const head = tableRow(r, child(node, "TableHeader"), "th", aligns);
  const rows = node.getChildren("TableRow").map(row => tableRow(r, row, "td", aligns)).join("");
  r.inTable = false;
  return `<div class="${tags.cls("tw")}"${tags.data}><table><thead>${head}</thead>${rows ? `<tbody>${rows}</tbody>` : ""}</table></div>`;
}

const NESTED = {only: "", data: "", cls: name => name};

function nested(r, nodes) {
  return nodes.map(node => block(r, node, NESTED)).join("");
}

function callout(r, node, found, tags) {
  const style = CALLOUT_STYLE[found.type];
  const words = found.type[0] + found.type.slice(1).toLowerCase();
  const title = found.titleFrom < found.lineEnd ? inlineRange(r, found.para, found.titleFrom, found.lineEnd).trim() : esc(words);
  const rest = found.lineEnd < found.para.to ? inlineRange(r, found.para, found.lineEnd + 1, found.para.to).trim() : "";
  const after = children(node).filter(c => c.name !== "QuoteMark" && c.from > found.para.from);
  return `<div class="${tags.cls(`call${style ? ` ${style}` : ""}`)}"${tags.data}><div class="ct">${title}</div>${rest ? `<p>${rest}</p>` : ""}${nested(r, after)}</div>`;
}

function quote(r, node, tags) {
  const found = calloutOf(r.src, node);
  if (found) return callout(r, node, found, tags);
  return `<blockquote${tags.only}>${nested(r, children(node).filter(c => c.name !== "QuoteMark"))}</blockquote>`;
}

// A list is loose when a blank line stands between its items or between the blocks in one item.
function isLoose(r, node) {
  const gap = (a, b) => /\n[ \t>]*\n/.test(r.src.slice(a.to, b.from));
  const items = node.getChildren("ListItem");
  const paired = list => list.some((c, i) => i > 0 && gap(list[i - 1], c));
  return paired(items) || items.some(item => paired(children(item).filter(c => c.name !== "ListMark")));
}

function listItem(r, item, loose) {
  const html = children(item).filter(c => c.name !== "ListMark").map(c => {
    if (c.name === "Task") {
      const marker = child(c, "TaskMarker");
      const done = /x/i.test(r.src.slice(marker.from, marker.to));
      const place = r.orig ? attrs({"data-task": r.orig(marker.from)}) : "";
      return `<span class="chk${done ? " on" : ""}" role="checkbox" aria-checked="${done}" aria-disabled="true" aria-label="Task"${place}></span>${inlineAll(r, c).trim()}`;
    }
    return c.name === "Paragraph" && !loose ? inlineAll(r, c) : block(r, c, NESTED);
  });
  return `<li>${html.join("")}</li>`;
}

function list(r, node, tags) {
  const tag = node.name === "OrderedList" ? "ol" : "ul";
  const start = tag === "ol" ? parseInt(r.src.slice(node.from, node.from + 10), 10) : 1;
  const loose = isLoose(r, node);
  const items = node.getChildren("ListItem").map(item => listItem(r, item, loose)).join("");
  return `<${tag}${tags.only}${Number.isInteger(start) && start !== 1 ? attrs({start}) : ""}>${items}</${tag}>`;
}

function block(r, node, tags) {
  if (isHeading(node)) return heading(r, node, tags);
  switch (node.name) {
    case "Paragraph": return `<p${tags.only}>${inlineAll(r, node).trim()}</p>`;
    case "BulletList": case "OrderedList": return list(r, node, tags);
    case "Blockquote": return quote(r, node, tags);
    case "FencedCode": case "CodeBlock": return codeBox(r, node, tags);
    case "Table": return table(r, node, tags);
    case "HorizontalRule": return `<hr${tags.only}>`;
    case "HTMLBlock": return rawBlock(r, node, tags);
    case "CommentBlock": case "ProcessingInstructionBlock": case "LinkReference": return "";
    default: return `<p${tags.only}>${esc(r.src.slice(node.from, node.to))}</p>`;
  }
}

function blockTags({index, from, to}) {
  const data = attrs({"data-block": index, "data-from": from, "data-to": to});
  return {only: ` class="blk"${data}`, data, cls: name => `${name} blk`};
}

export function toHTML(text, ctx = {}) {
  const doc = openDoc(text);
  const r = renderer(doc.src, doc.tree, ctx, pos => lineOf(doc.starts, doc.orig(pos)), doc.orig);
  return scanDoc(doc).map(({node, block: found}) => block(r, node, blockTags(found))).filter(Boolean).join("\n");
}

// `text` is what the node's positions point into, with LF line ends, as in the editor. Reference definitions are not looked up.
export function renderInline(node, text, ctx = {}) {
  return inlineAll(renderer(text, null, ctx), node);
}

export function renderTable(node, text, ctx = {}) {
  return table(renderer(text, null, ctx), node, NESTED);
}

export function inlineHTML(text, ctx = {}) {
  const src = text.replace(LINE_BREAK, "\n");
  const tree = inlineParser.parse(src);
  const r = renderer(src, tree, ctx);
  return children(tree.topNode).map(node => inlineAll(r, node).trim()).join(" ");
}

export function tableHTML(text, ctx = {}) {
  const src = text.replace(LINE_BREAK, "\n");
  const tree = parser.parse(src);
  const node = children(tree.topNode).find(c => c.name === "Table");
  return node ? table(renderer(src, tree, ctx), node, NESTED) : "";
}
