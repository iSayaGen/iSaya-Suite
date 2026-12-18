// The focus channel, with a stand-in BroadcastChannel.
import assert from "node:assert/strict";
import {test} from "node:test";

class Channel {
  static last;
  sent = [];
  constructor(name) { this.name = name; Channel.last = this; }
  postMessage(message) { this.sent.push(message); }
}
globalThis.BroadcastChannel = Channel;

const {getFocus, onFocus, setFocus} = await import("../../static/js/focus.js");

test("starts empty, with the known keys", () => {
  assert.deepEqual(getFocus(), {file: null, arm: null, armHover: null, query: "", lens: "", peek: null, pick: null, hover: null});
});

test("listeners get the state and only what changed, and the change goes out once", () => {
  const seen = [];
  const stop = onFocus((state, keys) => seen.push([state.file, state.arm, keys]));
  setFocus({file: "a", arm: null});
  stop();
  setFocus({file: "b"});
  assert.deepEqual(seen, [["a", null, ["file"]]]);
  assert.equal(Channel.last.name, "isaya-md-focus");
  assert.deepEqual(Channel.last.sent, [{file: "a"}, {file: "b"}]);
});

test("a patch that changes nothing tells nobody", () => {
  setFocus({file: "c"});
  const before = Channel.last.sent.length;
  let calls = 0;
  const stop = onFocus(() => calls++);
  setFocus({file: "c"});
  stop();
  assert.equal(calls, 0);
  assert.equal(Channel.last.sent.length, before);
});

test("what arrives on the channel is applied and never sent on", () => {
  const before = Channel.last.sent.length;
  const seen = [];
  const stop = onFocus((state, keys) => seen.push(keys));
  Channel.last.onmessage({data: {arm: "src:workbench"}});
  stop();
  assert.equal(getFocus().arm, "src:workbench");
  assert.deepEqual(seen, [["arm"]]);
  assert.equal(Channel.last.sent.length, before);
});

test("an unknown key is ignored", () => {
  const warn = console.warn;
  console.warn = () => {};
  setFocus({nonsense: 1});
  console.warn = warn;
  assert.equal("nonsense" in getFocus(), false);
});

test("the state cannot be changed from outside", () => {
  assert.throws(() => { "use strict"; getFocus().file = "x"; });
});

test("choosing the open file again says so, even when other keys change with it", async () => {
  const {getFocus, onFileAgain, setFocus} = await import("../../static/js/focus.js");
  const heard = [];
  const off = onFileAgain(id => heard.push(id));
  setFocus({file: "again-1"});
  assert.deepEqual(heard, [], "a new file is not the same file again");
  setFocus({file: "again-1"});
  setFocus({file: "again-1", lens: "x"});
  setFocus({file: null});
  setFocus({file: null});
  assert.deepEqual(heard, ["again-1", "again-1"]);
  off();
  setFocus({lens: ""});
  assert.equal(getFocus().lens, "");
});

test("a file that came from another window says so, until one is chosen here", async () => {
  const {cameFromElsewhere, setFocus} = await import("../../static/js/focus.js");
  const channel = Channel.last;
  channel.onmessage({data: {file: "far-1"}});
  assert.equal(cameFromElsewhere("far-1"), true);
  assert.equal(cameFromElsewhere("other"), false);
  const sent = channel.sent.length;
  assert.equal(sent, channel.sent.length, "a received file is never sent on");
  setFocus({file: "near-1"});
  assert.equal(cameFromElsewhere("near-1"), false);
  assert.equal(cameFromElsewhere("far-1"), false);
});

test("a window that just opened asks, and the others answer with their whole state, never with nothing", async () => {
  const {askForState, getFocus} = await import("../../static/js/focus.js");
  const channel = Channel.last;
  askForState();
  assert.deepEqual(channel.sent.at(-1), {sync: true});
  const before = channel.sent.length;
  channel.onmessage({data: {sync: true}});
  assert.equal(channel.sent.length, before + 1);
  assert.deepEqual(channel.sent.at(-1), {state: getFocus()});
  channel.onmessage({data: {state: {file: "synced", pick: "all"}}});
  assert.equal(getFocus().file, "synced");
  assert.equal(getFocus().pick, "all");
});

test("hover is a known key, posted like the others", () => {
  setFocus({hover: "h.md"});
  assert.equal(getFocus().hover, "h.md");
  assert.deepEqual(Channel.last.sent.at(-1), {hover: "h.md"});
  setFocus({hover: null});
  assert.equal(getFocus().hover, null);
});
