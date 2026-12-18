// Boot: everything starts here, and no other module does anything when it is imported.
import {follow as followChanges} from "./changes.js";
import * as design from "./design.js";
import {askForState, setFocus} from "./focus.js";
import {initHand} from "./hand.js";
import {layout} from "./layout.js";
import {mount as mountMap} from "./map.js";
import {initNew} from "./new.js";
import {mount as mountPage} from "./page.js";
import {initPopout, isPopout} from "./popout.js";
import {begin as beginPickup, explicitOpen, setNeedsProvider, setUnfinishedProvider} from "./pickup.js";
import {follow as followPins, needs, onPins, unfinished} from "./pins.js";
import {setPopped as shortcutsPopped, start as startShortcuts} from "./shortcuts.js";
import {store} from "./store.js";
import {mount as mountTree} from "./tree.js";
import * as ui from "./ui.js";

const FILE_ID = /^[0-9a-f]{16}$/;
const $ = id => document.getElementById(id);

function showStates() {
  store.on("online", online => ui.stateLine("server", online ? null : "iSaya md server stopped · open iSaya md from the Start menu: this window goes on, nothing typed is lost"));
  store.on("status", status => ui.stateLine("terminal", status.terminal.found ? null : status.terminal.reason));
  store.on("files", () => { $("treeMeta").textContent = `${store.visible().length} files`; });
}

function followOpens() {
  store.on("tick", tick => { if (tick.open) { explicitOpen(); setFocus({file: tick.open}); } });
  if (isPopout) return; // the pop-out keeps its address (?page=1), so a reload stays a pop-out
  const wanted = new URLSearchParams(location.search).get("open");
  if (location.search) history.replaceState(null, "", "/"); // a reload must not open it again
  if (FILE_ID.test(wanted || "")) { explicitOpen(); setFocus({file: wanted}); }
}

// The pop-out is the Page alone: no Tree, no Map, no top bar, and none of the keys that belong to them.
if (isPopout) {
  document.body.classList.add("popout");
  shortcutsPopped(true);
}
// The Pop out button: made first so popout.js can listen to it, put in the Page's title row (#pageActions) once mountPage has made that.
function popButton() {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "mini-btn popbtn";
  b.title = "Open this page in its own window (drag it to another screen)";
  b.textContent = "↗ Pop out";
  return b;
}

ui.init();
if (!isPopout) layout.init();
design.start();
startShortcuts();
showStates();
if (!isPopout) {
  mountTree($("treeBody"));
  initNew();
}
const popBtn = isPopout ? null : popButton();
initPopout({button: popBtn, rail: document.querySelector("[data-bring]")}); // before the Page: it hands on the Map's events
mountPage($("pageBody"));
$("pageActions")?.append(...(popBtn ? [popBtn] : []));
if (!isPopout) mountMap($("mapBody"));
followOpens();
askForState();
followChanges();
followPins();
initHand();
setNeedsProvider(needs);
setUnfinishedProvider(unfinished);
onPins(() => { setNeedsProvider(needs); setUnfinishedProvider(unfinished); }); // Pick up's count and its page follow the pins
beginPickup();
store.start({remember: !isPopout});
