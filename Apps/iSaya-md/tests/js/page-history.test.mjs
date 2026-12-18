// The Page's Back list: pure, so every rule is checked here.
import assert from "node:assert/strict";
import {test} from "node:test";

import {createHistory} from "../../static/js/page-history.js";

// Walks the files in order, as the page would: each step leaves the file before for the next one.
function walk(trail, ids, top = 0) {
  for (let i = 1; i < ids.length; i++) trail.push({id: ids[i - 1], top}, ids[i]);
}

test("an empty list gives nothing back", () => {
  const trail = createHistory();
  assert.equal(trail.size(), 0);
  assert.equal(trail.peekBack(), null);
  assert.equal(trail.back(), null);
});

test("each file left is kept with its scroll, newest first back", () => {
  const trail = createHistory();
  trail.push({id: "a", top: 120}, "b");
  trail.push({id: "b", top: 40}, "c");
  assert.equal(trail.size(), 2);
  assert.deepEqual(trail.peekBack(), {id: "b", top: 40});
  assert.equal(trail.size(), 2, "peekBack changes nothing");
  assert.deepEqual(trail.back(), {id: "b", top: 40});
  trail.push({id: "c", top: 0}, "b"); // the move Back started
  assert.deepEqual(trail.back(), {id: "a", top: 120});
  trail.push({id: "b", top: 0}, "a");
  assert.equal(trail.size(), 0);
  assert.equal(trail.back(), null);
});

test("going Back never pushes the file it leaves", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c"]);
  assert.equal(trail.back().id, "b");
  trail.push({id: "c", top: 5}, "b");
  assert.deepEqual(trail.peekBack(), {id: "a", top: 0});
  assert.equal(trail.size(), 1);
});

test("after the Back move, a later visit to that file by another way is recorded", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c"]);
  trail.back(); // to b
  trail.push({id: "c", top: 0}, "b");
  trail.push({id: "b", top: 0}, "d"); // a link
  trail.push({id: "d", top: 0}, "b"); // b again, from the Tree: d is kept
  assert.deepEqual([trail.back().id, trail.back().id], ["d", "b"]);
});

test("a Back whose move never arrives does not swallow the next push", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c"]);
  trail.back(); // to b, but the page went elsewhere (another window, a quick click)
  trail.push({id: "c", top: 0}, "x");
  trail.push({id: "x", top: 0}, "b"); // b now is a visit like any other
  assert.deepEqual(trail.peekBack(), {id: "x", top: 0});
});

test("rapid double Back walks two steps and keeps neither file left", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c", "d"]);
  assert.equal(trail.back().id, "c");
  trail.push({id: "d", top: 0}, "c");
  assert.equal(trail.back().id, "b");
  trail.push({id: "c", top: 0}, "b");
  assert.deepEqual(trail.peekBack(), {id: "a", top: 0});
  assert.equal(trail.size(), 1);
});

test("the same id twice in a row is one entry, the newest scroll wins", () => {
  const trail = createHistory();
  trail.push({id: "a", top: 10}, "b");
  trail.push({id: "a", top: 70}, "c"); // the list did not see b: a was left once more
  assert.equal(trail.size(), 1);
  assert.deepEqual(trail.peekBack(), {id: "a", top: 70});
  trail.push({id: "c", top: 0}, "a");
  trail.push({id: "a", top: 0}, "c");
  assert.equal(trail.size(), 3, "not in a row: kept");
});

test("leaving a file for itself keeps nothing", () => {
  const trail = createHistory();
  trail.push({id: "a", top: 10}, "a");
  assert.equal(trail.size(), 0);
});

test("at most 50 entries: the oldest go first", () => {
  const trail = createHistory();
  for (let i = 0; i < 60; i++) trail.push({id: `f${i}`, top: i}, `f${i + 1}`);
  assert.equal(trail.size(), 50);
  assert.deepEqual(trail.peekBack(), {id: "f59", top: 59});
  let last;
  for (let entry = trail.back(); entry; entry = trail.back()) last = entry;
  assert.deepEqual(last, {id: "f10", top: 10});
});

test("max can be set", () => {
  const trail = createHistory({max: 2});
  walk(trail, ["a", "b", "c", "d"]);
  assert.equal(trail.size(), 2);
  assert.equal(trail.back().id, "c");
});

test("files that are gone are skipped, and dropped on the way", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c", "d"]);
  const known = id => id !== "c" && id !== "b";
  assert.deepEqual(trail.peekBack(known), {id: "a", top: 0});
  assert.equal(trail.size(), 3, "peekBack drops nothing");
  assert.equal(trail.back(known).id, "a");
  assert.equal(trail.size(), 0);
});

test("when no entry is known, back gives nothing and the list is empty", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c"]);
  assert.equal(trail.peekBack(() => false), null);
  assert.equal(trail.back(() => false), null);
  assert.equal(trail.size(), 0);
});

test("a bad entry or scroll is not kept as it is", () => {
  const trail = createHistory();
  trail.push(null, "b");
  trail.push({id: "", top: 1}, "b");
  trail.push({top: 1}, "b");
  assert.equal(trail.size(), 0);
  trail.push({id: "a", top: NaN}, "b");
  assert.deepEqual(trail.peekBack(), {id: "a", top: 0});
});

test("a returned entry is a copy: changing it changes nothing", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c"]);
  trail.peekBack().id = "z";
  assert.equal(trail.peekBack().id, "b");
});

test("clear empties the list and forgets a Back on its way", () => {
  const trail = createHistory();
  walk(trail, ["a", "b", "c"]);
  trail.back(); // to b
  trail.clear();
  assert.equal(trail.size(), 0);
  trail.push({id: "c", top: 0}, "b"); // would have been the Back move: now an ordinary visit
  assert.deepEqual(trail.peekBack(), {id: "c", top: 0});
});

test("each list is its own: one per window", () => {
  const one = createHistory();
  const two = createHistory();
  one.push({id: "a", top: 0}, "b");
  assert.equal(two.size(), 0);
});
