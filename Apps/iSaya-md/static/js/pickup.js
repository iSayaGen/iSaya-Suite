// Pick up where you left off: a page in the Page panel that says what is new, and puts the Map where the news is.
//
// What it is: a welcome back, not a to-do list. It lists the files that changed since the last visit (by agents and by you), and the
// files with `status: draft`. A section with nothing in it is not shown. "Needs you" and "Open comments" come from the pins: setNeedsProvider, setUnfinishedProvider.
//
// While it is open: the Tree and the Map stay as they are, those files glow on the Map, and pointing at a row lights that file with
// a ring and its name. focus.pick says it: "all" while open, a file id while a row is pointed at, null when closed. Nothing here sets
// focus.file or focus.peek, so the sphere never turns for a hover. Opening a file, from here or anywhere, closes it.
//
// Ways in: the ◎ Pick up button (in the header row of a file, in Pick up's own header row, and in the Page's title row when no file is
// shown), H, the first entry of Ctrl K, and the first start of the day or of all time, or after a break (setting at the foot of the page).
// Every way in that the person starts first asks editor-page.js's confirmLeave(), so unsaved work gets its Save, Discard, Stay question.
// The ways in that the page starts alone never ask anything: they skip when Edit is on or a popup is open.
//
// The bar has a Quick ideas button when the Terminal's Later notes are there: it opens a popup (quick-ideas.js). No notes are on the page.
// The Backlog box (files with `status: backlog`) comes first, full width. Each of its rows has a
// ✓ Done button that sets `status: done` through `setStatus`; a click on it never opens the file. The Parked box (`status: parked`)
// comes last, full width, flat; each row has To backlog, which sets `status: backlog` the same way. Decision 0015.
//
// createPickup({root, acts, file, editing, setStatus})  once, from page.js. root: #pageBody. acts: the file header's button slot.
//   file() {id, row, name} of the file on the page, or null.  editing() true while Edit is on.  setStatus(row, value): see file-status.js.
// begin()  once the page has started: asks the server about this start and opens Pick up when it should.
// holdsLooks()  true while the page must not count a file as looked at: Pick up is open or the start is still being decided.
// onClosed(fn)  after Pick up went away, or after the start was decided without opening it: the file on the page is in sight now.
import {changes, onChanges, pickState, refresh, startInfo} from "./changes.js";
import {confirmLeave} from "./editor-page.js";
import {onFileAgain, onFocus, setFocus} from "./focus.js";
import {bindKey} from "./keys.js";
import {BREAKS, FOLD_KEY, FULL_WIDTH, backlogBlocks, boxKey, cardKey, dateLine, leadText, listedIds, needsCount, parseBreak, parseFold, sections, serializeFold, startMode, tileRows} from "./pickup-logic.js";
import {away, isPopout, settled} from "./popout.js";
import {createQuickIdeas} from "./quick-ideas.js";
import {addQuickEntry, isQuickOpen} from "./quickopen.js";
import {addShortcut} from "./shortcuts.js";
import {store} from "./store.js";
import {chipText, formatChanged, whereLabel} from "./tree-logic.js";
import {note} from "./ui.js";

const BREAK_KEY = "isaya-md-pickup-break";
const NAME = "Pick up where you left off";
const TIPS_KEY = "isaya-md-tips";
const TIPS = [
  ["Ctrl K", "Find any file", "Type part of a name, a project or a property."],
  ["Comment", "Comment on a block", "Press Comment above an open file, click a paragraph and write what you want. Hand to harness sends it to your agent."],
  ["Map", "See how files connect", "Every dot is a file. The open file\u2019s outline, links and comments stand under the sphere."],
];
const tipsDone = () => { try { return localStorage.getItem(TIPS_KEY) === "1"; } catch { return true; } }; // no storage: never nag
const HOW = {start: " · first start today", break: " · after a break"}; // the date line says why the page opened by itself

let needsProvider = () => [];
let unfinishedProvider = () => [];
let controller = null;
const closers = [];

// main.js calls this with a function that returns [{id, reason}]: the files with a pin an agent sent back, and why. Called again, it redraws.
export function setNeedsProvider(fn) {
  needsProvider = fn;
  controller?.render();
}

// Likewise with [{id, open, sent, review}]: the files with comments not ticked off yet, for "Open comments".
export function setUnfinishedProvider(fn) {
  unfinishedProvider = fn;
  controller?.render();
}

export function onClosed(fn) {
  closers.push(fn);
}

export const holdsLooks = () => !!controller?.holds();
export const isPicking = () => !!controller?.isOpen();
export const begin = () => controller?.begin();
export const toggle = () => controller?.toggle();
export const explicitOpen = () => { if (controller) controller.explicit = true; }; // a file was asked for by name: no Pick up over it

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const savedBreak = () => {
  try { return parseBreak(localStorage.getItem(BREAK_KEY)); } catch { return parseBreak(null); }
};

const saveBreak = value => {
  try { localStorage.setItem(BREAK_KEY, value); } catch { /* the page works without it: the default stays */ }
};

const savedFold = () => {
  try { return parseFold(localStorage.getItem(FOLD_KEY)); } catch { return {}; }
};

const saveFold = state => {
  try { localStorage.setItem(FOLD_KEY, serializeFold(state)); } catch { /* the page works without it: the folds are just not remembered */ }
};

export function createPickup({root, acts, file, editing, setStatus}) {
  const page = make("section", "pickpage");
  page.hidden = true;
  page.setAttribute("aria-label", NAME);
  root.append(page);

  const buttons = [];
  let open = false;
  let opening = false;
  let deciding = true; // the start has not been decided yet
  let mode = "session";
  let breakValue = savedBreak();
  const folded = savedFold(); // {"box:<key>": true, "card:<key>": true}; kept here, so every rebuild of the page applies it
  const narrow = matchMedia("(max-width:640px)");
  let drawn = ""; // what the page shows now, as text
  const quick = createQuickIdeas({active: () => open && mode !== "first", onChange: () => render()});

  // ---- the button: one for each place it can be reached from, all showing the same
  function makeButton() {
    const button = make("button", "mini-btn pkbtn");
    button.type = "button";
    button.append(make("span", "", "◎ Pick up"), make("b", "badge"));
    button.addEventListener("click", () => toggle());
    buttons.push(button);
    return button;
  }

  const needs = () => needsProvider().filter(n => store.byId.has(n.id));

  function syncButtons() {
    const count = needs().length;
    for (const button of buttons) {
      const badge = button.querySelector(".badge");
      badge.textContent = count ? String(count) : "";
      badge.hidden = !count;
      button.setAttribute("aria-pressed", String(open));
      button.title = (open ? "Back to the page (H)" : `${NAME} (H)`) + (count ? ` · ${count} need${count === 1 ? "s" : ""} you` : "");
    }
  }

  // ---- the page
  const secsNow = () => sections({files: store.visible(), changes, needs: needsProvider(), unfinished: unfinishedProvider(), mode});

  function row(r, section, inCard = false) {
    const f = r.file;
    const item = make("button", "prow");
    item.type = "button";
    item.dataset.id = f.id;
    item.title = `${whereLabel(f)} · ${f.rel}`;
    const top = make("span", "prtop");
    top.append(make("i", `dot s-${f.source}`), make("span", "nm", f.name));
    if (r.kind) top.append(make("span", "prkind", r.kind));
    const meta = make("span", "prmeta");
    // inside a project card the project is the heading: the meta keeps only where in the project (ws, repo, folder)
    const where = inCard ? (f.source === "project" ? chipText(f.where) : "") : whereLabel(f);
    if (where) meta.append(make("span", "", where));
    meta.append(make("span", "", r.words ?? formatChanged(f.mtime, Date.now())));
    if (section.key === "changed" && r.by) meta.append(make("b", r.by, r.by === "agent" ? "agent" : "you"));
    item.append(top, meta);
    const wrap = make("div", "prwrap");
    wrap.append(item);
    if (section.key === "backlog") {
      const done = make("button", "prdone", "✓ Done");
      done.type = "button";
      done.title = `Mark ${f.name} done: it leaves the Backlog`;
      done.addEventListener("click", () => {
        done.disabled = true;
        Promise.resolve(setStatus(f, "done")).finally(() => { done.disabled = false; });
      });
      wrap.classList.add("hasdone");
      wrap.append(done);
    } else if (section.key === "parked") {
      const back = make("button", "prdone", "To backlog");
      back.type = "button";
      back.title = `Move ${f.name} to the Backlog`;
      back.addEventListener("click", () => {
        back.disabled = true;
        Promise.resolve(setStatus(f, "backlog")).finally(() => { back.disabled = false; });
      });
      wrap.classList.add("hasdone", "wide");
      wrap.append(back);
    }
    if (r.reason) wrap.append(make("div", "prep", r.reason));
    return wrap;
  }

  // A box or a card that folds. The whole bar is one button (chevron, title, count, and the description when there is one); the body
  // sits in a grid whose row goes 1fr to 0fr, with its padding inside the clipped box, so a folded body is exactly 0 high.
  function foldable(box, id, barNodes, bodyNodes) {
    const bar = make("button", "pth");
    bar.type = "button";
    bar.dataset.fold = id;
    bar.append(make("span", "chev", "▸"), ...barNodes);
    const clip = make("div", "pclip");
    const pad = make("div", "ppad");
    pad.append(...bodyNodes);
    clip.append(pad);
    const wrap = make("div", "pfold");
    wrap.append(clip);
    const set = fold => {
      box.classList.toggle("folded", fold);
      bar.setAttribute("aria-expanded", String(!fold));
      clip.inert = fold;
    };
    set(!!folded[id]);
    bar.addEventListener("click", () => {
      const fold = !box.classList.contains("folded");
      set(fold);
      if (fold) folded[id] = true;
      else delete folded[id];
      saveFold(folded);
    });
    box.append(bar, wrap);
  }

  // the Backlog's project cards: two fixed columns (one on a narrow window), dealt left, right, left, right
  function layoutCards(grid) {
    const count = narrow.matches ? 1 : 2;
    grid.dataset.cols = String(count);
    const cols = Array.from({length: count}, () => make("div", "pcol"));
    grid._cards.forEach((card, i) => cols[i % count].append(card));
    grid.replaceChildren(...cols);
  }

  function card(group, section) {
    const box = make("div", "pcard");
    const count = group.rows.length;
    foldable(box, cardKey(group.key), [make("span", "pj", group.label), make("span", count > 1 ? "pcnt multi" : "pcnt", String(count))], group.rows.map(r => row(r, section, true)));
    return box;
  }

  // A repo that holds the code of several projects: a heading that folds, with those projects' cards inside (decision 0021).
  function repoBox(block, section) {
    const box = make("div", "pcard prepo");
    const count = block.rows.length;
    const name = make("span", "pj", block.label);
    name.append(make("span", "src repo prk", "repo"));
    foldable(box, cardKey(block.key), [name, make("span", count > 1 ? "pcnt multi" : "pcnt", String(count))],
      block.cards.map(g => card(g, section)));
    return box;
  }

  function tile(section) {
    const box = make("div", `ptile ${section.key}`);
    const total = section.rows.length + section.more;
    const bar = [make("span", "ttl", section.title), make("b", "tn", String(total)), make("span", "psub", section.sub)];
    let body;
    if (section.key === "backlog") {
      const grid = make("div", "pcards");
      grid._cards = backlogBlocks(section.rows, store.files).map(b => (b.kind === "repo" ? repoBox(b, section) : card(b, section)));
      layoutCards(grid);
      body = [grid];
    } else body = section.rows.map(r => row(r, section));
    if (section.more) body.push(make("div", "pkmore", `and ${section.more} more`));
    foldable(box, boxKey(section.key), bar, body);
    return box;
  }

  function foot() {
    const box = make("div", "pkfoot");
    const label = make("label", "lbl", "Open it after a break");
    const select = make("select");
    select.setAttribute("aria-label", "Open Pick up after a break");
    for (const [value, text] of BREAKS) {
      const option = make("option", "", text);
      option.value = value;
      select.append(option);
    }
    select.value = breakValue;
    select.addEventListener("change", () => { breakValue = parseBreak(select.value); saveBreak(breakValue); });
    label.append(select);
    box.append(label, make("span", "meta", "Any time: ◎ Pick up in the Page header · H · Ctrl K"));
    return box;
  }

  // Three tips for someone new, above the lists until Got it is pressed (kept per app window, like the folds).
  function tips() {
    const box = make("section", "ptips");
    box.setAttribute("aria-label", "Tips");
    for (const [key, head, text] of TIPS) {
      const tip = make("div", "ptip");
      tip.append(make("kbd", "", key), make("b", "", head), make("span", "", text));
      box.append(tip);
    }
    const ok = make("button", "btn", "Got it");
    ok.type = "button";
    ok.addEventListener("click", () => {
      try { localStorage.setItem(TIPS_KEY, "1"); } catch { /* the tips come back next time */ }
      box.remove();
      headerButton.focus();
    });
    const end = make("div", "ptipsend");
    end.append(ok);
    box.append(end);
    return box;
  }

  function render() {
    syncButtons();
    if (!open) return;
    const secs = secsNow();
    const shown = file();
    const ideas = mode !== "first" && quick.available() ? quick.count() : null; // null: no button
    const now = JSON.stringify([mode, shown?.id, ideas, secs.map(s => [s.key, s.more, s.rows.map(r => [r.file.id, r.by, r.mtime, r.reason, r.words, r.kind])])]);
    if (now === drawn) return; // nothing new: a row keeps the keyboard, and an open menu stays open
    drawn = now;
    const held = page.contains(document.activeElement) ? document.activeElement : null;
    const pointed = held?.closest(".prwrap")?.querySelector(".prow").dataset.id ?? null;
    const heldBar = held?.dataset.fold ?? null; // a fold bar keeps the keyboard too
    const bar = make("div", "pkh");
    const first = mode === "first";
    bar.append(make("span", "sub", dateLine(Date.now()) + (HOW[mode] ?? "")));
    const right = make("div", "pkacts");
    if (shown) {
      const back = make("button", "btn pkback", `← Back to ${shown.name}`);
      back.type = "button";
      back.title = "Back to the page you had open (H or Esc)";
      back.addEventListener("click", () => close());
      right.append(back);
    }
    if (ideas !== null) right.append(quick.button());
    right.append(makeButton());
    bar.append(right);
    const title = make("h1", "", first ? `Welcome to ${document.querySelector(".top h1")?.textContent || "iSaya md"}` : NAME);
    const lead = make("p", "plead", leadText(secs, mode));
    const rows = tileRows(secs).map(list => {
      const tiles = make("div", list.some(s => FULL_WIDTH.includes(s.key)) ? "ptiles one" : "ptiles");
      tiles.append(...list.map(tile));
      return tiles;
    });
    page.replaceChildren(bar, title, lead, ...(tipsDone() ? [] : [tips()]), ...rows, foot());
    buttons.length = 0;
    buttons.push(...fixed, ...bar.querySelectorAll(".pkbtn"));
    syncButtons();
    if (pointed) page.querySelector(`.prow[data-id="${CSS.escape(pointed)}"]`)?.focus();
    else if (heldBar) page.querySelector(`.pth[data-fold="${CSS.escape(heldBar)}"]`)?.focus();
  }

  narrow.addEventListener("change", () => { for (const grid of page.querySelectorAll(".pcards")) layoutCards(grid); });

  // the buttons that never go away: the file header's and the Page title row's
  const fixed = [];
  const headerButton = makeButton();
  acts.prepend(headerButton);
  fixed.push(headerButton);
  const slot = document.getElementById("pageActions");
  if (slot) {
    const titleButton = makeButton();
    slot.append(titleButton);
    fixed.push(titleButton);
  }
  buttons.length = 0;
  buttons.push(...fixed);

  // ---- in and out
  async function openPage(how, {auto = false} = {}) {
    if (open || opening) return;
    if (away()) { if (!auto) note("The Page is in its own window: Pick up is there"); return; }
    if (auto && (editing() || document.querySelector(".popwin") || isQuickOpen())) return;
    opening = true;
    try {
      if (!auto && !await confirmLeave()) return; // unsaved work: Save, Discard or Stay first; Stay keeps the page as it is
      if (open) return;
      mode = pickState.mode = how;
      open = true;
      root.classList.add("picking");
      page.hidden = false;
      render();
      quick.refresh();
      setFocus({pick: "all"});
      root.scrollTop = 0;
      if (matchMedia("(max-width:1100px)").matches && root.getBoundingClientRect().top < 0) root.scrollIntoView();
    } finally {
      opening = false;
    }
  }

  function close() {
    if (!open) return;
    open = false;
    drawn = "";
    root.classList.remove("picking");
    page.hidden = true;
    page.replaceChildren();
    buttons.length = 0;
    buttons.push(...fixed);
    setFocus({pick: null});
    syncButtons();
    for (const fn of closers) fn();
  }

  function toggle() {
    if (open) close();
    else openPage("session");
  }

  // a file was chosen, here or anywhere (the Tree, Ctrl K, the Map, a link): Pick up has done its job
  function leaveFor() {
    if (open) close();
  }

  page.addEventListener("click", e => { // a click on ✓ Done is not on the row, so it never opens the file
    const item = e.target.closest?.(".prow");
    if (item) setFocus({file: item.dataset.id}); // the listeners below close the page
  });

  // pointing at a row lights it on the Map, the others keep their glow; leaving the rows lights them all again
  const point = id => { if (open) setFocus({pick: id}); };
  page.addEventListener("pointerover", e => point(e.target.closest?.(".prwrap")?.querySelector(".prow").dataset.id ?? "all"));
  page.addEventListener("pointerleave", () => point("all"));
  page.addEventListener("focusin", e => point(e.target.closest?.(".prwrap")?.querySelector(".prow").dataset.id ?? "all"));
  page.addEventListener("focusout", () => point("all"));

  onFocus((state, keys) => { if (keys.includes("file") && state.file) leaveFor(); });

  onFileAgain(leaveFor); // the file behind this page was chosen: nothing changes in the focus, and it still has to come forward
  onChanges(() => render());
  store.on("files", () => render());
  store.on("tick", tick => quick.onTick(tick)); // reads only when the heartbeat says later.json changed: a read holds the file for a moment

  bindKey("h", () => toggle(), {when: () => !editing() && !away()});
  bindKey("escape", () => close(), {when: () => open && !isQuickOpen()});
  addShortcut({section: "Reading and the app", keys: "H", text: "Pick up where you left off; again: back"});
  addQuickEntry({
    label: `◎ ${NAME}`, first: true, run: () => openPage("session"),
    hint: () => { const n = needs().length; return n ? `${n} need${n === 1 ? "s" : ""} you · H` : "H"; },
  });

  // ---- the start of a session
  const loaded = () => new Promise(resolve => {
    if (store.loaded) return resolve();
    const off = store.on("files", () => { off(); resolve(); });
  });

  async function begin() {
    await loaded();
    await settled(); // a reloaded window first finds out whether the Page is away
    if (isPopout) { deciding = false; for (const fn of closers) fn(); return; } // the pop-out never opens Pick up by itself
    const found = startMode(await startInfo(), breakValue);
    await refresh();
    if (found && !controller.explicit && !away()) await openPage(found, {auto: true});
    deciding = false;
    if (!open) for (const fn of closers) fn(); // not opened: the file on the page is in sight, and counts as looked at
  }

  controller = {render, toggle, begin, holds: () => deciding || open, isOpen: () => open, explicit: false};
  syncButtons();
  return controller;
}
