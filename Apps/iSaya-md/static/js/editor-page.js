// Edit in the Page: the buttons, the editing line, the Changed on disk bar, leaving with unsaved work, and keeping the scroll on the same
// text. page.js owns the read view; while this module edits, page.js keeps its hands off.
//
// edit = editMode(page). page:
//   root, md, doc, acts          #pageBody, the read view's element, its parent, and the header's slot for buttons
//   file()                       {id, row} of the file on the page, or null
//   read(row)                    the /api/file answer
//   context(row)                 {ctx, final}: the read view's links, images and nets
//   scroller()                   {top, scrolled, by(dy)}: the top edge of what is visible, whether the page is scrolled at all, a way to scroll
//   follow(el)                   a Ctrl click on a link
//   show(text, hash)             draw the read view from this text
//   refresh()                    let the read view look at the disk
//   load()                       show the file the focus is on
//   saved()                      the file was saved: what the person has in front of them is what is on disk
//   editing(on)                  Edit started or ended
// edit.active()                  the page is being edited
// edit.begin({end})              start editing; end: true puts the cursor at the end (a file that was just made)
// edit.shown(file)               the read view shows this /api/file answer, or null: the Edit button follows it
// edit.row(row)                  the file list has new facts about the file
// edit.goTo({slug} | {line})     the same as the read view's goTo
// Done saves and closes, Save goes on editing, Cancel closes without saving and offers Undo (decision 0027).
// edit.leaveFor(id)              the focus moved to another file: Save, Discard or Stay first. True when the page stayed.
// confirmLeave()                 for anything else that would take the page away: true when it may go, and Edit has ended. Pick up uses this.
import {EditorView, searchPanelOpen, syntaxTree} from "../vendor/isaya-vendor.js";
import {api} from "./api.js";
import {EDITOR_KEYS, createEditor} from "./editor.js";
import {baseOf, docPos, givesBack, isDirty, openText, refusal, textOffset, textToSave} from "./editor-bytes.js";
import {createSession} from "./editor-session.js";
import {getFocus, setFocus} from "./focus.js";
import {createInsertUi} from "./insert-ui.js";
import {bindKey} from "./keys.js";
import {blockModel, setLive} from "./live-preview.js";
import {slug} from "./markdown.js";
import {isQuickOpen} from "./quickopen.js";
import {addShortcut, openShortcuts, setEditing} from "./shortcuts.js";
import {note, popup, undo} from "./ui.js";

const ASK_TITLE = "Unsaved changes";
const REFUSE_TITLE = "Can't edit this file";
const SETTLE_ROUNDS = 3; // heights of lines out of view are estimates: each round measures what the last one scrolled to
const TALL = 240; // px
const UNDO_CANCEL_MS = 12000; // longer than other Undos: this one holds text

let leaveGuard = async () => true;

export const confirmLeave = () => leaveGuard();

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    note("Copied");
  } catch {
    note("Could not copy");
  }
}

// The text at the top of the read view: {offset, y}, an offset in the file and where that lies on the screen. That is the start of the
// first block in sight, even when it is cut off by the top edge. In a tall block the start says too little, so the place at the edge counts.
function readTop(md, top) {
  for (const block of md.querySelectorAll("[data-from]")) {
    const box = block.getBoundingClientRect();
    if (box.bottom <= top) continue;
    const from = Number(block.dataset.from);
    if (box.height <= TALL || box.top >= top) return {offset: from, y: box.top};
    return {offset: Math.round(from + (top - box.top) / box.height * (Number(block.dataset.to) - from)), y: top};
  }
  return null;
}

// Where an offset in the file lies on the screen in the read view, or null.
function readAt(md, offset) {
  let last = null;
  for (const block of md.querySelectorAll("[data-from]")) {
    const from = Number(block.dataset.from);
    const to = Number(block.dataset.to);
    if (from > offset) break;
    last = {block, part: to > from ? Math.min((offset - from) / (to - from), 1) : 0};
  }
  if (!last) return null;
  const box = last.block.getBoundingClientRect();
  return box.top + last.part * box.height;
}

// A heading by the slug the read view gives it, or null.
function headingPos(state, wanted) {
  const {doc} = state;
  const seen = new Map();
  for (let node = syntaxTree(state).topNode.firstChild; node; node = node.nextSibling) {
    if (!/^(ATX|Setext)Heading\d$/.test(node.name)) continue;
    const words = doc.lineAt(node.from).text.replace(/^\s*#+\s*/, "").replace(/\s+#+\s*$/, "");
    const base = slug(words);
    const count = seen.get(base) ?? 0;
    seen.set(base, count + 1);
    if ((count ? `${base}-${count}` : base) === wanted) return node.from;
  }
  return null;
}

// The line to put the cursor on at the start: not inside a drawn table, because that would turn it into source right away.
function startPos(state, pos) {
  let at = pos;
  blockModel(state).deco.between(pos, pos, (from, to) => { at = to < state.doc.length ? to + 1 : from; });
  return at;
}

export function editMode(page) {
  const edit = make("button", "btn", "Edit");
  const save = make("button", "btn", "Save");
  edit.dataset.act = "edit";
  save.dataset.act = "save";
  save.title = "Save and go on editing (Ctrl S)";
  const cancel = make("button", "btn", "Cancel");
  cancel.dataset.act = "cancel";
  cancel.title = "Close without saving (Esc)";
  page.acts.append(edit, save, cancel);

  const unsaved = make("i");
  const unsavedWords = make("span", "unsaved", "Unsaved");
  const bar = make("div", "editbar");
  bar.append(make("span", "", "Editing"), unsaved, unsavedWords);
  const diskTitle = make("b");
  const diskWords = make("span");
  const reload = make("button", "btn", "Reload");
  const keep = make("button", "btn", "Keep mine");
  const copyMine = make("button", "btn", "Copy my text");
  const disk = make("div", "bar-y");
  disk.append(diskTitle, diskWords, make("span", "sp"), reload, keep, copyMine);
  const line = make("div", "editstate");
  line.append(bar, disk);
  const host = make("div", "md live");
  page.doc.insertBefore(line, page.md);
  page.doc.append(host);
  const head = page.doc.querySelector(".dh"); // the header row: crumb, Edit or Done, Save, Cancel. Always sticky; while editing, the editing line sits right below it
  const inserts = createInsertUi({doc: page.doc, view: () => view, note, shortcuts: openShortcuts});

  // How much of the top edge the two sticky rows cover. They can wrap, so it is measured, never a fixed number.
  const stuck = () => head.offsetHeight + line.offsetHeight;
  const measureRows = () => {
    page.doc.style.setProperty("--dh-h", `${head.offsetHeight}px`);
    page.doc.style.setProperty("--rows-h", `${stuck()}px`);
  };
  const rowsWatcher = new ResizeObserver(measureRows);
  rowsWatcher.observe(head);
  rowsWatcher.observe(line);

  let view = null;
  let session = null;
  let entering = false;
  let asking = null;
  let shown = null;
  let saving = null; // the newest save, done or on its way
  let finishing = false;
  let pending = null; // what Cancel left behind, on its way back: its file is not on the page yet

  const state = () => view.state;
  const dirty = () => !!view && isDirty(view.state);

  function paint() {
    const on = !!view;
    page.doc.classList.toggle("editing", on);
    edit.textContent = on ? "Done" : "Edit";
    edit.classList.toggle("on", on);
    save.hidden = cancel.hidden = line.hidden = host.hidden = !on;
    page.md.hidden = on;
    measureRows();
    inserts.active(on);
    page.editing(on);
    if (!on) {
      const reason = shown ? refusal(shown) : null;
      edit.disabled = !shown || !!reason;
      edit.title = reason ?? "";
      return;
    }
    edit.disabled = false;
    edit.title = "Save and close (Alt Enter)";
    const changed = dirty();
    save.disabled = !changed || session.isSaving();
    cancel.disabled = session.isSaving();
    unsaved.hidden = unsavedWords.hidden = !changed;
    const {conflict} = session;
    disk.classList.toggle("on", !!conflict);
    diskTitle.textContent = conflict === "gone" ? "Gone from disk" : "Changed on disk";
    diskWords.textContent = conflict === "gone" ? "This file is no longer there. A save creates nothing." : "This file changed while it was open.";
    reload.hidden = keep.hidden = conflict !== "changed";
    copyMine.hidden = conflict !== "gone";
  }

  function refuse(reason) {
    const body = make("div", "mdask");
    const copyButton = make("button", "btn", "Copy for Claude");
    const buttons = make("div", "row");
    buttons.append(copyButton);
    body.append(make("div", "", reason), buttons);
    popup({title: REFUSE_TITLE, body});
    copyButton.addEventListener("click", () => copy(`${REFUSE_TITLE}\nPath: ${page.file()?.row.path ?? ""}\nReason: ${reason}`));
  }

  // ---- the same text at the same height, however much the two views differ in length

  // Where a line's text starts on the screen. In the read view a block's box starts there too; here a line carries its gap as padding.
  const textTopOf = el => el.getBoundingClientRect().top + parseFloat(getComputedStyle(el).paddingTop);

  function textTop(pos) {
    const {from, to} = view.viewport;
    const {node} = view.domAtPos(pos);
    const el = pos >= from && pos <= to ? (node.nodeType === 1 ? node : node.parentElement).closest(".cm-line") : null;
    return el ? textTopOf(el) : view.documentTop + view.lineBlockAt(pos).top;
  }

  // The first line in sight, read from the page itself: {pos, y}.
  function editTop(top) {
    for (const el of view.contentDOM.querySelectorAll(".cm-line, .lp-table")) {
      if (el.getBoundingClientRect().bottom > top) return {pos: view.posAtDOM(el), y: textTopOf(el)};
    }
    return {pos: 0, y: top};
  }

  // view.measure() is not in CodeMirror's public docs, but only a measure on the spot avoids a frame on the wrong text.
  function place(pos, y) {
    for (let round = 0; round < SETTLE_ROUNDS; round++) {
      view.measure();
      page.scroller().by(textTop(pos) - y);
    }
    view.measure();
  }

  // ---- in and out

  const liveFor = row => ({...page.context(row), follow: page.follow});

  // redraw false: another file is about to take the page.
  function leave(redraw = true) {
    if (!view) return;
    const {top, by} = page.scroller();
    const {pos, y} = editTop(top + stuck()); // the first line below the sticky rows
    const base = baseOf(state());
    const offset = textOffset(base, pos);
    const hash = session.hash();
    session.stop();
    view.destroy();
    view = session = null;
    setEditing(false);
    paint();
    if (!redraw) return;
    page.show(base.text, hash);
    const at = readAt(page.md, offset);
    if (at !== null) by(at - y);
    page.refresh();
  }

  const optionsFor = row => ({
    live: liveFor(row),
    save: () => { saveNow(); return true; },
    done: () => { finish(); return true; },
    onUpdate: update => {
      if (update.docChanged) paint();
      inserts.sync(update);
    },
    margins: () => ({top: stuck() + 4, bottom: inserts.height()}),
    extensions: inserts.extensions,
  });

  const sessionFor = (path, file) => createSession({api, path, file, host: {state, dispatch: spec => view?.dispatch(spec), note, changed: paint, refused: refuse, saved: () => page.saved()}});

  async function enter(opts = {}) {
    const current = page.file();
    if (view || entering || !current) return;
    entering = true;
    try {
      const file = await page.read(current.row);
      if (view || page.file()?.id !== current.id) return;
      const reason = refusal(file);
      if (reason) {
        shown = file;
        paint();
        note(reason);
        return;
      }
      const {top, scrolled} = page.scroller();
      const anchor = readTop(page.md, top + stuck());
      const base = openText(file.text);
      host.hidden = false;
      page.md.hidden = true;
      view = createEditor(host, base, optionsFor(current.row));
      if (!givesBack(view.state)) {
        view.destroy();
        view = null;
        paint();
        refuse("This file could not be given back byte for byte, so it was not opened for editing.");
        return;
      }
      session = sessionFor(current.row.path, file);
      setEditing(true);
      paint();
      const end = opts.end === true; // a file that was just made: the cursor waits at its end
      const pos = end ? view.state.doc.length : view.state.doc.lineAt(anchor ? docPos(base, anchor.offset) : 0).from;
      if (!end && anchor && scrolled) place(pos, Math.max(anchor.y, top + stuck())); // not under the sticky rows: the text may move down by their height
      view.dispatch({selection: {anchor: end ? pos : startPos(view.state, pos)}, ...(end ? {effects: EditorView.scrollIntoView(pos, {y: "nearest"})} : {})});
      inserts.sync({state: view.state, docChanged: false, selectionSet: true});
      view.focus();
      session.start();
    } catch (e) {
      note(e.body?.reason || e.message);
    } finally {
      entering = false;
    }
  }

  // Asks once, however many things want an answer. The cross, Esc and a click outside close the popup: that is Stay.
  function ask() {
    asking ??= new Promise(resolve => {
      const body = make("div", "mdask");
      const buttons = make("div", "row");
      const choices = {save: make("button", "btn", "Save"), discard: make("button", "btn", "Discard"), stay: make("button", "btn", "Stay")};
      buttons.append(...Object.values(choices));
      body.append(make("div", "", `${page.file()?.row.name ?? "This file"} has changes that are not saved.`), buttons);
      const close = popup({title: ASK_TITLE, body});
      const finish = answer => {
        watcher.disconnect();
        close();
        asking = null;
        resolve(answer);
      };
      const watcher = new MutationObserver(() => { if (!body.isConnected) finish("stay"); });
      watcher.observe(document.getElementById("popups"), {childList: true});
      for (const [answer, button] of Object.entries(choices)) button.addEventListener("click", () => finish(answer));
    });
    return asking;
  }

  // True when nothing would be lost: there was nothing unsaved, it was saved, or the person chose to discard it.
  async function settle() {
    if (!dirty()) return true;
    const answer = await ask();
    if (answer === "discard") return true;
    if (answer === "save") return saveNow();
    view?.focus();
    return false;
  }

  const saveNow = () => (saving = session ? session.save() : Promise.resolve(false));

  // Done: save and close in one step. A save that does not go through keeps Edit open, with its reason in sight.
  async function finish() {
    if (!view || finishing) return;
    finishing = true;
    const mine = session;
    try {
      if (mine.isSaving()) await saving;
      while (session === mine && dirty()) { // again when something was typed while the save was on its way
        if (await saveNow()) continue;
        if (session !== mine) return;
        if (mine.conflict) note(mine.conflict === "gone" ? "Not saved: this file is gone from disk. Copy your text first" : "Not saved: choose Reload or Keep mine first");
        view.focus();
        return;
      }
      if (session === mine) leave();
    } finally {
      finishing = false;
    }
  }

  // Cancel: close without saving. The editor's whole state waits behind Undo, with the version of the file it is based on, so after an
  // Undo a file that changed meanwhile is still noticed. A file that is gone has no page to come back to, so there it asks first.
  function cancelEdit() {
    if (!view || finishing || session.isSaving()) return;
    if (!dirty()) return leave();
    if (session.conflict === "gone") return leaveGuard();
    const {row, id} = page.file();
    const kept = {id, name: row.name, state: view.state, hash: session.hash(), top: editTop(page.scroller().top + stuck()).pos};
    leave();
    offer(kept);
  }

  const offer = kept => undo(`Changes to ${kept.name} not saved`, () => bringBack(kept), UNDO_CANCEL_MS);

  async function bringBack(kept) {
    if (view && !await leaveGuard()) return offer(kept); // another text is being edited, and Stay was the answer
    pending = kept;
    if (page.file()?.id !== kept.id) setFocus({file: kept.id}); // another file, or Pick up over this one; shown() goes on when it has to be read
    if (pending && page.file()?.id === kept.id) reopen();
  }

  function reopen() {
    const kept = pending;
    pending = null;
    if (view || entering) return offer(kept);
    const {row} = page.file();
    const {top, scrolled} = page.scroller();
    host.hidden = false;
    page.md.hidden = true;
    view = createEditor(host, null, {state: kept.state});
    session = sessionFor(row.path, {hash: kept.hash}); // no time or size: the first look at the disk compares the text itself
    setEditing(true);
    paint();
    view.dispatch({effects: setLive.of(liveFor(row))});
    if (scrolled) place(kept.top, top + stuck());
    inserts.sync({state: view.state, docChanged: false, selectionSet: true});
    view.focus();
    session.start();
  }

  // The file of a cancelled edit cannot be shown any more: the text is all that can be given back.
  function giveText(kept) {
    const body = make("div", "mdask");
    const copyButton = make("button", "btn", "Copy my text");
    const buttons = make("div", "row");
    buttons.append(copyButton);
    body.append(make("div", "", `${kept.name} cannot be opened any more, but your text is still here.`), buttons);
    popup({title: REFUSE_TITLE, body});
    copyButton.addEventListener("click", () => copy(textToSave(kept.state) ?? kept.state.sliceDoc()));
  }

  leaveGuard = async () => {
    const free = await settle();
    if (free) leave();
    return free;
  };

  // ---- the controls

  edit.addEventListener("click", () => { if (view) finish(); else enter(); });
  save.addEventListener("click", () => saveNow());
  cancel.addEventListener("click", () => cancelEdit());
  reload.addEventListener("click", () => session?.reload());
  keep.addEventListener("click", () => session?.keepMine());
  copyMine.addEventListener("click", () => copy(textToSave(state()) ?? state().sliceDoc()));
  addEventListener("beforeunload", e => { if (dirty()) e.preventDefault(); });

  // The Tree and the Map have their own Esc while their search is open, so this one counts only with the focus on the Page.
  const inPage = () => document.activeElement === document.body || page.root.contains(document.activeElement);
  const mayLeave = () => !!view && !searchPanelOpen(state()) && !document.querySelector(".popwin, .imenu") && !isQuickOpen() && inPage();
  bindKey("e", enter, {when: () => !view && !!page.file()});
  bindKey("escape", () => cancelEdit(), {when: mayLeave, typing: true});
  bindKey("ctrl+s", () => saveNow(), {when: () => !!view, typing: true}); // the editor has its own Ctrl S and Alt Enter: these are for the focus elsewhere
  bindKey("alt+enter", () => finish(), {when: mayLeave, typing: true});

  addShortcut({section: "Reading and the app", keys: "E", text: "Edit this file"});
  addShortcut({section: "Editing · iSaya md", keys: "Alt Enter", text: "Done: save and close"});
  addShortcut({section: "Editing · iSaya md", keys: "Ctrl S", text: "Save and go on editing"});
  addShortcut({section: "Editing · iSaya md", keys: "Esc", text: "Cancel: close without saving, with Undo"});
  addShortcut({section: "Editing · iSaya md", keys: "/", text: "Insert menu, at the start of a line"});
  addShortcut({section: "Editing · iSaya md", keys: "Shift Enter", text: "Leave the block and start a new one below"});
  addShortcut({section: "Editing · iSaya md", keys: "Ctrl ↑ / ↓", text: "Previous or next block"});
  addShortcut({section: "Editing · iSaya md", keys: "Ctrl ? / F1", text: "This list"});
  for (const {keys, text} of EDITOR_KEYS) addShortcut({section: "Editing · CodeMirror's own", keys, text});

  paint();

  return {
    active: () => !!view,

    begin: opts => enter(opts), // Edit, as the Edit button does; {end: true} puts the cursor at the end of the text

    shown(file) {
      shown = file;
      paint();
      if (!pending) return;
      if (file && page.file()?.id === pending.id) return reopen();
      const kept = pending;
      pending = null;
      if (file) offer(kept);
      else giveText(kept);
    },

    row(row) {
      view?.dispatch({effects: setLive.of(liveFor(row))});
    },

    goTo(target) {
      const {doc} = state();
      const pos = target.slug !== undefined ? headingPos(state(), target.slug) : doc.line(Math.min(target.line, doc.lines)).from;
      if (pos === null) return;
      view.dispatch({selection: {anchor: pos}, effects: EditorView.scrollIntoView(pos, {y: "start"})});
      view.focus();
    },

    async leaveFor(id) {
      if (dirty()) {
        setFocus({file: page.file().id});
        if (!await settle()) return true;
      }
      leave(false);
      if (getFocus().file === id) page.load(); // nothing had to be asked, so the focus never moved back and setting it would change nothing
      else setFocus({file: id});
      return false;
    },
  };
}
