// The Map panel's words for lost and waiting comments (the comment logic itself is isaya-core's, tested there).
import assert from "node:assert/strict";
import {test} from "node:test";

class Channel { postMessage() {} }
globalThis.BroadcastChannel = Channel;
const {lostWords, waitingWords} = await import("../../static/js/map-comments.js");

test("words", () => {
  assert.equal(lostWords(3, false), "Lost pins · 3");
  assert.equal(lostWords(1, true), "Lost pins · 1 · looking for moved files");
  assert.match(waitingWords(1), /^1 comment waits/);
  assert.match(waitingWords(2), /^2 comments wait/);
});
