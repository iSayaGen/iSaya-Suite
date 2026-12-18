// Recent files: the "Recent ▾" popover in the top bar and the list in the "nothing open" state. The server keeps the paths;
// the page sees a handle, the file's name, its folder's name, when it was opened and whether it is still there.
import {api} from "./api.js";
import {el} from "./dom.js";

// Seconds since `opened` (unix seconds) in words.
export function ago(opened, now = Date.now() / 1000) {
  const s = Math.max(0, now - opened);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const days = Math.floor(s / 86400);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

async function load() {
  const list = await api.get("/api/recent");
  return Array.isArray(list) ? list : [];
}

// The entries as list items. onOpen(entry) for a file that is there; onRemove(entry) for ✕.
function items(list, {onOpen, onRemove}) {
  return list.map((entry) => {
    const where = [entry.folder, ago(entry.opened)].filter(Boolean).join(" · ");
    const name = el("button", {
      class: "rname", type: "button", disabled: entry.missing, title: entry.missing ? "This file is no longer there." : null,
      onclick: () => onOpen(entry),
    }, el("span", {class: "n"}, entry.name), el("span", {class: "meta"}, where));
    return el("li", {class: entry.missing ? "gone" : ""},
      name,
      entry.missing && el("span", {class: "tag t-gone"}, "gone"),
      el("button", {class: "x", type: "button", "aria-label": `Remove ${entry.name} from recent files`, title: "Remove from recent files",
        onclick: (e) => { e.stopPropagation(); onRemove(entry); }}, "✕"));
  });
}

// The "Recent ▾" button and its popover. onOpen(id): open the source the server answered; onError(e): a refused open;
// onChange(): the list changed (an entry was removed).
export function mountRecent(host, {onOpen, onError, onChange}) {
  const button = el("button", {class: "btn", type: "button", "aria-haspopup": "true", "aria-expanded": "false"}, "Recent ▾");
  const wrap = el("span", {class: "recentbox"}, button);
  let pop = null;

  async function fill() {
    const mine = pop;
    let list;
    try {
      list = await load();
    } catch {
      if (pop === mine && pop) pop.replaceChildren(el("p", {class: "empty"}, "The recent files cannot be read."));
      return;
    }
    if (pop !== mine || !pop) return;
    pop.replaceChildren(list.length
      ? el("ul", {class: "rl"}, items(list, {onOpen: pick, onRemove: remove}))
      : el("p", {class: "empty"}, "No recent files yet."));
    pop.querySelector("button:not(:disabled)")?.focus();
  }

  async function pick(entry) {
    close();
    await openRecent(entry.id, {onOpen, onError});
  }

  async function remove(entry) {
    try { await api.post("/api/recent/remove", {id: entry.id}); } catch { /* the list below shows what is stored */ }
    if (pop) await fill();
    if (!pop) button.focus();
    onChange?.();
  }

  function open() {
    pop = el("div", {class: "pop recentpop", role: "dialog", "aria-label": "Recent files"}, el("p", {class: "empty"}, "Loading…"));
    wrap.append(pop);
    button.setAttribute("aria-expanded", "true");
    fill();
  }

  function close() {
    pop?.remove();
    pop = null;
    button.setAttribute("aria-expanded", "false");
  }

  button.addEventListener("click", () => (pop ? close() : open()));
  document.addEventListener("click", (e) => { if (pop && !wrap.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pop) { close(); button.focus(); } });
  host.append(wrap);
  return {close};
}

async function openRecent(id, {onOpen, onError}) {
  try {
    const answer = await api.post("/api/recent/open", {id});
    await onOpen(answer.id);
  } catch (e) {
    onError(e);
  }
}

// The recent files in the "nothing open" state, under its sentence; nothing when there are none. Answers how many there are
// (undefined when they could not be read), so main.js can say what the app does to someone who has not opened a file yet.
export async function fillNothingOpen(host, {onOpen, onError}) {
  let list;
  try { list = await load(); } catch { return undefined; }
  if (!host.isConnected || !list.length) return list.length;
  const redraw = () => { host.replaceChildren(); fillNothingOpen(host, {onOpen, onError}); };
  host.replaceChildren(el("div", {class: "recentlist"},
    el("h2", {class: "lab"}, "Recent"),
    el("ul", {class: "rl"}, items(list, {
      onOpen: (entry) => openRecent(entry.id, {onOpen, onError}),
      onRemove: async (entry) => { try { await api.post("/api/recent/remove", {id: entry.id}); } catch { /* shown as stored */ } redraw(); },
    }))));
  return list.length;
}
