// iSaya Terminal · part 6. Work tools: token usage popup, comment pins on previews, Later inbox.
// Shares the global scope of parts 1-5 (loaded after them, see index.html).
const isayaPost = (url, body, more = {}) => fetch(url, {...more, method: "POST", body: JSON.stringify(body),
  headers: {"Content-Type": "application/json", "X-Isaya-Token": document.querySelector('meta[name="isaya-token"]').content}});

/* ---------- token usage: which projects, sessions and skills cost the most (read from Claude's transcripts) ---------- */
let usageDays = 7, usageTab = "projects", usageReq = 0; // days 0 = all time
async function openUsage(days = usageDays, tab = usageTab){
  usageDays = days; usageTab = tab;
  const req = ++usageReq, wasOpen = $("popwin")?.dataset.kind === "usage";
  let d; try { d = await (await fetch("/usage/board?days=" + days)).json(); } catch { return note("Server not reachable"); }
  if (req !== usageReq || (wasOpen && $("popwin")?.dataset.kind !== "usage")) return; // a newer choice was made, or the popup was closed meanwhile
  if (!d.ready) { // the server is still reading every transcript (first time only): ask again
    popup("usage", "Token usage", `<div class="empty">Counting every transcript… (only the first time takes a while)</div>`);
    return setTimeout(() => { if (req === usageReq && $("popwin")?.dataset.kind === "usage") openUsage(); }, 2000);
  }
  const rows = d[tab], max = Math.max(1, ...rows.map(r => r.total)), sum = k => d.sessions.reduce((a, r) => a + r[k], 0);
  const split = r => `${fmtTok(r.new)} new input · ${fmtTok(r.write)} cache writes · ${fmtTok(r.read)} cached re-reads · ${fmtTok(r.out)} output`;
  const label = r => tab === "sessions" ? `${esc(r.project)} <small>${esc(r.key.slice(0, 8))}${TITLES[r.key] ? " · " + esc(TITLES[r.key]) : S[r.key]?.recaps[0] ? " · " + esc(S[r.key].recaps[0].summary.slice(0, 70)) : ""}</small>`
    : tab === "skills" ? "/" + esc(r.key) : esc(r.key);
  const used = new Set(d.skills.map(r => r.key)), unused = tab === "skills" ? d.skills_all.filter(s => !used.has(s)) : [];
  const since = !days && d.first ? ` · since ${new Date(d.first + "T00:00").toLocaleDateString([], {day: "numeric", month: "short", year: "numeric"})}` : "";
  const html = `<div class="us-nav">${[[1, "Today"], [7, "7 days"], [30, "30 days"], [0, "All time"]].map(([n, l]) => `<button class="fchip ${days === n ? "on" : ""}" data-d="${n}">${l}</button>`).join("")}
      <span style="flex:1"></span>${[["projects", "Projects"], ["sessions", "Sessions"], ["skills", "Skills"]].map(([k, l]) => `<button class="fchip ${tab === k ? "on" : ""}" data-t="${k}">${l}</button>`).join("")}</div>
    <div class="us-sum"><b>${fmtTok(sum("total"))}</b> tokens in all${since}<br>${split({new: sum("new"), write: sum("write"), read: sum("read"), out: sum("out")})} (re-reads are much cheaper)</div>
    ${rows.length ? `<div class="us-list">` + rows.slice(0, 40).map(r => `<div class="us-r" ${tab === "sessions" ? `data-s="${esc(r.key)}"` : ""} title="${split(r)}"><div class="us-l">${label(r)}</div>
      <div class="us-bar"><i style="width:${(100 * r.total / max).toFixed(1)}%"></i></div>
      <div class="us-n"><b>${fmtTok(r.total)}</b><small>${fmtTok(r.read)} cached · ${r.calls} replies${r.helpers ? ` · ${fmtTok(r.helpers)} helpers` : ""}</small></div></div>`).join("") + `</div>`
      : `<div class="empty">No token use recorded in this period.</div>`}
    ${tab === "skills" ? `<div class="us-note">An estimate: transcripts record when a skill starts, not when it ends. A skill counts until your next message${d.build_skills.length ? `; ${d.build_skills.map(s => "/" + esc(s)).join(", ")} until another of these starts or the session ends` : ""}. Helpers count too; skills running at once split the tokens.${unused.length ? `<br><b>Not used in this period (${unused.length}):</b> ${unused.map(s => "/" + esc(s)).join(", ")} — candidates to retire.` : ""}</div>` : ""}`;
  const w = popup("usage", "Token usage", html);
  w.querySelector(".us-nav").addEventListener("click", ev => { const b = ev.target.closest("button"); if (!b) return;
    b.dataset.d != null ? openUsage(+b.dataset.d, usageTab) : openUsage(usageDays, b.dataset.t); });
  w.querySelectorAll(".us-r[data-s]").forEach(r => r.onclick = () => { if (S[r.dataset.s]) { selected = r.dataset.s; closePopup(); renderAll(); } });
}
$("tUsage").onclick = ev => { ev.stopPropagation(); $("popwin")?.dataset.kind === "usage" ? closePopup() : openUsage(); };

/* ---------- comment pins on previews: click a spot, write a note, copy all notes for your agent in one go ---------- */
let PIN = null; // the preview open in the dialog: {id, path, ext, list, mode, el, layer, view, hit} (id: its preview id; path: for the copied text)
// An HTML preview runs sandboxed in an origin of its own, so the dashboard cannot read it. The server adds a small bridge
// to it (server.py PIN_BRIDGE) that posts its scroll position and size ("view") and names the element under a point ("hit").
// Its messages are data from the previewed page: only from this frame, numbers checked, the element name kept as plain text.
// The frame only ever gets coordinates from here, never a path or the token.
async function pinsAttach(url, ext){
  const id = new URL(url, location.origin).searchParams.get("id"), el = $("dlgBody").querySelector("iframe, img");
  if (!id || !el) return;
  let list = [], path = ""; try { const r = await fetch("/pins?id=" + encodeURIComponent(id)); if (r.ok) { const d = await r.json(); list = d.pins || []; path = d.path || ""; } } catch {}
  const layer = document.createElement("div"); layer.className = "pinlayer"; $("dlgBody").style.position = "relative"; $("dlgBody").appendChild(layer);
  PIN = {id, path, ext, list, mode: false, el, layer, view: null, hit: null};
  layer.onclick = ev => { if (PIN.mode && ev.target === layer) pinBubble(null, ev.offsetX, ev.offsetY); };
  layer.onwheel = ev => { if (pinFrame()) { pinTell({isayaPin: "scroll", dx: ev.deltaX, dy: ev.deltaY}); ev.preventDefault(); } }; // pin mode covers the page: keep scrolling it
  el.addEventListener("load", () => { pinTell({isayaPin: "ask"}); pinRender(); });
  pinTell({isayaPin: "ask"}); // loaded before the pins arrived: the bridge answers with its view
  pinTools(); pinRender();
}
const pinFrame = () => PIN?.el.tagName === "IFRAME" ? PIN.el.contentWindow : null;
const pinTell = msg => { try { pinFrame()?.postMessage(msg, "*"); } catch {} };
addEventListener("message", ev => {
  const w = pinFrame(), d = ev.data; if (!w || ev.source !== w || !d || typeof d !== "object") return;
  const num = v => typeof v === "number" && Number.isFinite(v);
  if (d.isayaPin === "view" && num(d.sx) && num(d.sy) && num(d.w) && d.w > 0) { PIN.view = {sx: d.sx, sy: d.sy, w: d.w}; pinRender(); }
  else if (d.isayaPin === "hit" && PIN.hit && d.n === PIN.hit.n) { PIN.hit.at.el = typeof d.el === "string" ? d.el.slice(0, 200) : ""; PIN.hit = null; }
});
function pinImgRect(){ // where the picture really is inside the <img> box (object-fit: contain)
  const im = PIN.el, W = im.clientWidth, H = im.clientHeight, s = Math.min(W / (im.naturalWidth || W), H / (im.naturalHeight || H));
  const w = (im.naturalWidth || W) * s, h = (im.naturalHeight || H) * s; return {x: (W - w) / 2, y: (H - h) / 2, w, h};
}
// stored positions: HTML = share of the page width + pixels from the top of the page; image = shares of the picture
function pinToScreen(p){
  if (PIN.ext === "html" || PIN.ext === "htm") { const v = PIN.view; return v ? {x: p.x * v.w - v.sx, y: p.y - v.sy} : {x: -99, y: -99}; }
  const r = pinImgRect(); return {x: r.x + p.x * r.w, y: r.y + p.y * r.h};
}
function pinFromScreen(lx, ly){
  if (PIN.ext === "html" || PIN.ext === "htm") { const v = PIN.view; if (!v) return null;
    const at = {x: (lx + v.sx) / v.w, y: ly + v.sy, el: ""}, n = Date.now() + Math.random();
    PIN.hit = {n, at}; pinTell({isayaPin: "hit", n, x: lx, y: ly}); // the element's name arrives by message, before you finish typing
    return at; }
  const r = pinImgRect(); if (lx < r.x || ly < r.y || lx > r.x + r.w || ly > r.y + r.h) return null;
  return {x: (lx - r.x) / r.w, y: (ly - r.y) / r.h, el: ""};
}
function pinRender(){
  if (!PIN) return; const {el, layer} = PIN;
  Object.assign(layer.style, {left: el.offsetLeft + "px", top: el.offsetTop + "px", width: el.offsetWidth + "px", height: el.offsetHeight + "px"});
  layer.classList.toggle("on", PIN.mode);
  layer.querySelectorAll(".pin").forEach(p => p.remove());
  PIN.list.forEach((p, i) => { const s = pinToScreen(p); if (s.y < -20 || s.y > el.offsetHeight + 20) return;
    const d = document.createElement("button"); d.className = "pin"; d.textContent = i + 1; d.title = p.text; d.style.left = s.x + "px"; d.style.top = s.y + "px";
    d.onclick = ev => { ev.stopPropagation(); pinBubble(i, s.x, s.y); }; layer.appendChild(d); });
}
function pinTools(){
  const n = PIN.list.length;
  $("dlgTools").innerHTML = `<button class="btn ${PIN.mode ? "on" : ""}" id="pinMode" title="Click on the page to pin a comment">📍 ${PIN.mode ? "Pinning… (click page)" : "Pin a comment"}</button>
    <button class="btn" id="pinCopy" ${n ? "" : "disabled"} title="Copy all comments with their positions, ready to paste to your agent">Copy for agent${n ? ` (${n})` : ""}</button>
    <button class="btn" id="pinClear" ${n ? "" : "disabled"} title="Remove all pins on this file">Clear</button>`;
  $("pinMode").onclick = () => { PIN.mode = !PIN.mode; pinTools(); pinRender(); };
  $("pinCopy").onclick = () => {
    const html = PIN.ext === "html" || PIN.ext === "htm";
    const lines = PIN.list.map((p, i) => `${i + 1}. [${Math.round(p.x * 100)}% across, ${html ? Math.round(p.y) + "px down the page" : Math.round(p.y * 100) + "% down"}${p.el ? ", on " + p.el : ""}] ${p.text}`);
    navigator.clipboard?.writeText(`Feedback on ${PIN.path} (${lines.length} comment${lines.length > 1 ? "s" : ""} pinned on the page${html ? "; positions are % of the page width and px from the top of the page" : ""}):\n${lines.join("\n")}`).catch(() => {});
    note(`Copied ${lines.length} comment${lines.length > 1 ? "s" : ""} — paste them to your agent`);
  };
  $("pinClear").onclick = () => { if (confirm(`Remove all ${PIN.list.length} pins on this file?`)) { PIN.list = []; pinSave(); } };
}
function pinBubble(i, x, y){
  PIN.layer.querySelector(".pinbub")?.remove();
  const at = i == null ? pinFromScreen(x, y) : null; if (i == null && !at) return;
  const b = document.createElement("div"); b.className = "pinbub";
  b.style.left = Math.min(x + 14, PIN.layer.clientWidth - 270) + "px"; b.style.top = Math.min(y + 10, PIN.layer.clientHeight - 130) + "px";
  b.innerHTML = `<textarea maxlength="2000" placeholder="What should change here? (Enter saves)">${i == null ? "" : esc(PIN.list[i].text)}</textarea>
    <div><button class="btn" data-a="save">Save</button>${i == null ? "" : `<button class="btn" data-a="del">Delete</button>`}<button class="btn" data-a="x">Cancel</button></div>`;
  PIN.layer.appendChild(b); const ta = b.querySelector("textarea"); ta.focus();
  const save = () => { const t = ta.value.trim(); if (!t) return b.remove();
    if (i == null) PIN.list.push({...at, text: t, ts: Date.now() / 1000}); else PIN.list[i].text = t; pinSave(); };
  b.onclick = ev => { ev.stopPropagation(); const a = ev.target.dataset.a;
    if (a === "save") save(); else if (a === "del") { PIN.list.splice(i, 1); pinSave(); } else if (a === "x") b.remove(); };
  ta.onkeydown = ev => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); save(); } else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); b.remove(); } };
}
async function pinSave(){
  try { const r = await isayaPost("/pins", {id: PIN.id, pins: PIN.list}); if (!r.ok) throw 0; PIN.list = (await r.json()).pins; }
  catch { note("Could not save the pins"); }
  PIN.layer.querySelector(".pinbub")?.remove(); pinTools(); pinRender(); loadPinCounts();
}
$("dlg").addEventListener("cancel", ev => { if (PIN?.layer.querySelector(".pinbub")) { ev.preventDefault(); PIN.layer.querySelector(".pinbub").remove(); } });
$("dlg").addEventListener("close", () => { if ($("dlg").open) return; PIN = null; $("dlgTools").innerHTML = ""; MDC_MOD?.hide(); }); // the event comes late: a preview opened since keeps its tools
addEventListener("resize", () => PIN && pinRender());
async function loadPinCounts(){ try { const c = await (await fetch("/pins/counts")).json();
  if (JSON.stringify(c) !== JSON.stringify(PINC)) { PINC = c; renderRight(); } } catch {} }

/* ---------- Later inbox: park ideas mid-task (here or with /note), send the picked ones to your agent when you have time ---------- */
let LATER = [], LATER_UNDO = {n: 0, last: ""}; const laterPick = new Set(); // LATER_UNDO: what the server can still bring back
let LATER_ERR = ""; // why the server could not read the notes (e.g. not migrated yet), shown in place of the list; "" when it could
// Folders an idea can sit in: General (no project) plus every project seen in sessions or notes. Value = a folder path.
function laterFolders(){
  const m = new Map([["General", ""]]);
  for (const c of [...Object.values(S).filter(s => !s.old).map(s => s.cwd), ...LATER.map(i => i.project)]) { const n = c && folderOf(c); if (n && !m.has(n)) m.set(n, c); }
  return m;
}
const folderOf = p => p ? (/^scratch-/i.test(topic(p) || base(p)) ? "General" : topic(p) || base(p)) : "General";
function folderMenu(btn, fm){
  document.querySelector(".ltmenu")?.remove();
  const it = LATER.find(i => i.id === btn.dataset.move), cur = folderOf(it?.project), m = document.createElement("div"); m.className = "ltmenu";
  m.innerHTML = `<h4>Move to</h4>` + [...fm].map(([n, c]) => `<button data-c="${esc(c)}" class="${n === cur ? "on" : ""}">${esc(n)}</button>`).join("");
  document.body.appendChild(m);
  const r = btn.getBoundingClientRect(), h = m.offsetHeight;
  m.style.left = Math.min(r.left, innerWidth - m.offsetWidth - 8) + "px"; m.style.top = (r.bottom + h + 8 > innerHeight ? r.top - h - 4 : r.bottom + 4) + "px";
  const close = () => { m.remove(); removeEventListener("pointerdown", out, true); removeEventListener("keydown", esc_, true); };
  const out = e => { if (!m.contains(e.target)) close(); }, esc_ = e => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  addEventListener("pointerdown", out, true); addEventListener("keydown", esc_, true);
  m.querySelectorAll("button").forEach(b => b.onclick = () => { close(); if (b.textContent !== cur) laterDo({action: "move", id: btn.dataset.move, project: b.dataset.c}); });
}
function renderLater(){
  const fm = laterFolders();
  const shown = LATER, open = shown.filter(i => !i.done).length;
  const ub = $("laterUndo"); ub.disabled = !LATER_UNDO.n;
  ub.title = LATER_UNDO.n ? `Bring back: ${LATER_UNDO.last.toLowerCase()}${LATER_UNDO.n > 1 ? ` (${LATER_UNDO.n - 1} more after that)` : ""}` : "Nothing deleted to bring back";
  $("laterMeta").textContent = shown.length && !LATER_ERR ? `${open} open${laterPick.size ? ` · ${laterPick.size} ticked` : ""}` : "";
  // one group per folder (General first, then A-Z), newest idea first inside each: moving an idea moves it to its new group
  const groups = new Map(); for (const i of [...shown].reverse()) { const f = folderOf(i.project); groups.has(f) || groups.set(f, []); groups.get(f).push(i); }
  const order = [...groups.keys()].sort((a, b) => (b === "General") - (a === "General") || a.localeCompare(b));
  $("later").innerHTML = LATER_ERR ? `<div class="empty">${esc(LATER_ERR)}</div>` : shown.length ? order.map(f => `<div class="lt-g">${esc(f)} <span>${groups.get(f).filter(i => !i.done).length}</span></div>` + groups.get(f).map(i => `<div class="lt ${i.done ? "done" : ""}" title="${esc(i.text)}">
      <input type="checkbox" data-pick="${esc(i.id)}" ${laterPick.has(i.id) ? "checked" : ""} ${i.done ? "disabled" : ""} title="Tick to include in Copy for agent">
      <div class="lt-t">${esc(i.text)}<small><button class="lt-f" data-move="${esc(i.id)}" title="Move to another folder">${esc(folderOf(i.project))}</button> · ${hhmm(i.ts)}</small></div>
      ${i.done ? "" : `<button class="lt-b" data-deep="${esc(i.id)}" title="Deepen: copy this idea wrapped in the 'deeper version' prompt (what a top professional would do, raw material, methods, outside proof)">⤓</button>`}
      <button class="lt-b" data-done="${esc(i.id)}" title="${i.done ? "Mark as open again" : "Mark as done"}">${i.done ? "↺" : "✓"}</button>
      <button class="lt-b" data-del="${esc(i.id)}" title="Delete">✕</button></div>`).join("")).join("")
    : `<div class="empty">Ideas you park (here or with /note) wait here.</div>`;
  $("later").querySelectorAll("[data-pick]").forEach(c => c.onchange = () => { c.checked ? laterPick.add(c.dataset.pick) : laterPick.delete(c.dataset.pick); renderLater(); });
  // folder name -> small menu in the dashboard's own style (a native <select> opens a white system list)
  $("later").querySelectorAll("[data-move]").forEach(b => b.onclick = ev => { ev.stopPropagation(); folderMenu(b, laterFolders()); }); // fresh list: sessions may have loaded since
  $("later").querySelectorAll("[data-done]").forEach(b => b.onclick = ev => { ev.stopPropagation(); const it = LATER.find(i => i.id === b.dataset.done);
    laterPick.delete(b.dataset.done); laterDo({action: it?.done ? "undo" : "done", id: b.dataset.done}); });
  $("later").querySelectorAll("[data-del]").forEach(b => b.onclick = ev => { ev.stopPropagation(); const id = b.dataset.del; laterPick.delete(id);
    laterDo({action: "delete", id}).then(ok => ok && undoable("Idea deleted", laterRestore)); });
  $("later").querySelectorAll("[data-deep]").forEach(b => b.onclick = ev => { ev.stopPropagation(); const it = LATER.find(i => i.id === b.dataset.deep); if (!it) return;
    navigator.clipboard?.writeText(DEEPEN(it.text + (it.project ? ` (project: ${it.project})` : ""))).catch(() => {});
    note("Copied the deeper version — paste it to your agent"); });
}
async function laterDo(body){
  try { const r = await isayaPost("/later", body);
    if (!r.ok) { const why = await r.json().then(e => e.error, () => ""); note(why || "Could not save to Later"); return false; } // the server's text, e.g. "run migrate"
    const d = await r.json(); LATER_ERR = ""; LATER = d.items; LATER_UNDO = d.undo || LATER_UNDO; renderLater(); return true; }
  catch { note("Could not save to Later"); return false; }
}
// brings back the newest removal (delete or Clear done), also after a reload; again and again, newest first
const laterRestore = () => { $("undoBar")?.remove(); return laterDo({action: "restore"}); };
async function loadLater(){ try { const d = await (await fetch("/later")).json();
  if (d.error) { if (d.error !== LATER_ERR) { LATER_ERR = d.error; renderLater(); } return; }
  if (LATER_ERR || JSON.stringify([d.items, d.undo]) !== JSON.stringify([LATER, LATER_UNDO])) { LATER_ERR = ""; LATER = d.items; LATER_UNDO = d.undo || LATER_UNDO; renderLater(); } } catch {} }
$("laterIn").onkeydown = ev => { if (ev.key !== "Enter") return; const t = $("laterIn").value.trim(); if (!t) return;
  // a session selected -> its project's folder; nothing selected (all sessions) -> General. Change it later on the idea itself.
  laterDo({action: "add", text: t, project: selected ? S[selected]?.cwd || "" : ""}); $("laterIn").value = ""; };
$("laterCopy").onclick = () => {
  const pick = LATER.filter(i => !i.done && (laterPick.size ? laterPick.has(i.id) : true));
  if (!pick.length) return note("Nothing open to copy");
  navigator.clipboard?.writeText(`Please apply these parked improvements (from my Later list):\n${pick.map((i, n) => `${n + 1}. ${i.text}${i.project ? ` (project: ${i.project})` : ""}`).join("\n")}`).catch(() => {});
  note(`Copied ${pick.length} idea${pick.length > 1 ? "s" : ""} — paste to your agent, then tick them off with ✓`);
};
$("laterClear").onclick = () => { const ids = LATER.filter(i => i.done).map(i => i.id); if (!ids.length) return note("Nothing finished to clear");
  laterDo({action: "clear_done"}).then(ok => ok && undoable(`${ids.length} finished idea${ids.length > 1 ? "s" : ""} cleared`, laterRestore)); };
$("laterUndo").onclick = () => LATER_UNDO.n ? laterRestore() : note("Nothing deleted to bring back");

/* shortcuts + background refresh */
KEYS.splice(KEYS.length - 3, 0, ["U", "Token usage"], ["L", "Park an idea in Later"]);
addEventListener("keydown", ev => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest("input, textarea, [contenteditable]") || $("dlg").open) return;
  if (ev.key.toLowerCase() === "u") { ev.preventDefault(); $("popwin")?.dataset.kind === "usage" ? closePopup() : openUsage(); }
  else if (ev.key.toLowerCase() === "l" && $("laterIn").offsetParent) { ev.preventDefault(); $("laterIn").focus(); }
});
/* iSaya-md's unfinished comments per listed .md file (GET /md/counts, read only): the 📍 count on .md rows (3-panels.js) */
async function loadMdCounts(){ try { const c = await (await fetch("/md/counts")).json();
  if (JSON.stringify(c) !== JSON.stringify(MDC)) { MDC = c; renderRight(); } } catch {} }
loadCache(); loadLater(); loadPinCounts(); loadMdCounts();
setInterval(() => { if (!document.hidden) { loadCache(); loadLater(); loadPinCounts(); loadMdCounts(); } }, 15000);
