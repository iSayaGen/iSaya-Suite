// Pick up: which sections exist, what they list, what the lead says, and when the page opens it by itself.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";

import {
  BREAKS, FIRST_LIMIT, FOLD_KEY, SHOWN, backlogBlocks, boxKey, breakSeconds, cardKey, commentWords, dateLine, groupBacklog, inBacklog, inTestFolder, isParked, kindOf, leadText, listedIds, needsCount, parseBreak, parseFold, sections, serializeFold, startMode, tileRows,
} from "../../static/js/pickup-logic.js";
import {withStatus} from "../../static/js/file-status.js";

let n = 0;
const file = (over = {}) => ({id: `id${++n}`, name: `f${n}.md`, source: "project", project: "alpha", where: "workspace", mtime: 1000 + n, props: {}, ...over});

test("empty sections are left out, and nothing changed is one quiet line", () => {
  const files = [file(), file()];
  assert.deepEqual(sections({files, changes: {list: []}, mode: "start"}), []);
  assert.equal(leadText([], "start"), "Nothing has changed since your last visit.");
  assert.equal(leadText([], "session"), "Nothing has changed since you last looked.");
  assert.equal(leadText([], "break"), "Nothing has changed since your last visit.");
});

test("Needs you stays out until something brings pins; then it comes first", () => {
  const a = file(), b = file();
  assert.equal(sections({files: [a, b], changes: {list: []}}).some(s => s.key === "needs"), false);
  const secs = sections({files: [a, b], changes: {list: [{id: b.id, by: "you", mtime: 5}]}, needs: [{id: a.id, reason: "only you can decide"}, {id: "gone", reason: "x"}]});
  assert.deepEqual(secs.map(s => s.key), ["changed", "needs"]);
  assert.equal(secs[1].rows.length, 1);
  assert.equal(secs[1].rows[0].reason, "only you can decide");
  assert.equal(needsCount(secs), 1);
  assert.equal(needsCount([]), 0);
});

test("Changed keeps the server's order and says by agent or by you; files that are gone or hidden from the list are dropped", () => {
  const a = file(), b = file(), c = file();
  const secs = sections({files: [a, b], changes: {list: [{id: c.id, by: "agent", mtime: 9}, {id: b.id, by: "agent", mtime: 8}, {id: a.id, by: "you", mtime: 7}]}, mode: "start"});
  assert.equal(secs.length, 1);
  assert.equal(secs[0].title, "Changed since your last visit");
  assert.deepEqual(secs[0].rows.map(r => [r.file.id, r.by]), [[b.id, "agent"], [a.id, "you"]]);
});

test("the heading reads 'since you last looked' during a session", () => {
  const a = file();
  assert.equal(sections({files: [a], changes: {list: [{id: a.id, by: "you", mtime: 1}]}, mode: "session"})[0].title, "Changed since you last looked");
});

test("In progress lists files with status: draft, newest first", () => {
  const old = file({props: {status: "draft"}, mtime: 5}), fresh = file({props: {status: " Draft "}, mtime: 50}), done = file({props: {status: "active"}}), none = file();
  const secs = sections({files: [old, done, fresh, none], changes: {list: []}});
  assert.deepEqual(secs.map(s => s.key), ["progress"]);
  assert.deepEqual(secs[0].rows.map(r => r.file.id), [fresh.id, old.id]);
});

test("a long section is cut, and says how many were left out", () => {
  const files = Array.from({length: SHOWN + 7}, () => file({props: {status: "draft"}}));
  const [s] = sections({files, changes: {list: []}});
  assert.equal(s.rows.length, SHOWN);
  assert.equal(s.more, 7);
});

test("the very first start lists only the newest files", () => {
  const files = Array.from({length: FIRST_LIMIT + 4}, () => file());
  const secs = sections({files, changes: {list: []}, mode: "first"});
  assert.deepEqual(secs.map(s => s.key), ["recent"]);
  assert.equal(secs[0].rows.length, FIRST_LIMIT);
  assert.ok(secs[0].rows[0].file.mtime >= secs[0].rows[1].file.mtime);
  assert.deepEqual(sections({files: [], changes: {list: []}, mode: "first"}), []);
  assert.match(leadText(secs, "first"), /Start with a recent change/);
  assert.match(leadText([], "first"), /no files/);
});

test("the lead counts what there is and leaves out what there is not", () => {
  const a = file(), b = file({props: {status: "draft"}});
  const secs = sections({files: [a, b], changes: {list: [{id: a.id, by: "agent", mtime: 1}]}, mode: "start"});
  assert.equal(leadText(secs, "start"), "1 changed since your last visit · 1 in progress. They glow on the Map; point at one to find it.");
});

test("a file listed twice glows once", () => {
  const a = file({props: {status: "draft"}});
  const secs = sections({files: [a], changes: {list: [{id: a.id, by: "you", mtime: 1}]}});
  assert.equal(secs.reduce((sum, s) => sum + s.rows.length, 0), 2);
  assert.deepEqual([...listedIds(secs)], [a.id]);
});

test("the date line", () => {
  assert.equal(dateLine(new Date(2026, 10, 4, 9, 0).getTime()), "Wednesday · 4 November");
});

test("the break setting: off, 30 min or 2 h, and anything else is the default", () => {
  assert.deepEqual(BREAKS.map(b => b[0]), ["off", "30", "120"]);
  assert.equal(parseBreak("120"), "120");
  assert.equal(parseBreak("nonsense"), "30");
  assert.equal(parseBreak(null), "30");
  assert.equal(breakSeconds("off"), 0);
  assert.equal(breakSeconds("30"), 1800);
  assert.equal(breakSeconds("120"), 7200);
});

test("when the page opens Pick up by itself", () => {
  assert.equal(startMode(null, "30"), null);
  assert.equal(startMode({first_run: true, first_day: true, away: null}, "off"), "first");
  assert.equal(startMode({first_run: false, first_day: true, away: 10}, "off"), "start", "the first start of the day opens it whatever the break says");
  assert.equal(startMode({first_run: false, first_day: false, away: 1799}, "30"), null);
  assert.equal(startMode({first_run: false, first_day: false, away: 1800}, "30"), "break");
  assert.equal(startMode({first_run: false, first_day: false, away: 5000}, "120"), null);
  assert.equal(startMode({first_run: false, first_day: false, away: 7200}, "120"), "break");
  assert.equal(startMode({first_run: false, first_day: false, away: 99999}, "off"), null);
  assert.equal(startMode({first_run: false, first_day: false, away: null}, "30"), null);
});

test("what the server left out of its list still counts", () => {
  const a = {id: "a", name: "a.md", source: "workbench", mtime: 2, props: {}};
  const secs = sections({files: [a], changes: {list: [{id: "a", by: "you", mtime: 2}], more: 7}, mode: "session"});
  assert.equal(secs[0].more, 7);
  assert.match(leadText(secs, "session"), /^8 changed since you last looked/);
});

test("Open comments: after Changed, before In progress, one row per file, counts in words", () => {
  const a = file(), b = file({props: {status: "draft"}}), c = file();
  const secs = sections({
    files: [a, b, c],
    changes: {list: [{id: c.id, by: "agent", mtime: 5}]},
    needs: [{id: a.id, reason: "q"}],
    unfinished: [{id: a.id, open: 2, sent: 1, review: 0}, {id: b.id, open: 0, sent: 0, review: 1}, {id: "gone", open: 1, sent: 0, review: 0}],
    mode: "session",
  });
  assert.deepEqual(secs.map(s => s.key), ["progress", "changed", "comments", "needs"]);
  assert.deepEqual(tileRows(secs).map(row => row.map(s => s.key)), [["progress", "changed"], ["comments", "needs"]], "the files on top, the comments below");
  assert.deepEqual(tileRows(secs.filter(s => s.key === "needs")).map(row => row.map(s => s.key)), [["needs"]], "a row with nothing in it is left out");
  const sec = secs[2];
  assert.equal(sec.title, "Open comments");
  assert.equal(sec.sub, "Not ticked off yet");
  assert.deepEqual(sec.rows.map(r => [r.file.id, r.words]), [[a.id, "2 open · 1 sent"], [b.id, "1 to review"]]);
  assert.equal(needsCount(secs), 1); // the calm count stays Needs you only
  assert.ok(listedIds(secs).has(b.id));
});

test("commentWords leaves out the zeros", () => {
  assert.equal(commentWords({open: 2, sent: 1, review: 1}), "2 open · 1 sent · 1 to review");
  assert.equal(commentWords({open: 0, sent: 3, review: 0}), "3 sent");
});

test("Open comments: empty section is not shown, the lead names it, and the first start lists only recent files", () => {
  const a = file(), b = file();
  assert.equal(sections({files: [a], changes: {list: []}, unfinished: [], mode: "start"}).length, 0);
  const secs = sections({files: [a, b], changes: {list: []}, unfinished: [{id: a.id, open: 1, sent: 0, review: 0}, {id: b.id, open: 0, sent: 1, review: 0}], mode: "start"});
  assert.equal(leadText(secs, "start"), "2 with open comments. They glow on the Map; point at one to find it.");
  const first = sections({files: [a, b], changes: {list: []}, unfinished: [{id: a.id, open: 1, sent: 0, review: 0}], mode: "first"});
  assert.deepEqual(first.map(s => s.key), ["recent"]);
});

test("Backlog: status: backlog, any case, newest first, with its kind", () => {
  const old = file({props: {status: "backlog", kind: "todo"}, mtime: 5}), fresh = file({props: {status: " Backlog ", kind: "plan"}, mtime: 50}), other = file({props: {status: "active"}});
  const secs = sections({files: [old, other, fresh], changes: {list: []}});
  assert.deepEqual(secs.map(s => s.key), ["backlog"]);
  assert.equal(secs[0].title, "Backlog");
  assert.equal(secs[0].sub, "Waiting to be picked up");
  assert.deepEqual(secs[0].rows.map(r => [r.file.id, r.kind]), [[fresh.id, "plan"], [old.id, "todo"]]);
});

test("Backlog: the folder does not count, only the status does", () => {
  const none = file({rel: "drafts/idea.md"}), empty = file({rel: "drafts/d.md", props: {status: ""}}), asked = file({rel: "drafts/e.md", props: {status: "backlog"}});
  const secs = sections({files: [none, empty, asked], changes: {list: []}});
  assert.deepEqual(secs.map(s => [s.key, s.rows.map(r => r.file.id)]), [["backlog", [asked.id]]]);
  assert.equal(inBacklog(none), false);
});

test("test data: files in tests, fixtures, corpus or templates folders (any case, any depth inside the root) stay out of the status boxes", () => {
  const rels = ["tests/a.md", "fixtures/b.md", "design/parser-golden/corpus/c.md", "templates/d.md", "design/Fixtures/e.md", "TESTS/deep/f.md"];
  const data = rels.flatMap(rel => ["backlog", "draft", "parked"].map(status => file({rel, props: {status}})));
  assert.deepEqual(sections({files: data, changes: {list: []}, mode: "start"}), []);
  assert.ok(data.every(inTestFolder));
});

test("test data: only folders count, only inside the root, and only the four names", () => {
  const kept = [
    file({rel: "templates.md", props: {status: "backlog"}}), // a file, not a folder
    file({rel: "mytests/a.md", props: {status: "backlog"}}),
    file({rel: "test/a.md", props: {status: "backlog"}}),
    file({path: "C:/Code/tests/proj/a.md", rel: "a.md", props: {status: "backlog"}}), // the folder is above the root
  ];
  const secs = sections({files: kept, changes: {list: []}});
  assert.deepEqual(secs.map(s => [s.key, s.rows.length]), [["backlog", kept.length]]);
  assert.ok(kept.every(f => !inTestFolder(f)));
  assert.equal(inTestFolder(file({path: "C:/x/fixtures/a.md"})), true, "a row without rel falls back to its path");
});

test("test data: Changed, Open comments and Needs you still list it, and the Map does not light it as a status file", () => {
  const t = file({rel: "fixtures/a.md", props: {status: "draft"}});
  const secs = sections({files: [t], changes: {list: [{id: t.id, by: "agent", mtime: 5}]}, unfinished: [{id: t.id, open: 1, sent: 0, review: 0}], needs: [{id: t.id, reason: "x"}]});
  assert.deepEqual(secs.map(s => s.key), ["changed", "comments", "needs"]);
  assert.equal(listedIds(sections({files: [t], changes: {list: []}})).has(t.id), false);
  assert.equal(sections({files: [t], changes: {list: []}, mode: "first"})[0].key, "recent", "the very first start still shows it as a recent change");
});

test("Backlog: a draft goes to In progress, and a file with status: backlog never shows there", () => {
  const draft = file({props: {status: "draft"}}), waiting = file({props: {status: "backlog"}});
  const secs = sections({files: [draft, waiting], changes: {list: []}});
  assert.deepEqual(secs.map(s => [s.key, s.rows.map(r => r.file.id)]), [["backlog", [waiting.id]], ["progress", [draft.id]]]);
});


test("kind is one short word, or hyphenated words, of at most 20 characters", () => {
  const kind = k => kindOf({props: {kind: k}});
  assert.equal(kind(" todo "), "todo");
  assert.equal(kind("ready-prompt"), "ready-prompt");
  assert.equal(kind("a".repeat(20)), "a".repeat(20));
  assert.equal(kind("a".repeat(21)), "");
  assert.equal(kind("two words"), "");
  assert.equal(kind("-x"), "");
  assert.equal(kind("x--y"), "");
  assert.equal(kind(["todo"]), "");
  assert.equal(kind(""), "");
  assert.equal(kindOf({}), "");
});

test("sections go backlog, progress, changed, comments, needs; the page shows three rows and leaves empty ones out", () => {
  const a = file({props: {status: "backlog"}}), b = file({props: {status: "draft"}}), c = file(), d = file(), e = file();
  const secs = sections({
    files: [a, b, c, d, e], changes: {list: [{id: c.id, by: "you", mtime: 5}]}, needs: [{id: e.id, reason: "q"}],
    unfinished: [{id: d.id, open: 1, sent: 0, review: 0}], mode: "session",
  });
  assert.deepEqual(secs.map(s => s.key), ["backlog", "progress", "changed", "comments", "needs"]);
  assert.deepEqual(tileRows(secs).map(row => row.map(s => s.key)), [["backlog"], ["progress", "changed"], ["comments", "needs"]]);
  assert.deepEqual(tileRows(secs.filter(s => s.key === "backlog" || s.key === "needs")).map(row => row.map(s => s.key)), [["backlog"], ["needs"]]);
  assert.deepEqual(tileRows(secs.filter(s => s.key === "comments")).map(row => row.map(s => s.key)), [["comments"]]);
  assert.deepEqual(tileRows([]), []);
});

test("Backlog: the lead names it, the Map lights its files, and a long list says how many were left out", () => {
  const a = file({props: {status: "backlog"}}), b = file({props: {status: "backlog"}});
  const secs = sections({files: [a, b], changes: {list: []}, mode: "start"});
  assert.equal(leadText(secs, "start"), "2 in the backlog. They glow on the Map; point at one to find it.");
  assert.deepEqual([...listedIds(secs)].sort(), [a.id, b.id].sort());
  const many = Array.from({length: SHOWN + 3}, () => file({props: {status: "backlog"}}));
  const [s] = sections({files: many, changes: {list: []}});
  assert.equal(s.rows.length, SHOWN);
  assert.equal(s.more, 3);
});

const brow = over => ({file: file({props: {status: "backlog"}, ...over}), kind: ""});

test("the Backlog groups by project: most files first, then by name, Notes last", () => {
  const rows = [brow({project: "beta"}), brow({project: "alpha"}), brow({project: "zeta"}), brow({project: "zeta"}), brow({project: "gamma"}), brow({project: "gamma"}), brow({project: "Alpha2"})];
  const groups = groupBacklog(rows);
  assert.deepEqual(groups.map(g => [g.key, g.label, g.rows.length]), [["gamma", "gamma", 2], ["zeta", "zeta", 2], ["alpha", "alpha", 1], ["Alpha2", "Alpha2", 1], ["beta", "beta", 1]]);
  assert.equal(groups[0].rows[0], rows[4]); // the rows are the same objects, in the order they came
});

test("a file from another source is grouped under its source label; a file with neither is in Notes, always last", () => {
  const rows = [
    brow({source: "workbench", project: undefined}), brow({source: "workbench", project: undefined}), brow({source: "library", project: undefined}),
    brow({source: "mystery", project: undefined}), brow({source: undefined, project: undefined}), brow({source: undefined, project: ""}), brow({source: undefined, project: undefined}),
    brow({project: "alpha"}),
  ];
  const groups = groupBacklog(rows);
  assert.deepEqual(groups.map(g => [g.key, g.rows.length]), [["Workbench", 2], ["alpha", 1], ["Library", 1], ["mystery", 1], ["Notes", 3]]);
  assert.deepEqual(groupBacklog([]), []);
  assert.equal(groupBacklog([brow({source: undefined, project: undefined}), brow({project: "a"})]).at(-1).key, "Notes");
});

test("fold keys are named box: and card:", () => {
  assert.equal(FOLD_KEY, "isaya-md-pickup-fold");
  assert.equal(boxKey("backlog"), "box:backlog");
  assert.equal(cardKey("alpha"), "card:alpha");
});

test("the stored fold state survives junk, and a round trip", () => {
  for (const junk of [null, undefined, "", "not json", "[]", "[true]", "42", "true", "null", '"x"']) assert.deepEqual(parseFold(junk), {}, String(junk));
  assert.deepEqual(parseFold('{"box:backlog":true,"card:alpha":true,"box:changed":false,"card:beta":"yes","other":true,"box:":true,"card:gamma":1}'), {"box:backlog": true, "card:alpha": true});
  assert.deepEqual(parseFold('{"__proto__":true,"box:x":true}'), {"box:x": true});
  const state = {[boxKey("backlog")]: true, [cardKey("alpha")]: true, [cardKey("beta")]: false};
  assert.equal(serializeFold(state), '{"box:backlog":true,"card:alpha":true}');
  assert.deepEqual(parseFold(serializeFold(state)), {"box:backlog": true, "card:alpha": true});
  assert.equal(serializeFold({}), "{}");
});

// ---- Parked (decision 0015)

test("Parked: status: parked, any case, newest first, with its kind; never in the Backlog or In progress", () => {
  const old = file({props: {status: "parked", kind: "idea"}, mtime: 5}), fresh = file({props: {status: " PARKED ", kind: "plan"}, mtime: 50});
  const inDrafts = file({rel: "drafts/x.md", props: {status: "parked"}});
  const secs = sections({files: [old, fresh, inDrafts], changes: {list: []}, mode: "start"});
  assert.deepEqual(secs.map(s => s.key), ["parked"]);
  const box = secs[0];
  assert.equal(box.title, "Parked");
  assert.equal(box.sub, "Saved for later");
  assert.deepEqual(box.rows.map(r => r.file.id), [inDrafts.id, fresh.id, old.id]);
  assert.deepEqual(box.rows.map(r => r.kind), ["", "plan", "idea"]);
  assert.ok(isParked(fresh) && !inBacklog(fresh) && !inBacklog(inDrafts));
  assert.ok(!isParked(file({props: {status: "backlog"}})) && !isParked(file()));
});

test("Parked comes last, in a row of its own", () => {
  const files = [file({props: {status: "parked"}}), file({props: {status: "backlog"}}), file({props: {status: "draft"}}), file()];
  const secs = sections({files, changes: {list: [{id: files[3].id, by: "you", mtime: 9}]}, needs: [{id: files[3].id, reason: "x"}], mode: "start"});
  assert.deepEqual(secs.map(s => s.key), ["backlog", "progress", "changed", "needs", "parked"]);
  assert.deepEqual(tileRows(secs).map(row => row.map(s => s.key)), [["backlog"], ["progress", "changed"], ["needs"], ["parked"]]);
  assert.deepEqual(tileRows(secs.filter(s => s.key === "parked")).map(row => row.map(s => s.key)), [["parked"]]);
});

test("Parked: the lead counts it, the Map lights its files, and the first start leaves it out", () => {
  const a = file({props: {status: "parked"}}), b = file({props: {status: "parked"}}), c = file({props: {status: "backlog"}});
  const secs = sections({files: [a, b, c], changes: {list: []}, mode: "start"});
  assert.equal(leadText(secs, "start"), "1 in the backlog · 2 parked. They glow on the Map; point at one to find it.");
  assert.deepEqual([...listedIds(secs)].sort(), [a.id, b.id, c.id].sort());
  assert.ok(!sections({files: [a], changes: {list: []}, mode: "first"}).some(s => s.key === "parked"));
});

test("park and unpark change only the status line", () => {
  const text = ["---", "title: x", "status: Backlog", "kind: idea", "---", "body", ""].join("\r\n");
  const parked = withStatus(text, "parked");
  assert.equal(parked, text.replace("status: Backlog", "status: parked"));
  assert.equal(withStatus(parked, "backlog"), text.replace("status: Backlog", "status: backlog"));
  assert.equal(withStatus("# no block\n", "parked"), "---\nstatus: parked\n---\n\n# no block\n");
});


test("Backlog: projects whose code shares a repo sit under a heading named after it, newest change first (decision 0021)", () => {
  const all = [
    file({project: "md", where: "repo", repo: "iSaya"}), file({project: "term", where: "repo", repo: "iSaya"}),
    file({project: "solo", where: "repo", repo: "solo"}), file({source: "code", project: null, where: "repo", repo: "iSaya"}),
  ];
  const rows = [
    brow({project: "md", mtime: 10}), brow({project: "md", mtime: 11}), brow({project: "term", mtime: 50}),
    brow({project: "solo", mtime: 5}), brow({source: "code", project: null, repo: "iSaya", mtime: 1}), brow({project: "ws-only", mtime: 2}),
  ];
  const blocks = backlogBlocks(rows, all);
  assert.deepEqual(blocks.map(b => [b.kind, b.key, b.rows.length]), [["repo", "repo:iSaya", 4], ["card", "solo", 1], ["card", "ws-only", 1]]);
  assert.deepEqual(blocks[0].cards.map(c => c.key), ["term", "md", "Code · iSaya"], "inside a heading: newest change first");
  assert.equal(cardKey(blocks[0].key), "card:repo:iSaya", "its fold is remembered like a card's");
  assert.deepEqual(backlogBlocks(rows, all.slice(2)).map(b => b.kind), ["card", "card", "card", "card", "card"], "one project per repo: no heading");
});

test("Pick up never touches the panels: it does not even import layout.js", () => {
  const source = readFileSync(new URL("../../static/js/pickup.js", import.meta.url), "utf8");
  assert.doesNotMatch(source, /layout\.js/);
});
