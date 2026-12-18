// What Live Preview hides and draws, from real EditorState objects: the signs show only where the cursor is, and nothing here touches the text.
import assert from "node:assert/strict";
import {test} from "node:test";

import {EditorState, ensureSyntaxTree} from "../../static/vendor/isaya-vendor.js";
import {editorExtensions} from "../../static/js/editor.js";
import {openText, textToSave} from "../../static/js/editor-bytes.js";
import {frontEnd, rowPipes, tablePads, taskToggle} from "../../static/js/live-model.js";
import {belowTable, blockModel, inlineDecorations, setLive} from "../../static/js/live-preview.js";

const LINK = {ctx: {link: ({target}) => target === "here" ? {status: "ok", to: "abc"} : {status: "missing"}, image: src => ({src: `/api/asset?path=${src}`})}, final: html => html};

function open(text, cursor = 0, live = LINK) {
  const base = openText(text);
  const state = EditorState.create({doc: base.doc, selection: {anchor: cursor}, extensions: editorExtensions(base, {live})});
  ensureSyntaxTree(state, state.doc.length, 1000);
  return state;
}

const at = (state, pos) => state.update({selection: {anchor: pos}}).state;

function decorations(state) {
  const found = [];
  inlineDecorations(state, [{from: 0, to: state.doc.length}]).between(0, state.doc.length, (from, to, value) => {
    found.push({from, to, text: state.sliceDoc(from, to), spec: value.spec});
  });
  return found;
}

const hidden = state => decorations(state).filter(d => d.to > d.from && d.spec.widget === undefined && !d.spec.class && !d.spec.tagName && !d.spec.attributes).map(d => d.text);
const signs = state => decorations(state).filter(d => d.spec.class?.includes("lp-sign")).map(d => d.text);
const lineClasses = (state, n) => decorations(state).filter(d => d.from === state.doc.line(n).from && d.from === d.to && d.spec.class).map(d => d.spec.class).join(" ");
const widgets = state => decorations(state).filter(d => d.spec.widget).map(d => d.spec.widget);

test("a heading's signs are hidden away from the cursor, and show on its line", () => {
  const state = open("# Title\n\ntext\n", 10);
  assert.deepEqual(hidden(state), ["# "]);
  assert.match(lineClasses(state, 1), /lp-h1/);
  assert.deepEqual(signs(at(state, 2)), ["# "]);
  assert.deepEqual(hidden(at(state, 2)), []);
});

test("closing signs of a heading go the same way", () => {
  assert.deepEqual(hidden(open("## Title ##\n\ntext\n", 14)), ["## ", " ##"]);
});

test("emphasis, code and strikethrough keep their tag and lose their signs", () => {
  const state = open("**b** *e* ~~s~~ `c`\n\nx\n", 22);
  assert.deepEqual(hidden(state), ["**", "**", "*", "*", "~~", "~~", "`", "`"]);
  const tags = decorations(state).filter(d => d.spec.tagName).map(d => `${d.spec.tagName}:${d.text}`);
  assert.deepEqual(tags, ["strong:**b**", "em:*e*", "del:~~s~~", "code:`c`"]);
});

test("a link shows only its words, and says where it goes", () => {
  const state = open("[words](https://a.example \"T\")\n\nx\n", 33);
  assert.deepEqual(hidden(state), ["[", "](https://a.example \"T\")"]);
  const link = decorations(state).find(d => d.spec.attributes?.["data-href"]);
  assert.equal(link.text, "words");
  assert.equal(link.spec.attributes["data-href"], "https://a.example");
  assert.equal(link.spec.tagName, undefined); // never an <a>: the browser would follow it
});

test("a link to a scheme the read view refuses is plain text, with no address anywhere", () => {
  const state = open("[x](javascript:alert(1))\n\ny\n", 27);
  assert.equal(decorations(state).filter(d => d.spec.attributes).length, 0);
});

test("square brackets without an address stay as they are", () => {
  assert.deepEqual(hidden(open("[not a link]\n\nx\n", 15)), []);
});

test("a reference link finds its address further down", () => {
  const state = open("[a][r]\n\n[r]: https://b.example\n", 8);
  assert.equal(decorations(state).find(d => d.spec.attributes?.["data-href"]).spec.attributes["data-href"], "https://b.example");
  assert.match(lineClasses(state, 3), /lp-ref/);
});

test("[[links]] are styled like the read view, with and without their own words", () => {
  const state = open("[[here]] [[here|named]] [[nowhere]]\n\nx\n", 38);
  assert.deepEqual(hidden(state), ["[[", "]]", "[[here|", "]]", "[[", "]]"]);
  const links = decorations(state).filter(d => d.spec.attributes);
  assert.deepEqual(links.map(d => d.spec.attributes.class), ["wl", "wl", "wl miss"]);
  assert.equal(links[0].spec.attributes["data-file"], "abc");
});

test("a [[link]] with the cursor on its line shows its brackets and stays a link", () => {
  const state = open("[[here]]\n\nx\n", 3);
  assert.deepEqual(signs(state), ["[[", "]]"]);
  assert.equal(decorations(state).find(d => d.spec.attributes).spec.attributes["data-file"], "abc");
});

test("list markers become the read view's, one level deeper for each nesting", () => {
  const state = open("- one\n  - two\n1. three\n\nx\n", 24);
  const marks = widgets(state).filter(w => w.className === "lp-lm").map(w => w.text);
  assert.deepEqual(marks, ["•", "◦", "1."]);
  assert.match(lineClasses(state, 2), /lp-li/);
  assert.equal(decorations(state).find(d => d.from === state.doc.line(2).from && d.from === d.to).spec.attributes.style, "--in:40px");
});

test("on the cursor's line a marker is plain text at the same place", () => {
  const state = open("- one\n\nx\n", 2);
  assert.deepEqual(decorations(state).filter(d => d.spec.class === "lp-sign lp-lead").map(d => d.text), ["- "]);
  assert.deepEqual(widgets(state).filter(w => w.className === "lp-lm"), []);
});

test("task boxes: a checkbox away from the cursor, the text on its line", () => {
  const state = open("- [ ] open\n- [x] done\n\nx\n", 23);
  assert.deepEqual(widgets(state).filter(w => w.on !== undefined).map(w => w.on), [false, true]);
  assert.ok(signs(at(state, 14)).includes("[x] "));
});

test("a click on a task box changes one character, as a normal edit", () => {
  const state = open("- [ ] open\r\n- [x] done\r\n", 0);
  const checked = state.update(taskToggle(state, 2)).state;
  assert.equal(textToSave(checked), "- [x] open\r\n- [x] done\r\n");
  const unchecked = checked.update(taskToggle(checked, 2 + 11)).state;
  assert.equal(textToSave(unchecked), "- [x] open\r\n- [ ] done\r\n");
  assert.equal(taskToggle(state, 0), null);
});

test("quotes: the signs go, and the box comes from a wrapper", () => {
  const state = open("> a\n> b\n\nx\n", 9);
  assert.deepEqual(hidden(state), ["> ", "> "]);
  const tags = [];
  blockModel(state).wrappers.between(0, state.doc.length, (from, to, value) => { tags.push(value.tagName); });
  assert.deepEqual(tags, ["div", "blockquote"]);
});

test("the five callouts get the read view's classes", () => {
  for (const [type, cls] of [["NOTE", "call"], ["TIP", "call tip"], ["IMPORTANT", "call important"], ["WARNING", "call warn"], ["CAUTION", "call caution"]]) {
    const text = `> [!${type}]\n> body\n\nx\n`;
    const state = open(text, text.length - 2);
    const classes = [];
    blockModel(state).wrappers.between(0, state.doc.length, (from, to, value) => { classes.push(value.attributes.class); });
    assert.ok(classes.includes(cls), type);
    assert.match(lineClasses(state, 1), /lp-ct/);
    assert.equal(widgets(state).find(w => w.className === "lp-ctname").text.toUpperCase(), type);
  }
});

test("a callout's own title stays real text, and its sign goes", () => {
  const state = open("> [!TIP] Own title\n\nx\n", 21);
  assert.ok(hidden(state).includes("[!TIP] "));
});

test("a horizontal rule shows as a line, and as --- on the cursor's line", () => {
  const state = open("a\n\n---\n\nb\n", 0);
  assert.deepEqual(hidden(state), ["---"]);
  assert.match(lineClasses(state, 3), /lp-hr/);
  assert.deepEqual(signs(at(state, 4)), ["---"]);
});

test("a code box: the fences go, its language shows, and every line is code", () => {
  const text = "```python\n# c\n```\n\nx\n";
  const state = open(text, text.length - 2);
  assert.deepEqual(hidden(state), ["```"]);
  assert.equal(widgets(state).find(w => w.className === "lang").text, "python");
  assert.match(lineClasses(state, 1), /lp-fence/);
  assert.match(lineClasses(state, 2), /lp-code/);
  assert.match(lineClasses(state, 3), /lp-fence/);
  assert.equal(decorations(state).find(d => d.spec.class === "cm").text, "# c");
});

test("the fences show as soon as the cursor is anywhere in the box", () => {
  const state = open("```\na\nb\n```\n\nx\n", 4);
  assert.deepEqual(signs(state), ["```", "```"]);
  assert.deepEqual(hidden(state), []);
});

test("a blank line inside a code box stays a line of code, and one outside is a gap", () => {
  const state = open("```\na\n\nb\n```\n\nx\n", 15);
  assert.doesNotMatch(lineClasses(state, 3), /lp-gap/);
  assert.match(lineClasses(state, 6), /lp-gap/);
});

test("front matter stays plain source, with no sign hidden and no Setext heading", () => {
  const state = open("---\ntitle: x\n---\n\n# H\n", 18);
  assert.equal(frontEnd(state.doc), 16);
  assert.match(lineClasses(state, 1), /lp-front/);
  assert.match(lineClasses(state, 2), /lp-front/);
  assert.match(lineClasses(state, 3), /lp-front/);
  assert.equal(hidden(state).length, 0);
  assert.doesNotMatch(lineClasses(state, 2), /lp-h/);
  assert.equal(blockModel(state).front, 16);
});

test("--- without a closing line is no front matter", () => {
  assert.equal(frontEnd(openText("---\ntext\n").doc), -1);
  assert.equal(frontEnd(openText("").doc), -1);
});

test("raw HTML stays visible as source", () => {
  const state = open("<div onclick=\"x\">\ntext\n</div>\n\nand <b>this</b>\n\nx\n", 0);
  assert.deepEqual(hidden(state), []);
  assert.match(lineClasses(state, 1), /lp-raw/);
  assert.deepEqual(decorations(state).filter(d => d.spec.class === "lp-raw").map(d => d.text), ["<b>", "</b>"]);
  assert.equal(widgets(state).length, 0);
});

test("an image is replaced away from the cursor, through imageHTML and the final net", () => {
  const nets = [];
  const live = {ctx: LINK.ctx, final: html => { nets.push(html); return html; }};
  const state = open("![alt](pic.png)\n\nx\n", 18, live);
  const [widget] = widgets(state).filter(w => w.html);
  assert.match(widget.html, /src="\/api\/asset\?path=pic\.png"/);
  assert.equal(widget.live.final, live.final);
  assert.deepEqual(widgets(at(state, 2)).filter(w => w.html), []);
});

test("a table is one block replacement until the cursor enters", () => {
  const text = "| a | b |\n|---|---|\n| 1 | 2 |\n\nx\n";
  const away = open(text, text.length - 2);
  const replaced = [];
  blockModel(away).deco.between(0, away.doc.length, (from, to, value) => { replaced.push([from, to, value.spec.block]); });
  assert.deepEqual(replaced, [[0, 29, true]]);
  const inside = at(away, 12);
  assert.equal(blockModel(inside).deco.size, 0);
  assert.match(lineClasses(inside, 1), /lp-tsrc/);
  assert.equal(blockModel(at(inside, text.length - 2)).deco.size, 1);
});

test("a drawn table comes from renderTable, through the final net, and with CRLF too", () => {
  const nets = [];
  const live = {ctx: {}, final: html => { nets.push(html); return html; }};
  const text = "x\r\n\r\n| a | b |\r\n|---|---|\r\n| **1** | 2 |\r\n\r\ny\r\n";
  const state = open(text, 0, live);
  let widget;
  blockModel(state).deco.between(0, state.doc.length, (from, to, value) => { widget = value.spec.widget; });
  const html = widget.render();
  assert.match(html, /<strong>1<\/strong>/);
  assert.deepEqual(nets, [html]);
});

test("a table's source is aligned by room, not by characters", () => {
  const pads = tablePads([{from: 0, text: "| a | long |"}, {from: 20, text: "|---|---|"}, {from: 40, text: "| wide | b |"}]);
  assert.deepEqual(pads, [{at: 4, pad: 3}, {at: 24, pad: 3}, {at: 28, pad: 3}, {at: 51, pad: 3}]);
  assert.deepEqual(tablePads([{from: 0, text: "| a\\|b | c |"}]), []);
});

test("rowPipes finds the | of a line and tells the table's edge from the inner ones", () => {
  const outer = text => rowPipes(text).map(p => p.outer);
  assert.deepEqual(rowPipes("| a | b |"), [{i: 0, outer: true}, {i: 4, outer: false}, {i: 8, outer: true}]);
  assert.deepEqual(rowPipes("| a \\| b | c |").map(p => p.i), [0, 9, 13]); // a \| is text
  assert.deepEqual(outer("| a \\| b | c |"), [true, false, true]);
  assert.deepEqual(outer("| only |"), [true, true]); // a short row: just the two edges
  assert.deepEqual(outer("| a | b"), [true, false]); // no trailing |: the one after a is inner, b has none
  assert.deepEqual(outer("a | b"), [false]); // no leading |
  assert.deepEqual(outer("a | b |"), [false, true]);
  assert.deepEqual(outer("|   |   |"), [true, false, true]); // empty cells
  assert.deepEqual(outer("> | a | b |"), [true, false, true]); // a quote in front
  assert.deepEqual(outer("> > | a | b |"), [true, false, true]);
  assert.deepEqual(outer("- | a | b |"), [true, false, true]); // a list marker in front
  assert.deepEqual(outer("  12. | a | b |"), [true, false, true]);
  assert.deepEqual(outer("  | a | b |  "), [true, false, true]); // space around
  assert.deepEqual(rowPipes("no pipes \\| here"), []);
});

test("a table's source marks its | and the line of dashes", () => {
  const text = "| a | b |\n|---|---|\n| 1 | 2 |\n";
  const state = open(text, 2);
  const marks = [];
  inlineDecorations(state, [{from: 0, to: state.doc.length}]).between(0, state.doc.length, (from, to, value) => {
    if (/lp-tpipe/.test(value.spec.class ?? "")) marks.push([from, value.spec.class]);
  });
  assert.equal(marks.length, 9);
  assert.deepEqual(marks.slice(0, 3), [[0, "lp-tpipe"], [4, "lp-tpipe lp-tcol"], [8, "lp-tpipe"]]);
  assert.match(lineClasses(state, 2), /lp-tsrc-dash/);
  assert.doesNotMatch(lineClasses(state, 2), /lp-tsrc-on/);
  assert.match(lineClasses(at(state, 12), 2), /lp-tsrc-on/);
  assert.equal(textToSave(state), text);
});

test("alignment leaves the table's text alone", () => {
  const text = "| a | long |\n|---|---|\n| wide | b |\n";
  const state = open(text, 2);
  assert.ok(widgets(state).some(w => w.width));
  assert.equal(textToSave(state), text);
});

test("the tree's offsets are right in a CRLF document", () => {
  const text = "# One\r\n\r\ntext **b** end\r\n\r\n## Two\r\n";
  const state = open(text, state0(text));
  assert.equal(state.lineBreak, "\r\n");
  const marks = decorations(state).filter(d => d.spec.tagName === "strong");
  assert.equal(marks[0].text, "**b**");
  assert.deepEqual(hidden(state), ["# ", "**", "**", "## "]);
});

function state0(text) {
  return openText(text).doc.line(4).from;
}

test("the tree's offsets are right in a mixed document", () => {
  const text = "# One\r\n\ntext **b** end\r\n\n## Two\r";
  const state = open(text, 7);
  assert.equal(decorations(state).find(d => d.spec.tagName === "strong").text, "**b**");
});

test("new link facts arrive through setLive", () => {
  const state = open("[[other]]\n\nx\n", 11);
  assert.equal(decorations(state).find(d => d.spec.attributes).spec.attributes.class, "wl miss");
  const known = {ctx: {link: () => ({status: "ok", to: "def"})}, final: html => html};
  const next = state.update({effects: setLive.of(known)}).state;
  assert.equal(decorations(next).find(d => d.spec.attributes).spec.attributes["data-file"], "def");
});

test("only the asked range is decorated", () => {
  const state = open("# One\n\n# Two\n\n# Three\n", 6);
  const found = [];
  inlineDecorations(state, [{from: 0, to: 5}]).between(0, state.doc.length, (from, to) => found.push(state.sliceDoc(from, to)));
  assert.ok(!found.includes("# Two"));
  assert.ok(found.includes("# "));
  assert.equal(found.filter(text => text === "# ").length, 1);
});

test("a selection over several lines shows the signs on all of them", () => {
  const state = open("# One\n\n# Two\n\n# Three\n").update({selection: {anchor: 2, head: 9}}).state;
  assert.deepEqual(signs(state), ["# ", "# "]);
  assert.deepEqual(hidden(state), ["# "]);
});

test("the current block is marked, and a box carries that mark itself", () => {
  const state = open("para one\nline two\n\nother\n", 2);
  assert.match(lineClasses(state, 1), /lp-cur/);
  assert.match(lineClasses(state, 2), /lp-cur/);
  assert.doesNotMatch(lineClasses(state, 4), /lp-cur/);
  assert.match(lineClasses(state, 1), /lp-cur-top/); // only the block's ends are rounded, so the mark stays one line
  assert.doesNotMatch(lineClasses(state, 1), /lp-cur-end/);
  assert.match(lineClasses(state, 2), /lp-cur-end/);
  assert.doesNotMatch(lineClasses(state, 2), /lp-cur-top/);
  const box = open("```\na\n```\n", 4);
  const classes = [];
  blockModel(box).wrappers.between(0, box.doc.length, (from, to, value) => { classes.push(value.attributes.class); });
  assert.ok(classes.includes("code cur"));
  assert.doesNotMatch(lineClasses(box, 2), /lp-cur/);
});

test("a click in the gap under a drawn table goes to the line below it", () => {
  const state = open("para\n\n| a |\n|---|\n| 1 |\n\nnext\n", 0);
  assert.equal(belowTable(state, 6), 24);
  const end = open("para\n\n| a |\n|---|\n| 1 |", 0); // nothing below: the end of the file is all there is
  assert.equal(belowTable(end, 6), end.doc.length);
});

test("a click in the empty part of a cell snaps to the cell, a key press and a drag do not", () => {
  const source = "| a |  |\n|---|---|\n| 1 | 2 |\n";
  const state = open(source, source.length);
  const empty = source.indexOf("|  |");
  const go = spec => state.update(spec).state.selection.main;
  assert.equal(go({selection: {anchor: empty + 3}, userEvent: "select.pointer"}).head, empty + 2);
  assert.equal(go({selection: {anchor: empty + 3}, userEvent: "select"}).head, empty + 3);
  const drag = go({selection: {anchor: empty + 1, head: empty + 3}, userEvent: "select.pointer"});
  assert.deepEqual([drag.anchor, drag.head], [empty + 1, empty + 3]);
});

test("a heading right after a box is marked, so it keeps the read view's distance", () => {
  const state = open("| a |\n|---|\n| 1 |\n\n## one\n\ntext\n\n## two\n\n```\nx\n```\n\n### three\n\n> q\n\n## four\n", 0);
  assert.match(lineClasses(state, 5), /lp-after-box/);
  assert.doesNotMatch(lineClasses(state, 9), /lp-after-box/);
  assert.match(lineClasses(state, 15), /lp-after-box/);
  assert.match(lineClasses(state, 19), /lp-after-box/);
});
