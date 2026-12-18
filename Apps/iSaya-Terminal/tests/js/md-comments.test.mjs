// static/md-comments.js, its pure parts, with isaya-core's real bundle (ISAYA_CORE_WEB, set by tests/test_md_comments.py).
import assert from "node:assert/strict";
import {join} from "node:path";
import {test} from "node:test";
import {pathToFileURL} from "node:url";

const core = await import(pathToFileURL(join(process.env.ISAYA_CORE_WEB, "isaya-blocks.js")).href);
const {place, renderHTML, tally} = await import("../../static/md-comments.js");

const LONG = "This paragraph has enough words in it to be found again, and nothing else in the world reads quite like it.";
const DOC = `---\ntitle: x\n---\n# Title\n\n${LONG}\n\n<!-- hidden -->\n\n## Notes\n\nA second paragraph with words of its own here.\n`;
const show = s => `<p>${s.length}</p>`; // a stand-in renderer: what matters is where each block goes

async function pinOn(id, block, pos, ts, state = "open", heading = "Title") {
  const norm = core.normalise(block);
  return {id, ts, state, el: "paragraph", text: id, anchor: {hash: await core.digest(norm), pos, heading, excerpt: norm.slice(0, 120), sample: norm.slice(0, 2000), size: norm.length}};
}

test("every block gets the core's number, front matter first, comments and references show nothing", () => {
  const html = renderHTML(core, DOC, show);
  const blocks = core.blocks(DOC);
  assert.ok(html.startsWith("<p>"));  // the front matter, drawn by the renderer
  for (const b of blocks) assert.ok(html.includes(`data-block="${b.index}"`));
  const hidden = blocks.find(b => b.kind === "comment");
  assert.ok(html.includes(`<div class="mdb" data-block="${hidden.index}"></div>`));
});

test("a comment sits on the block iSaya-md puts it on, a changed block still finds it, a gone one is detached", async () => {
  const exact = await pinOn("a", LONG, 1, 1);
  const changed = await pinOn("b", "A second paragraph with words of its own there.", 4, 2, "needs", "## Notes"); // a row's heading is its source
  const gone = await pinOn("c", "Words that were in this file once and are not in it now, not even close.", 9, 3, "done");
  const list = await place(core, DOC, [gone, changed, exact]);
  const rows = await core.withHashes(core.blockRows(DOC));
  const byId = Object.fromEntries(list.map(r => [r.pin.id, r]));
  assert.equal(rows[byId.a.at].text, LONG);
  assert.equal(byId.a.how, "exact");
  assert.equal(byId.b.how, "changed");
  assert.equal(byId.c.at, null);
  assert.equal(byId.c.detached, true);
  assert.deepEqual(list.map(r => r.n), [1, 2, 3]);  // numbered by place in the file, detached last
});

test("without the core every comment is listed, by time, unplaced", async () => {
  const list = await place(null, DOC, [{id: "x", ts: 2, state: "open"}, {id: "y", ts: 1, state: "done"}]);
  assert.deepEqual(list.map(r => [r.pin.id, r.n, r.at]), [["y", 1, null], ["x", 2, null]]);
});

test("tally", () => {
  assert.deepEqual(tally([{state: "open"}, {state: "done"}, {state: "needs"}]), {open: 2, done: 1, needs: 1});
});
