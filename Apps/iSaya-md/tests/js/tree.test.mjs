// The Tree's logic: time buckets, the folding tree, cascade columns, lanes, table sorting, quick open. No page needed.
import assert from "node:assert/strict";
import {test} from "node:test";

import {
  buildSimple, cascadeColumns, cascadeOf, cellValue, dirHints, firstDir, formatChanged, groupFiles, isOpen, keysForArm, keysForFiles, keysTo, laneRows, noteText, normalizeCascade, openKeys,
  quickFiles, sortFiles, sourceNote, tableFiles, tableScope, timeBucket, whereLabel,
} from "../../static/js/tree-logic.js";

const NOW = new Date(2026, 10, 5, 15, 30).getTime(); // Thu 5 Nov 2026, 15:30 local
const at = (day, hour = 12, minute = 0) => new Date(2026, 10, day, hour, minute).getTime() / 1000;
let n = 0;
const file = (over = {}) => ({
  id: `id${++n}`, name: "README.md", rel: "README.md", source: "project", project: "alpha", where: "workspace", group: "Core",
  mtime: at(5), title: "T", props: {}, hidden: false, ...over,
});

test("other folders are a section of their own, one node per place, and only when there are some", () => {
  const files = [file(), file({project: "profile", section: "other", name: "AGENTS.md", rel: "AGENTS.md"}), file({project: "Agent setup", section: "other", group: "Other", name: "SKILL.md", rel: "skills/a/SKILL.md"})];
  const other = buildSimple(files, []).find(n => n.source === "other");
  assert.deepEqual([other.label, other.count, other.children.map(c => [c.label, c.arm, c.count])], ["Other folders", 2, [["Agent setup", "proj:Agent setup", 1], ["profile", "proj:profile", 1]]]);
  assert.deepEqual(keysTo(buildSimple(files, []), files[1].id).slice(0, 2), ["sec:other", "other:profile"]);
  assert.equal(whereLabel(files[1]), "profile");
  assert.deepEqual(cascadeOf(files[1]), {src: "other", mid: "profile"});
  assert.deepEqual(cascadeColumns(files, [], {src: "other", mid: "profile"}).third.map(g => g.files.length), [1]);
  assert.equal(buildSimple([file()], []).some(n => n.source === "other"), false);
  assert.equal(cascadeColumns([file()], [], {}).c1.some(x => x.source === "other"), false);
});

test("time buckets follow the local calendar, not 24-hour spans", () => {
  assert.equal(timeBucket(at(5, 0, 0), NOW), "today");
  assert.equal(timeBucket(at(4, 23, 59), NOW), "yesterday");
  assert.equal(timeBucket(at(4, 0, 0), NOW), "yesterday");
  assert.equal(timeBucket(at(3, 23, 59), NOW), "week");
  assert.equal(timeBucket(at(30 - 29 /* 1 Nov */, 0, 0), NOW), "week");
  assert.equal(timeBucket(new Date(2026, 9, 29, 23, 59).getTime() / 1000, NOW), "older");
  assert.equal(timeBucket(at(5, 23, 59) + 3600 * 5, NOW), "today", "a clock ahead of ours still counts as today");
});

test("the change time is short, and a column that says Yesterday needs only the clock", () => {
  assert.equal(formatChanged(at(5, 9, 5), NOW), "09:05");
  assert.equal(formatChanged(at(4, 8, 0), NOW), "Yesterday 08:00");
  assert.equal(formatChanged(at(4, 8, 0), NOW, true), "08:00");
  assert.equal(formatChanged(at(2, 18, 40), NOW), "Mon 18:40");
  assert.equal(formatChanged(new Date(2026, 9, 12, 10).getTime() / 1000, NOW), "12 Oct");
  assert.equal(formatChanged(new Date(2025, 11, 31, 10).getTime() / 1000, NOW), "31 Dec 2025");
});

test("where a file comes from, in words", () => {
  assert.equal(whereLabel(file({project: "alpha", where: "repo"})), "alpha · repo");
  assert.equal(whereLabel(file({project: "alpha", where: "workspace"})), "alpha · ws");
  assert.equal(whereLabel(file({source: "workbench", project: null})), "Workbench");
  assert.equal(whereLabel(file({source: "code", project: null, where: "repo", repo: "suite", dir: ["suite"]})), "Code · suite");
  assert.equal(whereLabel(file({source: "code", project: null, where: "repo", repo: "suite", dir: ["suite", "Apps", "one"]})), "Code · suite / one");
});

test("same-named files show their folder, only where the name is not alone", () => {
  const a = file({rel: "docs/README.md"});
  const b = file({rel: "README.md"});
  const c = file({name: "STATUS.md", rel: "STATUS.md"});
  const other = file({project: "beta", rel: "docs/README.md"});
  assert.deepEqual([...dirHints([a, b, c, other])], [a.id]);
  assert.deepEqual([...dirHints([a, other], whereLabel)], [], "different places need no folder");
});

const SOURCES = [{source: "project", name: "alpha"}, {source: "workbench", name: "Workbench", roots: []}, {source: "library", name: "Library", missing: true}];

test("the simple tree: source, project, group, files; a where level only when a project has two places", () => {
  const files = [
    file({project: "alpha", where: "workspace", group: "Core"}),
    file({project: "alpha", where: "repo", group: "Core", name: "AGENTS.md", rel: "AGENTS.md"}),
    file({project: "beta", where: "repo", group: "Decisions", rel: "docs/decisions/0001.md", name: "0001.md"}),
    file({project: "beta", where: "repo", group: "Core", name: "AGENTS.md", rel: "AGENTS.md"}),
    file({source: "workbench", project: null, where: "folder", group: "Other", name: "plan.md", rel: "plan.md"}),
  ];
  const nodes = buildSimple(files, SOURCES);
  assert.deepEqual(nodes.map(x => x.key), ["sec:workspaces", "src:workbench", "src:library"], "no Code folder set: no Code section");
  const [projects, workbench, library] = nodes;
  assert.match(projects.hint, /No Code folder is set/);
  assert.deepEqual(projects.children.map(x => x.key), ["ws:alpha", "ws:beta"]);
  const [alpha, beta] = projects.children;
  assert.deepEqual(alpha.also, ["proj:alpha"], "the Map's project arm unfolds it too");
  assert.deepEqual(alpha.children.map(x => x.type), ["where", "where"]);
  assert.deepEqual(alpha.children.map(x => x.key), ["where:alpha:workspace", "where:alpha:repo"]);
  assert.deepEqual(beta.children.map(x => [x.type, x.label, x.arm, x.chips]), [["group", "Core", "group:@ws/beta:Core", true], ["group", "Decisions", "group:@ws/beta:Decisions", true]]);
  assert.equal(workbench.children[0].arm, "group:@workbench:Other", "Workbench groups light through their @workbench scope");
  assert.equal(workbench.children[0].head, false, "one group needs no heading");
  assert.equal(library.note, "missing");
  assert.equal(noteText("library", library.note), "No Library folder yet. + New makes the first note.");
  assert.equal(buildSimple(files, SOURCES, "workbench").length, 1);
});

test("a repo level names its repo when all its files share one; the fold key stays the same", () => {
  const ws = file({project: "alpha", where: "workspace"});
  const one = buildSimple([ws, file({project: "alpha", where: "repo", repo: "mono"})], SOURCES)[0].children[0];
  assert.deepEqual(one.children.map(x => [x.key, x.label]), [["where:alpha:workspace", "workspace"], ["where:alpha:repo", "repo · mono"]]);
  const two = buildSimple([ws, file({project: "alpha", where: "repo", repo: "mono"}), file({project: "alpha", where: "repo", repo: "plugins"})], SOURCES)[0].children[0];
  assert.equal(two.children[1].label, "repo", "two repos: the plain word");
  const none = buildSimple([ws, file({project: "alpha", where: "repo"})], SOURCES)[0].children[0];
  assert.equal(none.children[1].label, "repo", "no name known: the plain word");
});

test("fold keys to a file and to an arm", () => {
  const a = file({project: "alpha", where: "workspace"});
  const b = file({project: "alpha", where: "repo", group: "Decisions", name: "0001.md", rel: "docs/decisions/0001.md"});
  const c = file({source: "workbench", project: null, where: "folder", group: "Other", name: "p.md", rel: "p.md"});
  const nodes = buildSimple([a, b, c], SOURCES);
  assert.deepEqual(keysTo(nodes, b.id), ["sec:workspaces", "ws:alpha", "where:alpha:repo", "fold:@ws/alpha:repo:Decisions"]);
  assert.deepEqual(keysTo(nodes, c.id), ["src:workbench"], "a group without a heading has no fold");
  assert.equal(keysTo(nodes, "nope"), null);
  assert.deepEqual(keysForArm(nodes, "proj:alpha").sort(), ["sec:workspaces", "where:alpha:repo", "where:alpha:workspace", "ws:alpha"]);
  assert.deepEqual(keysForArm(nodes, "group:@ws/alpha:Decisions").sort(), ["fold:@ws/alpha:repo:Decisions", "sec:workspaces", "where:alpha:repo", "ws:alpha"]);
  assert.deepEqual(keysForArm(nodes, "src:workbench"), ["src:workbench"]);
  assert.deepEqual(keysForArm(nodes, null), []);
});

test("fold keys above every search hit", () => {
  const a = file({project: "alpha", where: "repo", name: "hit.md", rel: "hit.md"});
  const b = file({project: "beta", where: "repo", name: "miss.md", rel: "miss.md"});
  const c = file({source: "workbench", project: null, where: "folder", group: "Other", name: "hit2.md", rel: "hit2.md"});
  const nodes = buildSimple([a, b, c], SOURCES);
  assert.deepEqual(keysForFiles(nodes, f => f.name.startsWith("hit")).sort(), ["fold:@ws/alpha:repo:Core", "sec:workspaces", "src:workbench", "ws:alpha"]);
  assert.deepEqual(keysForFiles(nodes, () => false), []);
});

test("Versions comes last and starts folded; the other groups start open; one fold per place", () => {
  const files = [
    file({group: "Versions", rel: "versions/v1/a.md", name: "a.md"}), file({group: "Other", rel: "x.md", name: "x.md"}), file(),
    file({where: "repo"}),
  ];
  assert.deepEqual(groupFiles(files).map(g => g.group), ["Core", "Other", "Versions"]);
  const [ws, repo] = buildSimple(files, SOURCES)[0].children[0].children;
  const [core, other, versions] = ws.children;
  assert.notEqual(core.key, repo.children[0].key, "folding Core in the workspace leaves Core in the repo");
  const open = new Set(), shut = new Set();
  assert.deepEqual([core, other, versions].map(g => isOpen(g, open, shut)), [true, true, false]);
  assert.equal(openKeys(open, shut, [versions.key]), true);
  assert.equal(isOpen(versions, open, shut), true);
  assert.equal(openKeys(open, shut, [versions.key]), false);
  shut.add(core.key);
  assert.equal(isOpen(core, open, shut), false);
  assert.equal(openKeys(open, shut, [core.key]), true);
  assert.equal(isOpen(core, open, shut), true);
});

test("source notes: missing, refused, empty", () => {
  assert.equal(sourceNote("library", SOURCES, 0), "missing");
  assert.equal(sourceNote("library", [], 0), "missing", "a source that is not set at all says so too");
  assert.equal(sourceNote("workbench", SOURCES, 0), "empty");
  assert.equal(sourceNote("workbench", SOURCES, 3), null);
  assert.equal(sourceNote("workbench", [{source: "workbench", refused: true}], 0), "refused");
  assert.equal(sourceNote("project", SOURCES, 0), "empty");
});

test("cascade: columns follow the choice, and a bad choice falls back", () => {
  const files = [
    file({project: "beta"}), file({project: "alpha"}), file({project: "alpha", group: "Other", name: "x.md", rel: "x.md"}),
    file({source: "workbench", project: null, group: "Other", name: "p.md", rel: "p.md"}),
  ];
  assert.deepEqual(normalizeCascade(files, {}), {src: "workspaces", mid: "alpha"});
  assert.deepEqual(normalizeCascade(files, {src: "workbench", mid: "nonsense"}), {src: "workbench", mid: "Other"});
  assert.deepEqual(normalizeCascade([], {}), {src: "workspaces", mid: null});
  const cols = cascadeColumns(files, SOURCES, {src: "workspaces", mid: "alpha"});
  assert.deepEqual(cols.c1.map(c => [c.label, c.count]), [["Workspaces", 3], ["Workbench", 1], ["Library", 0]]);
  assert.deepEqual(cols.items.map(i => [i.label, i.count, i.arm]), [["alpha", 2, "ws:alpha"], ["beta", 1, "ws:beta"]]);
  assert.deepEqual(cols.third.map(g => g.group), ["Core", "Other"]);
  const workbench = cascadeColumns(files, SOURCES, {src: "workbench", mid: "Other"});
  assert.deepEqual(workbench.items.map(i => i.arm), ["group:@workbench:Other"]);
  assert.deepEqual(workbench.third.map(g => [g.group, g.files.length]), [[null, 1]]);
  assert.deepEqual(cascadeOf(files[3]), {src: "workbench", mid: "Other"});
});

test("lanes: a lane per project, Workbench and Library always, newest first in each time column", () => {
  const files = [
    file({project: "alpha", mtime: at(5, 8)}), file({project: "alpha", mtime: at(5, 14), name: "b.md", rel: "b.md"}),
    file({project: "alpha", mtime: at(4, 10), name: "c.md", rel: "c.md"}),
    file({project: "alpha", mtime: new Date(2026, 8, 1).getTime() / 1000, name: "d.md", rel: "d.md"}),
    file({source: "workbench", project: null, mtime: at(2)}),
  ];
  const rows = laneRows(files, SOURCES, NOW);
  assert.deepEqual(rows.map(r => r.key), ["proj:alpha", "src:workbench", "src:library"]);
  assert.deepEqual(rows[0].cells.map(c => c.map(f => f.name)), [["b.md", "README.md"], ["c.md"], [], ["d.md"]]);
  assert.deepEqual(rows[1].cells.map(c => c.length), [0, 0, 1, 0]);
  assert.equal(rows[2].note, "missing");
  assert.equal(rows[0].note, null);
});

test("table: empty cells last, either direction; Changed starts newest first; ties keep path order", () => {
  const a = file({name: "a.md", rel: "a.md", props: {topic: "zebra"}, mtime: at(1)});
  const b = file({name: "b.md", rel: "b.md", props: {topic: "apple"}, mtime: at(3)});
  const c = file({name: "c.md", rel: "c.md", props: {}, mtime: at(2)});
  const d = file({name: "d.md", rel: "d.md", props: {topic: "apple"}, mtime: at(2)});
  const names = (key, dir) => sortFiles([a, b, c, d], key, dir).map(f => f.name);
  assert.deepEqual(names("topic", 1), ["b.md", "d.md", "a.md", "c.md"]);
  assert.deepEqual(names("topic", -1), ["a.md", "b.md", "d.md", "c.md"]);
  assert.deepEqual(names("mtime", firstDir("mtime")), ["b.md", "c.md", "d.md", "a.md"]);
  assert.deepEqual(names("name", 1), ["a.md", "b.md", "c.md", "d.md"]);
  assert.deepEqual(sortFiles([file({props: {tags: ["x", "y"]}})], "tags", 1).length, 1);
});

test("table scope: Library, unless it has no files; a choice stays", () => {
  const know = file({source: "library", project: null});
  const proj = file();
  assert.equal(tableScope([proj], null), "all");
  assert.equal(tableScope([proj, know], null), "library");
  assert.equal(tableScope([proj, know], "all"), "all");
  assert.equal(tableScope([proj], "library"), "library");
  assert.deepEqual(tableFiles([proj, know], "library"), [know]);
  assert.deepEqual(tableFiles([proj, know], "all"), [proj, know]);
});

test("quick open: newest eight without text; name hits first with text", () => {
  const files = Array.from({length: 12}, (_, i) => file({name: `f${i}.md`, rel: `f${i}.md`, mtime: at(1) + i}));
  assert.deepEqual(quickFiles(files, "").map(f => f.name), ["f11.md", "f10.md", "f9.md", "f8.md", "f7.md", "f6.md", "f5.md", "f4.md"]);
  const deep = file({name: "x.md", rel: "notes/f3-things.md", path: "root/notes/f3-things.md", mtime: at(5)});
  const list = quickFiles([...files, deep], "f3");
  assert.equal(list[0].name, "f3.md", "a hit in the name comes before a hit in the path");
  assert.ok(list.includes(deep));
  assert.deepEqual(quickFiles(files, "zzz"), []);
});

// ---- Lanes: By agents / By you, and the marks ----

test("lane chips: All shows every file, By agents and By you what that side changed last, new or not", async () => {
  const {laneBy, laneFilter, laneMode, LANE_MODES} = await import("../../static/js/tree-logic.js");
  const a = file({name: "a.md"}), b = file({name: "b.md"}), c = file({name: "c.md"}), d = file({name: "d.md"});
  const changes = {byId: new Map([[a.id, {by: "agent"}], [b.id, {by: "you"}]]), byAgent: new Set([b.id, c.id])};
  const files = [a, b, c, d];
  assert.deepEqual(laneFilter(files, changes, "all"), files);
  assert.deepEqual(laneFilter(files, changes, "agent"), [a, c], "a is new and an agent's, c is seen but still an agent's");
  assert.deepEqual(laneFilter(files, changes, "you"), [b, d], "a new file's own row wins; what the log does not know is the person's");
  assert.equal(laneBy(d.id, changes), "you");
  assert.deepEqual(laneFilter(files, {byId: new Map(), byAgent: new Set()}, "agent"), []);
  assert.deepEqual(laneFilter(files, changes, "nonsense"), files);
  assert.deepEqual(LANE_MODES.map(m => m[0]), ["all", "agent", "you"]);
  assert.equal(laneMode("agent"), "agent");
  assert.equal(laneMode("x"), "all");
  assert.equal(laneMode(undefined), "all");
});

test("lanes with a chip on leave out a lane with nothing to show", () => {
  const one = file({project: "alpha"});
  const quiet = laneRows([one], [], NOW);
  assert.deepEqual(quiet.map(r => r.label), ["alpha", "Workbench", "Library"]);
  const only = laneRows([one], [], NOW, true);
  assert.deepEqual(only.map(r => r.label), ["alpha"]);
  assert.deepEqual(laneRows([], [], NOW, true), []);
});


// ---- the Code and Workspaces sections (decision 0021) ----
const CODE_SOURCES = [...SOURCES, {source: "code", name: "Code", folder: "C:\\Code", roots: []}];
const codeFile = (over = {}) => file({section: "code", where: "repo", ...over});

test("Code mirrors the folders: suite > repo > project folder, subfolders before groups; counts hold everything below", () => {
  const files = [
    codeFile({source: "code", project: null, repo: "mono", dir: ["Suite", "mono"], name: "README.md", rel: "README.md"}),
    codeFile({source: "code", project: null, repo: "mono", dir: ["Suite", "mono"], group: "Other", name: "x.md", rel: "docs/x.md"}),
    codeFile({project: "alpha", repo: "mono", dir: ["Suite", "mono", "Apps", "alpha"]}),
    codeFile({source: "code", project: null, repo: "lone", dir: ["lone"], ignored: true, group: "Drafts", name: "d.md", rel: "drafts/d.md"}),
    file({project: "alpha", section: "workspaces"}),
    file({project: "beta", section: "workspaces"}),
  ];
  const nodes = buildSimple(files, CODE_SOURCES);
  assert.deepEqual(nodes.map(x => [x.key, x.count]), [["sec:code", 4], ["sec:workspaces", 2], ["src:workbench", 0], ["src:library", 0]]);
  assert.equal(nodes[1].hint, undefined, "a Code folder is set: no hint");
  const [lone, suite] = nodes[0].children;
  assert.deepEqual([lone.label, lone.repo, lone.count, suite.label, suite.repo, suite.count], ["lone", true, 1, "Suite", false, 3]);
  const mono = suite.children[0];
  assert.deepEqual(mono.children.map(c => [c.type, c.label]), [["dir", "Apps"], ["group", "Core"], ["group", "Other"]]);
  assert.deepEqual([mono.key, mono.arm, mono.repo, mono.count], ["dir:Suite/mono", "dir:Suite/mono", true, 3]);
  const alpha = mono.children[0].children[0];
  assert.deepEqual([alpha.label, alpha.project, alpha.link, alpha.also], ["alpha", "alpha", "ws:alpha", ["proj:alpha"]]);
  assert.equal(mono.children[1].arm, "group:@dir/Suite/mono:Core");
  const [wsAlpha, wsBeta] = nodes[1].children;
  assert.deepEqual([wsAlpha.link, wsBeta.link], ["dir:Suite/mono/Apps/alpha", null], "→ code only where the project has a code folder in Code");
  assert.deepEqual(keysTo(nodes, files[2].id), ["sec:code", "dir:Suite", "dir:Suite/mono", "dir:Suite/mono/Apps", "dir:Suite/mono/Apps/alpha"]);
  assert.deepEqual(keysForArm(nodes, "proj:alpha").sort(), ["dir:Suite", "dir:Suite/mono", "dir:Suite/mono/Apps", "dir:Suite/mono/Apps/alpha", "sec:code", "sec:workspaces", "ws:alpha"]);
  assert.deepEqual(buildSimple(files, CODE_SOURCES, "code").map(x => x.key), ["sec:code"]);
  assert.deepEqual(buildSimple([], CODE_SOURCES)[0].note, "empty");
});

test("arms: a folder lights everything below it, only in Code; ws and section arms keep to their section", async () => {
  const {inArm, armName} = await import("../../static/js/select.js");
  const a = codeFile({project: "alpha", dir: ["Suite", "mono", "Apps", "alpha"]});
  const r = codeFile({source: "code", project: null, dir: ["Suite", "mono"]});
  const w = file({project: "alpha", section: "workspaces"});
  const old = file({project: "alpha"}); // a server that sends no section: Workspaces
  assert.deepEqual([a, r, w, old].map(f => inArm(f, "dir:Suite/mono")), [true, true, false, false]);
  assert.deepEqual([a, r].map(f => inArm(f, "dir:Suite/mon")), [false, false], "a folder is matched by whole names");
  assert.deepEqual([a, r, w, old].map(f => inArm(f, "ws:alpha")), [false, false, true, true]);
  assert.deepEqual([a, r, w].map(f => inArm(f, "proj:alpha")), [true, false, true], "the Map's project arm still lights both places");
  assert.deepEqual([a, r, w].map(f => inArm(f, "sec:code")), [true, true, false]);
  assert.deepEqual([a, r, w].map(f => inArm(f, "group:@dir/Suite/mono:Core")), [false, true, false]);
  assert.deepEqual([a, w].map(f => inArm(f, "group:@ws/alpha:Core")), [false, true]);
  assert.equal(inArm(r, "src:code"), true);
  assert.deepEqual(["dir:Suite/mono", "ws:alpha", "sec:code", "group:@dir/Suite/mono:Core", "group:@ws/alpha:Core"].map(armName),
    ["mono", "alpha · workspace", "Code", "mono · Core", "alpha · Core"]);
});

test("cascade, lanes and table with a Code folder", () => {
  const files = [
    codeFile({project: "alpha", repo: "mono", dir: ["Suite", "mono", "Apps", "alpha"]}),
    codeFile({source: "code", project: null, repo: "mono", dir: ["Suite", "mono"], name: "R.md", rel: "R.md"}),
    file({project: "alpha", section: "workspaces"}),
  ];
  const cols = cascadeColumns(files, CODE_SOURCES, {src: "code"});
  assert.deepEqual(cols.c1.map(c => [c.label, c.count]), [["Code", 2], ["Workspaces", 1], ["Workbench", 0], ["Library", 0]]);
  assert.deepEqual(cols.items.map(i => [i.label, i.title, i.arm]), [["mono", "Suite/mono", "dir:Suite/mono"], ["alpha", "Suite/mono/Apps/alpha", "dir:Suite/mono/Apps/alpha"]]);
  assert.deepEqual(cols.third.map(g => g.files.map(f => f.name)), [["R.md"]]);
  assert.deepEqual(cascadeOf(files[0]), {src: "code", mid: "Suite/mono/Apps/alpha"});
  assert.deepEqual(laneRows(files, CODE_SOURCES, NOW).map(r => [r.key, r.count]), [["proj:alpha", 2], ["src:code", 1], ["src:workbench", 0], ["src:library", 0]]);
  assert.equal(whereLabel(files[1]), "Code · mono");
  assert.deepEqual(files.map(f => cellValue(f, "section")), ["Code", "Code", "Workspaces"]);
});

test("Workspaces: projects whose code shares a repo sit under a heading named after it; the rest stay at the top", () => {
  const files = [
    file({project: "md", section: "workspaces"}), file({project: "md", section: "code", where: "repo", repo: "iSaya", dir: ["S", "iSaya", "Apps", "md"]}),
    file({project: "term", section: "workspaces"}), file({project: "term", section: "code", where: "repo", repo: "iSaya", dir: ["S", "iSaya", "Apps", "term"]}),
    file({project: "zen", section: "workspaces"}), file({project: "Alpha", section: "workspaces"}),
  ];
  const ws = buildSimple(files, CODE_SOURCES)[1];
  assert.deepEqual(ws.children.map(c => [c.type, c.label, c.count]), [["proj", "Alpha", 1], ["repo", "iSaya", 2], ["proj", "zen", 1]]);
  const head = ws.children[1];
  assert.deepEqual([head.key, head.arm, head.children.map(c => c.key)], ["wsrepo:iSaya", null, ["ws:md", "ws:term"]]);
  const nodes = buildSimple(files, CODE_SOURCES);
  assert.deepEqual(keysTo(nodes, files[0].id), ["sec:workspaces", "wsrepo:iSaya", "ws:md", "fold:@ws/md:workspace:Core"], "a file under a heading unfolds it too");
  assert.ok(keysForArm(nodes, "proj:md").includes("wsrepo:iSaya"));
});
