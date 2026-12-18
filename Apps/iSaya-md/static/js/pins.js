// Comments, the page's data: what /api/pins says, and where the pins of the file on the page are now. Nothing here touches the DOM.
//
// pins                     files (Map from file id to pins), lost, waiting, searching, notices, aside, loaded, editing
// onPins(fn)               fn() after any change. Returns a function that stops listening.
// follow()                 once, from main.js: asks again when the heartbeat says the store moved, or the list did.
// act(body)                a change, POST /api/pin. Throws like api.post. Then asks again.
// show(id, text)           the read view shows this saved text of this file (null: nothing). The only way a pin gets placed:
//                          what Edit holds has no part in it.
// ticked(row, index, text)  a task box in block `index` was ticked, and this is the saved text now: the pins on that block stay on it.
// shownRows()              the blocks of that text.
// listFor(id)              pinList of that file.
// needs()                  what Pick up lists under Needs you.
// unfinished()             what Pick up lists under Open comments: [{id, open, sent, review}].
// setEditing(on)           Edit started or ended: while it is on, the Map's comments only show.
import {api} from "./api.js";
import {blockRows, needsOf, openOf, pinList, resolve, withHashes} from "/core/isaya-blocks.js";
import {store} from "./store.js";

export const pins = {files: new Map(), lost: [], waiting: 0, searching: false, notices: [], aside: false, loaded: false, editing: false};
let listeners = [];
let asking = false;
let again = false;
let lastBeat = null;
let shown = null; // {id, text, rows, hashed}
let where = null; // Map from pin id to {index, how}; null while it is not known
let placing = 0; // only the newest placing may show its answer

const emit = () => { for (const fn of [...listeners]) fn(); };

export function onPins(fn) {
  listeners.push(fn);
  return () => { listeners = listeners.filter(f => f !== fn); };
}

export function shownRows() {
  if (!shown) return [];
  try {
    shown.rows ??= blockRows(shown.text);
  } catch {
    shown.rows = []; // nested too deeply for the parser: the read view says so itself
  }
  return shown.rows;
}

async function place() {
  const turn = ++placing;
  const now = shown;
  const list = now ? pins.files.get(now.id) ?? [] : [];
  if (!list.length) {
    where = now ? new Map() : null;
    emit();
    return;
  }
  now.hashed ??= withHashes(shownRows());
  const rows = await now.hashed;
  if (turn !== placing) return;
  where = resolve(list, rows);
  emit();
}

export function show(id, text) {
  shown = id ? {id, text, rows: null, hashed: null} : null;
  where = null;
  return place();
}

// A tick changes one character of one block, so here it is known, not guessed, which block a pin is on. Left to the core's search, a pin on
// a short checklist would come off after a tick or two, because too few of its words stay the same. Throws like act.
export async function ticked(row, index, text) {
  if (!where) await place();
  if (shown?.id !== row.id) return; // another file came onto the page meanwhile
  const held = (pins.files.get(row.id) ?? []).filter(pin => where?.get(pin.id)?.index === index);
  await show(row.id, text);
  const block = shownRows().find(r => r.index === index);
  if (!block) return;
  for (const pin of held) await act({op: "repin", id: pin.id, path: row.path, block: block.text, pos: block.index, heading: block.heading, kind: block.kind});
}

export async function refresh() {
  if (asking) { again = true; return; }
  asking = true;
  try {
    const answer = await api.get("/api/pins");
    pins.files = new Map(Object.entries(answer.files ?? {}));
    pins.lost = Array.isArray(answer.lost) ? answer.lost : [];
    pins.waiting = answer.waiting || 0;
    pins.searching = answer.searching === true;
    pins.notices = Array.isArray(answer.notices) ? answer.notices : [];
    pins.aside = answer.aside === true;
    pins.loaded = true;
    await place();
  } catch { /* the server is away: the next beat tries again */ } finally {
    asking = false;
    if (again) { again = false; refresh(); }
  }
}

export function follow() {
  store.on("files", refresh);
  store.on("online", online => { if (online) refresh(); });
  store.on("tick", tick => {
    if (tick.pins === lastBeat) return;
    lastBeat = tick.pins;
    refresh();
  });
}

export async function act(body) {
  try {
    await api.post("/api/pin", body);
  } catch (e) {
    if (e.status !== 403 || !await api.renewToken()) throw e; // a restarted server has a new token
    await api.post("/api/pin", body);
  }
  await refresh();
}

export const listFor = id => pinList(pins.files.get(id) ?? [], id === shown?.id ? where : null);
export const needs = () => needsOf(pins.files);
export const unfinished = () => openOf(pins.files);

export function setEditing(on) {
  if (on === pins.editing) return;
  pins.editing = on;
  emit();
}
