// Pop out: the Page in a window of its own, and the "Page ↗" rail in the main window that brings it back.
//
// isPopout         true in the pop-out window itself (its address says ?page=1). Fixed when the page loads.
// away()           true in the main window while a pop-out holds the Page. The Page there loads nothing and records no looks.
// onAway(fn)       fn(true or false) when the Page leaves or comes back. Returns a function that stops listening.
// settled()        a promise that comes true once a window has found out whether a pop-out is open (the pop-out: whether the main window
//                  sent the file), or given up asking.
// initPopout({button, rail})   once, from main.js, before the Page is mounted. In the main window: `button` is the Pop out button (made
//                  by the caller), `rail` the "Page ↗" button. In the pop-out: answers the main window, and tells it when it closes.
//
// A BroadcastChannel of its own ("isaya-md-popout") carries: who / here (is a pop-out open?), bring / ack (come back: the pop-out asks
// its own confirmLeave() first, so Stay changes nothing), gone (the pop-out closed, by Bring back or by its own ✕), focus, and ev:
// the window events the Map sends to the Page (isaya-md:heading, :pin, :repin, :hand, :new), which the main window hands on while
// the Page is away. The pop-out says `here` every two seconds, so a window that vanished without a word is noticed. The file and every
// selection travel on the focus channel as before; the main window's Tree and Map keep driving the pop-out through it.
import {confirmLeave} from "./editor-page.js";
import {askForState, getFocus, setFocus} from "./focus.js";
import {layout} from "./layout.js";
import {note} from "./ui.js";

const CHANNEL = "isaya-md-popout";
const WINDOW_NAME = "isaya-md-page";
const FEATURES = "popup,width=960,height=900";
const FORWARDED = ["isaya-md:heading", "isaya-md:pin", "isaya-md:repin", "isaya-md:hand", "isaya-md:new"];
const HERE_MS = 2000;
const LOST_MS = 10000; // no `here` for this long: the pop-out is gone, and said nothing
const GONE_MS = 700; // a pop-out that is only being reloaded says gone and here again
const ACK_MS = 1500;
const ASK_MS = 400;

export const isPopout = new URLSearchParams(location.search).get("page") === "1";

let channel = null;
let isAway = false;
let listeners = [];
let handle = null; // the window we opened ourselves, if this page did it
let lastHere = 0;
let goneTimer;
let ackTimer;
let settle;
const settledPromise = new Promise(resolve => { settle = resolve; });

export const away = () => isAway;
export const settled = () => settledPromise;

export function onAway(fn) {
  listeners.push(fn);
  return () => { listeners = listeners.filter(f => f !== fn); };
}

const post = message => { try { channel?.postMessage(message); } catch { /* a closed channel: nothing to tell */ } };

function setAway(on) {
  if (on === isAway) return;
  isAway = on;
  if (!on) handle = null;
  layout.setPopped(on);
  for (const fn of [...listeners]) fn(on);
}

// Asks once whether a pop-out is open: true when one answers in time.
const anyoneThere = () => new Promise(resolve => {
  const off = onHere(() => { off(); clearTimeout(timer); resolve(true); });
  const timer = setTimeout(() => { off(); resolve(false); }, ASK_MS);
  post({t: "who"});
});

let hereListeners = [];
const onHere = fn => {
  hereListeners.push(fn);
  return () => { hereListeners = hereListeners.filter(f => f !== fn); };
};

function focusIt() {
  try {
    (handle && !handle.closed ? handle : window.open("", WINDOW_NAME))?.focus();
  } catch { /* the browser decides what may come to the front */ }
  post({t: "focus"});
}

async function popOut() {
  if (isAway) { focusIt(); return; }
  if (!await confirmLeave()) return; // unsaved work: Save, Discard or Stay first
  if (await anyoneThere()) { lastHere = Date.now(); setAway(true); focusIt(); return; } // one is open already: never a second
  let opened = null;
  try { opened = window.open("/?page=1", WINDOW_NAME, FEATURES); } catch { /* blocked */ }
  if (!opened) { note("The browser did not open the window"); return; }
  handle = opened;
  lastHere = Date.now();
  setAway(true);
}

function bring() {
  if (!isAway) return;
  clearTimeout(ackTimer);
  ackTimer = setTimeout(() => setAway(false), ACK_MS); // nobody answers: the window is not there
  post({t: "bring"});
}

function forwardEvents() {
  for (const name of FORWARDED) {
    addEventListener(name, e => {
      if (!isAway || e.detail?.forwarded) return;
      e.stopImmediatePropagation(); // the Page here is away: the pop-out's Page gets it instead
      post({t: "ev", name, detail: e.detail ?? null});
    });
  }
}

function mainWindow(button, rail) {
  button?.addEventListener("click", () => popOut());
  rail?.addEventListener("click", () => bring());
  forwardEvents();
  channel.onmessage = ({data}) => {
    if (data?.t === "here") {
      lastHere = Date.now();
      clearTimeout(goneTimer);
      setAway(true);
      for (const fn of [...hereListeners]) fn();
    } else if (data?.t === "gone") {
      clearTimeout(ackTimer);
      clearTimeout(goneTimer);
      goneTimer = setTimeout(() => setAway(false), GONE_MS);
    } else if (data?.t === "ack") clearTimeout(ackTimer);
  };
  setInterval(() => {
    if (isAway && Date.now() - lastHere > LOST_MS && !(handle && !handle.closed)) setAway(false); // a window we can see is open is only quiet: a hidden one's timers slow down
    if (isAway && handle?.closed) { handle = null; lastHere = 0; }
  }, 800);
  post({t: "who"});
  setTimeout(settle, ASK_MS + 100);
}

function popoutWindow() {
  const announce = () => post({t: "here"});
  channel.onmessage = async ({data}) => {
    if (data?.t === "who") announce();
    else if (data?.t === "focus") window.focus();
    else if (data?.t === "bring") {
      post({t: "ack"});
      if (await confirmLeave()) { post({t: "gone"}); window.close(); } // said here as well: a window that is closing may not get to say it in pagehide
    } else if (data?.t === "ev" && FORWARDED.includes(data.name)) {
      dispatchEvent(new CustomEvent(data.name, {detail: {...(data.detail ?? {}), forwarded: true}}));
    }
  };
  announce();
  setInterval(announce, HERE_MS);
  addEventListener("pagehide", () => {
    if (getFocus().pick) setFocus({pick: null}); // the main Map came forward for Pick up: it goes back
    post({t: "gone"});
  });
  document.title += " · Page"; // the server wrote "iSaya md", or the person's own name
  askForState(); // the file and the rest come from the main window
  setTimeout(settle, ASK_MS + 100); // until then the Page does not pick "the last file" by itself
}

export function initPopout({button, rail} = {}) {
  try {
    channel = new BroadcastChannel(CHANNEL);
  } catch {
    button?.remove(); // no channel, no way to bring the Page back
    settle();
    return;
  }
  if (isPopout) popoutWindow();
  else mainWindow(button, rail);
}
