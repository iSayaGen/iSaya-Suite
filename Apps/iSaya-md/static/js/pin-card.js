// The comment card, made once for both places that show it: the Map's list and the small box on the Page.
// Pin text always goes in as text, never as HTML.
//
// pinCard(item, {go, excerpt, writing, start, stop})   item: a row of listFor(). Returns the card element (.cmt).
//   go        true: a click on the card sends isaya-md:pin {id}, and the Page goes to the block (the Map's list)
//   excerpt   true: the block's first words show as a button (the Map's list; the box already stands by the block)
//   writing() the id of the comment being rewritten, or null
//   start(id) Edit was pressed on this card: the owner must not redraw it now
//   stop()    Edit ended (Save or Cancel): the owner draws the card again
// send(body)   a change through pins.act; true when it went through, else the reason shows as a note
// remove(id)   deletes, and offers undo for a few seconds
//
// "Pin again" sends isaya-md:repin {id}. While Edit is on, the card only shows. Not data-pin: that is the layout's pin button.
import {act, pins} from "./pins.js";
import {STATE_WORDS, kindWords} from "/core/isaya-blocks.js";
import {note, undo} from "./ui.js";

const MAX_TEXT = 2000; // pins.MAX_TEXT

export function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

export function btn(text, className = "btn") {
  const b = make("button", className, text);
  b.type = "button";
  return b;
}

export async function send(body) {
  try {
    await act(body);
    return true;
  } catch (e) {
    note(e.body?.reason || e.message);
    return false;
  }
}

export async function remove(id) {
  if (await send({op: "delete", id})) undo("Comment deleted", () => send({op: "restore", id}));
}

function rewrite(box, item, {start, stop}) {
  start(item.pin.id);
  const area = make("textarea");
  area.value = item.pin.text;
  area.maxLength = MAX_TEXT;
  area.rows = 3;
  area.setAttribute("aria-label", "Comment");
  const save = btn("Save");
  const cancel = btn("Cancel");
  const buttons = make("div", "crow");
  buttons.append(save, cancel);
  cancel.addEventListener("click", stop);
  save.addEventListener("click", async () => {
    const text = area.value.trim();
    if (text && await send({op: "edit", id: item.pin.id, text})) stop();
  });
  box.querySelector(".txt").replaceWith(area);
  box.querySelector(".crow").replaceWith(buttons);
  area.focus();
}

export function pinCard(item, {go = false, excerpt = false, writing = () => null, start = () => {}, stop = () => {}} = {}) {
  const {pin} = item;
  const state = pin.state in STATE_WORDS ? pin.state : "open";
  const box = make("div", `cmt${state === "done" ? " done" : ""}${item.detached ? " off" : ""}`);
  box.dataset.comment = pin.id; // not data-pin: that is the layout's pin button
  const who = make("div", "who", `📍${item.n} · you · on ${kindWords(pin.el)}`);
  who.append(make("span", `pst ${state}`, STATE_WORDS[state]));
  if (item.detached) who.append(make("span", "pst", "detached"));
  box.append(who);
  if (excerpt) {
    const ex = btn(pin.anchor.excerpt, "ex");
    ex.title = item.detached ? "This block changed too much to be found" : "Go to the block";
    ex.disabled = item.detached;
    box.append(ex);
  }
  box.append(make("div", "txt", pin.text));
  if (pin.report) box.append(make("div", "rep", `Agent: ${pin.report}`));
  if (pin.reason) box.append(make("div", "rep", pin.reason));
  if (go) {
    box.addEventListener("click", e => {
      if (writing() !== pin.id && (!e.target.closest("button, textarea") || e.target.closest(".ex"))) dispatchEvent(new CustomEvent("isaya-md:pin", {detail: {id: pin.id}}));
    });
  }
  if (pins.editing) return box;
  const del = btn("✕", "del");
  del.title = "Delete (undo for 6 s)";
  del.setAttribute("aria-label", `Delete comment ${item.n}`);
  del.addEventListener("click", () => remove(pin.id));
  box.prepend(del);
  const buttons = make("div", "crow");
  if (state === "done") {
    const again = btn("Open again");
    again.addEventListener("click", () => send({op: "undone", id: pin.id}));
    buttons.append(again);
  } else { // any state: the person can always tick a comment off, also an open one
    const done = btn("✓ Done");
    done.addEventListener("click", () => send({op: "done", id: pin.id}));
    buttons.append(done);
  }
  if (state === "sent") { // the session never started: the pin is what it was before, and a question is back on Pick up
    const back = btn("Not sent after all");
    back.addEventListener("click", () => send({op: "reopen", id: pin.id}));
    buttons.append(back);
  }
  const edit = btn("Edit");
  edit.addEventListener("click", () => rewrite(box, item, {start, stop}));
  buttons.append(edit);
  if (item.detached) {
    const again = btn("Pin again");
    again.addEventListener("click", () => dispatchEvent(new CustomEvent("isaya-md:repin", {detail: {id: pin.id}})));
    buttons.append(again);
  }
  box.append(buttons);
  return box;
}
