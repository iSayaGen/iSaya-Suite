// What a search hits and which files an arm holds: one rule, shared by the Tree and the Map, so they always light the same files.
//
// Arm ids: src:projects, src:workbench, src:library, src:code, proj:<name>, group:<scope>:<group>; and the Tree's sections:
// sec:code, sec:workspaces, sec:other, dir:<folder path in Code>, ws:<project>.
// A group scope is the project's name; Workbench, Library and Code files have no project, so theirs is @workbench, @library or
// @code (a project can never be confused with them). Two scopes keep a group inside one section of the Tree: @dir/<path> (the
// Code files of exactly that folder) and @ws/<project> (that project's files in Workspaces).
// A Code file's `dir` is the folder names from the Code folder down to its root; a folder arm lights everything below it.
const SOURCES = {"src:projects": "project", "src:workbench": "workbench", "src:library": "library", "src:code": "code"};
const SOURCE_NAMES = {"src:projects": "Projects", "src:workbench": "Workbench", "src:library": "Library", "src:code": "Code",
  "sec:code": "Code", "sec:workspaces": "Workspaces", "sec:other": "Other folders"};
const SCOPE_NAMES = {"@workbench": "Workbench", "@library": "Library", "@code": "Code"};

export const groupScope = file => file.project ?? `@${file.source}`;

// code, workspaces, workbench, library or other: the Tree section a file shows in. A project file from a server that sends no
// section counts as Workspaces (code folders next to their workspaces, as before the Code folder).
export const sectionOf = file => file.section || (file.source === "project" ? "workspaces" : file.source);
export const dirPath = file => (file.dir || []).join("/");

const below = (file, path) => {
  if (sectionOf(file) !== "code") return false;
  const d = dirPath(file);
  return d === path || d.startsWith(`${path}/`);
};

function inScope(file, scope) {
  if (scope.startsWith("@dir/")) return sectionOf(file) === "code" && dirPath(file) === scope.slice(5);
  if (scope.startsWith("@ws/")) return sectionOf(file) === "workspaces" && file.project === scope.slice(4);
  return groupScope(file) === scope;
}

const searchText = file => [file.name, file.path, file.title, ...Object.values(file.props || {}).flat()].join(" ").toLowerCase();

// True if this file is a hit for the search text. An empty search hits nothing.
export function matches(file, query) {
  const wanted = (query || "").trim().toLowerCase();
  return !!wanted && searchText(file).includes(wanted);
}

// True if this file belongs to the arm.
export function inArm(file, arm) {
  if (!arm) return false;
  if (SOURCES[arm]) return file.source === SOURCES[arm];
  if (arm.startsWith("sec:")) return sectionOf(file) === arm.slice(4);
  if (arm.startsWith("dir:")) return below(file, arm.slice(4));
  if (arm.startsWith("ws:")) return sectionOf(file) === "workspaces" && file.project === arm.slice(3);
  if (arm.startsWith("proj:")) return file.project === arm.slice(5);
  if (arm.startsWith("group:")) {
    const cut = arm.lastIndexOf(":"); // a group name has no colon, a project name might
    return inScope(file, arm.slice(6, cut)) && file.group === arm.slice(cut + 1);
  }
  return false;
}

export const armFiles = (arm, files) => files.filter(file => inArm(file, arm));

const last = path => path.slice(path.lastIndexOf("/") + 1);

function scopeName(scope) {
  if (scope.startsWith("@dir/")) return last(scope.slice(5));
  if (scope.startsWith("@ws/")) return scope.slice(4);
  return SCOPE_NAMES[scope] || scope;
}

// The name to show for an arm.
export function armName(arm) {
  if (!arm) return "";
  if (SOURCE_NAMES[arm]) return SOURCE_NAMES[arm];
  if (arm.startsWith("dir:")) return last(arm.slice(4));
  if (arm.startsWith("ws:")) return `${arm.slice(3)} · workspace`;
  if (arm.startsWith("proj:")) return arm.slice(5);
  if (arm.startsWith("group:")) {
    const cut = arm.lastIndexOf(":");
    return `${scopeName(arm.slice(6, cut))} · ${arm.slice(cut + 1)}`;
  }
  return arm;
}
