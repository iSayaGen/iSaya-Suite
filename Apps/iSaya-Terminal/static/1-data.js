// App page skeletons (dashboard, Vite frontends) render blank as a preview, so the gallery hides them.
const APP_SHELL = { test: p => /(^|\/)(isaya-terminal|frontend)\/index\.html$/i.test(p.split(String.fromCharCode(92)).join("/")) };
// Open-only files (databases, server: walk.OPEN_ONLY_EXT) are never a preview tile: their bytes are never shown here.
const OPEN_ONLY = /\.(db|sqlite|sqlite3|db3)$/i;
// iSaya Terminal · part 1 of 7. The parts share one global scope and load in order (see index.html).
/* ---------- data ---------- */
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const base = p => (p || "").split(/[\\/]/).filter(Boolean).pop() || p;
// A plan step's state as a class name: only the three known states, so an odd value in the event log never becomes markup.
const STEP_STATES = new Set(["pending", "in_progress", "completed"]), stepState = p => STEP_STATES.has(p?.s) ? p.s : "pending";
// Project name of a folder: sub-folders roll up to the project ("demo-app\frontend" -> demo-app).
const topicCache = new Map();
function topic(cwd){
  if (!cwd) return "";
  if (topicCache.has(cwd)) return topicCache.get(cwd);
  const norm = p => p.replace(/[\\/]+$/, "").toLowerCase();
  let root = cwd;
  for (const s of Object.values(S)) if (!s.old && s.cwd && s.cwd.length < root.length && norm(cwd).startsWith(norm(s.cwd) + "\\")) root = s.cwd;
  const name = base(root), t = name; topicCache.set(cwd, t); return t;
}
const hhmm = ts => new Date(ts * 1000).toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"});
// a day line for lists by date ("Fri 5 Dec"; the year only when it is not this one)
const dayOf = ts => { const d = new Date(ts * 1000);
  return d.toLocaleDateString([], {weekday: "short", day: "numeric", month: "short", ...(d.getFullYear() !== new Date().getFullYear() && {year: "numeric"})}); };
// time, with the date in front when it is not today ("26 Nov 14:32")
const whenAt = ts => new Date(ts * 1000).toDateString() === new Date().toDateString() ? hhmm(ts)
  : new Date(ts * 1000).toLocaleDateString([], {day:"numeric", month:"short"}) + " " + hhmm(ts);
const S = {}; let events = [], next = 0, selected = null, firstLoad = true, V = null, feedTop = -1;
const previews = new Map(), gone = new Set();
const kindCount = {};

let THEME = document.documentElement.dataset.theme || "sphere"; // changes live via applyTheme()
// Design registry. Every design (Orb, 3D Space, Matrix) registers itself in 2-designs.js;
// it is declared here so a design group loaded between parts 1 and 2 can register too.
const DESIGNS = {};
