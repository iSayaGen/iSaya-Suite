// What is new to the person, from the server (GET /api/changes), and the looks they leave behind (POST /api/visit).
// The server decides what counts as changed and who changed it; the page only shows it. Used by Pick up, the Map and the Lanes view.
//
// changes.list     [{id, by: "agent" | "you", mtime}], newest first      changes.byId   Map from id to that row
// changes.agents   false when agents cannot be told apart (no Terminal, no projects yet, no log): everything then counts as the person's own
// changes.byAgent  Set of the file ids whose newest change came from an agent, new to the person or not
// changes.base     seconds since 1970 of the last visit before this session, or null          changes.loaded  the first answer is in
// onChanges(fn)    fn(changes) after each new answer. Returns a function that stops listening.
// follow()         once, from main.js: asks again when the list moves or the heartbeat says who changed what could have moved.
// startInfo()      what the server says about this start (once per session): {first_run, first_day, away}, or null.
// look(row)        the person is shown this file now.
import {api} from "./api.js";
import {store} from "./store.js";

export const pickState = {mode: "session"}; // how Pick up is open (session, start or first): the Map lists the same files as the page
export const changes = {list: [], byId: new Map(), byAgent: new Set(), agents: false, base: null, more: 0, loaded: false};
let listeners = [];
let asking = false;
let again = false;
let lastBeat = null;

export function onChanges(fn) {
  listeners.push(fn);
  return () => { listeners = listeners.filter(f => f !== fn); };
}

export async function refresh() {
  if (asking) { again = true; return; }
  asking = true;
  try {
    const answer = await api.get("/api/changes");
    changes.list = Array.isArray(answer.changed) ? answer.changed : [];
    changes.byId = new Map(changes.list.map(c => [c.id, c]));
    changes.byAgent = new Set(Array.isArray(answer.by_agent) ? answer.by_agent : []);
    changes.agents = answer.agents === true;
    changes.base = typeof answer.base === "number" ? answer.base : null;
    changes.more = answer.more || 0;
    changes.loaded = true;
    for (const fn of [...listeners]) fn(changes);
  } catch { /* the server is away: the next beat tries again */ } finally {
    asking = false;
    if (again) { again = false; refresh(); }
  }
}

export function follow() {
  store.on("files", refresh);
  store.on("tick", tick => {
    if (tick.changes === lastBeat) return;
    lastBeat = tick.changes;
    refresh();
  });
}

export async function startInfo() {
  try {
    return (await api.post("/api/visit", {start: true})).start ?? null;
  } catch {
    return null;
  }
}

export async function look(row) {
  if (!row?.path) return;
  try {
    await api.post("/api/visit", {path: row.path});
    refresh();
  } catch { /* a look that was not recorded only means the file may show as changed once more */ }
}
