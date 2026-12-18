// Comments on the Page: the Comment button, pin mode, the small box, and the quiet marks on pinned blocks.
// page.js owns the read view; this only adds to it. Pin text always goes in as text, never as HTML.
//
// comments = createPagePins({md, doc, acts, file, goLine})
//   file()                  {id, row} of the file on the page, or null
//   goLine(line)            go to this line while Edit is on
// comments.drawn(row, text) the read view has just been drawn from this saved text; drawn(null): nothing is shown
// comments.ticked(row, index, text)   a task box in this block was ticked: its marks stay. Nothing was redrawn
// comments.editing(on)      Edit started or ended
//
// A click on a mark opens that comment's card (pin-card.js) in a small box right by the mark. Nothing in the layout moves and the page
// does not scroll. One box at a time: another mark moves it; the same mark, Esc, a click outside, another file, Edit, Pick up or
// pin mode close it. It follows the store, and closes when its pin is gone. While it is being rewritten nothing redraws it.
//
// Window events: isaya-md:pin {id} goes to a pin's block, isaya-md:repin {id} puts a pin on a block the person chooses.
import {onFocus} from "./focus.js";
import {bindKey} from "./keys.js";
import {make, pinCard, send} from "./pin-card.js";
import {listFor, onPins, pins, setEditing, show, shownRows, ticked} from "./pins.js";
import {note} from "./ui.js";

const HANG = 34; // px: what a mark needs beside the text to hang in the margin
const HIT_MS = 1400;
const GAP = 4; // px between a mark and its card
const MAX_TEXT = 2000; // pins.MAX_TEXT

export function createPagePins({md, doc, acts, file, goLine}) {
  const button = make("button", "btn pincmd", "Comment");
  button.type = "button";
  button.title = "Pin a comment on a block";
  button.hidden = true;
  const hand = make("button", "btn cmd pincmd", "Hand to harness");
  hand.type = "button";
  hand.title = "Start a session in the right folder with this file";
  hand.hidden = true;
  hand.addEventListener("click", () => dispatchEvent(new CustomEvent("isaya-md:hand")));
  acts.append(button, hand);

  const layer = make("div", "pinmarks");
  const box = make("div", "pinbox");
  const area = make("textarea");
  area.maxLength = MAX_TEXT;
  area.rows = 3;
  area.setAttribute("aria-label", "Comment");
  const save = make("button", "btn", "Pin");
  const cancel = make("button", "btn", "Cancel");
  save.type = cancel.type = "button";
  const row = make("div", "crow");
  row.append(save, cancel);
  box.append(area, row);
  box.hidden = true;
  doc.append(box);

  let mode = null; // null, or {repin: id or null}
  let chosen = null; // the block the box belongs to: a row of shownRows()
  let hitTimer;

  const blockEl = index => md.querySelector(`[data-block="${index}"]`);
  const isOn = () => mode !== null;

  function end() {
    mode = chosen = null;
    box.hidden = true;
    area.value = "";
    md.classList.remove("pinning");
    button.classList.remove("on");
    button.setAttribute("aria-pressed", "false");
  }

  function begin(repin = null) {
    if (!file() || pins.editing) return;
    closeCard();
    mode = {repin};
    md.classList.add("pinning");
    button.classList.add("on");
    button.setAttribute("aria-pressed", "true");
    note(repin ? "Click the block this comment belongs to · Esc cancels" : "Click a block to pin a comment · Esc cancels");
  }

  // The box stands right under its block. A floated image (img align=right) is not inside its raw block's height, which can be 0,
  // so the box goes under the image; the image is positioned, so its offsetParent is the block.
  function placeBox() {
    const el = chosen && blockEl(chosen.index);
    if (!el) return;
    const bottom = Math.max(el.offsetHeight, ...[...el.querySelectorAll("img")].filter(i => i.offsetParent === el).map(i => i.offsetTop + i.offsetHeight));
    box.style.top = `${md.offsetTop + el.offsetTop + bottom + 6}px`;
  }

  const facts = block => ({path: file()?.row.path, block: block.text, pos: block.index, heading: block.heading, kind: block.kind});

  function choose(el) {
    const block = shownRows().find(r => r.index === Number(el.dataset.block));
    if (!block) return;
    if (mode.repin) {
      const id = mode.repin;
      end();
      send({op: "repin", id, ...facts(block)});
      return;
    }
    chosen = block;
    md.classList.remove("pinning");
    box.hidden = false;
    placeBox();
    area.focus();
    box.scrollIntoView({block: "nearest"});
  }

  // Capture, so that a link inside a block is not followed.
  md.addEventListener("click", e => {
    if (!mode || chosen) return;
    e.preventDefault();
    e.stopPropagation();
    const el = e.target.closest?.("[data-block]");
    if (el) choose(el);
  }, true);

  button.addEventListener("click", () => (isOn() ? end() : begin()));
  cancel.addEventListener("click", end);
  save.addEventListener("click", async () => {
    const text = area.value.trim();
    if (!text) { area.focus(); return; }
    if (await send({op: "add", text, ...facts(chosen)})) end();
  });
  bindKey("escape", end, {when: isOn, typing: true});

  // ---- the marks

  let placed = []; // the blocks that have a set of marks, in the order of the sets

  function arrange() {
    layer.classList.toggle("hang", doc.clientWidth - md.offsetWidth >= HANG);
    [...layer.children].forEach((set, k) => {
      const el = blockEl(placed[k]);
      if (el) set.style.top = `${el.offsetTop}px`;
    });
    placeBox();
    placeCard();
  }

  // ---- the card of one comment, by its mark

  let open = null; // the id of the pin whose card is open
  let card = null; // its box, or null
  let shownKey = ""; // what the card shows now
  let writing = false; // being rewritten: nothing redraws it
  const marks = new Map(); // pin id -> its mark

  const itemFor = id => {
    const at = file()?.id;
    return at ? listFor(at).find(i => i.pin.id === id && i.at !== null && blockEl(i.at)) : undefined;
  };

  // The visible part of the panel: the nearest box that scrolls, or the window.
  function visible() {
    let top = 0;
    let bottom = innerHeight;
    for (let el = doc.parentElement; el && el !== document.body; el = el.parentElement) {
      if (!/auto|scroll|overlay/.test(getComputedStyle(el).overflowY)) continue;
      const r = el.getBoundingClientRect();
      top = Math.max(top, r.top);
      bottom = Math.min(bottom, r.bottom);
    }
    return {top, bottom};
  }

  // Under its mark with the right edges level, inside the page; above the mark when the bottom of the panel is in the way.
  function placeCard() {
    const mark = card && marks.get(open);
    if (!mark) return;
    const m = mark.getBoundingClientRect();
    const d = doc.getBoundingClientRect();
    const w = card.offsetWidth;
    const h = card.offsetHeight;
    card.style.left = `${Math.max(0, Math.min(m.right - d.left - w, doc.clientWidth - w))}px`;
    const view = visible();
    const room = {below: view.bottom - m.bottom - GAP, above: m.top - view.top - GAP};
    const up = room.below < h && room.above > room.below;
    card.style.top = `${Math.max(0, (up ? m.top - GAP - h : m.bottom + GAP) - d.top)}px`;
  }

  function drawCard() {
    const item = open && itemFor(open);
    if (!item) { closeCard(); return; }
    marks.get(open)?.classList.add("cardon");
    marks.get(open)?.setAttribute("aria-expanded", "true");
    if (writing) { placeCard(); return; }
    const key = JSON.stringify([item.pin, item.n, pins.editing]);
    if (key !== shownKey) {
      shownKey = key;
      card.setAttribute("aria-label", `Comment ${item.n}`);
      card.replaceChildren(pinCard(item, {
        start: () => { writing = true; },
        stop: () => { writing = false; shownKey = ""; drawCard(); },
      }));
    }
    placeCard();
  }

  function closeCard(back = false) {
    const mark = marks.get(open);
    mark?.classList.remove("cardon");
    mark?.setAttribute("aria-expanded", "false");
    card?.remove();
    open = card = null;
    writing = false;
    shownKey = "";
    if (back) mark?.focus();
  }

  function openCard(id, byKey) {
    if (open === id) { closeCard(true); return; }
    const mark = marks.get(open);
    mark?.classList.remove("cardon");
    mark?.setAttribute("aria-expanded", "false");
    if (!card) {
      card = make("div", "pinbox pincard");
      card.tabIndex = -1;
      card.setAttribute("role", "group");
      doc.append(card);
      new ResizeObserver(placeCard).observe(card);
    }
    open = id;
    writing = false;
    shownKey = "";
    drawCard();
    if (byKey) card.focus();
  }

  addEventListener("resize", placeCard);
  bindKey("escape", () => closeCard(true), {when: () => open !== null, typing: true});
  document.addEventListener("pointerdown", e => {
    if (open !== null && !card.contains(e.target) && !e.target.closest?.(".pin")) closeCard();
  }, true);

  function paint() {
    const id = file()?.id;
    const sets = new Map();
    marks.clear();
    for (const item of id ? listFor(id) : []) {
      if (item.at === null || !blockEl(item.at)) continue; // detached, or a block that draws nothing, such as an HTML comment
      if (!sets.has(item.at)) sets.set(item.at, make("div", "pinset"));
      const mark = make("button", `pin ${item.pin.state}`, `📍${item.n}`);
      mark.type = "button";
      mark.setAttribute("aria-label", `Comment ${item.n}`);
      mark.setAttribute("aria-expanded", "false");
      mark.append(make("span", "tip", item.pin.text));
      mark.addEventListener("click", e => openCard(item.pin.id, e.detail === 0));
      marks.set(item.pin.id, mark);
      sets.get(item.at).append(mark);
    }
    placed = [...sets.keys()];
    layer.replaceChildren(...sets.values());
    if (sets.size) md.append(layer);
    else layer.remove();
    arrange();
    if (open !== null) drawCard();
  }

  new ResizeObserver(arrange).observe(md); // an image that loads, an open <details>, a narrower window
  onPins(paint);

  function goTo(id) {
    const open = file()?.id;
    const at = open ? listFor(open).find(p => p.pin.id === id)?.at ?? null : null;
    if (at === null) return;
    if (pins.editing) {
      const line = shownRows().find(r => r.index === at)?.line;
      if (line) goLine(line);
      return;
    }
    const el = blockEl(at);
    if (!el) return;
    el.scrollIntoView({block: "start"});
    for (const old of md.querySelectorAll(".pinhit")) old.classList.remove("pinhit");
    el.classList.add("pinhit");
    clearTimeout(hitTimer);
    hitTimer = setTimeout(() => el.classList.remove("pinhit"), HIT_MS);
  }

  addEventListener("isaya-md:pin", e => goTo(e.detail?.id));
  addEventListener("isaya-md:repin", e => { end(); begin(e.detail?.id); });
  onFocus((_, keys) => { if (keys.includes("file") || keys.includes("pick")) { end(); closeCard(); } });

  return {
    drawn(row, text) {
      button.hidden = hand.hidden = !row;
      if (!row) { end(); closeCard(); }
      show(row?.id ?? null, text);
    },

    ticked,

    editing(on) {
      if (on) { end(); closeCard(); }
      setEditing(on);
    },
  };
}
