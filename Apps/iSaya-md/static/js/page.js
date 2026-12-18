// The Page: the read view. Owns #pageBody, header row included. Edit lives in editor-page.js, on this same page.
//
// Only the rendered Markdown goes in as HTML, after both nets in page-safe.js. The rest is built with text nodes.
// #pageActions and .dh .acts are the slots for Edit, Save, Cancel, Comment, + Backlog, ✓ Done + Park, or To backlog (file-status.js), Hand to harness, Pick up and Pop out.
// While the Page is in a pop-out window (popout.js) this one, in the main window, loads nothing and records no looks: the pop-out does.
// A file id that came from another window and is not in this window's list: the list is asked for once more, and if it is still
// not there this window keeps what it shows and says so quietly. A file chosen here that is gone keeps its "not in the list" message.
// Listens for the window event isaya-md:heading with detail.line: the Map's Outline uses it.
// Back (page-history.js): every time the Page leaves a file, from any way in, that file and its scroll are kept; the ← button left of the
// crumb, Alt ← (read view only) and the mouse's back button go back to it. A path in backticks the server found (a mention) is followed
// like a link. One list per window, and nothing is kept while the Page is in the pop-out.
// Remote images (decision 0020): held until the reader clicks Load remote images on the line above the text. The click is remembered for
// that file's path in this window only, until it closes or reloads; Edit's preview and the Peek card follow it.
// Task boxes (decision 0027): a click flips the one character in the saved text and saves at once, with Undo; not in Edit, in a read-only
// file, in the Peek card, or while a comment is being placed.
import {api} from "./api.js";
import {look} from "./changes.js";
import {confirmLeave, editMode} from "./editor-page.js";
import {setStatus} from "./file-status.js";
import {cameFromElsewhere, getFocus, onFocus, setFocus} from "./focus.js";
import {bindKey} from "./keys.js";
import {toHTML} from "./markdown.js";
import {createHistory} from "./page-history.js";
import {pageContext} from "./page-links.js";
import {createPeek} from "./page-peek.js";
import {createPagePins} from "./page-pins.js";
import {makeSafe} from "./page-safe.js";
import {away, onAway, settled} from "./popout.js";
import {inBacklog, inTestFolder, isParked} from "./pickup-logic.js";
import {createPickup, holdsLooks, isPicking, onClosed} from "./pickup.js";
import {addShortcut} from "./shortcuts.js";
import {tickText, writeTick} from "./task-tick.js";
import {store} from "./store.js";
import {wantsPeek, peekTarget} from "./peek-logic.js";
import {hoverFile, leftLink} from "./hover-logic.js";
import {note, popup, undo} from "./ui.js";

const SVG = "http://www.w3.org/2000/svg";
const LAST_FILE = "isaya-md-last-file";
const SOURCE_NAMES = {workbench: "Workbench", library: "Library", code: "Code"};
const STACKED = "(max-width:1100px)"; // the shell's breakpoint: from here on the window scrolls, not the panel
const REASONS = {
  0: "The server cannot be reached. Open iSaya md from the Start menu: this window goes on.",
  403: "iSaya md may not read this file: it is outside your sources, or a link leads out of them.",
  404: "This file no longer exists. It was moved or deleted after the list was made.",
  413: "This file is too large to open.",
  423: "Another program holds this file.",
};

function icon() {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  for (const d of ["M6 3h8l4 4v14H6z", "M14 3v4h4"]) {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

const ownerOf = file => file.project ?? SOURCE_NAMES[file.source] ?? file.source;

function rememberFile(id) {
  try { localStorage.setItem(LAST_FILE, id); } catch { /* the page works without it */ }
}

function lastFile() {
  try { return localStorage.getItem(LAST_FILE); } catch { return null; }
}

// "project · workspace · name", or "Workbench · name".
function crumbParts(file) {
  const sep = () => make("span", "", "·");
  const place = file.project ? [sep(), make("span", file.where === "repo" ? "src repo" : "src", file.where === "repo" && file.repo ? `repo · ${file.repo}` : file.where)] : [];
  return [make("span", `dot ${file.source}`), make("b", "", ownerOf(file)), ...place, sep(), make("b", "", file.name)];
}

const unfilled = value => value === "" || value === null || (Array.isArray(value) && !value.length); // a template's empty topic: says nothing yet

function propChips(props) {
  return Object.entries(props ?? {}).filter(([, value]) => !unfilled(value)).map(([key, value]) => {
    const chip = make("span", "prop", `${key}: `);
    chip.append(make("b", "", Array.isArray(value) ? value.join(", ") : String(value)));
    return chip;
  });
}

function chooseFile(ids, heading, open) {
  const list = make("div", "mdpick");
  const close = popup({title: "Which file?", body: list});
  for (const id of ids) {
    const file = store.byId.get(id);
    if (!file) continue;
    const row = make("button");
    row.append(make("b", "", file.project ? `${file.project} · ${file.where}` : ownerOf(file)), make("span", "", file.rel));
    row.addEventListener("click", () => { close(); open(id, heading); });
    list.append(row);
  }
}

export function mount(el) {
  const head = make("div", "ph");
  const name = make("span", "meta");
  const slot = make("div");
  slot.id = "pageActions";
  head.append(icon(), make("h2", "", "Page"), name, slot);

  const crumb = make("div", "crumb");
  const dh = make("div", "dh");
  const acts = make("div", "acts");
  const backBtn = make("button", "back", "← ");
  backBtn.type = "button";
  backBtn.hidden = true;
  const backName = make("span", "n");
  backBtn.append(backName);
  dh.append(backBtn, crumb, acts);
  const path = make("div", "path");
  // A look is recorded when the file is really in sight. `reloaded`: it came back from the disk by itself, which only counts in a window in use.
  let unseen = false;
  const seen = reloaded => {
    if (away() || !state.row || state.failed || state.id !== getFocus().file || holdsLooks()) return;
    unseen = reloaded === true && !document.hasFocus();
    if (!unseen) look(state.row);
  };
  addEventListener("focus", () => { if (unseen) seen(); });
  const props = make("div", "props");
  const propsError = make("div", "empty");
  const md = make("div", "md");
  // Load remote images: shown only when the file on the page holds some back. Paths allowed in this window, never written anywhere.
  const imgLine = make("div", "imgline");
  const imgWords = make("span");
  const imgBtn = make("button", "btn", "Load remote images");
  imgBtn.type = "button";
  imgBtn.title = "Load this file's images from other servers. Each server learns your IP address and the time.";
  imgLine.append(imgWords, imgBtn);
  imgLine.hidden = true;
  const allowed = new Set();
  const doc = make("div", "doc");
  doc.append(dh, path, props, propsError, imgLine, md);
  const empty = make("div", "empty");
  el.replaceChildren(head, doc, empty);

  let safe;
  let asked = 0; // only the newest request may show its answer
  let state = {id: null, row: null, mtime: null, hash: null, readonly: false, failed: false};
  let restored = false;
  const rechecked = new Set(); // file ids from another window that were looked up once more already
  let unknownSaid = null;
  let wanted = null; // a heading to go to once the file is on the page: {slug} or {line}
  let drawn = null; // {id, text, hash}: the saved text the read view was drawn from. A tick changes this text and no other
  let drawings = 0; // counts the drawings: a tick that waited must not land on a newer one, where its place may be another box
  let editNew = null; // a file that was just made (isaya-md:new): Edit starts as soon as it is on the page
  let comments = null; // made after Edit, which it follows

  // + Backlog / ✓ Done / To backlog: one button that moves the file by changing its status (file-status.js); Park beside it on a Backlog file.
  // Not during Edit (the editor owns the text), not for a read-only file, and not under Pick up (the file is hidden then).
  const statusBtn = make("button", "btn statusbtn");
  statusBtn.type = "button";
  statusBtn.hidden = true;
  // Park: only on a Backlog file, next to ✓ Done; it moves the file to the Parked box (decision 0015).
  const parkBtn = make("button", "btn statusbtn");
  parkBtn.type = "button";
  parkBtn.hidden = true;
  parkBtn.textContent = "Park";
  parkBtn.title = "Park this file: saved for later, in the Parked box on Pick up";
  // The main button's move: a parked file goes back to the Backlog, a Backlog file is done, any other file joins the Backlog.
  const STATUS_MOVE = {
    parked: ["backlog", "To backlog", "Move this file back to the Backlog"],
    backlog: ["done", "✓ Done", "Mark this file done: it leaves the Backlog"],
    other: ["backlog", "+ Backlog", "Add this file to the Backlog on Pick up"],
  };
  const moveOf = row => (isParked(row) ? "parked" : inBacklog(row) ? "backlog" : "other");
  let editing = false;
  const syncStatus = () => {
    const row = state.row;
    const show = !!row && !state.failed && !state.readonly && !editing && !isPicking() && !away() && !inTestFolder(row); // Pick up skips test data
    statusBtn.hidden = !show;
    parkBtn.hidden = !show || !inBacklog(row);
    if (!show) return;
    const [, text, title] = STATUS_MOVE[moveOf(row)];
    statusBtn.textContent = text;
    statusBtn.title = title;
  };
  const changeStatus = (row, value) => setStatus(row, value, {
    api, note, undo, // no recheck: asked at once the server would still send the old list, and the heartbeat brings the new one
    saved: (saved, hash, status) => { // our own write is no news to the Page, and shows at once
      store.setRowStatus(saved.id, status);
      if (saved.path === state.row?.path) state = {...state, hash, row: store.byId.get(saved.id) ?? state.row};
      syncStatus();
    },
  });
  statusBtn.addEventListener("click", async () => {
    const row = state.row;
    if (!row) return;
    statusBtn.disabled = true;
    try { await changeStatus(row, STATUS_MOVE[moveOf(row)][0]); } finally { statusBtn.disabled = false; }
  });
  parkBtn.addEventListener("click", async () => {
    const row = state.row;
    if (!row) return;
    parkBtn.disabled = true;
    try { await changeStatus(row, "parked"); } finally { parkBtn.disabled = false; }
  });

  const stacked = () => el.scrollHeight <= el.clientHeight + 1; // at 1100 px or narrower the window scrolls, not the panel
  const root = () => document.scrollingElement;

  const scrollBox = () => matchMedia(STACKED).matches ? root() : el; // what scrolls the page: the window when stacked, else the panel

  const toTop = () => {
    el.scrollTop = 0;
    if (stacked() && el.getBoundingClientRect().top < 0) el.scrollIntoView();
  };

  // ---- Back: the files this window's Page left, newest last (page-history.js)
  const trail = createHistory();
  let restore = null; // {id, top}: Back is opening this file, and its scroll comes back once it is drawn
  let quiet = false; // the Page came back from the pop-out: the file it shows before its next change was never left here
  let backing = false;
  const knownBack = id => store.byId.has(id) && id !== state.id; // a file that is gone, or the one on the page, is skipped

  const syncBack = () => {
    const entry = away() ? null : trail.peekBack(knownBack);
    const file = entry ? store.byId.get(entry.id) : null;
    backBtn.hidden = !file;
    backName.textContent = file?.name ?? "";
    backBtn.title = file ? `Back to ${file.name} (Alt ←)` : "";
  };

  // The page is about to leave the file it shows for `to` (an id, or null for no file). Called before state.id changes, whatever changed the focus.
  const leaving = to => {
    if (restore?.id !== to) restore = null;
    if (state.id && !quiet) trail.push({id: state.id, top: scrollBox().scrollTop}, to);
    quiet = false;
    queueMicrotask(syncBack); // once state.id names the new file: the file on the page is never offered
  };

  const goBack = async () => {
    if (backing || away() || !trail.peekBack(knownBack)) return;
    backing = true;
    try {
      if (!await confirmLeave()) return; // unsaved work and Stay: nothing changes, the entry stays
      const entry = trail.back(knownBack);
      if (!entry) return;
      restore = entry;
      wanted = null;
      setFocus({file: entry.id}); // Pick up, if open, closes on this as on any file chosen
    } finally {
      backing = false;
      syncBack();
    }
  };

  const say = text => {
    if (state.id) leaving(null);
    state = {...state, id: null, row: null, failed: false};
    comments?.drawn(null);
    imgLine.hidden = true;
    name.textContent = "";
    doc.hidden = true;
    empty.hidden = false;
    empty.textContent = text;
    syncStatus();
  };

  const header = row => {
    name.textContent = row.name;
    crumb.replaceChildren(...crumbParts(row));
    path.textContent = row.path;
    const chips = propChips(row.props);
    props.replaceChildren(...chips);
    props.hidden = !chips.length;
    propsError.hidden = !row.props_error;
    propsError.textContent = row.props_error ? `Properties not read: ${row.props_error}` : "";
    doc.hidden = false;
    empty.hidden = true;
    syncStatus();
  };

  const goTo = target => {
    if (edit.active()) return edit.goTo(target);
    const heads = [...md.querySelectorAll("[data-slug]")];
    const hit = target.slug !== undefined ? heads.find(h => h.dataset.slug === target.slug)
      : heads.filter(h => Number(h.dataset.line) <= target.line).at(-1); // the list's headings and the parser's can differ a little
    hit?.scrollIntoView({block: "start"});
  };

  const fail = (row, reason) => {
    state = {...state, failed: true};
    syncStatus();
    wanted = null;
    edit.shown(null);
    comments?.drawn(null);
    const box = make("div", "errbox");
    const again = make("button", "btn", "Try again");
    const copy = make("button", "btn", "Copy for Claude");
    const buttons = make("div", "row");
    buttons.append(again, copy);
    box.append(make("b", "", "Can't read this file"), reason, buttons);
    again.addEventListener("click", () => load());
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(`Can't read this file\nPath: ${row?.path ?? getFocus().file}\nReason: ${reason}`);
        note("Copied");
      } catch {
        note("Could not copy");
      }
    });
    md.replaceChildren(box);
    imgLine.hidden = true;
    if (row) header(row);
    else {
      name.textContent = "";
      crumb.replaceChildren();
      path.textContent = "";
      props.hidden = propsError.hidden = true;
      doc.hidden = false;
      empty.hidden = true;
    }
  };

  const reasonOf = e => e.body?.reason || REASONS[e.status] || e.message;

  const read = async row => {
    try {
      return await api.get("/api/file", {path: row.path});
    } catch (e) {
      if (e.status !== 403 || !await api.renewToken()) throw e; // a restarted server has a new token
      return api.get("/api/file", {path: row.path});
    }
  };

  const context = row => {
    safe ??= makeSafe(window);
    const remote = allowed.has(row.path);
    const ctx = pageContext(row, {remote});
    ctx.sanitize = html => safe.raw(html, ctx);
    return {ctx, final: html => safe.final(html, {remote})};
  };

  const render = (row, text, hash) => {
    const {ctx, final} = context(row);
    md.innerHTML = final(toHTML(text, ctx));
    drawn = {id: row.id, text, hash};
    drawings++;
    const held = ctx.held();
    imgLine.hidden = !held;
    imgWords.textContent = `${held} remote image${held === 1 ? " is" : "s are"} off in this file`;
    comments?.drawn(row, text); // only here: the read view draws saved text, and what Edit holds has no part in where a pin is
  };

  // ---- task boxes

  const boxAt = at => md.querySelector(`[data-task="${at}"]`);
  const mayTick = () => !!drawn && drawn.id === state.id && !state.failed && !state.readonly && !editing && !isPicking() && !away();

  // The renderer draws the boxes as marks that do nothing; here the Page's own become real ones, unless the file is read-only.
  const armTicks = () => {
    md.classList.toggle("ticks", !state.readonly);
    if (state.readonly) return;
    for (const box of md.querySelectorAll("[data-task]")) {
      box.removeAttribute("aria-disabled");
      box.tabIndex = 0;
    }
  };

  // Writes `to` over `from` ({text, hash}) and shows it in place: no redraw, so nothing moves and the keyboard stays on its box.
  const putTick = async (row, from, to, at, changedNote) => {
    const said = {reason: "", changed: false};
    const hash = await writeTick(row.path, to.text, from.hash, {api, say: (reason, changed) => Object.assign(said, {reason, changed})});
    if (!hash) {
      if (said.changed && state.id === row.id) await load({keep: true}); // first, because it has a note of its own
      note(said.changed ? changedNote : said.reason);
      return null;
    }
    if (drawn?.id === row.id && state.id === row.id && !editing) {
      if (drawn.hash === from.hash) {
        drawn = {...drawn, text: to.text, hash};
        state = {...state, hash}; // our own write is no news to the Page
        const box = boxAt(at);
        box?.classList.toggle("on", to.on);
        box?.setAttribute("aria-checked", String(to.on));
        seen();
        await comments?.ticked(state.row, Number(box?.closest("[data-block]")?.dataset.block), to.text).catch(e => note(reasonOf(e)));
      } else if (drawn.hash !== hash) load({keep: true});
    }
    return hash;
  };

  let ticking = Promise.resolve(); // one after the other: each tick goes on the text the one before it left
  const inTurn = fn => { ticking = ticking.then(fn).catch(e => note(reasonOf(e))); };

  const tick = at => {
    const drawing = drawings;
    inTurn(async () => {
      if (!mayTick()) return;
      const from = drawn;
      const to = drawing === drawings ? tickText(from.text, at) : null;
      if (!to) return note("The page was just updated. Click the box again");
      const row = state.row;
      const hash = await putTick(row, from, to, at, "This file changed on disk, so nothing was written. Click the box again");
      if (!hash) return;
      undo(`${to.on ? "Ticked" : "Unticked"}${to.words ? `: ${to.words}` : ""}`, () => inTurn(() =>
        putTick(row, {text: to.text, hash}, {text: from.text, on: !to.on}, at, "This file changed again, so Undo wrote nothing")));
    });
  };

  md.addEventListener("click", e => { // while a comment is being placed, page-pins.js takes the click first
    const box = e.target.closest?.("[data-task]");
    if (box && mayTick()) tick(Number(box.dataset.task));
  });
  md.addEventListener("keydown", e => {
    if (e.key !== " " && e.key !== "Enter" || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.repeat) return;
    const box = e.target.closest?.("[data-task]");
    if (!box || !mayTick() || md.classList.contains("pinning")) return;
    e.preventDefault(); // Space would scroll
    tick(Number(box.dataset.task));
  });

  // The Peek card: the same file path and both nets as the Page, for another row (page-peek.js). Records no look.
  const peek = createPeek({host: el.parentElement, read, canPeek: () => !edit.active() && !away() && !isPicking(),
    html: (row, text) => { const {ctx, final} = context(row); return final(toHTML(text, ctx)); },
    openHere: (id, heading) => open(id, heading)});

  const load = async ({keep = false} = {}) => {
    if (edit.active() || away()) return;
    const id = getFocus().file;
    let row = store.byId.get(id);
    const request = ++asked;
    if (!id) return say(store.loaded ? "Pick a file in the Tree." : "Reading your files…");
    if (!row && store.loaded && cameFromElsewhere(id)) { // chosen in the other window: this list may be a moment behind
      if (!rechecked.has(id)) {
        rechecked.add(id);
        await store.recheck();
        if (request !== asked) return;
        row = store.byId.get(id);
      }
      if (!row) {
        if (unknownSaid !== id) { unknownSaid = id; note("The other window shows a file this window does not know yet"); }
        return; // keep what is shown: nothing is broadcast, and the next list that has it loads it
      }
    }
    if (!row) {
      if (!store.loaded) return say("Reading your files…");
      if (id !== state.id) leaving(id);
      else quiet = false;
      state = {id, row: null, mtime: null, hash: null, readonly: false, failed: true};
      return fail(null, "This file is not in the list any more.");
    }
    const fresh = id !== state.id;
    if (fresh) leaving(id);
    else quiet = false;
    state = {...state, id, row, mtime: row.mtime};
    rememberFile(id);
    if (fresh) {
      md.replaceChildren();
      imgLine.hidden = true;
      comments?.drawn(null);
      header(row);
    }
    let answer;
    try {
      answer = await read(row);
    } catch (e) {
      if (request === asked) fail(row, reasonOf(e));
      return;
    }
    if (request !== asked || edit.active()) return;
    const at = [el.scrollTop, root().scrollTop];
    const onBox = md.contains(document.activeElement) ? document.activeElement.dataset.task : undefined;
    try {
      render(row, answer.text, answer.hash);
    } catch (e) {
      return fail(row, e instanceof RangeError ? "This file is nested too deeply to show." : e.message);
    }
    const changed = answer.hash !== state.hash; // the app's own save, or a touch that changed nothing, is no news
    state = {...state, hash: answer.hash, readonly: answer.readonly, failed: false};
    armTicks();
    if (onBox !== undefined) boxAt(onBox)?.focus({preventScroll: true});
    header(row);
    edit.shown(answer);
    seen(keep);
    if (editNew && editNew === state.id) {
      editNew = null;
      edit.begin({end: true});
    }
    if (keep) {
      el.scrollTop = at[0];
      root().scrollTop = at[1];
      if (changed) note("Updated from disk");
    } else if (fresh && restore?.id === id) scrollBox().scrollTop = restore.top; // Back: where it was left
    else if (fresh) toTop();
    if (restore?.id === id) restore = null;
    if (wanted) goTo(wanted);
    wanted = null;
  };

  const open = (id, heading) => {
    wanted = heading ? {slug: heading} : null;
    if (id === getFocus().file) {
      if (wanted) goTo(wanted);
      wanted = null;
    } else setFocus({file: id});
  };

  const followInApp = ({dataset: {file, cand, jump, heading}}) => {
    if (file) open(file, heading);
    else if (cand) chooseFile(cand.split(" "), heading, open);
    else if (jump !== undefined) goTo({slug: jump});
  };

  // A Ctrl click in the editor: a link in a drawn table is an <a>, a link in the source a span that names its address.
  const followFromEditor = el => {
    const away = el.dataset.href ?? (el.target === "_blank" || el.protocol === "mailto:" ? el.href : null);
    if (away) window.open(away, "_blank", "noopener,noreferrer");
    else followInApp(el);
  };

  md.addEventListener("click", e => {
    const a = e.target.closest?.("a, code.lp"); // code.lp: a mention, followed like a link
    if (!a) return;
    if (a.target === "_blank" || a.protocol === "mailto:") return; // these leave the app, with the browser's own handling
    e.preventDefault();
    if (wantsPeek(e) && peekTarget(a)) return setFocus({hover: null}), peek.open(a.dataset.file, a.dataset.heading, a); // Ctrl click; an ambiguous or same-file link follows as usual
    followInApp(a);
  });

  // A link or mention to another file: its file gets a light mark on the Map while the pointer is on it (not in Edit).
  md.addEventListener("pointerover", e => {
    const id = hoverFile(e.target, state.id);
    if (id && !editing) setFocus({hover: id});
  });
  md.addEventListener("pointerout", e => {
    if (leftLink(e.target, e.relatedTarget) && getFocus().hover === hoverFile(e.target, state.id)) setFocus({hover: null});
  });
  const dropHover = () => { if (getFocus().hover) setFocus({hover: null}); };
  addEventListener("blur", dropHover);
  document.addEventListener("visibilitychange", () => { if (document.hidden) dropHover(); });

  // error does not bubble, so this listens on the way down. An image the server refuses shows its words instead.
  md.addEventListener("error", e => {
    if (e.target.nodeName === "IMG") e.target.replaceWith(make("span", "imgoff", e.target.alt || "Image"));
  }, true);

  // + New made a file and the list has it: open it, then Edit with the cursor at the end
  addEventListener("isaya-md:new", e => {
    const id = e.detail?.id;
    if (typeof id !== "string") return;
    editNew = id;
    if (getFocus().file === id) load(); else setFocus({file: id});
  });

  addEventListener("isaya-md:heading", e => {
    const line = e.detail?.line;
    if (!Number.isInteger(line)) return;
    if (edit.active() || state.id === getFocus().file && md.querySelector("[data-slug]")) goTo({line});
    else wanted = {line};
  });

  const scroller = () => {
    const box = matchMedia(STACKED).matches ? root() : el;
    return {top: box === el ? el.getBoundingClientRect().top : 0, scrolled: box.scrollTop > 0, by: dy => { box.scrollTop += dy; }};
  };

  createPickup({root: el, acts, file: () => state.row && !state.failed ? {id: state.id, row: state.row, name: state.row.name} : null, editing: () => edit.active(),
    setStatus: (row, value) => changeStatus(row, value)});
  onClosed(() => seen());

  const edit = editMode({root: el, md, doc, acts, read, context, scroller, follow: followFromEditor, refresh: () => load({keep: true}), load: () => load(), saved: () => seen(),
    editing: on => { editing = on; if (on) { dropHover(); peek.close(false); } syncStatus(); comments?.editing(on); },
    file: () => state.row && !state.failed && !isPicking() && !away() ? {id: state.id, row: state.row} : null,
    show(text, hash) {
      state = {...state, hash};
      try {
        render(state.row, text, hash);
        armTicks();
      } catch (e) {
        fail(state.row, e instanceof RangeError ? "This file is nested too deeply to show." : e.message);
      }
    },
  });

  imgBtn.addEventListener("click", () => {
    const row = state.row;
    if (!row) return;
    allowed.add(row.path);
    imgLine.hidden = true;
    if (edit.active()) edit.row(row); // the preview draws its images again; the read view follows when Edit ends
    else load({keep: true});
  });

  comments = createPagePins({md, doc, acts, goLine: line => edit.goTo({line}), file: () => (state.row && !state.failed ? {id: state.id, row: state.row} : null)});
  acts.querySelector(".pincmd").after(statusBtn, parkBtn); // next to Comment; Park right of ✓ Done
  syncStatus();

  // Back: the button, Alt ← in the read view (in Edit the editor keeps it), and the mouse's back button anywhere in this window.
  // The window never goes back through its own history: Alt ← and the mouse's back button are stopped even where they do nothing here.
  backBtn.addEventListener("click", () => goBack());
  bindKey("alt+arrowleft", () => goBack(), {when: () => !edit.active()});
  addEventListener("keydown", e => { if (e.altKey && !e.ctrlKey && !e.metaKey && e.key === "ArrowLeft") e.preventDefault(); });
  const backButton = e => e.button === 3;
  for (const type of ["mousedown", "pointerup", "auxclick"]) addEventListener(type, e => { if (backButton(e)) e.preventDefault(); });
  addEventListener("mouseup", e => {
    if (!backButton(e)) return;
    e.preventDefault();
    if (!document.querySelector(".popwin")) goBack(); // not over a popup, as with the keys
  });
  addShortcut({section: "Reading and the app", keys: "Alt ←", text: "Back to the file before"});
  store.on("files", () => syncBack()); // a file that is gone is skipped: the button names the next one, or hides

  load();
  onFocus(async (focus, keys) => {
    if (!keys.includes("file")) return;
    dropHover();
    if (!edit.active()) return load();
    if (focus.file !== state.id && await edit.leaveFor(focus.file)) wanted = null;
  });
  const filesChanged = () => {
    if (away()) return;
    if (!restored) {
      restored = true;
      const last = lastFile();
      if (!getFocus().file && store.byId.has(last)) return setFocus({file: last});
    }
    const id = getFocus().file;
    const row = store.byId.get(id);
    if (edit.active()) { // the editor watches the disk itself; the row still has news about links and properties
      if (row && id === state.id) {
        state = {...state, row, mtime: row.mtime};
        header(row);
        edit.row(row);
      }
      return;
    }
    if (!id || id !== state.id || !row || !state.row) return load();
    if (row.mtime !== state.mtime) load({keep: !state.failed});
  };
  // A reloaded window first finds out whether a pop-out holds the Page: it must not pick "the last file" and tell the pop-out so.
  let known = false;
  settled().then(() => { known = true; if (store.loaded) filesChanged(); }); // a list still on its way says so itself when it comes
  store.on("files", () => { if (known) filesChanged(); });
  onAway(on => { // the Page is back: the same file, read again; the files it showed over there are the pop-out's to keep
    syncBack();
    peek.close(false);
    if (on) quiet = true;
    else { unknownSaid = null; load(); }
  });
}
