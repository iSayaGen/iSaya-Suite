// + New: the choices the menu and the panel make, as pure functions. No page, no store. Tested in tests/js/new.test.mjs.
//
// `offers` is what GET /api/new answers: {templates: [{name, label, to, kind}], homes: [{key, kind, label, state, line, project}],
// ideas: [{key, label, project}], terminal}. A home's state is ok, missing (set, made on Create), noparent, refused or unset.
// The page only ever sends back a key it was offered.

import {armFiles} from "./select.js";

// The one project the files of an arm belong to, or null (none, or more than one).
function onlyProject(arm, files) {
  const names = new Set(armFiles(arm, files || []).filter(f => f.source === "project").map(f => f.project));
  return names.size === 1 ? [...names][0] : null;
}

// The project a new file belongs to by default: the open file's project, else the lit arm's. null when there is none.
// A Code folder (dir:, group:@dir/...) names a project only when all its project files share one; `files` is the list.
export function contextProject(file, arm, files = []) {
  if (file && file.source === "project" && file.project) return file.project;
  if (typeof arm === "string") {
    if (arm.startsWith("proj:")) return arm.slice(5);
    if (arm.startsWith("ws:")) return arm.slice(3);
    if (arm.startsWith("dir:")) return onlyProject(arm, files);
    if (arm.startsWith("group:")) {
      const scope = arm.slice(6, arm.lastIndexOf(":"));
      if (scope.startsWith("@ws/")) return scope.slice(4);
      if (scope.startsWith("@dir/")) return onlyProject(arm, files);
      if (scope && !scope.startsWith("@")) return scope;
    }
  }
  return null;
}

// The menu: one entry per template, each saying where it goes. The decision record goes to the project of the context.
export function menuEntries(offers, project) {
  return (offers?.templates ?? []).map(t => ({name: t.name, label: t.label, to: t.kind === "adr" ? (project || "a project") : t.to, kind: t.kind}));
}

export const canCreate = home => !!home && (home.state === "ok" || home.state === "missing");

// What the panel asks. Returns {kind, choices, pick, ask}:
//   choices  the homes (or, for an idea, the groups) to choose from; pick the key preselected (or null); ask: true when the person must see a select
// The template decides the home, so Learning note, Post draft and Plan never ask. A decision record asks when the project is unclear:
// no project in the context, or a project with several code folders. An idea always has its select, preselected to the context's project.
export function destination(template, offers, project) {
  const kind = template.kind;
  if (kind === "idea") {
    const choices = offers.ideas ?? [];
    const own = choices.find(i => project && i.project === project);
    return {kind, choices, pick: (own ?? choices.find(i => i.key === "general") ?? choices[0] ?? {}).key ?? null, ask: true};
  }
  const choices = (offers.homes ?? []).filter(h => h.kind === kind);
  if (kind !== "adr") return {kind, choices, pick: choices[0]?.key ?? null, ask: false};
  const mine = project ? choices.filter(h => h.project === project) : [];
  if (mine.length === 1) return {kind, choices: mine, pick: mine[0].key, ask: false};
  return {kind, choices: mine.length ? mine : choices, pick: mine[0]?.key ?? null, ask: true};
}

// The one line that says where the file lands. For an idea: the group. Empty when nothing is chosen yet.
export function landingLine(template, offers, key) {
  if (template.kind === "idea") {
    const group = (offers.ideas ?? []).find(i => i.key === key);
    return group ? `Parked in the Terminal's Later inbox, not as a file. Group: ${group.label}.` : "";
  }
  const home = (offers.homes ?? []).find(h => h.key === key);
  return home ? home.line : "";
}

// The words on the main button.
export function actionLabel(template, home) {
  if (template.kind === "idea") return "Park in Later";
  return home?.state === "missing" ? "Create folder and file" : "Create";
}
