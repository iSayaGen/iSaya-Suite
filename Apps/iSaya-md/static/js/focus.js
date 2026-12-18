// The focus channel (decision 0004): every selection goes through here, and views listen instead of calling each other.
// Other apps will depend on this state, so it stays small.
//
//   file     open file id, or null
//   arm      lit arm id, or null: src:workbench, src:library, src:projects, proj:<name>, group:<project>:<group>
//   armHover arm id under the pointer, or null
//   query    Tree search text
//   lens     Ctrl K text
//   peek     file id pointed at in Ctrl K, or null
//   pick     Pick up: null, "all" or a file id
//   hover    file id under the pointer in the Tree or in a link of the Page, or null: a light mark on the Map (peek and pick win)
//
// getFocus() the state.  setFocus(patch) changes it.  onFocus(fn) calls fn(state, changedKeys), and returns a function that
// stops listening. Each change also goes out on a BroadcastChannel, and what arrives there is applied without being sent on,
// so a popped-out window can join.
// askForState() a window that has just opened (the pop-out, a reloaded window) asks the others for what they hold; they answer with
//   their whole state, which is applied like any received patch. A window with nothing set stays quiet.
// cameFromElsewhere(id) true when the open file was last set by another window and not chosen here: this window's list may not
//   have it yet. page.js uses it to ask for the list once more and to stay quiet instead of failing.
// onFileAgain(fn) calls fn(id) when the open file is chosen once more here: the state stays the same, so onFocus says nothing.
const CHANNEL = "isaya-md-focus";
const EMPTY = Object.freeze({file: null, arm: null, armHover: null, query: "", lens: "", peek: null, pick: null, hover: null});

let state = EMPTY;
let listeners = [];
let again = [];
let channel;
let elsewhere = null; // the file id that came from another window, until a file is chosen here

function join() {
  if (channel !== undefined) return;
  channel = null;
  try {
    channel = new BroadcastChannel(CHANNEL);
    channel.onmessage = e => {
      if (e.data?.sync) { if (state !== EMPTY) channel.postMessage({state}); } // never answers with nothing
      else if (e.data?.state) apply(e.data.state, false);
      else apply(e.data, false);
    };
  } catch { /* no channel: this window still works alone */ }
}

function apply(patch, send) {
  const chosenAgain = send && patch?.file && patch.file === state.file;
  const changed = {};
  for (const [key, value] of Object.entries(patch || {})) {
    if (!(key in EMPTY)) console.warn(`Unknown focus key: ${key}`);
    else if (state[key] !== value) changed[key] = value;
  }
  const keys = Object.keys(changed);
  if (keys.length) {
    if ("file" in changed) elsewhere = send ? null : changed.file;
    state = Object.freeze({...state, ...changed});
    if (send) channel?.postMessage(changed);
    const now = state;
    for (const fn of [...listeners]) fn(now, keys);
  }
  if (chosenAgain) for (const fn of [...again]) fn(patch.file);
}

export function getFocus() {
  return state;
}

export function setFocus(patch) {
  join();
  apply(patch, true);
}

export function askForState() {
  join();
  channel?.postMessage({sync: true});
}

export const cameFromElsewhere = id => !!id && id === elsewhere && id === state.file;

export function onFileAgain(fn) {
  again.push(fn);
  return () => { again = again.filter(f => f !== fn); };
}

export function onFocus(fn) {
  join();
  listeners.push(fn);
  return () => { listeners = listeners.filter(f => f !== fn); };
}
