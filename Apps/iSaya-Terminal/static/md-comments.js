// iSaya-md's comments in a .md preview, read only (decision 0014). An ES module the classic page loads with import().
//
// The text is split into blocks by isaya-core's parser (/core/isaya-blocks.js), the same one iSaya-md uses, so block N here is
// block N there; each block is drawn by the Terminal's own small renderer inside <div class="mdb" data-block="N">. Where a
// comment sits is worked out by the core's comment logic (withHashes, resolve, pinList) from the saved text, exactly as in
// iSaya-md, and never stored. The look is iSaya-md's: 📍n marks in its state colours, its card (who line, state chip, text,
// Agent report), detached comments listed above the text. Nothing here writes: changes are made in iSaya-md.
//
// Pure (tested in node with the core passed in): renderHTML(core, text, mdToHtml), place(core, text, pins), tally(pins).
// Page: loadCore(), show({core, text, pid, article, tools, openApp, appFound}), hide().

export const SILENT = ["comment", "reference"]; // blocks that show nothing, as in iSaya-md

export const loadCore = () => import("/core/isaya-blocks.js");

// The preview's HTML: front matter as before (the renderer's table), then one wrapper per top-level block.
export function renderHTML(core, text, mdToHtml) {
  const {front} = core.split(text);
  const head = front ? mdToHtml(front.text) : "";
  const body = core.blocks(text).map(b => `<div class="mdb" data-block="${b.index}">${SILENT.includes(b.kind) ? "" : mdToHtml(b.text)}</div>`);
  return head + body.join("\n");
}

// [{pin, n, at, how, detached}] in iSaya-md's order and numbers. Without the core: every comment, unplaced (at null).
export async function place(core, text, pins) {
  if (!core) return [...pins].sort((a, b) => a.ts - b.ts).map((pin, k) => ({pin, n: k + 1, at: null, how: null, detached: false}));
  const rows = await core.withHashes(core.blockRows(text));
  return core.pinList(pins, core.resolve(pins, rows));
}

// {open, done, needs}: what the dialog's tool line says.
export const tally = pins => ({open: pins.filter(p => p.state !== "done").length, done: pins.filter(p => p.state === "done").length,
  needs: pins.filter(p => p.state === "needs").length});

// ---------- the page ----------

const FALLBACK_WORDS = {open: "open", sent: "sent", done: "done", needs: "needs you", review: "to review"};
let seq = 0, marks = [], observer = null, closeCard = null;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function card(core, item) {
  const {pin} = item, words = core?.STATE_WORDS || FALLBACK_WORDS;
  const state = pin.state in words ? pin.state : "open";
  const box = el("div", `mdcmt${state === "done" ? " done" : ""}${item.detached ? " off" : ""}`);
  const who = el("div", "who", `📍${item.n} · you · on ${core ? core.kindWords(pin.el) : pin.el || "block"}`);
  who.append(el("span", `pst ${state}`, words[state]));
  if (item.detached) who.append(el("span", "pst", "detached"));
  box.append(who);
  if (item.at === null && pin.anchor?.excerpt) box.append(el("div", "ex", pin.anchor.excerpt));
  box.append(el("div", "txt", pin.text));
  if (pin.report) box.append(el("div", "rep", `Agent: ${pin.report}`));
  if (pin.reason) box.append(el("div", "rep", pin.reason));
  return box;
}

function layout() {
  for (const {set, block} of marks) if (block.isConnected) set.style.top = `${block.offsetTop}px`;
}

export function hide() {
  seq++;
  marks = [];
  observer?.disconnect();
  closeCard?.();
}

// The preview's tool line: how many comments, and the way to iSaya md, where the file is changed and commented (also without comments).
function toolLine(tools, count, pid, openApp, appFound) {
  tools.innerHTML = count + `<button class="btn" id="mdcOpen" ${appFound ? "" : "disabled"} title="${appFound ? "Edit the file or comment on it there" : "iSaya md is not installed"}">Open in iSaya md</button>`;
  if (appFound) tools.querySelector("#mdcOpen").onclick = () => openApp("isaya-md", pid);
}

// Fetches the comments of this listed file and draws them. A newer preview (or a closed dialog) drops an older answer.
export async function show({core, text, pid, article, tools, openApp, appFound}) {
  hide();
  const mine = ++seq;
  toolLine(tools, "", pid, openApp, appFound);
  let got = {pins: [], why: ""};
  try {
    const r = await fetch("/md/comments?id=" + encodeURIComponent(pid));
    if (r.ok) got = await r.json();
  } catch { return; }
  if (mine !== seq || !article.isConnected) return;
  const pins = got.pins || [];
  if (!pins.length) return;
  const list = await place(core, text, pins).catch(() => place(null, text, pins));
  if (mine !== seq || !article.isConnected) return;

  const layer = el("div", "mdpins");
  const sets = new Map();
  const away = [];
  for (const item of list) {
    const block = item.at === null ? null : article.querySelector(`:scope > .mdb[data-block="${item.at}"]`);
    if (!block) { away.push(item); continue; }
    if (!sets.has(block)) { const set = el("div", "mdpinset"); sets.set(block, set); layer.append(set); marks.push({set, block}); }
    const mark = el("button", `mdpin ${item.pin.state}`, `📍${item.n}`);
    mark.type = "button";
    mark.append(el("span", "tip", item.pin.text));
    mark.addEventListener("click", ev => {
      ev.stopPropagation();
      const open = mark.classList.contains("cardon");
      closeCard?.();
      if (open) return;
      const box = el("div", "mdpincard");
      box.append(card(core, item));
      mark.parentElement.append(box);
      mark.classList.add("cardon");
      closeCard = () => { box.remove(); mark.classList.remove("cardon"); closeCard = null; };
    });
    sets.get(block).append(mark);
  }
  article.prepend(layer);
  if (away.length) {
    const words = core ? `${away.length} comment${away.length > 1 ? "s" : ""} from iSaya md, detached: the block changed too much to be found`
      : `${away.length} comment${away.length > 1 ? "s" : ""} from iSaya md (not placed: isaya-core's parser did not load)`;
    const det = el("details", "mdaway");
    det.append(el("summary", "", `📍 ${words}`));
    for (const item of away) det.append(card(core, {...item, detached: !!core}));
    article.prepend(det);
  }
  layout();
  observer = new ResizeObserver(layout);
  observer.observe(article);
  const t = tally(pins);
  toolLine(tools, `<span class="mdcsum" title="Comments from iSaya md, shown read only">💬 ${t.open} open${t.done ? ` · ${t.done} done` : ""}</span>`, pid, openApp, appFound);
}

globalThis.addEventListener?.("click", ev => { if (closeCard && !ev.target.closest?.(".mdpincard, .mdpin")) closeCard(); });
