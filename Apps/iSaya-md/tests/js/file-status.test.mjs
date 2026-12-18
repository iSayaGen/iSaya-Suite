// file-status.js: the one line it may change, byte for byte, and the save that carries it.
import assert from "node:assert/strict";
import {test} from "node:test";

import {setStatus, withStatus} from "../../static/js/file-status.js";

test("an existing status keeps its key and changes only its value (LF)", () => {
  assert.equal(withStatus("---\ntitle: A\nstatus: draft\nkind: todo\n---\n# A\n", "backlog"), "---\ntitle: A\nstatus: backlog\nkind: todo\n---\n# A\n");
  assert.equal(withStatus("---\nstatus:   backlog\n---\nbody", "done"), "---\nstatus:   done\n---\nbody", "the spacing of the key stays");
  assert.equal(withStatus("---\nstatus:\n---\nbody", "backlog"), "---\nstatus: backlog\n---\nbody", "an empty status gets its value");
  assert.equal(withStatus('---\nstatus: "draft"\n---\n', "done"), "---\nstatus: done\n---\n");
});

test("CRLF stays CRLF, also in the line that is added", () => {
  assert.equal(withStatus("---\r\ntitle: A\r\nstatus: draft\r\n---\r\n# A\r\nlast", "backlog"), "---\r\ntitle: A\r\nstatus: backlog\r\n---\r\n# A\r\nlast");
  assert.equal(withStatus("---\r\ntitle: A\r\n---\r\n# A\r\n", "backlog"), "---\r\ntitle: A\r\nstatus: backlog\r\n---\r\n# A\r\n");
  assert.equal(withStatus("# A\r\n\r\ntext\r\n", "backlog"), "---\r\nstatus: backlog\r\n---\r\n\r\n# A\r\n\r\ntext\r\n");
});

test("front matter without status gets it as the last line, before the closing ---", () => {
  assert.equal(withStatus("---\ntitle: A\ntags: [x]\n---\n# A\n", "backlog"), "---\ntitle: A\ntags: [x]\nstatus: backlog\n---\n# A\n");
  assert.equal(withStatus("---\n---\nbody\n", "backlog"), "---\nstatus: backlog\n---\nbody\n", "an empty block");
  assert.equal(withStatus("---\ntitle: A\n---", "backlog"), "---\ntitle: A\nstatus: backlog\n---", "no line break after the closing line");
  assert.equal(withStatus("---  \ntitle: A\n---  \nx", "done"), "---  \ntitle: A\nstatus: done\n---  \nx", "trailing spaces on the fences");
});

test("no front matter: a block of its own and one empty line", () => {
  assert.equal(withStatus("# A\ntext\n", "backlog"), "---\nstatus: backlog\n---\n\n# A\ntext\n");
  assert.equal(withStatus("", "backlog"), "---\nstatus: backlog\n---\n\n");
  assert.equal(withStatus("one line", "done"), "---\nstatus: done\n---\n\none line");
});

test("a BOM never comes in with the text (the server strips it and writes it back); one that does is refused", () => {
  assert.equal(withStatus("\uFEFF---\nstatus: draft\n---\n", "backlog"), null);
  assert.equal(withStatus("\uFEFF# A\n", "backlog"), null);
});

test("an opening --- with no closing one is not touched", () => {
  assert.equal(withStatus("---\ntitle: A\n# A\n", "backlog"), null);
  assert.equal(withStatus("---", "backlog"), null);
  assert.equal(withStatus("---\r\n", "backlog"), null);
});

test("a block the app cannot read is not touched either", () => {
  assert.equal(withStatus("---\nnot a key\n---\n", "backlog"), null);
  assert.equal(withStatus("---\nstatus: a\nstatus: b\n---\n", "backlog"), null, "a key twice");
});

test("a status of several lines or a list is not ours to rewrite", () => {
  assert.equal(withStatus("---\nstatus:\n  - a\n  - b\n---\n", "backlog"), null);
  assert.equal(withStatus("---\nstatus: a\n  more\n---\n", "backlog"), null);
  assert.equal(withStatus("---\nstatus: draft\n\ntitle: A\n---\n", "backlog"), "---\nstatus: backlog\n\ntitle: A\n---\n", "a blank line after it is no value");
});

test("a nested status is not the status: a new one is added at the top level", () => {
  assert.equal(withStatus("---\nmeta:\n  status: draft\n---\nx\n", "backlog"), "---\nmeta:\n  status: draft\nstatus: backlog\n---\nx\n");
});

test("a --- further down the body, and a status line in the body, stay as they are", () => {
  assert.equal(withStatus("---\nstatus: draft\n---\ntext\n---\nstatus: draft\n---\n", "done"), "---\nstatus: done\n---\ntext\n---\nstatus: draft\n---\n");
  assert.equal(withStatus("# A\n\n---\nstatus: draft\n---\n", "backlog"), "---\nstatus: backlog\n---\n\n# A\n\n---\nstatus: draft\n---\n", "a rule in the body is no front matter");
});

test("only a plain word is a value", () => {
  assert.equal(withStatus("x", "back log"), null);
  assert.equal(withStatus("x", ""), null);
  assert.equal(withStatus(null, "done"), null);
});

// ---- the save

const fakeApi = ({file, saveError} = {}) => {
  const calls = [];
  return {
    calls,
    async get(path, params) { calls.push(["get", path, params]); return {...file}; },
    async post(path, body) {
      calls.push(["post", path, body]);
      if (saveError) throw saveError;
      return {hash: `h${calls.length}`};
    },
    renewToken: async () => false,
  };
};

const host = (api, extra = {}) => {
  const out = {notes: [], undos: [], rechecks: 0, saved: []};
  return {out, host: {api, note: t => out.notes.push(t), undo: (t, fn) => out.undos.push([t, fn]), recheck: async () => { out.rechecks++; }, saved: (r, h) => out.saved.push(h), ...extra}};
};

test("setStatus saves the changed text on the hash it read, offers Undo, and refreshes the list", async () => {
  const api = fakeApi({file: {text: "---\r\nstatus: draft\r\n---\r\nx\r\n", hash: "h0", readonly: false}});
  const {out, host: h} = host(api);
  const row = {path: "C:/a.md", name: "a.md"};
  const result = await setStatus(row, "backlog", h);
  assert.deepEqual(api.calls[1], ["post", "/api/save", {path: "C:/a.md", text: "---\r\nstatus: backlog\r\n---\r\nx\r\n", base_hash: "h0"}]);
  assert.equal(result.hash, "h2");
  assert.equal(out.rechecks, 1);
  assert.equal(out.undos.length, 1);
  await out.undos[0][1]();
  assert.deepEqual(api.calls[2], ["post", "/api/save", {path: "C:/a.md", text: "---\r\nstatus: draft\r\n---\r\nx\r\n", base_hash: "h2"}], "Undo writes the exact earlier text on the hash the save answered");
  assert.equal(out.rechecks, 2);
});

test("a changed file (409) writes nothing, says so, and offers no Undo", async () => {
  const api = fakeApi({file: {text: "x", hash: "h0", readonly: false}, saveError: Object.assign(new Error("conflict"), {status: 409, body: {error: "conflict"}})});
  const {out, host: h} = host(api);
  assert.equal(await setStatus({path: "p", name: "a.md"}, "done", h), null);
  assert.match(out.notes[0], /changed on disk.*Try again/);
  assert.equal(out.undos.length, 0);
  assert.equal(out.rechecks, 0);
});

test("properties that cannot be read, and a read-only file, write nothing", async () => {
  const bad = fakeApi({file: {text: "---\nno end\n", hash: "h0", readonly: false}});
  const a = host(bad);
  assert.equal(await setStatus({path: "p", name: "a.md"}, "done", a.host), null);
  assert.match(a.out.notes[0], /properties of this file cannot be read/);
  assert.equal(bad.calls.filter(c => c[0] === "post").length, 0);
  const ro = fakeApi({file: {text: "x", hash: "h0", readonly: true}});
  const b = host(ro);
  assert.equal(await setStatus({path: "p", name: "a.md"}, "done", b.host), null);
  assert.match(b.out.notes[0], /read-only/);
  assert.equal(ro.calls.filter(c => c[0] === "post").length, 0);
});

test("Undo that meets a changed file writes nothing and says so", async () => {
  const api = fakeApi({file: {text: "x", hash: "h0", readonly: false}});
  const {out, host: h} = host(api);
  await setStatus({path: "p", name: "a.md"}, "done", h);
  api.post = async () => { throw Object.assign(new Error("conflict"), {status: 409, body: null}); };
  await out.undos[0][1]();
  assert.match(out.notes.at(-1), /changed again/);
});
