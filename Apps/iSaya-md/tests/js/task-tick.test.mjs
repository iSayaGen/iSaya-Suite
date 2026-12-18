// task-tick.js: the one character a tick may change, where the renderer says it is, and the save that carries it.
import assert from "node:assert/strict";
import {test} from "node:test";

import {toHTML} from "../../static/js/markdown.js";
import {tickText, writeTick} from "../../static/js/task-tick.js";

const places = text => [...toHTML(text).matchAll(/data-task="(\d+)"/g)].map(m => Number(m[1]));

test("a tick changes one character and gives it back", () => {
  const text = "- [ ] one\n- [x] two\n- [X] three\n";
  assert.deepEqual(tickText(text, 2), {text: "- [x] one\n- [x] two\n- [X] three\n", on: true, words: "one"});
  assert.deepEqual(tickText(text, 12), {text: "- [ ] one\n- [ ] two\n- [X] three\n", on: false, words: "two"});
  assert.equal(tickText(text, 22).text, "- [ ] one\n- [x] two\n- [ ] three\n");
  assert.equal(tickText(tickText(text, 2).text, 2).text, text);
});

test("a place without a box changes nothing", () => {
  for (const at of [0, 1, 3, 900, -1, NaN, undefined]) assert.equal(tickText("- [ ] one\n", at), null);
  assert.equal(tickText("- [link](x)\n", 2), null);
});

test("long words are cut for the Undo bar", () => {
  assert.equal(tickText(`- [ ] ${"a".repeat(80)}\r\nnext`, 2).words, `${"a".repeat(48)}…`);
});

test("the renderer's places are the boxes of the file itself: front matter, CRLF, nested, quoted", () => {
  const lines = ["---", "title: A", "---", "# T", "", "- [ ] a", "  - [x] b", "", "1. [ ] c", "", "> - [ ] d", "", "> [!NOTE]", "> - [X] e", "", "```", "- [ ] code", "```", ""];
  for (const eol of ["\n", "\r\n"]) {
    const text = lines.join(eol);
    const found = places(text);
    assert.deepEqual(found.map(at => text.slice(at, at + 3)), ["[ ]", "[x]", "[ ]", "[ ]", "[X]"]);
    assert.deepEqual(found.map(at => tickText(text, at).words), ["a", "b", "c", "d", "e"]);
    for (const at of found) assert.equal(tickText(text, at).text.length, text.length);
  }
});

test("a save names the version the box was drawn from", async () => {
  const sent = [];
  const api = {post: async (path, body) => { sent.push([path, body]); return {hash: "new"}; }};
  assert.equal(await writeTick("C:/a.md", "- [x] a", "old", {api, say: assert.fail}), "new");
  assert.deepEqual(sent, [["/api/save", {path: "C:/a.md", text: "- [x] a", base_hash: "old"}]]);
});

test("a file that changed on disk is told apart from other reasons, and nothing counts as written", async () => {
  for (const [status, changed] of [[409, true], [423, false], [0, false]]) {
    const said = [];
    const api = {post: async () => { throw Object.assign(new Error("no"), {status, body: {reason: "why"}}); }};
    assert.equal(await writeTick("C:/a.md", "x", "old", {api, say: (...args) => said.push(args)}), null);
    assert.deepEqual(said, [["why", changed]]);
  }
});
