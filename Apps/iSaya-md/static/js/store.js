// What the server knows: the file list, the sources and the status, kept fresh by one heartbeat.
//
// store.files, sources, byId (id -> row), byPath (listed path -> row), status, rev, truncated
// store.loaded: the first list has arrived.  store.online: the last tick got through.
// store.on(event, fn) returns a function that stops listening. Events:
//   files  (store)     the list changed, or arrived for the first time
//   status (status)    /api/status changed, or arrived for the first time
//   tick   (tick)      each heartbeat: {design, rev, open}
//   online (true/false)  the server went away or came back
import {api} from "./api.js";

const BEAT_MS = 1000;
const RETRY_MS = 3000;
const TICK_TIMEOUT_MS = 10000;
const listeners = {};

function emit(event, value) {
  for (const fn of [...(listeners[event] || [])]) fn(value);
}

async function refresh() {
  const [list, status] = await Promise.all([api.get("/api/files", {rev: store.rev}), api.get("/api/status")]);
  const first = !store.loaded;
  store.loaded = true;
  if (first || JSON.stringify(status) !== JSON.stringify(store.status)) {
    store.status = status;
    emit("status", status);
  }
  store.rev = list.rev;
  if (first || !list.unchanged) {
    if (!list.unchanged) {
      store.files = list.files;
      store.sources = list.sources;
      store.truncated = list.truncated;
      store.byId = new Map(list.files.map(f => [f.id, f]));
      store.byPath = new Map(list.files.map(f => [f.path, f]));
    }
    emit("files", store);
  }
}

function setOnline(online) {
  if (online === store.online) return;
  store.online = online;
  if (online) store.rev = null; // a restarted server counts its rev from the start again, so the old one says nothing
  emit("online", online);
}

let page = ""; // this page's id: the server counts the open pages and stops with the last one
const tick = () => api.get("/api/tick", {page}, {signal: AbortSignal.timeout(TICK_TIMEOUT_MS)});

async function beat() {
  const began = performance.now();
  try {
    let answer;
    try {
      answer = await tick();
    } catch (e) {
      if (e.status !== 403 || !await api.renewToken()) throw e;
      answer = await tick();
    }
    setOnline(true);
    emit("tick", answer);
    if (answer.rev !== store.rev) await refresh();
  } catch {
    setOnline(false);
  }
  setTimeout(beat, Math.max(0, (store.online ? BEAT_MS : RETRY_MS) - (performance.now() - began)));
}

export const store = {
  files: [], sources: [], byId: new Map(), byPath: new Map(), status: null, rev: null, truncated: false, loaded: false, online: true,
  showHidden: false,

  // The files every view shows: pointer-only files stay out unless "show hidden" is on.
  visible() {
    return this.showHidden ? this.files : this.files.filter(f => !f.hidden);
  },

  // Asks for the whole list again, whatever the rev says: a file that another window knows may not be in this one's list yet.
  async recheck() {
    this.rev = null;
    try { await refresh(); } catch { /* the next beat tries again */ }
  },

  // Our own change of a file's status, shown at once. The server's next list says the same a moment later (it walks every few seconds).
  setRowStatus(id, status) {
    const row = this.byId.get(id);
    if (!row) return;
    const props = {...row.props};
    if (status === undefined) delete props.status;
    else props.status = status;
    row.props = props;
    emit("files", this);
  },

  setShowHidden(on) {
    this.showHidden = on;
    emit("files", this);
  },

  on(event, fn) {
    (listeners[event] ||= []).push(fn);
    return () => { listeners[event] = listeners[event].filter(f => f !== fn); };
  },

  // Starts the heartbeat: once, from main.js, after the views listen. A closing (or reloading) page says so: with the last
  // one the server stops a moment later; a reloaded page is a new one and ticks before that. keepalive lets the request outlive the page.
  // The main window also says where it is and how big its screen is, so the next window opens there (isaya_core.windowplace); the pop-out does not.
  start({remember = true} = {}) {
    page = (remember ? "" : "popout-") + crypto.randomUUID(); // app.py tells a pop-out by this
    addEventListener("pagehide", () => {
      const place = remember ? {x: screenX, y: screenY, w: outerWidth, h: outerHeight, screen: {w: screen.width, h: screen.height}} : undefined;
      api.post("/api/bye", place ? {page, place} : {page}, {keepalive: true}).catch(() => {});
    });
    beat();
  },
};
