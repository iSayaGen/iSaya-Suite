// Hand to harness: the confirm panel. Text always goes in as text, never as HTML.
//
// initHand()                  once, from main.js: opens on the window event isaya-md:hand, for the file the focus is on.
//
// The panel shows where the session starts and why, the pins as ticks, and a first prompt to edit. The ticks write the prompt until
// the person has typed in it. The server decides the folder; the page only passes on "auto", ":create" or a folder it was offered.
// When the link cannot do it, the prompt is copied first and the folder opens after, because a window that opens takes the focus
// the clipboard needs.
import {api} from "./api.js";
import {getFocus} from "./focus.js";
import {buildPrompt, lineOf, startsTicked} from "./hand-logic.js";
import {listFor, pins, refresh, shownRows} from "./pins.js";
import {STATE_WORDS, kindWords} from "/core/isaya-blocks.js";
import {store} from "./store.js";
import {note, popup, toast} from "./ui.js";

const AUTO_KEY = "isaya-md-hand-auto";

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function savedAuto() {
  try {
    return localStorage.getItem(AUTO_KEY) !== "off";
  } catch {
    return true;
  }
}

function saveAuto(on) {
  try {
    localStorage.setItem(AUTO_KEY, on ? "on" : "off");
  } catch { /* it starts on again next time */ }
}

const rowOf = (label, ...content) => {
  const row = make("div", "mrow");
  row.append(make("span", "lbl", label), ...content);
  return row;
};

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function folderRow(offer, onChange) {
  if (offer.folder) {
    const box = [make("div", "hfolder", offer.folder), make("div", "hwhy", offer.why)];
    if (offer.note) box.push(make("div", "hwhy hwarn", offer.note));
    return rowOf("Session starts in", ...box);
  }
  const pick = make("select");
  pick.setAttribute("aria-label", "Workspace");
  const add = (value, text) => {
    const option = make("option", "", text);
    option.value = value;
    pick.append(option);
  };
  add("", "Choose…");
  if (offer.create) add(":create", `Make a new workspace: ${offer.create}`); // handoff.CREATE: no folder can have this name
  for (const name of offer.choices) add(name, name);
  pick.addEventListener("change", () => onChange(pick.value));
  return rowOf("Session starts in", make("div", "hwhy hwarn", offer.why), pick);
}

function panel(file, offer) {
  const items = listFor(file.id).map(item => ({...item, line: lineOf(shownRows(), item.at)}));
  const ticked = new Set(items.filter(item => startsTicked(item.pin)).map(item => item.pin.id));
  let edited = false;
  let where = offer.folder ? "auto" : "";

  const prompt = make("textarea", "hprompt");
  prompt.spellcheck = false;
  prompt.setAttribute("aria-label", "First prompt");
  const fill = () => { if (!edited) prompt.value = buildPrompt({path: file.path, items, ticked, command: offer.command}); };
  const promptRow = rowOf("First prompt (edit it if you like)", prompt);
  const editedLine = make("div", "hwhy", "You edited the prompt, so the ticks no longer change it. Only ticked comments named in it are sent.");
  prompt.addEventListener("input", () => {
    edited = true;
    promptRow.append(editedLine);
  });
  fill();

  const start = make("button", "btn cmd", "Start session");
  start.type = "button";
  const ready = () => { start.disabled = !where; };

  const list = make("div", "hpins");
  if (!items.length) list.append(make("div", "empty", "No pins on this file: write the task in the prompt."));
  for (const item of items) {
    const line = make("label", "pchk");
    const box = make("input");
    box.type = "checkbox";
    box.checked = ticked.has(item.pin.id);
    box.addEventListener("change", () => {
      if (box.checked) ticked.add(item.pin.id);
      else ticked.delete(item.pin.id);
      fill();
    });
    const words = make("span");
    const state = item.pin.state in STATE_WORDS ? item.pin.state : "open";
    const head = make("span", "", `📍${item.n} · on ${kindWords(item.pin.el)} `);
    head.append(make("span", `pst ${state}`, STATE_WORDS[state]));
    if (item.detached) head.append(make("span", "pst", "detached"));
    words.append(head, make("div", "txt", item.pin.text));
    line.append(box, words);
    list.append(line);
  }

  let auto = savedAuto();
  const toggle = make("button", auto ? "tog on" : "tog");
  toggle.type = "button";
  toggle.title = "On: a pin the agent reports done counts as done. Off: it waits under To review.";
  toggle.setAttribute("aria-label", "Auto-tick pins the agent reports done");
  toggle.setAttribute("aria-pressed", String(auto));
  toggle.append(make("i"));
  toggle.addEventListener("click", () => {
    auto = !auto;
    toggle.classList.toggle("on", auto);
    toggle.setAttribute("aria-pressed", String(auto));
    saveAuto(auto);
  });

  const cancel = make("button", "btn", "Cancel");
  cancel.type = "button";
  const foot = make("div", "mact");
  foot.append(make("span", "lbl", "Auto-tick pins the agent reports done"), toggle, make("span", "hgap"), cancel, start);

  const body = make("div", "handp");
  body.append(
    folderRow(offer, value => { where = value; ready(); }),
    rowOf("Harness", make("div", "hwhy", "Claude Code. It opens with the prompt filled in: confirm the folder, then press Enter.")),
    rowOf("Pins to include", list),
    promptRow,
    foot,
  );
  const close = popup({title: "Hand to harness", body});
  cancel.addEventListener("click", close);
  ready();

  start.addEventListener("click", async () => {
    const text = prompt.value.trim();
    if (!text) { prompt.focus(); return; }
    start.disabled = true;
    let answer;
    try {
      answer = await api.post("/api/handoff", {op: "start", id: file.id, where, prompt: text, pins: [...ticked], auto});
    } catch (e) {
      note(e.body?.reason || e.message);
      ready();
      return;
    }
    refresh();
    if (answer.mode !== "fallback") {
      close();
      toast({title: "Prefilled in Claude Code", text: "Confirm the folder there, then press Enter to start."});
      return;
    }
    const copied = await copy(text);
    if (!copied) {
      // The prompt stays in front of the person, to copy by hand. Nothing is lost, and the pins are already marked as sent.
      prompt.focus();
      prompt.select();
      note(`${answer.reason} Copy the prompt yourself.`);
    } else {
      close();
      toast({title: "Start it yourself", text: `${answer.reason} The prompt is copied, and the folder opens now.`});
    }
    try {
      await api.post("/api/handoff", {op: "open", id: file.id, where});
    } catch (e) {
      note(e.body?.reason || e.message);
    }
  });
}

export function initHand() {
  addEventListener("isaya-md:hand", async () => {
    const file = store.byId.get(getFocus().file);
    if (!file || pins.editing) return;
    try {
      panel(file, await api.get("/api/handoff", {id: file.id}));
    } catch (e) {
      note(e.body?.reason || e.message);
    }
  });
}
