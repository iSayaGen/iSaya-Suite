// Live Preview: the text looks like the read view, and the Markdown signs show only where the cursor is. Everything here is a
// decoration on the Lezer tree: no character of the document is added, changed or moved.
//
// livePreview(live)          the extension. live: {ctx, final, follow}: the read view's ctx for links and images, its last net, and what
//                            a Ctrl click on a link does.
// setLive                    effect: new `live`, when the file list has new facts about the links.
// inlineDecorations(state, ranges)   what the ViewPlugin draws in these ranges. Pure, for the tests.
// blockModel(state)          what the StateField holds.
// belowTable(state, pos)     the place right under the drawn table at pos.
//
// Two parts, because CodeMirror needs to know block widgets before it can lay out a viewport:
//   the StateField holds the tables (a block replacement) and the boxes around code, quotes, callouts and table source (block wrappers).
//   the ViewPlugin marks everything else, and only in the visible ranges.
//
// A line touched by a selection shows its signs. Heights do not depend on that, except for a table, so text does not jump: a fence line
// is as tall as the box's padding, and signs at the start of a line hang in the margin, left of the text.
import {BlockWrapper, Decoration, EditorState, EditorView, IterMode, StateEffect, StateField, ViewPlugin, ensureSyntaxTree, syntaxTree} from "../vendor/isaya-vendor.js";
import {hlParts} from "./highlight.js";
import {CALLOUT, CALLOUT_STYLE, imageHTML, linkFor, parseWiki, renderTable, wikiFor} from "./markdown.js";
import {frontEnd, rowPipes, tablePads, touched} from "./live-model.js";
import {cellPos, snapToCell, tableAt} from "./structure.js";
import {CheckWidget, ImageWidget, PadWidget, TableWidget, TextWidget} from "./live-widgets.js";

const INDENT = 20; // px per list level, as `.md ul` in the read view
const FIRST_BUDGET = 400; // ms of parsing when the editor opens, so tables far down are known before the page is laid out
const BULLETS = ["•", "◦", "▪"]; // what the browser's lists show in the read view
const BOXES = new Set(["Table", "FencedCode", "CodeBlock", "Blockquote"]);
const SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const HIDE = Decoration.replace({});
const SIGN = Decoration.mark({class: "lp-sign"});
const HANG = Decoration.mark({class: "lp-sign lp-hang"});
const LEAD = Decoration.mark({class: "lp-sign lp-lead"});
const TASK = Decoration.mark({class: "lp-sign lp-task"});
const RAW = Decoration.mark({class: "lp-raw"});
const TPIPE = Decoration.mark({class: "lp-tpipe"}); // a | at the edge of a table's source: invisible, but still a caret stop
const TCOL = Decoration.mark({class: "lp-tpipe lp-tcol"}); // an inner |: a faint column line stands in its place
const TAGS = {Emphasis: Decoration.mark({tagName: "em"}), StrongEmphasis: Decoration.mark({tagName: "strong"}), Strikethrough: Decoration.mark({tagName: "del"}),
  InlineCode: Decoration.mark({tagName: "code"})};
const COLOURS = Object.fromEntries(["cm", "st", "kw", "fn", "vr", "nu"].map(name => [name, Decoration.mark({class: name})]));

export const setLive = StateEffect.define();

const linesBetween = (doc, from, to) => {
  const lines = [];
  for (let pos = from; pos <= to;) {
    const line = doc.lineAt(pos);
    lines.push(line);
    pos = line.to + 1;
  }
  return lines;
};

// ---- the StateField

// A callout's first line: {start, sign, title, type}, or null. Follows calloutOf in markdown.js.
function calloutIn(doc, quote) {
  let first = quote.firstChild;
  while (first?.name === "QuoteMark") first = first.nextSibling;
  if (first?.name !== "Paragraph") return null;
  const end = Math.min(doc.lineAt(first.from).to, first.to);
  const m = CALLOUT.exec(doc.sliceString(first.from, end));
  return m && {start: first.from, sign: first.from + m[1].length + 3, title: end - m[2].length, end, type: m[1].toUpperCase()};
}

function buildBlocks(state, live) {
  const {doc} = state;
  const front = frontEnd(doc);
  const tree = syntaxTree(state);
  const deco = [];
  const wrappers = [];
  const head = state.selection.main.head;
  let current = null;
  for (let top = tree.topNode.firstChild; top && !current; top = top.nextSibling) {
    if (top.from > front && top.from <= head && head <= top.to) current = {from: doc.lineAt(top.from).from, to: doc.lineAt(top.to).to, boxed: false};
  }

  // Two wrappers, because CodeMirror counts what lies inside a wrapper, and a margin between two of them would throw its heights off:
  // clicks would land on the wrong line. So the gap around a box is the padding of an outer one.
  const wrap = (node, tagName, className, items, rank) => {
    const from = doc.lineAt(node.from).from;
    const to = doc.lineAt(node.to).to;
    const isCurrent = current?.from === from && current.to === to;
    if (isCurrent) current.boxed = true;
    const outer = {class: "lp-box"};
    if (items) outer.style = `padding-left:${items * INDENT}px`;
    wrappers.push(BlockWrapper.create({tagName: "div", attributes: outer, rank: rank + 1}).range(from, to));
    wrappers.push(BlockWrapper.create({tagName, attributes: {class: isCurrent ? `${className} cur` : className}, rank}).range(from, to));
  };

  const table = (node, items, rank) => {
    const from = doc.lineAt(node.from).from;
    const to = doc.lineAt(node.to).to;
    if (touched(state, from, to)) return wrap(node, "div", "tw", items, rank);
    const render = () => live.final(renderTable(node, doc.sliceString(0, node.to, "\n"), live.ctx));
    const widget = new TableWidget(doc.sliceString(from, to, "\n"), render, live, doc.lineAt(to).number - doc.lineAt(from).number);
    deco.push(Decoration.replace({widget, block: true}).range(from, to));
  };

  const walk = (parent, items, rank) => {
    for (let node = parent.firstChild; node; node = node.nextSibling) {
      if (node.from < front) continue;
      const {name} = node;
      if (name === "BulletList" || name === "OrderedList") walk(node, items, rank);
      else if (name === "ListItem") walk(node, items + 1, rank);
      else if (name === "FencedCode" || name === "CodeBlock") wrap(node, "div", "code", items, rank - 3);
      else if (name === "Table") table(node, items, rank - 3);
      else if (name === "Blockquote") {
        const found = calloutIn(doc, node);
        const style = found && CALLOUT_STYLE[found.type];
        if (found) wrap(node, "div", style ? `call ${style}` : "call", items, rank);
        else wrap(node, "blockquote", "", items, rank);
        walk(node, 0, rank - 3);
      }
    }
  };
  walk(tree.topNode, 0, 90);
  return {deco: Decoration.set(deco, true), wrappers: BlockWrapper.set(wrappers, true), front, current, live, tree};
}

const blocks = StateField.define({
  create: () => { throw new Error("Live Preview needs livePreview(live)."); },
  update(model, tr) {
    let {live} = model;
    for (const e of tr.effects) if (e.is(setLive)) live = e.value;
    if (!tr.docChanged && !tr.selection && live === model.live && syntaxTree(tr.state) === model.tree) return model;
    return buildBlocks(tr.state, live);
  },
  provide: field => [EditorView.decorations.from(field, model => model.deco), EditorView.blockWrappers.from(field, model => model.wrappers)],
});

export const blockModel = state => state.field(blocks);

export function belowTable(state, pos) {
  let end = pos;
  blockModel(state).deco.between(pos, pos, (from, to) => { end = to; });
  return Math.min(end + 1, state.doc.length);
}

// ---- the ViewPlugin

const hrefOf = text => SCHEME.test(text) ? text : /^www\./i.test(text) ? `https://${text}` : text.includes("@") ? `mailto:${text}` : text;

// A link as text the editor can mark: the same class as in the read view, and the same facts in data- attributes. Never an <a>, because a
// browser follows those on its own.
function linkMark({attrs}) {
  const attributes = {class: attrs.class ?? "wl"};
  for (const name of ["data-file", "data-cand", "data-heading", "data-jump"]) if (attrs[name] !== undefined) attributes[name] = attrs[name];
  if (attrs.href && attrs.href !== "#") attributes["data-href"] = attrs.href;
  return Decoration.mark({attributes});
}

const unquote = s => s.startsWith("<") && s.endsWith(">") ? s.slice(1, -1) : s;
const labelKey = s => s.trim().replace(/\s+/g, " ").toLowerCase();

class Inline {
  constructor(state) {
    this.state = state;
    this.doc = state.doc;
    this.model = blockModel(state);
    this.ctx = this.model.live.ctx;
    this.out = [];
    this.lines = new Map();
    this.refs = null;
  }

  line(pos) {
    const {from} = this.doc.lineAt(pos);
    let found = this.lines.get(from);
    if (!found) this.lines.set(from, found = {classes: [], items: 0, quoteTo: 0, mark: null, code: false});
    return found;
  }

  on(pos) {
    const line = this.doc.lineAt(pos);
    return touched(this.state, line.from, line.to);
  }

  // Hidden on lines without the cursor, a dim sign on the others.
  sign(from, to) {
    if (from >= to) return;
    if (this.on(from)) this.out.push(SIGN.range(from, to));
    else this.hide(from, to);
  }

  hide(from, to) {
    for (const line of linesBetween(this.doc, from, to)) {
      const start = Math.max(from, line.from);
      const end = Math.min(to, line.to);
      if (start < end) this.out.push(HIDE.range(start, end));
    }
  }

  mark(deco, from, to) {
    if (from < to) this.out.push(deco.range(from, to));
  }

  // The address of a [reference]: read from the tree when the first one comes up.
  reference(label) {
    if (!this.refs) {
      this.refs = new Map();
      for (let node = syntaxTree(this.state).topNode.firstChild; node; node = node.nextSibling) {
        if (node.name !== "LinkReference") continue;
        const key = node.getChild("LinkLabel");
        const url = node.getChild("URL");
        if (key && url) this.refs.set(labelKey(this.doc.sliceString(key.from + 1, key.to - 1)), unquote(this.doc.sliceString(url.from, url.to)));
      }
    }
    return this.refs.get(labelKey(label));
  }

  // What [text](url) and ![text](url) say: where the label is, and the address, written there or from a [ref]: definition.
  target(node) {
    const marks = node.getChildren("LinkMark");
    if (marks.length < 2) return null;
    const from = marks[0].to;
    const to = marks[1].from;
    const url = node.getChild("URL");
    if (url) return {from, to, url: unquote(this.doc.sliceString(url.from, url.to))};
    const label = node.getChild("LinkLabel");
    const written = label && label.to - label.from > 2 ? this.doc.sliceString(label.from + 1, label.to - 1) : this.doc.sliceString(from, to);
    const ref = this.reference(written);
    return ref === undefined && marks.length < 3 ? null : {from, to, url: ref ?? ""};
  }

  link(ref) {
    const node = ref.node;
    const found = this.target(node);
    if (!found) return;
    const link = linkFor(found.url, this.ctx);
    if (link) this.mark(linkMark(link), found.from, found.to);
    this.sign(node.from, found.from);
    this.sign(found.to, node.to);
  }

  image(ref) {
    const node = ref.node;
    const found = this.target(node);
    if (!found) return false;
    if (this.on(node.from) || this.doc.lineAt(node.from).number !== this.doc.lineAt(node.to).number) {
      this.mark(SIGN, node.from, node.to);
      return false;
    }
    const titleNode = node.getChild("LinkTitle");
    const title = titleNode ? this.doc.sliceString(titleNode.from + 1, titleNode.to - 1) : "";
    const html = imageHTML(this.doc.sliceString(found.from, found.to), found.url, title, this.ctx);
    this.out.push(Decoration.replace({widget: new ImageWidget(html, this.model.live)}).range(node.from, node.to));
    return false;
  }

  wiki(ref) {
    const {from, to} = ref;
    const inner = this.doc.sliceString(from + 2, to - 2);
    const wiki = parseWiki(inner);
    const link = wikiFor(wiki, this.ctx);
    if (!link) return;
    this.mark(linkMark(link), from, to);
    const bar = inner.indexOf("|");
    this.sign(from, bar < 0 || !inner.slice(bar + 1).trim() ? from + 2 : from + 3 + bar);
    this.sign(to - 2, to);
  }

  autolink(ref) {
    const node = ref.node;
    const url = node.name === "URL" ? node : node.getChild("URL");
    if (!url) return;
    const link = linkFor(hrefOf(this.doc.sliceString(url.from, url.to)), this.ctx);
    if (link) this.mark(linkMark(link), url.from, url.to);
    if (node !== url) {
      this.sign(node.from, url.from);
      this.sign(url.to, node.to);
    }
  }

  heading(ref, level) {
    const {classes} = this.line(ref.from);
    classes.push("lp-h", `lp-h${level}`);
    if (BOXES.has(ref.node.prevSibling?.name)) classes.push("lp-after-box"); // the box brings its own padding, which the read view does not add
  }

  headerMark(ref) {
    const parent = ref.node.parent;
    const line = this.doc.lineAt(ref.from);
    if (parent.name.startsWith("Setext")) {
      this.line(ref.from).classes = ["lp-setext"];
      return this.sign(ref.from, ref.to);
    }
    if (ref.from === parent.from) { // the signs in front: with the space after them
      let end = ref.to;
      while (end < line.to && line.text[end - line.from] === " ") end++;
      if (!this.on(ref.from)) return this.hide(line.from, end);
      return this.mark(end < line.to ? HANG : SIGN, line.from, end);
    }
    let start = ref.from; // closing signs: with the space before them
    while (start > line.from && line.text[start - 1 - line.from] === " ") start--;
    this.sign(start, ref.to);
  }

  setext(ref, level) {
    const last = this.doc.lineAt(ref.to).number;
    for (const line of linesBetween(this.doc, ref.from, ref.to)) if (line.number < last) this.line(line.from).classes.push("lp-h", `lp-h${level}`);
  }

  blockLines(ref, name, from, to) {
    for (const line of linesBetween(this.doc, Math.max(ref.from, from), Math.min(ref.to, to))) this.line(line.from).classes.push(name);
  }

  fenced(ref, from, to) {
    const {doc} = this;
    const node = ref.node;
    const first = doc.lineAt(node.from);
    const last = doc.lineAt(node.to);
    const on = touched(this.state, first.from, last.to);
    const marks = node.getChildren("CodeMark");
    const closed = marks.length > 1;
    const info = node.getChild("CodeInfo");
    const lang = info ? doc.sliceString(info.from, info.to).split(/\s/)[0] : "";
    const codeFrom = first.to + 1;
    const codeTo = closed ? last.from - 1 : last.to;
    if (codeTo > codeFrom) {
      for (const part of hlParts(doc.sliceString(codeFrom, codeTo, "\n"), lang)) {
        this.mark(COLOURS[part.cls], Math.max(codeFrom + part.from, from), Math.min(codeFrom + part.to, to));
      }
    }
    for (const line of linesBetween(doc, Math.max(first.from, from), Math.min(last.to, to))) {
      const facts = this.line(line.from);
      const opening = line.number === first.number;
      const fence = opening || closed && line.number === last.number;
      facts.code = true;
      facts.classes.push(fence ? "lp-code lp-fence" : "lp-code");
      if (!closed && line.number === last.number) facts.classes.push("lp-code-end");
      if (!fence) continue;
      const start = (opening ? marks[0] : marks.at(-1)).from;
      if (on) this.mark(SIGN, start, line.to);
      else if (opening && lang) this.out.push(Decoration.replace({widget: new TextWidget("lang", lang)}).range(start, line.to));
      else this.hide(start, line.to);
    }
    return false;
  }

  indented(ref, from, to) {
    const {doc} = this;
    const first = doc.lineAt(ref.from);
    const last = doc.lineAt(ref.to);
    const on = touched(this.state, first.from, last.to);
    for (const line of linesBetween(doc, Math.max(first.from, from), Math.min(last.to, to))) {
      const facts = this.line(line.from);
      facts.code = true;
      facts.classes.push("lp-code");
      if (line.number === first.number) facts.classes.push("lp-code-top");
      if (line.number === last.number) facts.classes.push("lp-code-end");
      if (!on) this.hide(line.from, line.from + Math.min(4, line.text.length - line.text.trimStart().length));
    }
    return false;
  }

  table(ref, from, to) {
    const {doc} = this;
    const first = doc.lineAt(ref.from);
    const last = doc.lineAt(ref.to);
    if (!touched(this.state, first.from, last.to)) return false; // drawn by the StateField
    const rows = linesBetween(doc, first.from, last.to);
    for (const line of rows) {
      if (line.to < from || line.from > to) continue;
      const facts = this.line(line.from);
      facts.code = true;
      facts.classes.push("lp-tsrc");
      if (line.number === first.number) facts.classes.push("lp-tsrc-top");
      if (line.number === last.number) facts.classes.push("lp-tsrc-end");
      if (line.number === first.number + 1) facts.classes.push(this.on(line.from) ? "lp-tsrc-dash lp-tsrc-on" : "lp-tsrc-dash"); // the line of dashes
      for (const {i, outer} of rowPipes(line.text)) {
        const at = line.from + i;
        if (at >= from && at < to) this.out.push((outer ? TPIPE : TCOL).range(at, at + 1));
      }
    }
    for (const {at, pad} of tablePads(rows.map(line => ({from: line.from, text: line.text})))) {
      if (at >= from && at <= to) this.out.push(Decoration.widget({widget: new PadWidget(pad), side: -1}).range(at));
    }
    return false;
  }

  quote(ref) {
    const found = calloutIn(this.doc, ref.node);
    if (!found) return;
    const facts = this.line(found.start);
    if (this.on(found.start)) return facts.classes.push("lp-ct-src");
    facts.classes.push("lp-ct");
    if (found.title < found.end) this.hide(found.start, found.title);
    else this.out.push(Decoration.replace({widget: new TextWidget("lp-ctname", found.type[0] + found.type.slice(1).toLowerCase())}).range(found.start, found.sign));
  }

  task(ref) {
    const line = this.doc.lineAt(ref.from);
    const to = line.text[ref.to - line.from] === " " ? ref.to + 1 : ref.to;
    if (this.on(ref.from)) return this.mark(TASK, ref.from, to);
    const checked = /x/i.test(this.doc.sliceString(ref.from, ref.to));
    this.out.push(Decoration.replace({widget: new CheckWidget(checked)}).range(ref.from, to));
  }

  scan(from, to) {
    let items = 0;
    syntaxTree(this.state).iterate({from, to, mode: IterMode.IgnoreMounts,
      enter: ref => {
        if (ref.to <= this.model.front) return false;
        const {name} = ref;
        if (TAGS[name]) this.mark(TAGS[name], ref.from, ref.to);
        if (name.startsWith("ATXHeading")) return this.heading(ref, name.at(-1));
        if (name.startsWith("SetextHeading")) return this.setext(ref, name.at(-1));
        switch (name) {
          case "HeaderMark": return this.headerMark(ref);
          case "EmphasisMark": case "StrikethroughMark": case "CodeMark": return this.sign(ref.from, ref.to);
          case "Link": return this.link(ref);
          case "Image": return this.image(ref);
          case "WikiLink": return this.wiki(ref);
          case "Autolink": return this.autolink(ref);
          case "URL":
            return ["Link", "Image", "Autolink", "LinkReference"].includes(ref.node.parent.name) ? undefined : this.autolink(ref);
          case "Escape": return this.sign(ref.from, ref.from + 1);
          case "HTMLTag": case "Comment": case "ProcessingInstruction": return this.mark(RAW, ref.from, ref.to);
          case "HTMLBlock": case "CommentBlock": case "ProcessingInstructionBlock":
            this.blockLines(ref, "lp-raw", from, to);
            return false;
          case "LinkReference":
            this.blockLines(ref, "lp-ref", from, to);
            return false;
          case "HorizontalRule":
            this.line(ref.from).classes.push("lp-hr");
            return this.sign(ref.from, ref.to);
          case "FencedCode": return this.fenced(ref, from, to);
          case "CodeBlock": return this.indented(ref, from, to);
          case "Table": return this.table(ref, from, to);
          case "Blockquote": return this.quote(ref);
          case "QuoteMark":
            this.line(ref.from).quoteTo = Math.max(this.line(ref.from).quoteTo, ref.to);
            return undefined;
          case "ListItem":
            items++;
            for (const line of linesBetween(this.doc, Math.max(ref.from, from), Math.min(ref.to, to))) this.line(line.from).items = Math.max(this.line(line.from).items, items);
            return undefined;
          case "ListMark":
            this.line(ref.from).mark = {from: ref.from, to: ref.to, ordered: ref.node.parent.parent.name === "OrderedList", items};
            return undefined;
          case "TaskMarker": return this.task(ref);
          default: return undefined;
        }
      },
      leave: ref => { if (ref.name === "ListItem") items--; },
    });
  }

  // What stands in front of a line's text: quote signs, a list marker, the indentation of a list.
  lead(line, facts) {
    let end = Math.max(facts.mark?.to ?? 0, facts.quoteTo, line.from);
    if (end === line.from && !facts.items) return end;
    if (facts.code) return line.text[end - line.from] === " " && end > line.from ? end + 1 : end;
    while (end < line.to && " \t".includes(line.text[end - line.from])) end++;
    return end;
  }

  marker(facts) {
    const {mark} = facts;
    const text = mark.ordered ? `${parseInt(this.doc.sliceString(mark.from, mark.to), 10)}.` : BULLETS[Math.min(mark.items, BULLETS.length) - 1];
    return new TextWidget("lp-lm", text);
  }

  finishLine(line) {
    const {model} = this;
    if (line.to <= model.front) return this.out.push(Decoration.line({class: "lp-front"}).range(line.from));
    const facts = this.lines.get(line.from) ?? {classes: [], items: 0, quoteTo: 0, mark: null, code: false};
    const classes = [...facts.classes];
    const spec = {};
    const end = this.lead(line, facts);
    if (end > line.from) {
      if (this.on(line.from)) this.out.push((end < line.to ? LEAD : SIGN).range(line.from, end));
      else if (facts.mark) this.out.push(Decoration.replace({widget: this.marker(facts)}).range(line.from, end));
      else this.hide(line.from, end);
    }
    if (facts.items) {
      classes.push("lp-li");
      spec.attributes = {style: `--in:${facts.items * INDENT}px`};
    }
    if (facts.mark) classes.push("lp-item");
    if (!facts.code && !facts.mark && !line.text.slice(end - line.from).trim()) classes.push("lp-gap");
    if (model.current && !model.current.boxed && line.from >= model.current.from && line.to <= model.current.to) {
      classes.push("lp-cur");
      if (line.from === model.current.from) classes.push("lp-cur-top");
      if (line.to === model.current.to) classes.push("lp-cur-end");
    }
    if (classes.length) this.out.push(Decoration.line({...spec, class: classes.join(" ")}).range(line.from));
  }

  finish(ranges) {
    for (const {from, to} of ranges) for (const line of linesBetween(this.doc, from, to)) this.finishLine(line);
    return Decoration.set(this.out, true);
  }
}

export function inlineDecorations(state, ranges) {
  const inline = new Inline(state);
  for (const {from, to} of ranges) inline.scan(from, to);
  return inline.finish(ranges);
}

const inlinePlugin = ViewPlugin.fromClass(class {
  constructor(view) {
    this.decorations = inlineDecorations(view.state, view.visibleRanges);
  }

  update(update) {
    if (update.docChanged || update.viewportChanged || update.selectionSet || blockModel(update.state) !== blockModel(update.startState)) {
      this.decorations = inlineDecorations(update.state, update.view.visibleRanges);
    }
  }
}, {decorations: plugin => plugin.decorations});

// A click on a drawn table puts the cursor in that cell of the source, so + Column knows the column.
function cellClicked(view, row, cell) {
  const line = rowLine(view, row);
  const found = tableAt(view.state, line.from)?.rows.find(r => r.line.number === line.number);
  return found ? cellPos(view.state, found, cell?.cellIndex ?? 0) : line.from;
}

function rowLine(view, row) {
  const first = view.state.doc.lineAt(view.posAtDOM(row.closest(".lp-table")));
  const index = row.closest("thead") ? 0 : row.rowIndex + 1; // the line of dashes has no row
  return view.state.doc.line(Math.min(first.number + index, view.state.doc.lines));
}

const pointer = EditorView.domEventHandlers({
  mousedown(e, view) {
    const link = e.target.closest?.("[data-file], [data-cand], [data-jump], [data-href], a");
    if (link && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      blockModel(view.state).live.follow?.(link);
      return true;
    }
    if (e.target.classList?.contains("lp-table") && e.button === 0) { // the gap under a drawn table is empty space, and must not open the table
      e.preventDefault();
      view.dispatch({selection: {anchor: belowTable(view.state, view.posAtDOM(e.target))}});
      view.focus();
      return true;
    }
    const row = e.target.closest?.(".lp-table tr");
    if (!row || e.button !== 0) return false;
    e.preventDefault();
    view.dispatch({selection: {anchor: cellClicked(view, row, e.target.closest("td, th"))}});
    view.focus();
    return true;
  },
  click(e) {
    if (e.target.closest?.("a")) e.preventDefault(); // a link in a drawn table: only Ctrl click follows it
    return false;
  },
});

// The empty part of a cell in the source is only room for the eye. A click there counts as a click in that cell, so the cursor goes where text
// will be written and shows there. A click on the text keeps its place, and a drag selects as usual. The keyboard is not touched.
const clickInCell = EditorState.transactionFilter.of(tr => {
  const {main, ranges} = tr.newSelection;
  if (!tr.isUserEvent("select.pointer") || tr.docChanged || ranges.length > 1 || !main.empty) return tr;
  const at = snapToCell(tr.startState, main.head);
  return at === main.head ? tr : [tr, {selection: {anchor: at}, sequential: true}];
});

export function livePreview(live) {
  return [
    blocks.init(state => {
      ensureSyntaxTree(state, state.doc.length, FIRST_BUDGET);
      return buildBlocks(state, live);
    }),
    inlinePlugin,
    pointer,
    clickInCell,
  ];
}
