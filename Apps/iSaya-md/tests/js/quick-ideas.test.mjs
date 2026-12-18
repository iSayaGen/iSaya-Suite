// Quick ideas: how the popup groups the Terminal's notes.
import assert from "node:assert/strict";
import {test} from "node:test";

import {countNotes, groupNotes} from "../../static/js/quick-ideas-logic.js";
import {leadText, sections, tileRows} from "../../static/js/pickup-logic.js";

const note = (id, ts, group = "General", text = `note ${id}`) => ({id: String(id), ts, group, text});

test("groups go by their newest note, notes newest first inside a group", () => {
  const groups = groupNotes([note(1, 10, "alpha"), note(2, 50, "beta"), note(3, 30, "alpha"), note(4, 40, "General"), note(5, 5, "beta")]);
  assert.deepEqual(groups.map(g => g.group), ["beta", "General", "alpha"]);
  assert.deepEqual(groups.map(g => g.notes.map(n => n.id)), [["2", "5"], ["4"], ["3", "1"]]);
  assert.deepEqual(groups.map(g => g.newest), [50, 40, 30]);
  assert.equal(countNotes(groups), 5);
});

test("a tie between groups goes by name; no notes give no groups", () => {
  assert.deepEqual(groupNotes([note(1, 5, "b"), note(2, 5, "a")]).map(g => g.group), ["a", "b"]);
  assert.deepEqual(groupNotes([]), []);
  assert.deepEqual(groupNotes(undefined), []);
  assert.equal(countNotes([]), 0);
});

test("odd entries are left out, a missing group is General, a missing time is the oldest", () => {
  const groups = groupNotes([null, "x", {id: 3, text: "a"}, {id: "a"}, {id: "b", text: "kept", ts: 7}, {id: "c", text: "no time", group: ""}]);
  assert.deepEqual(groups.map(g => g.group), ["General"]);
  assert.deepEqual(groups[0].notes.map(n => [n.id, n.ts]), [["b", 7], ["c", 0]]);
});

test("the text is kept exactly as it came, line breaks and markup included", () => {
  const text = "line one\nline two <b>x</b>";
  assert.equal(groupNotes([note(1, 1, "g", text)])[0].notes[0].text, text);
});

test("Pick up knows nothing of notes: no section, no lead words", () => {
  const secs = sections({files: [{id: "a", name: "a.md", source: "workbench", mtime: 1, props: {}}], changes: {list: []}});
  assert.deepEqual(secs, []);
  assert.deepEqual(tileRows(secs), []);
  assert.equal(leadText(secs, "session"), "Nothing has changed since you last looked.");
  assert.doesNotMatch(leadText(secs, "start"), /idea/);
});
