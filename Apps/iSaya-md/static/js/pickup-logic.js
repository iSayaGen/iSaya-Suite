// Pick up where you left off: what the page says and which files it lists. Pure: no page, no store. Tested in tests/js/pickup.test.mjs.
//
// A file row is what /api/files sends. `changes` is what /api/changes sends: {list: [{id, by, mtime}], more}.
// `needs` is what the pins hand in: [{id, reason}]; `unfinished` too: [{id, open, sent, review}]. An empty section is never shown.
import {STATE_WORDS} from "/core/isaya-blocks.js";
import {SOURCE_LABEL, projectRepos, recentFiles, sharedRepos} from "./tree-logic.js";

export const SHOWN = 40; // rows per section; the rest is one quiet line
export const FIRST_LIMIT = 8; // the very first start lists this many recent changes
export const BREAKS = [["off", "Off", 0], ["30", "30 min", 1800], ["120", "2 h", 7200]];
export const DEFAULT_BREAK = "30";

const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export const parseBreak = raw => (BREAKS.some(([key]) => key === raw) ? raw : DEFAULT_BREAK);
export const breakSeconds = value => BREAKS.find(([key]) => key === parseBreak(value))[2];

export function dateLine(nowMs) {
  const at = new Date(nowMs);
  return `${DAYS[at.getDay()]} · ${at.getDate()} ${MONTHS[at.getMonth()]}`;
}

// What the page does when it starts. `start` is what POST /api/visit {start: true} answered, or null.
// "first": the very first start ever.  "start": the first start of the day.  "break": after a long enough break.  null: reopen the last file.
export function startMode(start, breakValue) {
  if (!start) return null;
  if (start.first_run) return "first";
  if (start.first_day) return "start";
  const wait = breakSeconds(breakValue);
  return wait > 0 && typeof start.away === "number" && start.away >= wait ? "break" : null;
}

const sinceWords = mode => (mode === "session" ? "since you last looked" : "since your last visit");
const statusOf = file => String(file.props?.status ?? "").trim().toLowerCase();
const isDraft = file => statusOf(file) === "draft";

// The folders of a file inside its root (`rel`), lower case, so a folder higher up cannot count; a row without `rel` falls back to its path.
const foldersOf = file => String(file.rel ?? file.path ?? "").split(/[\\/]/).slice(0, -1).map(part => part.toLowerCase());

// Test data: a file inside a folder named tests, fixtures, corpus or templates (any case, inside its root). Its status line is
// sample text, so Pick up's status boxes (Backlog, In progress, Parked) skip it, and the file's header offers no Pick up move.
// The Tree and the Map still show it; Changed, Open comments and Needs you still list it.
export const TEST_FOLDERS = ["tests", "fixtures", "corpus", "templates"];
export const inTestFolder = file => foldersOf(file).some(part => TEST_FOLDERS.includes(part));

// The Backlog: `status: backlog` (any case). The folder a file lies in does not count (decision 0025).
export const inBacklog = file => statusOf(file) === "backlog";

// Parked: `status: parked` (any case). Saved for later, not wanted soon; never in the Backlog or In progress. Decision 0015.
export const isParked = file => statusOf(file) === "parked";

// The label of a Backlog row: `kind` when it is one short word, or words joined by hyphens. Anything else says nothing.
const KIND = /^[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*$/u;
export const kindOf = file => {
  const kind = typeof file.props?.kind === "string" ? file.props.kind.trim() : "";
  return kind.length <= 20 && KIND.test(kind) ? kind : "";
};

// The sections of the page, in order, without the empty ones: [{key, title, sub, rows, more}]. A row: {file, by, mtime, reason}; a Backlog row also has kind (a label or "").
// mode "first" is the very first start: only the recent files. Any other mode says how the Changed heading reads.
// The counts of one file's unfinished comments in words: "2 open · 1 sent · 1 to review". The ones at zero are left out.
export const commentWords = u => ["open", "sent", "review"].filter(k => u[k] > 0).map(k => `${u[k]} ${STATE_WORDS[k]}`).join(" · ");

export function sections({files, changes, needs = [], unfinished = [], mode = "session"}) {
  const byId = new Map(files.map(f => [f.id, f]));
  const cut = (rows, key, title, sub, left = 0) => (rows.length ? [{key, title, sub, rows: rows.slice(0, SHOWN), more: Math.max(0, rows.length - SHOWN) + left}] : []);
  if (mode === "first") {
    return cut(recentFiles(files, FIRST_LIMIT).map(file => ({file, by: null, mtime: file.mtime, reason: ""})), "recent", "Recent changes", "The newest files");
  }
  const need = needs.filter(n => byId.has(n.id)).map(n => ({file: byId.get(n.id), by: null, mtime: byId.get(n.id).mtime, reason: n.reason || ""}));
  const changed = (changes?.list ?? []).filter(c => byId.has(c.id)).map(c => ({file: byId.get(c.id), by: c.by, mtime: c.mtime, reason: ""}));
  const commented = unfinished.filter(u => byId.has(u.id)).map(u => ({file: byId.get(u.id), by: null, mtime: byId.get(u.id).mtime, reason: "", words: commentWords(u)}));
  const real = files.filter(file => !inTestFolder(file)); // the status boxes skip test data
  const progress = real.filter(isDraft).sort((a, b) => b.mtime - a.mtime).map(file => ({file, by: null, mtime: file.mtime, reason: ""}));
  const backlog = real.filter(inBacklog).sort((a, b) => b.mtime - a.mtime).map(file => ({file, by: null, mtime: file.mtime, reason: "", kind: kindOf(file)}));
  const parked = real.filter(isParked).sort((a, b) => b.mtime - a.mtime).map(file => ({file, by: null, mtime: file.mtime, reason: "", kind: kindOf(file)}));
  return [
    ...cut(backlog, "backlog", "Backlog", "Waiting to be picked up"),
    ...cut(progress, "progress", "In progress", "Files with status: draft"),
    ...cut(changed, "changed", `Changed ${sinceWords(mode)}`, "By agents and by you", changes?.more ?? 0),
    ...cut(commented, "comments", "Open comments", "Not ticked off yet"),
    ...cut(need, "needs", "Needs you", "Pins an agent sent back to you"),
    ...cut(parked, "parked", "Parked", "Saved for later"),
  ];
}

// The page shows four rows: the Backlog on its own, then the files, then the comments, and Parked on its own, last. Each row is a list of sections; a row with none is left out.
const ROWS = [["backlog"], ["progress", "changed", "recent"], ["comments", "needs"], ["parked"]];
export const FULL_WIDTH = ["backlog", "parked"]; // the sections that stand alone in their row, full width
export const tileRows = secs => ROWS.map(keys => secs.filter(s => keys.includes(s.key))).filter(row => row.length);

// The ids of every file the page lists: what glows on the Map.
export const listedIds = secs => new Set(secs.flatMap(s => s.rows.map(r => r.file.id)));

// The one line under the heading. Calm: what there is, and where to find it; or that nothing changed.
export function leadText(secs, mode) {
  if (mode === "first") return secs.length ? "Start with a recent change, or choose a file in the Tree." : "There are no files to show yet.";
  const count = key => { const s = secs.find(x => x.key === key); return s ? s.rows.length + s.more : 0; };
  const since = sinceWords(mode);
  const parts = [];
  if (count("needs")) parts.push(`${count("needs")} need${count("needs") === 1 ? "s" : ""} you`);
  if (count("changed")) parts.push(`${count("changed")} changed ${since}`);
  if (count("comments")) parts.push(`${count("comments")} with open comments`);
  if (count("progress")) parts.push(`${count("progress")} in progress`);
  if (count("backlog")) parts.push(`${count("backlog")} in the backlog`);
  if (count("parked")) parts.push(`${count("parked")} parked`);
  if (!parts.length) return `Nothing has changed ${since}.`;
  return `${parts.join(" · ")}. They glow on the Map; point at one to find it.`;
}

// How many files need the person: the number beside the button. 0 shows nothing.
export const needsCount = secs => secs.find(s => s.key === "needs")?.rows.length ?? 0;

// The Backlog by project: [{key, label, rows}] from the Backlog section's rows. A project file goes under its project; a file from
// another source goes under that source's label (the words whereLabel uses); a file with neither goes under "Notes", always last.
// Most files first, then by name (case-insensitive).
export const NOTES = "Notes";
export function groupBacklog(rows) {
  const groups = new Map();
  for (const row of rows) {
    const f = row.file;
    const name = f.source === "project" ? f.project : f.source === "code" ? `Code · ${f.repo || "folder"}` : SOURCE_LABEL[f.source] || f.source;
    const key = typeof name === "string" && name.trim() ? name : NOTES;
    if (!groups.has(key)) groups.set(key, {key, label: key, rows: []});
    groups.get(key).rows.push(row);
  }
  const notes = (a, b) => (a.key === NOTES) - (b.key === NOTES);
  return [...groups.values()].sort((a, b) => notes(a, b) || b.rows.length - a.rows.length || a.key.toLowerCase().localeCompare(b.key.toLowerCase()) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
}

export {sharedRepos};

const latest = group => Math.max(0, ...group.rows.map(r => r.file.mtime || 0));

// The Backlog's cards, with the cards of projects whose code shares a repo gathered under a heading named after that repo
// (decision 0021): [{kind: "card", key, label, rows} | {kind: "repo", key, label, rows, cards}]. Inside a heading the cards go
// newest change first; the top level keeps groupBacklog's order (a heading counts all its rows). `files` is the whole list,
// so a repo counts as shared even when only one of its projects has a file in the Backlog.
export function backlogBlocks(rows, files) {
  const shared = sharedRepos(files);
  const repoOf = projectRepos(files);
  const blocks = [];
  const heads = new Map();
  for (const group of groupBacklog(rows)) {
    const first = group.rows[0].file;
    const repo = first.source === "project" ? repoOf.get(first.project) : first.source === "code" && shared.has(first.repo) ? first.repo : null;
    if (!repo) { blocks.push({kind: "card", ...group}); continue; }
    if (!heads.has(repo)) {
      const head = {kind: "repo", key: `repo:${repo}`, label: repo, rows: [], cards: []};
      heads.set(repo, head);
      blocks.push(head);
    }
    const head = heads.get(repo);
    head.cards.push({kind: "card", ...group});
    head.rows.push(...group.rows);
  }
  for (const head of heads.values()) head.cards.sort((a, b) => latest(b) - latest(a) || a.key.localeCompare(b.key));
  const notes = (a, b) => (a.key === NOTES) - (b.key === NOTES);
  return blocks.sort((a, b) => notes(a, b) || b.rows.length - a.rows.length || a.key.toLowerCase().localeCompare(b.key.toLowerCase()));
}

// Which boxes and cards are folded, remembered between visits: {"box:<section key>": true, "card:<group key>": true}. true = folded.
export const FOLD_KEY = "isaya-md-pickup-fold";
export const boxKey = key => `box:${key}`;
export const cardKey = key => `card:${key}`;

// Reads the stored text; anything that is not that object (junk, null, an array) gives nothing folded. Only `true` counts.
export function parseFold(raw) {
  const out = {};
  let data = null;
  try { data = JSON.parse(raw); } catch { return out; }
  if (!data || typeof data !== "object" || Array.isArray(data)) return out;
  for (const [k, v] of Object.entries(data)) if (v === true && /^(box|card):./.test(k)) out[k] = true;
  return out;
}

// The text to store: only the folded ones are kept, so an opened box leaves nothing behind.
export const serializeFold = state => JSON.stringify(Object.fromEntries(Object.entries(state).filter(([, v]) => v === true)));
