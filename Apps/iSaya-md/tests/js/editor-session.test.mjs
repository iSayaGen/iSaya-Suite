// One edited file and the disk around it, with a fake server and a real EditorState.
import assert from "node:assert/strict";
import {test} from "node:test";

import {EditorState, history, undo} from "../../static/vendor/isaya-vendor.js";
import {byteExtensions, isDirty, openText} from "../../static/js/editor-bytes.js";
import {createSession} from "../../static/js/editor-session.js";

const PATH = "fixture.md";
const hashOf = text => `hash of ${text}`;

// The disk as the server shows it, and the calls it got.
function fakeServer(text) {
  const server = {
    text, gone: false, mtime: 1, renewed: false, calls: [], waits: {},
    answer(route) {
      if (server.gone) throw Object.assign(new Error("gone"), {status: 404, body: {error: "gone"}});
      if (route === "/api/stat") return {mtime_ns: server.mtime, size: server.text.length};
      return file(server);
    },
    async hold(route) { await server.waits[route]; },
    api: {
      async get(route) {
        server.calls.push(route);
        await server.hold(route);
        return server.answer(route);
      },
      async post(route, body) {
        server.calls.push(route);
        await server.hold(route);
        if (route === "/api/keep-copy") return {hash: hashOf(server.text), copy: "conflicts/copy.md"};
        if (server.gone) throw Object.assign(new Error("gone"), {status: 409, body: {error: "conflict", hash: null}});
        if (body.base_hash !== hashOf(server.text)) throw Object.assign(new Error("conflict"), {status: 409, body: {error: "conflict", hash: hashOf(server.text)}});
        server.text = body.text;
        server.mtime++;
        return {hash: hashOf(body.text), mtime_ns: server.mtime, size: body.text.length};
      },
      async renewToken() {
        server.renewed = true;
        return false;
      },
    },
    write(next) {
      server.text = next;
      server.mtime++;
    },
  };
  return server;
}

const file = server => ({path: PATH, text: server.text, hash: hashOf(server.text), mtime_ns: server.mtime, size: server.text.length, encoding: "utf-8",
  eol: server.text.includes("\r\n") ? "crlf" : server.text.includes("\n") ? "lf" : "none", readonly: false});

function open(text) {
  const server = fakeServer(text);
  const base = openText(text);
  const host = {
    current: EditorState.create({doc: base.doc, extensions: [byteExtensions(base), history()]}),
    notes: [], refusals: [], changes: 0,
    state: () => host.current,
    dispatch(spec) { host.current = host.current.update(spec).state; },
    note: words => host.notes.push(words),
    changed() { host.changes++; },
    refused: reason => host.refusals.push(reason),
  };
  const session = createSession({api: server.api, path: PATH, file: file(server), host});
  return {server, host, session, type: words => host.dispatch({changes: {from: 0, insert: words}})};
}

test("a clean editor saves nothing", async () => {
  const {server, session} = open("a\n");
  assert.equal(await session.save(), true);
  assert.ok(!server.calls.includes("/api/save"));
});

test("a save sends the text and moves the base, and the next look at the disk sees nothing", async () => {
  const {server, host, session, type} = open("a\n");
  type("X");
  assert.equal(await session.save(), true);
  assert.equal(server.text, "Xa\n");
  assert.deepEqual(host.notes, ["Saved"]);
  assert.equal(isDirty(host.state()), false);
  await session.poll();
  assert.equal(session.conflict, null);
  assert.deepEqual(host.notes, ["Saved"]);
  assert.ok(!server.calls.includes("/api/file")); // the stat already matched
});

test("a look that was on its way during a save says nothing about the new base", async () => {
  const {server, host, session, type} = open("a\n");
  let letGo;
  server.waits["/api/file"] = new Promise(resolve => { letGo = resolve; });
  server.mtime++; // the stat differs, so the look goes on to read the file, and waits there
  const looking = session.poll();
  await new Promise(setImmediate);
  type("X");
  server.waits["/api/file"] = undefined;
  await session.save();
  letGo();
  await looking;
  assert.equal(session.conflict, null);
  assert.deepEqual(host.notes, ["Saved"]);
});

test("no look starts while a save is on its way", async () => {
  const {server, session, type} = open("a\n");
  type("X");
  let letGo;
  server.waits["/api/save"] = new Promise(resolve => { letGo = resolve; });
  const saving = session.save();
  await session.poll();
  assert.ok(!server.calls.includes("/api/stat"));
  letGo();
  await saving;
});

test("a second save while one is running is ignored", async () => {
  const {server, session, type} = open("a\n");
  type("X");
  const first = session.save();
  assert.equal(await session.save(), false);
  await first;
  assert.equal(server.calls.filter(route => route === "/api/save").length, 1);
});

test("what is typed during a save stays unsaved", async () => {
  const {server, host, session, type} = open("a\n");
  type("X");
  let letGo;
  server.waits["/api/save"] = new Promise(resolve => { letGo = resolve; });
  const saving = session.save();
  await new Promise(setImmediate);
  type("Y");
  letGo();
  await saving;
  assert.equal(server.text, "Xa\n");
  assert.equal(isDirty(host.state()), true);
  await session.save();
  assert.equal(server.text, "YXa\n");
});

test("same content touched from outside: nothing happens", async () => {
  const {server, host, session} = open("a\n");
  server.mtime++;
  await session.poll();
  assert.equal(session.conflict, null);
  assert.deepEqual(host.notes, []);
});

test("a clean editor follows the disk silently, with a note", async () => {
  const {server, host, session} = open("a\n");
  server.write("from disk\n");
  await session.poll();
  assert.equal(host.state().sliceDoc(), "from disk\n");
  assert.equal(isDirty(host.state()), false);
  assert.equal(session.conflict, null);
  assert.deepEqual(host.notes, ["Updated from disk"]);
  assert.equal(session.hash(), hashOf("from disk\n"));
});

test("unsaved work and a change on disk: the bar, and the text stays", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.write("from disk\n");
  await session.poll();
  assert.equal(session.conflict, "changed");
  assert.equal(host.state().sliceDoc(), "mine a\n");
});

test("a save over a change on disk gets the bar and writes nothing", async () => {
  const {server, session, type} = open("a\n");
  type("mine ");
  server.write("from disk\n");
  assert.equal(await session.save(), false);
  assert.equal(session.conflict, "changed");
  assert.equal(server.text, "from disk\n");
});

test("Reload takes the disk text, and undo brings the user's text back", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.write("from disk\n");
  await session.poll();
  assert.equal(await session.reload(), true);
  assert.equal(session.conflict, null);
  assert.equal(host.state().sliceDoc(), "from disk\n");
  assert.equal(isDirty(host.state()), false);
  undo({state: host.state(), dispatch: tr => { host.current = tr.state; }});
  assert.equal(host.state().sliceDoc(), "mine a\n");
  assert.equal(await session.save(), true);
  assert.equal(server.text, "mine a\n");
});

test("Keep mine makes the disk's hash the base, says where the copy is, and leaves the file alone", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.write("from disk\n");
  await session.poll();
  assert.equal(await session.keepMine(), true);
  assert.equal(session.conflict, null);
  assert.equal(server.text, "from disk\n");
  assert.match(host.notes.at(-1), /conflicts\/copy\.md/);
  await session.poll();
  assert.equal(session.conflict, null);
  assert.equal(await session.save(), true);
  assert.equal(server.text, "mine a\n");
});

test("after Keep mine even the original text can be saved over the disk", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.write("from disk\n");
  await session.poll();
  await session.keepMine();
  undo({state: host.state(), dispatch: tr => { host.current = tr.state; }});
  assert.equal(host.state().sliceDoc(), "a\n");
  assert.equal(isDirty(host.state()), true);
  assert.equal(await session.save(), true);
  assert.equal(server.text, "a\n");
});

test("a file gone from disk: the bar, a save creates nothing, and the text stays", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.gone = true;
  await session.poll();
  assert.equal(session.conflict, "gone");
  assert.equal(await session.save(), false);
  assert.equal(session.conflict, "gone");
  assert.equal(host.state().sliceDoc(), "mine a\n");
});

test("a clean editor shows a gone file too", async () => {
  const {server, session} = open("a\n");
  server.gone = true;
  await session.poll();
  assert.equal(session.conflict, "gone");
});

test("a file that comes back as it was takes the bar away", async () => {
  const {server, session, type} = open("a\n");
  type("mine ");
  server.gone = true;
  await session.poll();
  server.gone = false;
  await session.poll();
  assert.equal(session.conflict, null);
});

test("a file that comes back different counts as changed", async () => {
  const {server, session, type} = open("a\n");
  type("mine ");
  server.gone = true;
  await session.poll();
  server.gone = false;
  server.write("other\n");
  await session.poll();
  assert.equal(session.conflict, "changed");
});

test("a server that is away for a moment changes nothing", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.api.get = async () => { throw Object.assign(new Error("away"), {status: 0, body: null}); };
  await session.poll();
  assert.equal(session.conflict, null);
  server.api.post = server.api.get;
  assert.equal(await session.save(), false);
  assert.match(host.notes.at(-1), /cannot be reached/);
  assert.equal(isDirty(host.state()), true);
});

test("a 403 gets one try with a fresh token", async () => {
  const {server, session, type} = open("a\n");
  type("X");
  let refused = 1;
  const {post} = server.api;
  server.api.post = async (route, body) => {
    if (refused-- > 0) throw Object.assign(new Error("refused"), {status: 403, body: {error: "forbidden"}});
    return post(route, body);
  };
  server.api.renewToken = async () => true;
  assert.equal(await session.save(), true);
  assert.equal(server.text, "Xa\n");
});

test("a disk version that may not be edited stops at a refusal, and the document stays", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  server.write("from disk\n");
  await session.poll();
  const {get} = server.api;
  server.api.get = async route => ({...await get(route), readonly: true, encoding: "other"});
  assert.equal(await session.reload(), false);
  assert.match(host.refusals[0], /UTF-8/);
  assert.equal(host.state().sliceDoc(), "mine a\n");
});

test("Undo after Cancel: a new session on the old hash sees nothing new, or the bar, and never writes over a newer file", async () => {
  const {server, host, session, type} = open("a\n");
  type("mine ");
  const kept = {hash: session.hash()};
  session.stop();
  const again = createSession({api: server.api, path: PATH, file: kept, host});
  await again.poll();
  assert.equal(again.conflict, null, "the same file is no change");
  server.write("agent\n");
  const late = createSession({api: server.api, path: PATH, file: kept, host});
  assert.equal(await late.save(), false);
  assert.equal(late.conflict, "changed");
  assert.equal(server.text, "agent\n");
  assert.equal(host.current.doc.toString(), "mine a\n");
});

test("after stop nothing looks at the disk", async () => {
  const {server, session} = open("a\n");
  session.stop();
  await session.poll();
  assert.deepEqual(server.calls, []);
});
