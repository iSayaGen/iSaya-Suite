// The core's bundle (isaya_core/web/isaya-blocks.js): where a comment is now, real text through the real parser. The same answers
// as isaya_core/comments.py for tests/pins-vectors.json. Run by tests/test_web_js.py.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";

import {MIN_WORDS, SIMILAR, blockRows, digest, kindWords, needsOf, normalise, openOf, pinList, resolve, similarity, withHashes} from "../../isaya_core/web/isaya-blocks.js";

const VECTORS = JSON.parse(readFileSync(new URL("../pins-vectors.json", import.meta.url), "utf8"));
const ONE = "The first paragraph says what this page is about and why it exists at all.";
const TWO = "The second paragraph is the one with the comment on it, in plain words here.";
const THREE = "A third paragraph closes the section with a few remarks of its own for later.";
const PAGE = `# Title\n\n${ONE}\n\n## Part\n\n${TWO}\n\n${THREE}\n`;

const rowsOf = text => withHashes(blockRows(text));

// The pin as the server makes it from a block of the file.
async function pinOn(text, index, id = "p1") {
  const row = (await rowsOf(text)).find(r => r.index === index);
  return {id, el: row.kind, ts: 1, state: "open", anchor: {hash: row.hash, pos: index, heading: row.heading, excerpt: row.norm.slice(0, 120), sample: row.norm.slice(0, 2000), size: row.norm.length}};
}

async function at(pin, text) {
  const rows = await rowsOf(text);
  const found = resolve([pin], rows).get(pin.id);
  return found ? {text: rows[found.index].norm, how: found.how} : null;
}

for (const c of VECTORS) {
  test(`normalise and hash follow the shared vectors: ${c.name}`, async () => {
    assert.equal(normalise(c.text), c.norm);
    assert.equal(await digest(c.norm), c.hash);
  });
}

test("rows carry the nearest heading above, and a heading the one before it", () => {
  const rows = blockRows(PAGE);
  assert.deepEqual(rows.map(r => [r.index, r.kind, r.heading]), [[0, "heading", ""], [1, "paragraph", "# Title"], [2, "heading", "# Title"], [3, "paragraph", "## Part"], [4, "paragraph", "## Part"]]);
});

test("rows keep the parser's numbers, also over a block that draws nothing", () => {
  const rows = blockRows("One.\n\n<!-- a comment -->\n\nTwo.\n");
  assert.deepEqual(rows.map(r => [r.index, r.kind]), [[0, "paragraph"], [1, "comment"], [2, "paragraph"]]);
});

test("a pin survives edits above and below", async () => {
  const pin = await pinOn(PAGE, 3);
  const above = await at(pin, `# Title\n\nA new first line.\n\nAnd another one.\n\n${ONE}\n\n## Part\n\n${TWO}\n\n${THREE}\n`);
  assert.deepEqual(above, {text: TWO, how: "exact"});
  const below = await at(pin, `${PAGE}\nAnd more text below it.\n\n## Another part\n`);
  assert.deepEqual(below, {text: TWO, how: "exact"});
});

test("line endings and white space do not change a block", async () => {
  const pin = await pinOn(PAGE, 3);
  assert.equal((await at(pin, PAGE.replaceAll("\n", "\r\n"))).how, "exact");
});

test("front matter does not move a pin", async () => {
  const pin = await pinOn(PAGE, 3);
  assert.equal((await at(pin, `---\nstatus: draft\n---\n${PAGE}`)).how, "exact");
});

test("a block changed a little stays, a block changed a lot is detached, and its text coming back attaches it again", async () => {
  const pin = await pinOn(PAGE, 3);
  const little = PAGE.replace("plain words", "simple words");
  assert.equal((await at(pin, little)).how, "changed");
  const more = PAGE.replace(TWO, `${TWO} One more sentence goes on the end of it.`);
  assert.equal((await at(pin, more)).how, "changed");
  const lot = PAGE.replace(TWO, "Now it says something else altogether and shares almost nothing with what stood here.");
  assert.equal(await at(pin, lot), null);
  assert.deepEqual(await at(pin, PAGE), {text: TWO, how: "exact"});
});

test("the anchor is not what changes: resolving twice over edits gives the same", async () => {
  const pin = await pinOn(PAGE, 3);
  const before = JSON.stringify(pin);
  await at(pin, PAGE.replace("plain words", "simple words"));
  assert.equal(JSON.stringify(pin), before);
});

test("the threshold: 60 % of the words in order", () => {
  const words = n => Array.from({length: n}, (_, i) => `w${i}`);
  const change = k => [...words(10).slice(0, 10 - k), ...Array.from({length: k}, (_, i) => `x${i}`)].join(" ");
  const base = words(10).join(" ");
  assert.equal(similarity(base, base), 1);
  assert.equal(similarity(base, change(4)), SIMILAR);
  assert.ok(similarity(base, change(5)) < SIMILAR);
  assert.equal(similarity(base, "nothing in common at all"), 0);
});

test("a block with too few words is never matched as changed", async () => {
  const text = "# T\n\nOnly three words.\n";
  const pin = await pinOn(text, 1);
  assert.ok(pin.anchor.sample.split(" ").length < MIN_WORDS);
  assert.equal(await at(pin, "# T\n\nOnly three things.\n"), null);
});

test("a changed block under another heading is not guessed", async () => {
  const pin = await pinOn(PAGE, 3);
  const moved = `# Title\n\n${ONE}\n\n## Elsewhere\n\n${TWO.replace("plain", "simple")}\n\n${THREE}\n`;
  assert.equal(await at(pin, moved), null);
});

test("a changed block of another kind is not guessed", async () => {
  const pin = await pinOn(PAGE, 3);
  assert.equal(await at(pin, PAGE.replace(TWO, `- ${TWO}`)), null);
});

test("two blocks about as close: detached, never a guess", async () => {
  const pin = await pinOn(PAGE, 3);
  const twins = PAGE.replace(TWO, `${TWO.replace("plain", "simple")}\n\n${TWO.replace("plain", "clear")}`);
  assert.equal(await at(pin, twins), null);
});

test("equal blocks go to the nearest by position", async () => {
  const same = "This same paragraph is written down twice in the file, word for word as it is.";
  const text = `# T\n\n${same}\n\nBetween them.\n\nAnother.\n\nAnd one more.\n\n${same}\n`;
  const rows = await rowsOf(text);
  const first = await pinOn(text, 1);
  const last = await pinOn(text, 5);
  assert.equal(resolve([first], rows).get("p1").index, 1);
  assert.equal(resolve([last], rows).get("p1").index, 5);
  const shifted = await rowsOf(`# T\n\nNew one.\n\n${same}\n\nBetween them.\n\nAnother.\n\nAnd one more.\n\n${same}\n`);
  assert.equal(resolve([last], shifted).get("p1").index, 6);
});

test("equal blocks under different headings: its own heading first", async () => {
  const same = "This same paragraph is written down twice in the file, word for word as it is.";
  const text = `# A\n\n${same}\n\n# B\n\n${same}\n`;
  const pin = await pinOn(text, 3);
  const grown = await rowsOf(`# A\n\nNew.\n\nNew.\n\n${same}\n\n# B\n\nNew.\n\nNew.\n\nNew.\n\n${same}\n`);
  assert.equal(grown[resolve([pin], grown).get("p1").index].heading, "# B");
});

test("a block a pin holds word for word is no other pin's changed block", async () => {
  const a = await pinOn(PAGE, 3, "a");
  const near = TWO.replace("plain", "simple");
  const text = `# Title\n\n${ONE}\n\n## Part\n\n${near}\n\n${THREE}\n`;
  const b = await pinOn(text, 3, "b");
  const rows = await rowsOf(text);
  const found = resolve([a, b], rows);
  assert.equal(found.get("b").how, "exact");
  assert.equal(found.has("a"), false);
});

test("the list: by place in the file, detached last, numbered; unknown is not detached", () => {
  const pin = (id, ts) => ({id, ts, anchor: {}});
  const list = [pin("a", 1), pin("b", 2), pin("c", 3)];
  const where = new Map([["c", {index: 2, how: "exact"}], ["a", {index: 7, how: "changed"}]]);
  assert.deepEqual(pinList(list, where).map(r => [r.pin.id, r.n, r.at, r.detached]), [["c", 1, 2, false], ["a", 2, 7, false], ["b", 3, null, true]]);
  assert.deepEqual(pinList(list, null).map(r => r.detached), [false, false, false]);
});

test("needs: pins in state needs, with file ids and a reason", () => {
  const pin = (state, more = {}) => ({state, anchor: {excerpt: "the block"}, ...more});
  const files = new Map([["f1", [pin("open"), pin("needs", {reason: "Which one?"})]], ["f2", [pin("needs"), pin("review")]], ["f3", [pin("needs", {report: "Done half."})]]]);
  assert.deepEqual(needsOf(files), [{id: "f1", reason: "Which one?"}, {id: "f2", reason: "the block"}, {id: "f3", reason: "Done half."}]);
});

test("words", () => {
  assert.equal(kindWords("code"), "code box");
  assert.equal(kindWords("paragraph"), "paragraph");
});

test("openOf: one row per file with a comment that is open, sent or to review; needs-you and done do not count", () => {
  const pin = state => ({state});
  const files = new Map([
    ["f1", [pin("open"), pin("open"), pin("sent"), pin("review"), pin("done"), pin("needs")]],
    ["f2", [pin("needs"), pin("done")]],
    ["f3", [pin("done")]],
    ["f4", []],
    ["f5", [pin("review")]],
  ]);
  assert.deepEqual(openOf(files), [{id: "f1", open: 2, sent: 1, review: 1}, {id: "f5", open: 0, sent: 0, review: 1}]);
  assert.deepEqual(openOf(new Map()), []);
});

// ---- the parser: blocks of the same text are the same in every app

import {CALLOUT, WikiLink, blockParser, blocks, parser, split} from "../../isaya_core/web/isaya-blocks.js";

test("blocks: kinds, offsets into the full text, lines, front matter and CRLF", () => {
  const text = "---\r\ntitle: x\r\n---\r\n# H\r\n\r\nPara\r\n\r\n> [!TIP] t\r\n> b\r\n\r\n| a |\r\n|---|\r\n| 1 |\r\n";
  const got = blocks(text);
  assert.deepEqual(got.map(b => [b.index, b.kind, b.line]), [[0, "heading", 4], [1, "paragraph", 6], [2, "callout", 8], [3, "table", 11]]);
  for (const b of got) assert.equal(text.slice(b.from, b.to), b.text);
  assert.equal(split(text).line, 4);
});

test("the core's parser is not Lezer's plain one: Lezer's `parser` keeps its name for CodeMirror", () => {
  assert.notEqual(blockParser, parser);
  assert.ok(blockParser.parse("[[x]]").toString().includes("WikiLink"));
  assert.ok(!parser.parse("[[x]]").toString().includes("WikiLink"));
  assert.ok(WikiLink.defineNodes.includes("WikiLink") && CALLOUT.test("[!NOTE] x"));
});
