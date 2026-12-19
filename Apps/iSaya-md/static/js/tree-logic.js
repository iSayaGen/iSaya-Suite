// The Tree's pure logic: no page, no store. Folding trees, cascade columns, lanes, the table, time buckets. Tested in tests/js.
//
// A file row is what /api/files sends (see ARCHITECTURE.md). Arm ids come from select.js: src:<source>, sec:<section>,
// dir:<path>, ws:<name>, proj:<name>, group:<scope>:<group> (scope: the project, @workbench, @library, @code, @dir/<path>, @ws/<name>).
import {dirPath, matches, sectionOf} from "./select.js";

export {sectionOf};
export const SOURCE_ORDER = ["project", "workbench", "library", "code"];
export const SOURCE_ARM = {project: "src:projects", workbench: "src:workbench", library: "src:library", code: "src:code"};
export const SOURCE_LABEL = {project: "Projects", workbench: "Workbench", library: "Library", code: "Code"};
// The Tree's sections (decision 0021): Code mirrors the Code folder on disk, Workspaces holds the projects' workspaces. Other folders
// (decision 0028): files outside all of them, one place per folder; shown only when there are some.
export const SECTION_ORDER = ["code", "workspaces", "workbench", "library", "other"];
export const SECTION_ARM = {code: "sec:code", workspaces: "sec:workspaces", workbench: "src:workbench", library: "src:library", other: "sec:other"};
export const SECTION_LABEL = {code: "Code", workspaces: "Workspaces", workbench: "Workbench", library: "Library", other: "Other folders"};
export const hasCode = sources => (sources || []).some(s => s.source === "code");
export const GROUPS = ["Core", "Decisions", "Design", "Drafts", "Other", "Versions"];
const CLOSED_GROUPS = ["Versions"]; // folded until the person opens them
export const WHERES = ["workspace", "repo", "folder"];
const CHIP = {workspace: "ws", repo: "repo", folder: "folder"};
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const projectArm = name => `proj:${name}`;
export const groupArm = (project, group) => `group:${project}:${group}`;
export const chipText = where => CHIP[where] || where || "";
// A where level's label (an app folder in a monorepo names the shared repo): "repo · <name>" when all its files share one repo, else the plain word.
function whereNodeLabel(where, files) {
  const repos = new Set(files.map(f => f.repo || ""));
  return where === "repo" && repos.size === 1 && files[0].repo ? `repo · ${files[0].repo}` : where;
}
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const lower = text => String(text).toLowerCase();
const byRel = (a, b) => byText(lower(a.rel), lower(b.rel));

// "Workbench", "Library", "Code · <repo>" or "<project> · ws": where a file comes from, in words.
export function whereLabel(file) {
  if (file.section === "other") return file.project;
  if (file.source === "project") return `${file.project} · ${chipText(file.where)}`;
  if (file.source === "code") { // a part of a repo is named too: "Code · suite / app"
    const dir = file.dir || [], at = dir.indexOf(file.repo);
    return `Code · ${file.repo || dir.at(-1) || "folder"}${file.repo && at >= 0 && at < dir.length - 1 ? ` / ${dir.at(-1)}` : ""}`;
  }
  return SOURCE_LABEL[file.source] || file.source;
}

// The arm a file's source cell lights: its project, or its source.
export const sourceArmOf = file => (file.source === "project" ? projectArm(file.project) : SOURCE_ARM[file.source]);
export const dirArm = path => `dir:${path}`;
export const wsArm = name => `ws:${name}`;

export function dirOf(rel) {
  const cut = (rel || "").lastIndexOf("/");
  return cut < 0 ? "" : rel.slice(0, cut);
}

// Ids of the files whose name is not alone in this list, and that sit in a folder: those rows show the folder. keyOf says what
// counts as the same place (default: same source, project and where).
export function dirHints(files, keyOf = f => `${f.source}|${f.project}|${f.where}`) {
  const seen = new Map();
  for (const f of files) {
    const key = `${keyOf(f)}|${f.name}`;
    seen.set(key, (seen.get(key) || 0) + 1);
  }
  return new Set(files.filter(f => seen.get(`${keyOf(f)}|${f.name}`) > 1 && dirOf(f.rel)).map(f => f.id));
}

// ---- time ----

const dayStart = (now, back = 0) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - back).getTime();

export const BUCKETS = [["today", "Today"], ["yesterday", "Yesterday"], ["week", "This week"], ["older", "Older"]];

// today, yesterday, week (the five days before yesterday) or older. mtime is in seconds, nowMs in milliseconds.
export function timeBucket(mtime, nowMs) {
  const now = new Date(nowMs);
  const at = mtime * 1000;
  if (at >= dayStart(now)) return "today";
  if (at >= dayStart(now, 1)) return "yesterday";
  if (at >= dayStart(now, 6)) return "week";
  return "older";
}

const two = n => String(n).padStart(2, "0");

// The change time as short text. inColumn: the column already says Yesterday, so only the clock is needed.
export function formatChanged(mtime, nowMs, inColumn = false) {
  const at = new Date(mtime * 1000);
  const clock = `${two(at.getHours())}:${two(at.getMinutes())}`;
  const bucket = timeBucket(mtime, nowMs);
  if (bucket === "today" || (bucket === "yesterday" && inColumn)) return clock;
  if (bucket === "yesterday") return `Yesterday ${clock}`;
  if (bucket === "week") return `${DAYS[at.getDay()]} ${clock}`;
  const year = at.getFullYear() === new Date(nowMs).getFullYear() ? "" : ` ${at.getFullYear()}`;
  return `${at.getDate()} ${MONTHS[at.getMonth()]}${year}`;
}

export function recentFiles(files, count = 8) {
  return [...files].sort((a, b) => b.mtime - a.mtime).slice(0, count);
}

// ---- sources ----

// null, or why a source or section has nothing to show: missing (no folder), refused (not allowed), empty (no files), unset
// (Code: no Code folder is set).
export function sourceNote(source, sources, count) {
  if (source === "project" || source === "workspaces" || source === "other") return count ? null : "empty";
  if (source === "code") {
    const entry = (sources || []).find(s => s.source === "code");
    if (!entry) return "unset";
    return entry.missing ? "missing" : count ? null : "empty";
  }
  const entry = (sources || []).find(s => s.source === source);
  if (!entry || entry.missing) return "missing";
  if (entry.refused) return "refused";
  return count ? null : "empty";
}

export function noteText(source, note) {
  if (source === "code") {
    if (note === "unset") return "No Code folder is set, so code folders show next to their workspaces. Setup sets one (--code).";
    if (note === "missing") return "The Code folder is set, but it does not exist.";
    if (note === "empty") return "No Markdown files in the Code folder yet.";
  }
  if (source === "workspaces" && note === "empty") return "No workspace files yet.";
  const name = SOURCE_LABEL[source];
  if (note === "missing") return `No ${name} folder yet. + New makes the first note.`;
  if (note === "refused") return `The ${name} folder is set, but this app is not allowed to read it.`;
  if (note === "empty") return source === "project" ? "No project files yet." : `No notes in ${name} yet. + New makes the first note.`;
  return "";
}

export const projectNames = files => [...new Set(files.filter(f => f.source === "project").map(f => f.project))].sort((a, b) => byText(lower(a), lower(b)));

// [{group, files}] in the fixed group order; files sorted by path.
export function groupFiles(files) {
  const names = [...new Set(files.map(f => f.group))];
  names.sort((a, b) => (GROUPS.indexOf(a) + 1 || 99) - (GROUPS.indexOf(b) + 1 || 99) || byText(a, b));
  return names.map(group => ({group, files: files.filter(f => f.group === group).sort(byRel)}));
}

// ---- Simple: the folding tree ----
// Nodes: {type: "src"|"dir"|"proj"|"where"|"group", key (fold key), arm, label, count, children | files, ...}.
// Two sets remember the folds: `open` holds what was opened, `shut` the groups folded by hand (a group starts open).
// Sections (decision 0021): Code -> folders down to repos and project folders -> groups -> files; Workspaces -> project ->
// where (only for a project with files in more than one place) -> group -> files; Workbench and Library -> group -> files.
// `also`: other arms that unfold a node (the Map lights a whole project with proj:<name>).

function groupNodes(files, scope, chips, forceHeads, where = "") {
  const groups = groupFiles(files);
  return groups.map(({group, files: own}) => ({
    type: "group", key: `fold:${scope}:${where}:${group}`, arm: groupArm(scope, group), label: group, // one fold per place
    files: own, head: forceHeads || groups.length > 1, closed: CLOSED_GROUPS.includes(group), chips,
  }));
}

const byName = (a, b) => byText(lower(a), lower(b)) || byText(a, b);

// A folder of the Code section: its subfolders first, then the groups of the files right in it. A folder is marked `repo`
// when a file below names it as its repo, and `project` when a project's own folder is this one.
function dirNode(files, parts, wsProjects) {
  const path = parts.join("/");
  const depth = parts.length;
  const here = files.filter(f => (f.dir || []).length === depth);
  const deeper = files.filter(f => (f.dir || []).length > depth);
  const names = [...new Set(deeper.map(f => f.dir[depth]))].sort(byName);
  const kids = names.map(name => dirNode(deeper.filter(f => f.dir[depth] === name), [...parts, name], wsProjects));
  const groups = here.length ? groupNodes(here, `@dir/${path}`, false, kids.length > 0 || groupFiles(here).length > 1) : [];
  const name = parts[depth - 1];
  const projects = [...new Set(here.filter(f => f.source === "project").map(f => f.project))];
  const project = projects.length === 1 ? projects[0] : null;
  return {
    type: "dir", key: dirArm(path), arm: dirArm(path), label: name, count: files.length, children: [...kids, ...groups],
    repo: files.some(f => f.where === "repo" && f.repo === name && f.dir.indexOf(name) === depth - 1),
    project, also: project ? [projectArm(project)] : [], link: project && wsProjects.has(project) ? wsArm(project) : null,
  };
}

// The Code section's top folders.
export function codeNodes(files, wsProjects = new Set()) {
  const names = [...new Set(files.map(f => (f.dir || [])[0]).filter(Boolean))].sort(byName);
  return names.map(name => dirNode(files.filter(f => (f.dir || [])[0] === name), [name], wsProjects));
}

// The Code folder of each project that has one: {name: dir arm of its first code root}.
export function codeHomes(files) {
  const homes = {};
  for (const f of files) {
    if (f.source === "project" && sectionOf(f) === "code" && !(f.project in homes)) homes[f.project] = dirArm(dirPath(f));
  }
  return homes;
}

// Repos that hold the code of two or more projects: {repo name: Set of project names}, from every listed file.
export function sharedRepos(files) {
  const by = new Map();
  for (const f of files) {
    if (f.source !== "project" || f.where !== "repo" || !f.repo) continue;
    if (!by.has(f.repo)) by.set(f.repo, new Set());
    by.get(f.repo).add(f.project);
  }
  return new Map([...by].filter(([, names]) => names.size > 1));
}

// Map project -> the shared repo it belongs under (the one holding most of its files), for projects in a shared repo only.
export function projectRepos(files) {
  const best = new Map();
  for (const [repo, names] of sharedRepos(files)) {
    for (const name of names) {
      const mine = files.filter(f => f.project === name && f.repo === repo).length;
      const old = best.get(name);
      if (!old || mine > old.n) best.set(name, {repo, n: mine});
    }
  }
  return new Map([...best].map(([name, {repo}]) => [name, repo]));
}

function projectNodes(own, homes) {
  return projectNames(own).map(name => {
    const mine = own.filter(f => f.project === name);
    const scope = `@ws/${name}`;
    const wheres = WHERES.filter(w => mine.some(f => f.where === w));
    const proj = {type: "proj", key: wsArm(name), arm: wsArm(name), also: [projectArm(name)], label: name, count: mine.length, link: homes[name] || null};
    if (wheres.length > 1) {
      proj.children = wheres.map(where => {
        const there = mine.filter(f => f.where === where);
        return {type: "where", key: `where:${name}:${where}`, arm: null, label: whereNodeLabel(where, there), count: there.length, children: groupNodes(there, scope, false, true, where)};
      });
    } else {
      proj.children = groupNodes(mine, scope, true, true, wheres[0]);
    }
    return proj;
  });
}

// Workspaces: the projects whose code shares a repo sit under a heading named after it (the same rule as Pick up's Backlog);
// the others stay at the top. Headings and lone projects are sorted together by name. A heading only folds; it lights nothing.
function withRepoHeads(projects, repoOf) {
  const heads = new Map();
  const top = [];
  for (const proj of projects) {
    const repo = repoOf.get(proj.label);
    if (!repo) { top.push(proj); continue; }
    if (!heads.has(repo)) {
      const head = {type: "repo", key: `wsrepo:${repo}`, arm: null, label: repo, count: 0, children: []};
      heads.set(repo, head);
      top.push(head);
    }
    const head = heads.get(repo);
    head.children.push(proj);
    head.count += proj.count;
  }
  return top.sort((a, b) => byName(a.label, b.label));
}

// Other folders: one node per place, then the usual groups. The place's arm is proj:<name>, as everywhere a file has a project.
function otherNodes(own) {
  return projectNames(own).map(name => {
    const mine = own.filter(f => f.project === name);
    return {type: "proj", key: `other:${name}`, arm: projectArm(name), also: [], label: name, count: mine.length, link: null, children: groupNodes(mine, name, false, false)};
  });
}

export function buildSimple(files, sources, filter = "all") {
  const nodes = [];
  const code = hasCode(sources);
  const homes = codeHomes(files);
  const wsProjects = new Set(files.filter(f => f.source === "project" && sectionOf(f) === "workspaces").map(f => f.project));
  for (const section of SECTION_ORDER) {
    if (filter !== "all" && filter !== section) continue;
    if (section === "code" && !code) continue; // no Code folder set: no Code section; Workspaces says how to set one
    const own = files.filter(f => sectionOf(f) === section);
    if (section === "other" && !own.length) continue;
    const node = {type: "src", key: SECTION_ARM[section], arm: SECTION_ARM[section], label: SECTION_LABEL[section], source: section, count: own.length, children: [], note: sourceNote(section, sources, own.length)};
    if (section === "code") node.children = codeNodes(own, wsProjects);
    else if (section === "workspaces") {
      node.children = withRepoHeads(projectNodes(own, homes), projectRepos(files));
      if (!code && files.length) node.hint = noteText("code", "unset");
    } else if (section === "other") node.children = otherNodes(own);
    else node.children = groupNodes(own, `@${section}`, false, false);
    nodes.push(node);
  }
  return nodes;
}

// A group without a heading has nothing to click, so it is always open.
export function isOpen(node, open, shut) {
  if (node.type !== "group") return open.has(node.key);
  if (!node.head) return true;
  return node.closed ? open.has(node.key) : !shut.has(node.key);
}

// Opens every key; true when a set changed.
export function openKeys(open, shut, keys) {
  let changed = false;
  for (const key of keys) {
    if (shut.delete(key)) changed = true;
    if (!open.has(key)) { open.add(key); changed = true; }
  }
  return changed;
}

// The keys down to a group's files: the trail, and the group itself when it can fold.
const withGroup = (node, trail) => (node.head ? [...trail, node.key] : trail);

// The fold keys to a file, or null when the tree does not hold it.
export function keysTo(nodes, id, trail = []) {
  for (const node of nodes) {
    if (node.type === "group") {
      if (node.files.some(f => f.id === id)) return withGroup(node, trail);
      continue;
    }
    const found = keysTo(node.children, id, [...trail, node.key]);
    if (found) return found;
  }
  return null;
}

// The fold keys to every file that passes test (a search hit), so a hit never hides in a closed folder.
export function keysForFiles(nodes, test, trail = [], out = new Set()) {
  for (const node of nodes) {
    if (node.type === "group") {
      if (node.files.some(test)) withGroup(node, trail).forEach(k => out.add(k));
      continue;
    }
    keysForFiles(node.children, test, [...trail, node.key], out);
  }
  return [...out];
}

// The fold keys that show an arm: the arm itself, everything above it, and a project's places.
export function keysForArm(nodes, arm, trail = [], out = new Set()) {
  if (!arm) return [];
  for (const node of nodes) {
    if (node.type === "group") {
      if (node.arm === arm) withGroup(node, trail).forEach(k => out.add(k));
      continue;
    }
    if (node.arm === arm || node.also?.includes(arm)) {
      [...trail, node.key].forEach(k => out.add(k));
      if (node.type === "proj") node.children.filter(c => c.type === "where").forEach(c => out.add(c.key));
    }
    keysForArm(node.children, arm, [...trail, node.key], out);
  }
  return [...out];
}

// ---- Cascade ----
// First column: the sections. Middle: the places of Code (each repo or project folder, by its path), the projects of
// Workspaces, the groups of Workbench and Library. Third: the files, by group.

const lastPart = path => path.slice(path.lastIndexOf("/") + 1);

// The items of the middle column.
export function midItems(files, src) {
  const own = files.filter(f => sectionOf(f) === src);
  if (src === "workspaces") {
    return projectNames(own).map(name => ({key: name, label: name, count: own.filter(f => f.project === name).length, arm: wsArm(name)}));
  }
  if (src === "other") return projectNames(own).map(name => ({key: name, label: name, count: own.filter(f => f.project === name).length, arm: projectArm(name)}));
  if (src === "code") {
    const paths = [...new Set(own.map(dirPath))].sort(byName);
    return paths.map(path => ({key: path, label: lastPart(path) || "Code", title: path, count: own.filter(f => dirPath(f) === path).length, arm: dirArm(path)}));
  }
  return groupFiles(own).map(({group, files: g}) => ({key: group, label: group, count: g.length, arm: groupArm(`@${src}`, group)}));
}

// A selection that exists: src is a section (first one with files by default), mid one of its items.
export function normalizeCascade(files, want = {}) {
  let src = SECTION_ORDER.includes(want.src) ? want.src : null;
  if (!src) src = SECTION_ORDER.find(s => files.some(f => sectionOf(f) === s)) || "workspaces";
  const items = midItems(files, src);
  const mid = items.some(i => i.key === want.mid) ? want.mid : items[0]?.key ?? null;
  return {src, mid};
}

// The selection that shows a file.
export function cascadeOf(file) {
  const src = sectionOf(file);
  return {src, mid: src === "workspaces" || src === "other" ? file.project : src === "code" ? dirPath(file) : file.group};
}

export function cascadeColumns(files, sources, want) {
  const sel = normalizeCascade(files, want);
  const code = hasCode(sources);
  const c1 = SECTION_ORDER.filter(s => (s !== "code" || code) && (s !== "other" || files.some(f => sectionOf(f) === "other"))).map(section => ({source: section, arm: SECTION_ARM[section], label: SECTION_LABEL[section], count: files.filter(f => sectionOf(f) === section).length}));
  const items = midItems(files, sel.src);
  const own = files.filter(f => sectionOf(f) === sel.src && (sel.src === "workspaces" || sel.src === "other" ? f.project === sel.mid : sel.src === "code" ? dirPath(f) === sel.mid : f.group === sel.mid));
  const third = sel.src === "workspaces" || sel.src === "other" || sel.src === "code" ? groupFiles(own) : [{group: null, files: own.sort(byRel)}];
  return {sel, c1, items, third, note: sourceNote(sel.src, sources, files.filter(f => sectionOf(f) === sel.src).length)};
}

// ---- Lanes ----

export const LANE_MODES = [["all", "All changes"], ["agent", "By agents"], ["you", "By you"]];
export const laneMode = value => (LANE_MODES.some(([key]) => key === value) ? value : "all");

// Who changed a file: "agent" or "you". `changes` is changes.js's object: a file that is new to the person says it in its own row,
// any other by the event log. Whatever the log does not know counts as the person's own.
export const laneBy = (id, changes) => changes.byId.get(id)?.by ?? (changes.byAgent.has(id) ? "agent" : "you");

// The files a Lanes chip shows: All every file, By agents and By you the files that side changed last. New or not: the marks say that.
export function laneFilter(files, changes, mode) {
  if (mode !== "agent" && mode !== "you") return files;
  return files.filter(f => laneBy(f.id, changes) === mode);
}

// One lane per project, then Workbench and Library (always, so a missing folder can say so). `only`: a chip is on, so a lane with
// nothing to show is left out instead of explaining why it is empty.
export function laneRows(files, sources, nowMs, only = false) {
  const lane = (key, label, arm, source, own) => ({
    key, label, arm, source, count: own.length, note: source === "project" ? null : sourceNote(source, sources, own.length),
    cells: BUCKETS.map(([bucket]) => own.filter(f => timeBucket(f.mtime, nowMs) === bucket).sort((a, b) => b.mtime - a.mtime)),
    files: own,
  });
  const rows = projectNames(files).map(name => lane(projectArm(name), name, projectArm(name), "project", files.filter(f => f.project === name && f.source === "project")));
  const code = files.filter(f => f.source === "code"); // the Code folder's files that no project owns: one lane, only when there are some
  if (code.length) rows.push(lane(SOURCE_ARM.code, SOURCE_LABEL.code, SOURCE_ARM.code, "code", code));
  for (const source of ["workbench", "library"]) rows.push(lane(SOURCE_ARM[source], SOURCE_LABEL[source], SOURCE_ARM[source], source, files.filter(f => f.source === source)));
  return only ? rows.filter(r => r.count) : rows;
}

// ---- Table ----

export const TABLE_COLUMNS = [["name", "File"], ["source", "Source"], ["section", "Section"], ["kind", "Kind"], ["topic", "Topic"], ["status", "Status"], ["tags", "Tags"], ["mtime", "Changed"]];

export function propText(file, key) {
  const value = (file.props || {})[key];
  if (value === undefined || value === null) return "";
  return Array.isArray(value) ? value.join(", ") : String(value);
}

export function cellValue(file, key) {
  if (key === "name") return file.name;
  if (key === "source") return whereLabel(file);
  if (key === "section") return SECTION_LABEL[sectionOf(file)] || "";
  if (key === "mtime") return file.mtime;
  return propText(file, key);
}

// Sorted copy. dir 1 = ascending. Empty cells go last in either direction. Equal cells keep path order.
export function sortFiles(files, key, dir) {
  const empty = v => v === "" || v === undefined || v === null;
  const norm = f => { const v = cellValue(f, key); return typeof v === "string" ? v.toLowerCase() : v; };
  return [...files].sort(byRel).sort((a, b) => {
    const x = norm(a);
    const y = norm(b);
    if (empty(x) || empty(y)) return empty(x) && empty(y) ? 0 : empty(x) ? 1 : -1;
    return byText(x, y) * dir;
  });
}

// The first click on a column: newest first for Changed, A to Z for the others.
export const firstDir = key => (key === "mtime" ? -1 : 1);

// library or all. A scope the person chose stays; otherwise Library, and All files while Library has no files.
export function tableScope(files, chosen) {
  if (chosen === "library" || chosen === "all") return chosen;
  return files.some(f => f.source === "library") ? "library" : "all";
}

export const tableFiles = (files, scope) => (scope === "all" ? files : files.filter(f => f.source === "library"));

// ---- Quick open ----

// With text: files that match, name hits first, up to limit. Without: the newest files.
export function quickFiles(files, text, limit = 12, recent = 8) {
  const wanted = (text || "").trim();
  if (!wanted) return recentFiles(files, recent);
  const hits = files.filter(f => matches(f, wanted));
  const inName = f => lower(f.name).includes(lower(wanted));
  return hits.sort((a, b) => Number(inName(b)) - Number(inName(a)) || b.mtime - a.mtime).slice(0, limit);
}
