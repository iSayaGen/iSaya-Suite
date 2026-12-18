// iSaya Terminal · part 7. Session board, skill flows, session goals, Deepen, health badge, offline screen, undo.
// Ideas from three RoboNuggets videos (Felix Rieseberg on ambition, awesome-design-md / Rubric Console, Mobbin MCP).
// Shares the global scope of parts 1-6 (loaded after them, see index.html).

/* ---------- session goals: the outcome a session works toward, not just its current task ---------- */
// default = the first real prompt of the session; ✎ on a card sets your own (saved in localStorage isaya-goals)
const getGoals = () => { try { return JSON.parse(localStorage.getItem("isaya-goals") || "{}"); } catch { return {}; } };
function goalOf(s){
  const own = getGoals()[s.id]; if (own) return own;
  if (s.goal === undefined) { // prefer the first prompt in plain words; a /command is only the fallback
    const ps = events.filter(e => e.session === s.id && e.kind === "prompt" && !/^\s*</.test(e.summary || ""));
    const p = ps.find(e => !/^[\s`]*\//.test(e.summary)) || ps[0]; // also "```\n/watch …" pasted in a code block
    s.goal = p ? cleanPrompt(p.summary) : ""; }
  return s.goal;
}
function editGoal(id){
  const s = S[id]; if (!s) return;
  const t = prompt("Goal of this session: the outcome you want, not the next task.\n(Empty = use the first prompt again)", goalOf(s));
  if (t === null) return; const g = getGoals(); t.trim() ? g[id] = t.trim().slice(0, 300) : delete g[id];
  try { localStorage.setItem("isaya-goals", JSON.stringify(g)); } catch {} renderLeft(); boardLast = ""; renderBoard();
}
// a function declaration, so renderLeft (part 3) can check it exists before this part has loaded
function goalLine(s){ const g = goalOf(s); return `<div class="goal" title="${esc(g || "No goal yet")}"><span>◎</span>${g ? esc(g) : `<i>no goal yet</i>`}<button class="ge" data-goal="${esc(s.id)}" title="Set the goal (the outcome, not the task)">✎</button></div>`; }

/* ---------- session board: every session as a card in a column by its state ---------- */
function boardCol(s){
  const st = status(s), age = Date.now() / 1000 - s.last, open = s.plan.some(p => p.s !== "completed");
  if (st === "waiting") return "wait";
  if (st === "working") return "work";
  if (open && age < 7 * 86400) return "paused";
  if (age < 48 * 3600) return "done";
  return null;
}
// The board lives in the left column as its own panel ("Board"): narrow = columns stacked, Expand = all five side by side.
function boardHtml(){
  const cols = {parked: [], wait: [], work: [], paused: [], done: []};
  for (const s of Object.values(S)) { if (s.old) continue; const c = boardCol(s); if (c) cols[c].push(s); }
  for (const k in cols) if (k !== "parked") cols[k].sort((a, b) => b.last - a.last);
  const ago = ts => dur(Math.max(0, Date.now() / 1000 - ts)) + " ago";
  const card = s => { const done = s.plan.filter(p => p.s === "completed").length;
    return `<div class="bd-c" data-s="${esc(s.id)}"><b>${esc(topic(s.cwd))}</b>${goalLine(s)}
      ${s.plan.length ? `<div class="bar ${status(s) === "working" ? "" : "still"}">${s.plan.map(p => `<i class="${stepState(p)}"></i>`).join("")}</div><small>${done}/${s.plan.length} steps</small>` : ""}
      <div class="bd-now">${esc(boardCol(s) === "done" ? (s.recaps[0]?.summary || s.now) : s.now)}</div><small>${ago(s.last)}</small></div>`; };
  const parked = LATER.filter(i => !i.done).slice(-12).reverse().map(i => `<div class="bd-c park"><div class="bd-now">${esc(i.text)}</div><small>${esc(i.project ? topic(i.project) || base(i.project) : "")} · ${hhmm(i.ts)}</small></div>`);
  const COL = [["parked", "Parked", "Ideas in Later"], ["wait", "Needs you", "Waiting for your answer"], ["work", "Working", "The agent is busy"],
    ["paused", "Paused", "Plan not finished, idle"], ["done", "Done", "Finished in the last 48 h"]];
  const html = `<div class="board">${COL.map(([k, l, hint]) => { const items = k === "parked" ? parked : cols[k].map(card);
    return `<div class="bd-col ${k}"><h4 title="${hint}">${l}<span>${items.length}</span></h4>${items.join("") || `<div class="empty">${k === "wait" ? "Nobody is waiting on you." : k === "work" ? "No session is working." : "Nothing here."}</div>`}</div>`; }).join("")}</div>`;
  return {html, n: cols.wait.length + cols.work.length + cols.paused.length}; }
let boardLast = "";
function renderBoard(){
  const el = $("boardPanel"), p = el?.closest(".panel"); if (!el || p.classList.contains("min")) return; // folded: nothing to draw
  const {html, n} = boardHtml(); $("boardMeta").textContent = n ? `${n} active` : "";
  if (html === boardLast) return; boardLast = html; el.innerHTML = html; // only rebuild when something changed
  el.querySelectorAll(".bd-c[data-s]").forEach(c => c.onclick = () => { selected = c.dataset.s; closeDrawer(); renderAll(); });
  el.querySelectorAll("[data-goal]").forEach(b => b.onclick = ev => { ev.stopPropagation(); editGoal(b.dataset.goal); });
}
// "B" or the old entry point: unfold the Board panel and open it wide
function openBoard(){ const p = $("boardPanel").closest(".panel"); if (p.classList.contains("min")) setMin(p, false); boardLast = ""; renderBoard(); if (!p.classList.contains("drawer")) openDrawer(p); }
setInterval(renderBoard, 3000); setTimeout(renderBoard, 600);
new MutationObserver(() => { boardLast = ""; renderBoard(); }).observe($("boardPanel").closest(".panel"), {attributes: true, attributeFilter: ["class"]}); // unfolded / expanded: draw at once
try { if (!localStorage.getItem("isaya-board-init")) { localStorage.setItem("isaya-board-init", "1"); $("boardPanel").closest(".panel").classList.add("min"); layoutMin(); } } catch {} // first time: start as a tab on the left edge

/* ---------- skill flows: a skill's SKILL.md as stages and steps, with what it cost in the last 30 days ---------- */
async function openSkillFlow(name){
  let f, u; try { [f, u] = await Promise.all([fetch("/skill?name=" + encodeURIComponent(name)).then(r => r.ok ? r.json() : null), fetch("/usage/board?days=30").then(r => r.json())]); }
  catch { return note("Server not reachable"); }
  if (!f) return note(`No SKILL.md found for /${name}`);
  const row = u.skills.find(r => r.key === name);
  const stats = row ? `<b>${fmtTok(row.total)}</b> tokens (${fmtTok(row.read)} cached re-reads) · ${row.calls} replies in the last 30 days` : u.ready ? `<b>Not used</b> in the last 30 days` : `Tokens are still being counted`;
  const html = `<div class="sf-head"><div>${esc(f.desc) || "No description."}</div><small>from ${esc(f.source)} · ${stats}</small></div>
    ${f.stages.length ? `<div class="sf">${f.stages.map((st, i) => `<div class="sf-n"><span class="sf-i">${i + 1}</span><div><b>${esc(st.title)}</b>
      ${st.steps.length ? `<ul>${st.steps.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</div></div>`).join("")}</div>`
      : `<div class="empty">This skill has no ## sections, so there is no flow to draw. It runs as one block of instructions.</div>`}
    <div class="sf-foot"><button class="btn" id="sfCopy">Copy /${esc(name)}</button></div>`;
  const w = popup("skill", `Skill flow · /${esc(name)}`, html);
  w.querySelector("#sfCopy").onclick = () => copy("/" + name);
}

/* ---------- Deepen (Later): wrap an idea in Felix Rieseberg's "deeper version" prompt before sending it ---------- */
const DEEPEN = idea => `I want a deeper version of this task, not a bigger one. Before rewriting it:
(1) say what a top professional in this field would do here that I'm not asking for;
(2) name the rawest material they would start from instead of what has already been digested for me;
(3) name the specific methods and tools they would use;
(4) say what, other than you or me, would show the result is right.
Then rewrite my prompt to ask for exactly that, and wait for my OK before doing the work.

The task: ${idea}`;

/* ---------- undo bar after a change (Later ✕, Clear done, a session's group) ---------- */
// The change is already saved when this bar shows; Undo asks the server to reverse it. Nothing waits on a timer,
// so a reload or a second delete never loses one. The bar goes after 6 s; the Later panel's Undo button stays.
let undoTimer = null;
function undoable(label, undo){
  clearTimeout(undoTimer); $("undoBar")?.remove();
  const d = document.createElement("div"); d.className = "undo"; d.id = "undoBar";
  d.innerHTML = `<span>${esc(label)}</span><button class="btn">Undo</button>`; document.body.appendChild(d);
  const close = () => { clearTimeout(undoTimer); d.remove(); };
  d.querySelector("button").onclick = () => { close(); undo(); };
  undoTimer = setTimeout(close, 6000);
}

/* ---------- health: JavaScript errors on this page and server errors, as a badge in the top bar ---------- */
let HEALTH = [], lastErr = {};
function reportError(msg, at){
  const k = msg + at; if (Date.now() - (lastErr[k] || 0) < 10000) return; lastErr[k] = Date.now(); // the same error in a loop counts once per 10 s
  isayaPost("/health", {msg, at}).then(loadHealth).catch(() => {});
}
addEventListener("error", ev => reportError(ev.message || "error", `${base(ev.filename || "")}:${ev.lineno || 0}`));
addEventListener("unhandledrejection", ev => reportError("Unhandled promise: " + (ev.reason?.message || ev.reason || ""), ""));
async function loadHealth(){ try { const e = (await (await fetch("/health")).json()).errors;
  if (JSON.stringify(e) !== JSON.stringify(HEALTH)) { HEALTH = e; renderHealth(); } } catch {} }
function renderHealth(){
  const b = $("tHealth"); b.style.display = HEALTH.length ? "" : "none";
  b.querySelector("i").textContent = HEALTH.length; b.title = `${HEALTH.length} error${HEALTH.length > 1 ? "s" : ""} on the page or server (click for details)`;
  if ($("popwin")?.dataset.kind === "health") openHealth();
}
function openHealth(){
  const html = HEALTH.length ? `<div class="us-sum">Newest first. Page errors come from the dashboard's JavaScript, server errors from server.py. Copy them for your agent to fix.</div>
    ${HEALTH.map(e => `<div class="hl-r"><span class="hl-w ${e.where}">${e.where}</span><div>${esc(e.msg)}<small>${hhmm(e.ts)}${e.at ? " · " + esc(e.at) : ""}</small></div></div>`).join("")}
    <div class="sf-foot"><button class="btn" id="hlCopy">Copy for agent</button><button class="btn" id="hlClear">Clear</button></div>`
    : `<div class="empty">No errors. Everything is healthy.</div>`;
  const w = popup("health", "Health", html);
  w.querySelector("#hlCopy")?.addEventListener("click", () => {
    navigator.clipboard?.writeText(`iSaya Terminal reported these errors (newest first). Please find and fix the causes:\n${HEALTH.map((e, i) => `${i + 1}. [${e.where}${e.at ? " " + e.at : ""}] ${e.msg}`).join("\n")}`).catch(() => {});
    note(`Copied ${HEALTH.length} error${HEALTH.length > 1 ? "s" : ""} — paste them to your agent`); });
  w.querySelector("#hlClear")?.addEventListener("click", () => isayaPost("/health", {clear: true}).then(r => r.json()).then(d => { HEALTH = d.errors; renderHealth(); openHealth(); }).catch(() => {}));
}
$("tHealth").onclick = ev => { ev.stopPropagation(); $("popwin")?.dataset.kind === "health" ? closePopup() : openHealth(); };

/* ---------- Disk space window (toolbar icon): what grows quietly on the drive. Sizes come from server /disk ---------- */
const fmtB = b => b >= 1e9 ? (b / 1e9).toFixed(1) + " GB" : b >= 1e6 ? Math.round(b / 1e6) + " MB" : Math.round(b / 1e3) + " KB";
async function openDisk(){
  let d; try { d = await (await fetch("/disk")).json(); } catch { return note("Server not reachable"); }
  const total = d.items.reduce((s, i) => s + i.bytes, 0), max = Math.max(1, ...d.items.map(i => i.bytes));
  const html = !d.items.length ? `<div class="empty">Measuring… (a few seconds)</div>`
    : `<div class="us-sum">${fmtB(total)} in total · measured ${hhmm(d.t)}${d.busy ? " · updating…" : ""}. Nothing is deleted from here; old /watch videos are removed automatically after 3 days.</div>
    ${d.items.map(i => `<div class="dk-r"><div class="dk-h"><b>${esc(i.name)}</b><span>${fmtB(i.bytes)} · ${i.files.toLocaleString()} files</span></div>
      <div class="dk-bar"><i style="width:${(i.bytes / max * 100).toFixed(1)}%"></i></div><small>${esc(i.note)} <a href="#" data-open="${esc(i.path)}">Open folder</a></small></div>`).join("")}`;
  const w = popup("disk", "Disk space", html);
  w.querySelectorAll("[data-open]").forEach(a => a.onclick = ev => { ev.preventDefault(); isayaPost("/disk/open", {path: a.dataset.open}).catch(() => {}); });
  if (d.busy || !d.items.length) setTimeout(() => { if ($("popwin")?.dataset.kind === "disk") openDisk(); }, 3000);
}
$("tDisk").onclick = ev => { ev.stopPropagation(); $("popwin")?.dataset.kind === "disk" ? closePopup() : openDisk(); };

/* ---------- offline screen: shown after two failed polls, gone on the next good one ---------- */
// for someone without the shortcut: the app folder comes from the page itself (the server writes it into the isaya-app meta)
const OFF_CMD = `python "${document.querySelector('meta[name="isaya-app"]')?.content || "."}\\launch.py"`;
function setOffline(on){
  const o = $("offline"); if (o.classList.contains("on") === on) return; o.classList.toggle("on", on);
  if (on) { o.innerHTML = `<b>Server offline</b><p>Open iSaya Terminal from the Start menu: the server starts again and this window goes on. Or run this in PowerShell:</p>
    <code>${esc(OFF_CMD)}</code><div><button class="btn" id="offCopy">Copy command</button><span class="off-r">retrying every few seconds…</span></div>`;
    $("offCopy").onclick = () => copy(OFF_CMD); }
}

/* ---------- your name for the apps: "Nova Terminal" instead of "iSaya Terminal" (isaya-core decision 0005). Asked once on the first
   start, unless setup asked already; a click on the name in the header changes it. Closing the window without an answer asks next time. ---------- */
const BRAND = "iSaya", NAME_MAX = 24; // displayname.BRAND and MAX in isaya-core, which checks again
function openName(first = false){
  const now = $("myName").textContent, own = now === BRAND ? "" : now;
  const w = popup("name", first ? "Welcome" : "Your name", `<div class="nm-w"><div class="us-sum">${first ? "What should your apps be called? " : ""}Type your name, and every iSaya app carries it in its header and window title. ${
    first ? "You can change it any time: click the name at the top." : "iSaya md and iSaya db show a new name when you open them again."}</div>
    <input id="nmIn" type="text" maxlength="${NAME_MAX}" autocomplete="off" spellcheck="false" placeholder="Your name" aria-label="Your name" value="${esc(own)}">
    <div class="nm-see" id="nmSee"></div><div class="nm-err" id="nmErr" role="alert"></div>
    <div class="sf-foot"><button class="btn" id="nmKeep">${own ? "Use" : "Keep"} ${BRAND}</button><button class="btn on" id="nmSave">Save</button></div></div>`);
  const input = w.querySelector("#nmIn"), save = w.querySelector("#nmSave"), typed = () => input.value.trim().replace(/\s+/g, " ");
  const show = () => { w.querySelector("#nmSee").innerHTML = ["Terminal", "md", "db"].map(a => `<div>${esc(typed() || BRAND)} <span>${a}</span></div>`).join(""); save.disabled = !typed(); };
  const send = async name => {
    try {
      const r = await isayaPost("/name", {name}), d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || `The name could not be saved (${r.status}).`);
      setName(d.name || BRAND); closePopup();
      if (first && !tourSeen()) openTour();
    } catch (e) { w.querySelector("#nmErr").textContent = e instanceof TypeError ? "Not saved: the server is not answering. Open iSaya Terminal from the Start menu, then try again." : e.message; }
  };
  input.oninput = show; show();
  input.onkeydown = ev => { if (ev.key !== "Escape") ev.stopPropagation(); // typing 0, + or - must not move the design
    if (ev.key === "Enter" && typed()) send(typed()); };
  save.onclick = () => send(typed()); w.querySelector("#nmKeep").onclick = () => send("");
  input.focus(); input.select();
}
function setName(name){ $("myName").textContent = name; BASE_TITLE = `${name} Terminal`; renderLeft(); }
$("myName").onclick = ev => { ev.stopPropagation(); openName(); };

/* ---------- the quick look: four cards on the first start, after the name; ⓘ shows them again. Each outlines the part it talks about. Seen once = never by itself again
   (kept per app window, like the other view settings). Closing it in any way counts as skipped. ---------- */
const TOUR_KEY = "isaya-tour";
const tourSeen = () => { try { return localStorage.getItem(TOUR_KEY) === "1"; } catch { return true; } }; // no storage: never nag
const trSess = (name, tag, word, plan = "") => `<div class="tr-s"><div><b>${name}</b><span class="tag ${tag}">${word}</span></div>${plan}</div>`;
function tourLit(el){ document.querySelectorAll(".tr-lit").forEach(x => x.classList.remove("tr-lit")); el?.classList.add("tr-lit"); } // the part a card talks about gets an outline
const TOUR = [
  {t: "The middle is your work", at: () => $("stage"), s: () => `<div class="tr-chips">${Object.values(TYPE).map(([label, col]) => `<span class="chip"><i style="background:${col}"></i>${label}</span>`).join("")}</div>`,
   p: () => `Every light in it is something your agent made or uses, and it grows as you work. <b>Scroll</b> to fly in, <b>drag</b> to turn, point at one to see its name.${VARD ? `<br><br><b>${esc(VARD.name)}:</b> ${esc(VARD.about)}` : ""}`},
  {t: "See who needs you", at: () => $("sessions").closest(".panel"), s: () => trSess("garden-planner", "working", "working", `<div class="bar still"><i class="completed"></i><i class="completed"></i><i class="in_progress"></i><i></i></div>`) + trSess("recipe-box", "waiting", "needs you"),
   p: () => "<b>Sessions</b>, at the left, fills by itself: every session with its plan as a progress bar. <b>Yellow means it waits for you.</b> The window title says so too, so you can look away."},
  {t: "Look at what it made", at: () => $("gallery").closest(".panel"), s: () => `<div class="tr-duo"><div class="tr-th"><span>1</span><i></i><i></i><i></i></div><div class="tr-say">“Make this heading smaller.”</div></div>`,
   p: () => "Pages, pictures and Markdown files land in <b>Previews</b>, at the right. Open one, pin a comment where something is off, and copy your comments back to your agent."},
  {t: "Park it for later", at: () => $("later").closest(".panel"), s: () => `<div class="tr-in">Export the calendar as PDF</div>`,
   p: () => `An idea in the middle of something else? Type it in <b>Later</b>, at the left${V?.harness === "claude-code" ? ", or <kbd>/note</kbd> in Claude Code" : ""}. When you have time, copy your ideas back as one request.`},
];
function openTour(n = 0){
  try { localStorage.setItem(TOUR_KEY, "1"); } catch {}
  const c = TOUR[n], last = n === TOUR.length - 1;
  const w = popup("tour", `Quick look <small>${n + 1} of ${TOUR.length}</small>`, `<div class="tr-w"><div class="tr-show" aria-hidden="true">${c.s()}</div><h3>${c.t}</h3><p>${c.p()}</p>
    <div class="tr-foot"><div class="bar still" aria-hidden="true">${TOUR.map((_, i) => `<i class="${i <= n ? "completed" : ""}"></i>`).join("")}</div>${last ? "" : `<button class="btn" id="trSkip">Skip</button>`}${
    n ? `<button class="btn" id="trBack">Back</button>` : ""}<button class="btn on" id="trNext">${last ? "Start" : "Next"}</button></div></div>`);
  tourLit(c.at());
  const next = () => last ? closePopup() : openTour(n + 1), back = () => n && openTour(n - 1);
  w.querySelector("#trNext").onclick = next; w.querySelector("#trBack")?.addEventListener("click", back); w.querySelector("#trSkip")?.addEventListener("click", closePopup);
  w.onkeydown = ev => { if (ev.key === "Escape") return; ev.stopPropagation(); // Space on a button must not stop the rotation
    if (ev.key === "ArrowRight" && !last) next(); else if (ev.key === "ArrowLeft") back(); };
  w.querySelector("#trNext").focus();
}
if (document.querySelector('meta[name="isaya-ask-name"]')?.content === "1") openName(true);
else if (!tourSeen()) openTour();

/* shortcuts + background refresh */
KEYS.splice(KEYS.length - 3, 0, ["B", "Session board"]);
addEventListener("keydown", ev => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest("input, textarea, [contenteditable]") || $("dlg").open) return;
  if (ev.key.toLowerCase() === "b") { ev.preventDefault(); const p = $("boardPanel").closest(".panel"); p.classList.contains("drawer") ? closeDrawer() : openBoard(); }
});
loadHealth(); setInterval(() => { if (!document.hidden) loadHealth(); }, 15000);
renderLeft(); renderVault();
