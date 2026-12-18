// + New: which project is meant, what the menu says, and when the panel has to ask. No page needed.
import assert from "node:assert/strict";
import {test} from "node:test";

import {actionLabel, canCreate, contextProject, destination, landingLine, menuEntries} from "../../static/js/new-logic.js";

const T = {
  idea: {name: "idea", label: "Idea", to: "Later (dashboard)", kind: "idea"},
  note: {name: "note", label: "Learning note", to: "Library", kind: "library"},
  adr: {name: "adr", label: "Decision record", to: null, kind: "adr"},
  plan: {name: "plan", label: "Plan", to: "Workbench", kind: "workbench"},
};
const offers = {
  templates: Object.values(T),
  homes: [
    {key: "library", kind: "library", label: "Library", state: "missing", line: "k line", project: null},
    {key: "workbench", kind: "workbench", label: "Workbench", state: "ok", line: "l line", project: null},
    {key: "adr-1", kind: "adr", label: "alpha", state: "ok", line: "a line", project: "alpha"},
    {key: "adr-2", kind: "adr", label: "beta · app", state: "ok", line: "b1", project: "beta"},
    {key: "adr-3", kind: "adr", label: "beta · web", state: "missing", line: "b2", project: "beta"},
  ],
  ideas: [
    {key: "idea-a", label: "alpha", project: "alpha"}, {key: "idea-b", label: "beta", project: "beta"},
    {key: "cross", label: "shared-ws (cross-project)", project: null}, {key: "general", label: "General (no project)", project: null},
  ],
};

test("the project of the open file wins, then the lit arm's", () => {
  assert.equal(contextProject({source: "project", project: "alpha"}, "proj:beta"), "alpha");
  assert.equal(contextProject(null, "proj:beta"), "beta");
  assert.equal(contextProject({source: "workbench", project: null}, "group:beta:Core"), "beta");
  assert.equal(contextProject(undefined, "group:@workbench:Drafts"), null);
  assert.equal(contextProject({source: "library", project: null}, "src:workbench"), null);
  assert.equal(contextProject(null, null), null);
  assert.equal(contextProject({source: "project", project: "a:b"}, null), "a:b");
  // the Tree's Code and Workspaces arms (decision 0021)
  const files = [
    {id: "1", source: "project", project: "alpha", section: "code", dir: ["Suite", "mono", "Apps", "alpha"], group: "Core"},
    {id: "2", source: "project", project: "gamma", section: "code", dir: ["Suite", "mono", "Apps", "gamma"], group: "Core"},
    {id: "3", source: "code", project: null, section: "code", dir: ["Suite", "mono"], group: "Core"},
  ];
  assert.equal(contextProject(null, "ws:beta"), "beta");
  assert.equal(contextProject(null, "group:@ws/beta:Decisions"), "beta");
  assert.equal(contextProject(null, "dir:Suite/mono/Apps/alpha", files), "alpha");
  assert.equal(contextProject(null, "group:@dir/Suite/mono/Apps/alpha:Core", files), "alpha");
  assert.equal(contextProject(null, "dir:Suite/mono", files), null, "two projects below: none chosen");
  assert.equal(contextProject(null, "group:@dir/Suite/mono:Core", files), null, "only the repo's own files: no project");
  assert.equal(contextProject(null, "dir:Suite/mono/Apps/alpha"), null, "no list: none");
});

test("the menu says where each template goes; the decision record names the project", () => {
  const entries = menuEntries(offers, "alpha");
  assert.deepEqual(entries.map(e => [e.label, e.to]), [["Idea", "Later (dashboard)"], ["Learning note", "Library"], ["Decision record", "alpha"], ["Plan", "Workbench"]]);
  assert.equal(menuEntries(offers, null)[2].to, "a project");
  assert.deepEqual(menuEntries(null, null), []);
});

test("learning note, post draft and plan never ask", () => {
  for (const t of [T.note, T.plan]) {
    const d = destination(t, offers, "alpha");
    assert.equal(d.ask, false);
    assert.equal(d.choices.length, 1);
  }
  assert.equal(destination(T.note, offers, null).pick, "library");
  assert.equal(destination(T.plan, offers, null).pick, "workbench");
});

test("a decision record asks only when the project is unclear", () => {
  assert.deepEqual([destination(T.adr, offers, "alpha").ask, destination(T.adr, offers, "alpha").pick], [false, "adr-1"]);
  const several = destination(T.adr, offers, "beta");
  assert.equal(several.ask, true);
  assert.deepEqual(several.choices.map(c => c.key), ["adr-2", "adr-3"]);
  assert.equal(several.pick, "adr-2");
  const none = destination(T.adr, offers, null);
  assert.equal(none.ask, true);
  assert.equal(none.pick, null);
  assert.equal(none.choices.length, 3);
  assert.equal(destination(T.adr, offers, "gamma").pick, null, "a project with no home: choose from all");
  assert.equal(destination(T.adr, {homes: [], ideas: []}, "alpha").choices.length, 0);
});

test("an idea has its select, preselected to the project, else General", () => {
  assert.equal(destination(T.idea, offers, "beta").pick, "idea-b");
  assert.equal(destination(T.idea, offers, null).pick, "general");
  assert.equal(destination(T.idea, offers, "nope").pick, "general");
  assert.equal(destination(T.idea, offers, "beta").ask, true);
});

test("the landing line is exact, and the idea one says it is not a file", () => {
  assert.equal(landingLine(T.note, offers, "library"), "k line");
  assert.equal(landingLine(T.adr, offers, "adr-3"), "b2");
  assert.equal(landingLine(T.adr, offers, null), "");
  assert.match(landingLine(T.idea, offers, "idea-a"), /Later inbox.*not as a file.*alpha/);
  assert.equal(landingLine(T.idea, offers, "gone"), "");
});

test("Create is offered only where the folder exists or can be made", () => {
  assert.equal(canCreate({state: "ok"}), true);
  assert.equal(canCreate({state: "missing"}), true);
  for (const state of ["unset", "refused", "noparent"]) assert.equal(canCreate({state}), false);
  assert.equal(canCreate(undefined), false);
  assert.equal(actionLabel(T.idea, null), "Park in Later");
  assert.equal(actionLabel(T.note, {state: "missing"}), "Create folder and file");
  assert.equal(actionLabel(T.note, {state: "ok"}), "Create");
});
