// iSaya Terminal · part 3 of 7. The parts share one global scope and load in order (see index.html).
/* ---------- panels ---------- */
// project group of a folder; sessions without a project of their own (Claude's "scratch-…" folders) count as General
const projGroup = cwd => { const t = topic(cwd); return !t || /^scratch-/i.test(t) ? "General" : t; };
let BASE_TITLE = document.title; // changes with the name (7-board.js)
let showOldSess = false; const sessGrpOpen = new Set(); // projects whose older sessions are unfolded
// prompt cache per session (server reads Claude's transcripts): warm = the next message re-reads the context cheaply,
// cold (idle longer than the cache lifetime) = the whole context is loaded again at full price
let CACHE = {};
const fmtTok = n => n >= 1e9 ? (n / 1e9).toFixed(2) + "B" : n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(Math.round(n));
function cacheBadge(id){
  const c = CACHE[id]; if (!c || !c.ctx || Date.now() / 1000 - c.last > 86400) return "";
  const min = Math.ceil(c.left / 60), life = c.ttl === "1h" ? "1 hour" : "5 minutes";
  if (c.left > 0) return `<span class="cache ${min <= 10 ? "soon" : "warm"}" title="Prompt cache warm for ${min} more min (lifetime ${life} after the last reply). Sending now re-reads ${fmtTok(c.ctx)} tokens at the cheap cached rate.">● ${min}m · ${fmtTok(c.ctx)}</span>`;
  return `<span class="cache cold" title="Prompt cache is cold (idle longer than ${life}). The next message loads all ${fmtTok(c.ctx)} tokens of context again at full price. Consider a fresh session or /compact if the old context is not needed.">○ cold · ${fmtTok(c.ctx)}</span>`;
}
let PINC = {}; // lower-case preview path -> number of comment pins on it (6-tools.js)
let MDC = {}; // preview id -> {n, needs}: unfinished iSaya-md comments on that .md file (6-tools.js, GET /md/counts)
const mdcBadge = pid => { const c = pid && MDC[pid]; return c ? `<span class="mdcnt ${c.needs ? "needs" : ""}" title="${c.n} open comment${c.n > 1 ? "s" : ""} from iSaya md${c.needs ? `, ${c.needs} need${c.needs > 1 ? "" : "s"} you` : ""}">💬 ${c.n}</span>` : ""; };
let TITLES = {}; // session id -> session name (from Claude's transcripts); the project shows as a small tag beside it
let GROUPS = {}; // session id -> {group, source, auto}: the server decides (you > Claude's sidebar > project > General)
// Every session ever (the server's all-time index, GET /sessions). Sessions the feed does not hold come in as old rows:
// shown behind "show older", on selection and in their timeline; project names, recaps, board, designs and Later leave them out.
// Loaded once after the first poll, so a row never adds to counts the feed already made.
let oldTry = 0;
async function loadOldSessions(){
  let d = null; try { d = await (await fetch("/sessions")).json(); } catch {}
  if (!d || !d.ready) { if (oldTry < 6) setTimeout(loadOldSessions, 2000 * 2 ** oldTry++); return; } // still building: 2, 4, 8 ... s
  const fresh = Date.now() / 1000 - 300; // active in the last 5 min: the polls deliver it, an old row would count it twice
  for (const r of d.sessions) if (!S[r.id] && r.last < fresh) S[r.id] = {id: r.id, cwd: r.cwd, last: r.last, kind: r.kind === "wait" ? "stop" : r.kind,
    now: r.now || "", plan: [], recaps: r.recap ? [r.recap] : [], count: r.count, old: true};
  renderLeft();
}
// Before the first poll lands (its answer holds every recent event, which takes seconds right after a server start), the
// list shows the all-time index's rows as placeholders (pre), so the page is never empty. The first poll drops them before
// it ingests (dropEarlySessions), so nothing is counted twice; loadOldSessions then adds the older ones as usual.
let earlyTry = 0;
async function loadEarlySessions(){
  let d = null; try { d = await (await fetch("/sessions")).json(); } catch {}
  if (!firstLoad) return; // the first poll was faster: nothing to bridge
  if (!d || !d.ready) { if (earlyTry++ < 10) setTimeout(loadEarlySessions, 500); return; } // the index is still building
  for (const r of d.sessions) if (!S[r.id]) S[r.id] = {id: r.id, cwd: r.cwd, last: r.last, kind: r.kind, now: r.now || "", plan: [],
    recaps: r.recap ? [r.recap] : [], count: r.count, pre: true};
  topicCache.clear(); renderLeft();
}
function dropEarlySessions(){
  let n = 0; for (const id of Object.keys(S)) if (S[id].pre) { delete S[id]; n++; }
  if (n) topicCache.clear();
}
const NOW_GRACE = 180; // s: a session that just finished stays in the expanded panel's "Now" this long, so its result is easy to read
let GRP_SHOWN = []; // [group, its strongest source] for every group in the Sessions panel (the group picker lists them)
async function loadCache(){ // three independent fetches: one failing keeps the others
  const got = await Promise.allSettled(["/usage/cache", "/titles", "/groups"].map(async u => (await fetch(u)).json()));
  if (got[0].status === "fulfilled") CACHE = got[0].value;
  if (got[1].status === "fulfilled") TITLES = got[1].value;
  if (got[2].status === "fulfilled") GROUPS = got[2].value || {};
  renderLeft();
}
const getPins = () => { try { return new Set(JSON.parse(localStorage.getItem("isaya-pins") || "[]")); } catch { return new Set(); } };
// Live Feed filter chips
const FEEDF = {all: ["All", null], edit: ["Edits", ["edit", "artifact"]], run: ["Commands", ["run"]], fail: ["Errors", ["fail"]], wait: ["Needs you", ["wait"]], prompt: ["Prompts", ["prompt"]]};
let feedF = (() => { try { const f = localStorage.getItem("isaya-feedf"); return FEEDF[f] ? f : "all"; } catch { return "all"; } })();
function renderLeft(){
  const pins = getPins(), old = s => !pins.has(s.id) && s.id !== selected && Date.now() / 1000 - s.last > 48 * 3600;
  const all = Object.values(S).sort((a,b) => (pins.has(b.id) - pins.has(a.id)) || b.last - a.last), older = all.filter(old), hidden = older.length;
  const list = all.filter(s => !old(s)); // grouped by project below; the older ones follow apart, newest first (showOldSess)
  const gOf = s => GROUPS[s.id]?.group || projGroup(s.cwd); // projGroup: only while the server has not answered
  const working = all.filter(s => status(s) === "working").length;
  $("sessMeta").textContent = `${working} working · ${all.length}`;
  // sessions waiting for you show in the window title, so the taskbar tells you even while you work elsewhere
  const waiting = all.filter(s => status(s) === "waiting").length, title = waiting ? `(${waiting}) needs you · ${BASE_TITLE}` : BASE_TITLE;
  if (document.title !== title) document.title = title;
  const wide = isOpen("sessions");
  if (!all.length) $("sessions").innerHTML = `<div class="empty">No sessions yet. Start your agent (for example Claude Code) in any folder: it shows up here within a few seconds, with its plan and progress.</div>` + pastLine() + vaultLine();
  // one group per project. Shown: sessions that are working / need you / pinned / selected; if none, the most recent one.
  // The rest fold behind "+ N more" (per project, sessGrpOpen). Expand shows every session, live ones first in "Now" (below).
  const live = s => ["working", "waiting"].includes(status(s)) || pins.has(s.id) || s.id === selected, groups = new Map();
  for (const s of list) { const g = gOf(s); groups.has(g) || groups.set(g, []); groups.get(g).push(s); }
  const gkey = ss => [ss.some(s => ["working", "waiting"].includes(status(s))) ? 1 : 0, Math.max(...ss.map(s => s.last))];
  const order = [...groups].sort(([, a], [, b]) => { const x = gkey(a), y = gkey(b); return y[0] - x[0] || y[1] - x[1]; });
  const pick = new Map(order.map(([g, ss]) => [g, [...ss]])); // the group picker lists every group on screen, older rows too
  if (showOldSess) for (const s of older) { const g = gOf(s); pick.has(g) || pick.set(g, []); pick.get(g).push(s); }
  GRP_SHOWN = [...pick].map(([g, ss]) => [g, GSRC.find(x => ss.some(s => GROUPS[s.id]?.source === x)) || ""]);
  // older than 48 h: one list by last use (not by group), a day line where the date changes; the bar above it stays
  // at the top of the panel while you scroll through them, so folding them away is always one click
  let day = "", olderHtml = "";
  if (hidden) olderHtml = `<div class="oldhead ${showOldSess ? "open" : ""}" id="oldSess" title="${showOldSess ? "Fold away" : "Show"} the sessions idle for more than 48 h">Older than 48 h<span>${hidden}</span><b>${showOldSess ? "▴ Fold" : "▸ Show"}</b></div>`
    + (showOldSess ? older.map(s => { const d = dayOf(s.last), line = d !== day ? `<div class="sday">${d}</div>` : ""; day = d; return line + sessCard(s, true); }).join("")
      + `<div class="oldlink" id="oldFold">▴ Fold older sessions</div>` : "");
  olderHtml += pastLine() + vaultLine();
  // expanded: "Now" on top holds every session that works, needs you or finished in the last NOW_GRACE s, from all groups,
  // so a long group never pushes another group's live session out of sight. Steady order (group, then title), so cards do
  // not swap places while they work; the groups below hold the rest. Pinned / selected stay in their groups (no jump on click).
  const hot = s => ["working", "waiting"].includes(status(s)) || (["stop", "done"].includes(s.kind) && Date.now() / 1000 - s.last < NOW_GRACE);
  const name = s => TITLES[s.id] || topic(s.cwd);
  const now = wide ? list.filter(hot).sort((a, b) => gOf(a).localeCompare(gOf(b)) || name(a).localeCompare(name(b)) || a.id.localeCompare(b.id)) : [];
  const inNow = new Set(now.map(s => s.id));
  const nowHtml = now.length ? `<div class="sgrp snow" title="Working, needs you, or finished in the last ${NOW_GRACE / 60} min">Now<span>${now.length}</span></div>`
    + now.map(s => sessCard(s, true, true)).join("") + `<div class="snowend"></div>` : "";
  if (all.length) $("sessions").innerHTML = nowHtml + order.map(([g, gs]) => {
    const ss = inNow.size ? gs.filter(s => !inNow.has(s.id)) : gs;
    if (!ss.length) return "";
    const top = ss.filter(live), show = wide || sessGrpOpen.has(g) ? ss : top.length ? top : ss.slice(0, 1), rest = ss.length - (top.length ? top : ss.slice(0, 1)).length;
    const srcs = GSRC.filter(x => ss.some(s => GROUPS[s.id]?.source === x)); // you · sidebar · project, in that order
    const badge = srcs.some(x => x !== "project") ? `<i class="gsrc" title="Group from: ${esc(srcs.map(x => GSRC_LONG[x]).join(" · "))}">${esc(srcs.join(" · "))}</i>` : ""; // project / General groups show no badge
    const fold = !wide && rest > 0; // click the project label to unfold / fold its other sessions (stays at the top, no scrolling)
    return `<div class="sgrp ${fold ? "smore" : ""}" ${fold ? `data-g="${esc(g)}" title="${sessGrpOpen.has(g) ? "Fold away the older sessions" : `Show ${rest} more`}"` : ""}>${esc(g)}<span>${ss.length > 1 ? ss.length : ""}</span>${badge}${fold ? `<b>${sessGrpOpen.has(g) ? "▾" : `▸ +${rest}`}</b>` : ""}</div>` + show.map(s => sessCard(s)).join("");
  }).join("") + olderHtml;
  function sessCard(s, withGroup, inNowList){ // withGroup: rows outside their group (older list, "Now") name it beside the title; inNowList: idle = just finished
    const st = status(s), steps = wide ? s.plan : s.plan.filter(p => p.s !== "completed").slice(0,3);
    return `<div class="sess ${selected===s.id?"sel":""}" data-id="${esc(s.id)}">
      <div class="row"><button class="pin ${pins.has(s.id) ? "on" : ""}" data-pin="${esc(s.id)}" title="${pins.has(s.id) ? "Unpin" : "Pin to the top"}">${pins.has(s.id) ? "★" : "☆"}</button><span class="nm" title="${esc(TITLES[s.id] || topic(s.cwd))} · ${esc(s.cwd)}${GROUPS[s.id]?.group ? ` · group: ${esc(GROUPS[s.id].group)} (${esc(GSRC_LONG[GROUPS[s.id].source] || "General")})` : ""}">${esc(TITLES[s.id] || topic(s.cwd))}</span>${withGroup ? `<span class="og">${esc(gOf(s))}</span>` : ""}${cacheBadge(s.id)}<button class="grp ${$("grpPick")?.dataset.sid === s.id ? "on" : ""}" data-grp="${esc(s.id)}" title="Group (G)">▤</button><button class="tl" data-tl="${esc(s.id)}" title="Timeline (T)">⧗</button><span class="tag ${st}">${st==="waiting"?"needs you":inNowList && st==="idle"?"finished":st}</span></div>
      ${typeof goalLine === "function" ? goalLine(s) : ""}<div class="now">${esc(s.now) || "&nbsp;"}</div>
      ${s.plan.length ? `<div class="bar ${st === "working" ? "" : "still"}">${s.plan.map(p => `<i class="${stepState(p)}" title="${esc(p.t)}"></i>`).join("")}</div>
      <ul class="plan">${steps.map(p => `<li class="${stepState(p)}">${p.s==="in_progress"?"▸":p.s==="completed"?"✓":"○"} ${esc(p.t)}</li>`).join("")}</ul>` : ""}
      <div class="more">${esc(s.cwd)} · ${s.count} actions · last ${whenAt(s.last)}${s.recaps[0] ? `<br>Last finished: ${esc(s.recaps[0].summary)}` : ""}</div>
      </div>`;
  }
  const foldOld = () => { showOldSess = !showOldSess; renderLeft(); if (!showOldSess) $("oldSess")?.scrollIntoView({block: "nearest"}); };
  if (hidden) $("oldSess").onclick = foldOld;
  if ($("oldFold")) $("oldFold").onclick = foldOld;
  document.querySelector("#sessions [data-past]")?.addEventListener("click", openPast);
  document.querySelector("#sessions [data-vault]")?.addEventListener("click", openVaultOn);
  document.querySelectorAll(".smore").forEach(m => m.onclick = () => { const g = m.dataset.g; sessGrpOpen.has(g) ? sessGrpOpen.delete(g) : sessGrpOpen.add(g); renderLeft(); });
  document.querySelectorAll(".sess").forEach(c => c.onclick = () => { selected = selected === c.dataset.id ? null : c.dataset.id; renderAll(); });
  document.querySelectorAll(".sess .pin").forEach(b => b.onclick = ev => { ev.stopPropagation(); const p = getPins(), id = b.dataset.pin; p.has(id) ? p.delete(id) : p.add(id);
    try { localStorage.setItem("isaya-pins", JSON.stringify([...p])); } catch {} renderLeft(); });
  document.querySelectorAll(".sess .tl").forEach(b => b.onclick = ev => { ev.stopPropagation(); openTimeline(b.dataset.tl); });
  document.querySelectorAll(".sess .grp").forEach(b => b.onclick = ev => { ev.stopPropagation(); $("grpPick")?.dataset.sid === b.dataset.grp ? closeGrpPick() : openGrpPick(b.dataset.grp); });
  if ($("grpPick")) placeGrpPick($("grpPick")); // the cards were just rebuilt: follow the new button (or close)
  document.querySelectorAll(".sess [data-goal]").forEach(b => b.onclick = ev => { ev.stopPropagation(); editGoal(b.dataset.goal); });

  const kinds = (FEEDF[feedF] || FEEDF.all)[1], shown = events.filter(e => (!selected || e.session === selected) && e.kind !== "other" && (!kinds || kinds.includes(e.kind)));
  $("feedChips").innerHTML = Object.entries(FEEDF).map(([k, [l]]) => `<button class="fchip ${feedF === k ? "on" : ""}" data-f="${k}">${l}</button>`).join("");
  document.querySelectorAll("#feedChips .fchip").forEach(b => b.onclick = ev => { ev.stopPropagation(); feedF = b.dataset.f; try { localStorage.setItem("isaya-feedf", feedF); } catch {} renderLeft(); });
  if (!shown.length) $("feed").innerHTML = `<div class="empty">Nothing here${kinds ? " for this filter" : " yet"}.</div>`;
  $("feedMeta").textContent = selected ? topic(S[selected]?.cwd) : "all sessions";
  const seen = feedTop; feedTop = Math.max(feedTop, events.length ? events.at(-1).id : -1);
  if (shown.length) $("feed").innerHTML = shown.slice(isOpen("feed") ? -600 : -150).reverse().map(e => `
    <div class="tr ${e.id > seen && seen >= 0 ? "fresh" : ""}" title="${esc(e.cmd || e.file || e.summary)}"><span class="t">${hhmm(e.ts)}</span>
    <span class="x">${esc(e.summary)}<small>${esc(topic(e.cwd))}${e.sub?" · helper":""}</small></span>
    <span class="k" style="color:${KC[e.kind]||"#8b8a86"}">${e.kind === "done" ? "finished" : e.kind}</span></div>`).join("");
}

/* ---------- group picker: file a session under another group (saved in the shared data folder: groups.json, written by the server) ---------- */
const GSRC = ["you", "sidebar", "project"], GSRC_LONG = {you: "you (picked in iSaya)", sidebar: "Claude's sidebar", project: "project folder"};
const AUTO_SRC = {sidebar: "Claude sidebar", project: "project", general: "General"};
function closeGrpPick(){ $("grpPick")?.remove(); document.querySelectorAll(".sess .grp.on").forEach(b => b.classList.remove("on")); }
function openGrpPick(sid, focus = false){
  closeGrpPick(); const s = S[sid]; if (!s) return;
  const cur = GROUPS[sid], now = cur?.group || projGroup(s.cwd), auto = cur?.auto, rows = [...GRP_SHOWN];
  if (auto && !rows.some(([g]) => g === auto.group)) rows.push([auto.group, auto.source === "general" ? "" : auto.source]);
  const p = document.createElement("div"); p.id = "grpPick"; p.dataset.sid = sid;
  p.innerHTML = `<h4>Group</h4><div class="gp-rows">${rows.map(([g, src]) => `<button class="gp-r ${g === now ? "on" : ""}" data-g="${esc(g)}"><i>${g === now ? "●" : "○"}</i><span>${esc(g)}</span><small>${esc(src)}</small></button>`).join("")}</div>
    <input class="gp-new" type="text" maxlength="60" placeholder="+ New group…">` + (cur?.source === "you" && auto
    ? `<div class="gp-sep"></div><button class="gp-r gp-auto" data-auto="1"><i>↺</i><span>Automatic <small>(${esc(AUTO_SRC[auto.source] || "General")})</small></span></button>` : "");
  document.body.appendChild(p); if (!placeGrpPick(p)) return;
  p.querySelectorAll(".gp-r").forEach(r => r.onclick = () => r.dataset.auto ? pickGroup(sid, null) : r.dataset.g === now ? closeGrpPick() : pickGroup(sid, r.dataset.g));
  const inp = p.querySelector(".gp-new"); if (focus) inp.focus();
  inp.onkeydown = ev => { if (ev.key === "Enter") { ev.preventDefault(); const v = inp.value.trim(); if (v) pickGroup(sid, v); } }; // Esc: the listener below
}
function placeGrpPick(p){ // anchored by session id: the cards are rebuilt often, so look the button up each time
  const btn = document.querySelector(`.sess .grp[data-grp="${CSS.escape(p.dataset.sid)}"]`);
  if (!btn) { closeGrpPick(); return false; } // its card is folded away or filtered out
  btn.classList.add("on"); // keeps the button visible while its picker is open
  const r = btn.getBoundingClientRect(), w = p.offsetWidth, h = p.offsetHeight; // below, right edges aligned; above if no room
  const y = r.bottom + 4 + h > innerHeight - 8 ? Math.max(8, r.top - h - 4) : r.bottom + 4;
  const x = Math.max(8, Math.min(r.right - w, innerWidth - w - 8));
  p.style.left = x + scrollX + "px"; p.style.top = y + scrollY + "px"; return true;
}
async function pickGroup(sid, group, undo = true){
  const prev = GROUPS[sid]?.source === "you" ? GROUPS[sid].group : null; // what Undo puts back (null = automatic)
  let r; try { r = await isayaPost("/session/group", {id: sid, group}); } catch { return note("Server not reachable"); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { closeGrpPick(); return note("Group not saved: " + (d.reason || d.error || r.status), 5000); }
  GROUPS[sid] = d; closeGrpPick(); renderLeft();
  if (undo) undoable(`Moved to ${d.group}`, () => pickGroup(sid, prev, false)); // the change is saved already: Undo reverts it (7-board.js)
}
addEventListener("keydown", ev => { if (ev.key === "Escape" && $("grpPick")) { ev.preventDefault(); ev.stopPropagation(); closeGrpPick(); } }, true); // before the drawer's Esc
addEventListener("pointerdown", ev => { if ($("grpPick") && !ev.target.closest("#grpPick, .sess .grp")) closeGrpPick(); });

function renderRight(){
  const recaps = Object.values(S).filter(s => selected ? s.id === selected : !s.old).flatMap(s => s.recaps.map(r => ({...r, proj: topic(s.cwd)}))).sort((a,b) => b.ts - a.ts);
  $("doneMeta").textContent = recaps.length ? `${recaps.length} done` : "";
  if (recaps.length) $("done").innerHTML = recaps.slice(0, 30).map(r => `<div class="it"><svg viewBox="0 0 24 24"><path d="M4 12l5 5L20 6"/></svg>
    <div>${esc(r.recap || r.summary)}<small>${esc(r.proj)} · ${hhmm(r.ts)}</small></div></div>`).join("");

  const selTopic = selected && topic(S[selected]?.cwd), all = (pvAllOn ? projFiles : [...previews.values()]).filter(e => !selected || topic(e.cwd) === selTopic).filter(e => !APP_SHELL.test(e.preview) && !gone.has(e.preview.toLowerCase())).sort((a,b) => b.ts - a.ts);
  // search box + type filter
  const q = pvQ.toLowerCase(), ext = e => e.preview.split(".").pop().toLowerCase(), TY = {html: ["html", "htm"], img: ["png", "jpg", "jpeg", "gif", "webp", "svg"], md: ["md"], db: ["db", "sqlite", "sqlite3", "db3"]};
  $("pvTypes").innerHTML = [["all", "All"], ["html", "HTML"], ["img", "Images"], ["md", "MD"], ["db", "DB"]].map(([k, l]) => `<button class="fchip ${pvType === k ? "on" : ""}" data-t="${k}">${l}</button>`).join("");
  document.querySelectorAll("#pvTypes .fchip").forEach(b => b.onclick = ev => { ev.stopPropagation(); pvType = b.dataset.t; renderRight(); });
  const filtered = all.filter(e => (pvType === "all" || TY[pvType].includes(ext(e))) && (!q || base(e.preview).toLowerCase().includes(q) || topic(e.cwd).toLowerCase().includes(q)));
  if (filtered.length !== all.length) { all.length = 0; all.push(...filtered); }
  const isMd = e => e.preview.toLowerCase().endsWith(".md"), md = all.filter(isMd), db = all.filter(e => OPEN_ONLY.test(e.preview)), pv = all.filter(e => !isMd(e) && !OPEN_ONLY.test(e.preview)).slice(0, isOpen("gallery") ? 80 : 24);
  const fileUrl = e => "/file?id=" + encodeURIComponent(e.pid || "") + "&t=" + Math.floor(e.ts); // files are named by their preview id, never a path
  $("galEmpty").style.display = all.length ? "none" : ""; $("pvMeta").textContent = (pvAllOn ? "all files · " : "") + (all.length ? `${selTopic ? selTopic + " · " : ""}${pv.length} visual · ${md.length} md${db.length ? ` · ${db.length} db` : ""}` : "");
  // rebuilding the gallery reloads every live preview, so only rebuild when its content really changed
  const galKey = [pvQ, pvType, pvAllOn, selTopic, mdOpen, dbOpen, isOpen("gallery"), JSON.stringify(MDC), ...all.map(e => e.preview + Math.floor(e.ts) + ":" + (PINC[e.preview.toLowerCase()] || 0))].join("|");
  if (galKey === lastGalKey) return; lastGalKey = galKey;
  $("gallery").classList.toggle("mdlist", mdOpen || dbOpen);
  if (dbOpen) { // databases are never previewed: a row only opens iSaya-db, by the id the server listed
    const dbIcon = `<svg viewBox="0 0 24 24">${APP_INFO["isaya-db"].icon}</svg>`;
    $("gallery").innerHTML = `<div class="mdback" id="mdBack">← Back to previews <span>${db.length} databases</span></div>` + db.map(e =>
      `<div class="mdrow dbrow" data-pid="${esc(e.pid || "")}">${dbIcon}
        <div><b>${esc(base(e.preview))}</b><small>${esc(topic(e.cwd))} · ${hhmm(e.ts)}</small></div>${e.pid ? `<button class="toapp" data-pid="${esc(e.pid)}" title="Open in iSaya db">${dbIcon}</button>` : ""}</div>`).join("");
    $("mdBack").onclick = () => { dbOpen = false; renderRight(); };
    document.querySelectorAll(".dbrow").forEach(r => r.onclick = () => r.dataset.pid && openApp("isaya-db", r.dataset.pid));
    document.querySelectorAll(".dbrow .toapp").forEach(b => b.onclick = ev => { ev.stopPropagation(); openApp("isaya-db", b.dataset.pid); });
    thumbIO.disconnect(); return;
  }
  if (mdOpen) {
    $("gallery").innerHTML = `<div class="mdback" id="mdBack">← Back to previews <span>${md.length} Markdown files</span></div>` + md.map(e =>
      `<div class="mdrow" data-url="${fileUrl(e)}" data-ext="md" data-name="${esc(base(e.preview))}" data-pid="${esc(e.pid || "")}"><svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>
        <div><b>${esc(base(e.preview))}</b><small>${e.src ? `${esc(e.src.project)} <span class="src ${esc(e.src.where)}">${esc(e.src.where)}</span>` : esc(topic(e.cwd))} · ${hhmm(e.ts)}</small></div>${mdcBadge(e.pid)}${e.pid ? `<button class="toapp" data-pid="${esc(e.pid)}" title="Open in iSaya md"><svg viewBox="0 0 24 24">${APP_INFO["isaya-md"].icon}</svg></button>` : ""}</div>`).join("");
    $("mdBack").onclick = () => { mdOpen = false; renderRight(); };
    document.querySelectorAll(".mdrow .toapp").forEach(b => b.onclick = ev => { ev.stopPropagation(); openApp("isaya-md", b.dataset.pid); });
  } else {
    $("gallery").innerHTML = (md.length ? `<div class="thumb folder" id="mdFolder"><div class="frame"><svg viewBox="0 0 24 24"><path d="M3 7h6l2 2h10v10H3z"/></svg><span>.md</span></div>
      <div class="cap">Markdown · ${md.length}</div></div>` : "") + (db.length ? `<div class="thumb folder" id="dbFolder"><div class="frame"><svg viewBox="0 0 24 24">${APP_INFO["isaya-db"].icon}</svg><span>.db</span></div>
      <div class="cap">Databases · ${db.length}</div></div>` : "") + pv.map(e => {
      const url = fileUrl(e), ext = e.preview.split(".").pop().toLowerCase();
      const inner = ["html","htm"].includes(ext) ? `<img class="hth" data-th="${url.replace("/file?", "/thumb?")}" alt="">` : `<img src="${url}" loading="lazy">`;
      return `<div class="thumb" data-url="${url}" data-ext="${esc(ext)}" data-name="${esc(base(e.preview))}"><div class="frame">${inner}</div><div class="cap">${esc(base(e.preview))}</div>${PINC[e.preview.toLowerCase()] ? `<span class="pinc" title="Comment pins on this file">📍${PINC[e.preview.toLowerCase()]}</span>` : ""}<a class="ext" href="${url}" target="_blank" rel="noopener noreferrer" title="Open in the browser">↗</a></div>`;
    }).join("");
    if (md.length) $("mdFolder").onclick = ev => { ev.stopPropagation(); mdOpen = true; renderRight(); };
    if (db.length) $("dbFolder").onclick = ev => { ev.stopPropagation(); dbOpen = true; renderRight(); };
  }
  document.querySelectorAll(".thumb:not(.folder), .mdrow").forEach(t => t.onclick = () => openPreview(t.dataset));
  thumbIO.disconnect(); document.querySelectorAll("#gallery img.hth").forEach(i => thumbIO.observe(i));
}
let mdOpen = false, dbOpen = false, lastGalKey = "", pvQ = "", pvType = "all";
$("pvQ").oninput = () => { pvQ = $("pvQ").value.trim(); renderRight(); };
$("gallery").addEventListener("click", ev => { if (ev.target.closest(".ext")) ev.stopPropagation(); }, true);
// "All files": every viewable file inside the project folders (server scans them), not only files a session wrote
let pvAllOn = (() => { try { return localStorage.getItem("isaya-pvall") === "1"; } catch { return false; } })(), projFiles = [];
async function loadProjFiles(){ if (!pvAllOn) return; try { projFiles = (await (await fetch("/projectfiles")).json()).files; renderRight(); } catch {} }
$("pvAll").classList.toggle("on", pvAllOn);
$("pvAll").onclick = ev => { ev.stopPropagation(); pvAllOn = !pvAllOn; $("pvAll").classList.toggle("on", pvAllOn);
  try { localStorage.setItem("isaya-pvall", pvAllOn ? "1" : "0"); } catch {} pvAllOn ? loadProjFiles() : renderRight(); };
loadProjFiles(); setInterval(() => { if (!document.hidden) loadProjFiles(); }, 15000); // new files made outside a session show within ~30 s
// HTML previews show a still picture (server: thumbs.py screenshots the page once, cached). The live page only runs
// when you open it. The picture loads when its tile first comes on screen; 202 = still being made, ask again soon.
async function loadThumb(img, tries = 0){
  try { const r = await fetch(img.dataset.th); if (r.status === 200) { img.src = URL.createObjectURL(await r.blob()); img.classList.add("ok"); return; }
    if (r.status === 202 && tries < 60 && img.isConnected) setTimeout(() => loadThumb(img, tries + 1), 2500); } catch {}
}
// every tile asks right away (not only when scrolled into view): the server makes the pictures one by one in the
// background, so they are ready by the time you look. thumbIO keeps its name; it just doesn't wait for visibility.
const thumbIO = {observe: img => loadThumb(img), disconnect(){}};

const modOpen = new Set(); // mods whose command list is unfolded in the expanded Mods drawer
// commands come from the person's cheat sheet (server: cheatsheet.py) plus the mod's own skills; click one to copy it
// the sheet keeps itself up to date after one yes (askCheats); without it, or when that did not work, a button writes what is missing
const cheatN = n => `${n} mod${n > 1 ? "s" : ""}`;
function cheatBar(){ const c = V.cheats; if (!c) return "";
  if (c.problem) return `<div class="modwait">Cheat sheet: ${esc(c.problem)}</div>`;
  const n = c.missing.length, names = esc(c.missing.join(", "));
  const line = !n ? "" : c.waiting ? `<div class="modwait">Your agent is writing the commands of ${names}.</div>`
    : c.auto && !c.button ? `<div class="modwait">New: ${names}. The next session you start adds ${n > 1 ? "their" : "its"} commands.</div>` : "";
  const ask = n && (!c.auto || c.button || c.waiting) ? `<button class="btn" data-cheat="write" title="Opens a session with the command typed in: press Enter there">Add the commands of ${cheatN(n)}</button>` : "";
  // what iSaya wrote about an uninstalled mod goes by itself; only the person's own text waits for an answer
  const gone = c.gone.map(m => `<div class="modwait">${esc(m.name)} is uninstalled, but the cheat sheet still has your own text about it.</div>
    <div class="mask"><button class="btn" data-cheat="remove" data-id="${esc(m.id)}" title="Takes its section and its lines under When to use what out of the file">Remove it</button>
    <button class="btn" data-cheat="keep" data-id="${esc(m.id)}" title="Leaves the text as it is and does not ask again">Keep it</button></div>`).join("");
  return gone + line + (ask || isOpen("mods") ? `<div class="mask">${ask}${isOpen("mods") ? `<button class="btn ${c.auto ? "on" : ""}" data-cheat="auto" aria-pressed="${!!c.auto}" title="When a mod is new or updated, the next session you start lists its commands with a small helper">Cheat sheet updates itself: ${c.auto ? "on" : "off"}</button>
    <button class="btn" data-cheat="open" title="${esc(c.file)}">Open cheat sheet</button>` : ""}</div>` : ""); }
async function cheatDo(body){
  try { const r = await isayaPost("/cheatsheet", body), d = await r.json().catch(() => ({}));
    if (!r.ok) return note(d.error || "That did not work");
    if (d.cheats) V.cheats = d.cheats;
    if (d.mode === "opened") note("A new session opens: press Enter there", 5000);
    else if (d.mode === "copy") { navigator.clipboard?.writeText(d.prompt).catch(() => {}); note("Copied — paste it to your agent", 5000); }
    else if (d.reason) note(d.reason, 5000);
    else if (d.pid) openPreview({url: "/file?id=" + encodeURIComponent(d.pid), ext: "md", name: d.name, pid: d.pid}); // to change it: "Open in iSaya md" there
    renderVault();
  } catch { note("Server not reachable"); } }
// sessions from before the install (server: pastsessions.py): one popup, then a line at the end of the Sessions list
let pastAsked = false;
const pastN = n => `${n} session${n === 1 ? "" : "s"}`;
function pastLine(){ const p = V?.past; if (!p) return "";
  if (p.phase === "later") return `<div class="oldlink" data-past="1">+ Add ${p.found ? pastN(p.found) : `${p.archived} archived session${p.archived === 1 ? "" : "s"}`} from before iSaya</div>`;
  if (p.phase === "reading") return `<div class="oldlink still">Reading older sessions: ${p.read}</div>`;
  return p.phase === "ready" ? `<div class="oldlink still">${pastN(p.read)} from before iSaya come in at the next start</div>` : ""; }
// the session vault is off: one line at the end of the Sessions list, until it is on or a person says no
const VAULT_NO = "isaya-vault-no";
function vaultLine(){ let no = true; try { no = localStorage.getItem(VAULT_NO) === "1"; } catch {}
  return no || V?.copies?.on !== false ? "" : `<div class="oldlink still">Keep a copy of every session <button class="btn" data-vault="1">Turn on</button></div>`; }
function openVaultOn(){ const c = V.copies;
  const w = popup("vaulton", "Keep a copy of every session", `<div class="nm-w"><div class="us-sum">Your agent deletes old sessions after a while. The vault keeps them, so you can still search them later.</div>
    <div class="us-note">The copies stay on this computer, in the folder below. They hold whole conversations and take about as much space again as your agent's own history.</div>
    <div class="us-note"><label for="vaIn">Folder</label></div><input id="vaIn" type="text" spellcheck="false" value="${esc(c.folder)}" placeholder="Full path of a new folder">
    <div class="nm-err" id="vaErr" role="alert">${esc(c.reason)}</div>
    <div class="sf-foot"><button class="btn" id="vaNo">No, hide this</button><button class="btn on" id="vaYes">Turn on</button></div></div>`);
  const input = w.querySelector("#vaIn"), yes = w.querySelector("#vaYes"), err = w.querySelector("#vaErr");
  input.onkeydown = ev => { if (ev.key !== "Escape") ev.stopPropagation(); if (ev.key === "Enter") yes.click(); };
  w.querySelector("#vaNo").onclick = () => { try { localStorage.setItem(VAULT_NO, "1"); } catch {} closePopup(); renderLeft(); note("Turn it on later with: python isaya.py install", 5000); };
  yes.onclick = async () => { yes.disabled = true;
    try { const r = await isayaPost("/vault/on", {folder: input.value.trim()}), d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || "That did not work");
      V.copies = d; closePopup(); renderLeft(); note("On. The first copy is being made", 4000);
    } catch (e) { err.textContent = e instanceof TypeError ? "The server is not answering." : e.message; yes.disabled = false; } };
  yes.focus(); }
function askPast(){ const p = V?.past;
  if (pastAsked || p?.phase !== "ask" || $("popwin") || !tourSeen() || document.hidden) return;
  pastAsked = true; openPast(); }
function openPast(){ const p = V.past;
  const w = popup("past", "Your older sessions", `<div class="nm-w"><div class="us-sum" id="paN"></div>
    <div class="us-note">iSaya reads them on this computer, slowly in the background. No AI, no tokens. It keeps what it keeps of new sessions: prompts, commands, file names and finished tasks, never file contents. They show up the next time you open iSaya Terminal.</div>
    <label class="pa-arch" id="paArch"><input type="checkbox" id="paA"><span></span></label>
    <div class="us-note"><label for="paIn">Are there more in another folder?</label></div><input id="paIn" type="text" spellcheck="false" placeholder="Full path of a .claude folder">
    <div class="nm-err" id="paErr" role="alert"></div>
    <div class="sf-foot"><button class="btn" id="paNo">Not now</button><button class="btn on" id="paYes"></button></div></div>`);
  const input = w.querySelector("#paIn"), yes = w.querySelector("#paYes"), folder = () => input.value.trim();
  const arch = w.querySelector("#paA");
  const show = () => { const {found, archived} = V.past;
    w.querySelector("#paN").textContent = found ? `Found ${pastN(found)} from before iSaya. Add them?` : archived ? "Every session from before iSaya is archived." : "No sessions from before iSaya here.";
    w.querySelector("#paArch").hidden = !archived; w.querySelector("#paArch span").textContent = `${found ? "Also add" : "Add"} ${archived} archived one${archived === 1 ? "" : "s"}`;
    yes.textContent = folder() ? "Look there" : "Yes, add them"; yes.disabled = !folder() && !found && !(archived && arch.checked); };
  arch.onchange = show;
  let there = p.folder || null;
  const send = async body => { try { const r = await isayaPost("/past", body), d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || "That did not work"); V.past = d; return true; }
    catch (e) { w.querySelector("#paErr").textContent = e instanceof TypeError ? "The server is not answering." : e.message; return false; } };
  input.oninput = show; show(); input.onkeydown = ev => { if (ev.key !== "Escape") ev.stopPropagation(); if (ev.key === "Enter") yes.click(); };
  w.querySelector("#paNo").onclick = async () => { if (await send({answer: "no"})) { closePopup(); renderLeft(); } };
  yes.onclick = async () => {
    if (folder()) { const f = folder(); if (await send({folder: f})) { there = f; input.value = ""; w.querySelector("#paErr").textContent = ""; show(); } return; }
    if (await send({answer: "yes", archived: arch.checked, ...(there ? {folder: there} : {})})) { closePopup(); renderLeft(); note("Reading them in the background", 4000); } };
  yes.focus(); }
let cheatsAsked = false; // at most once per page, and never over another window; the answer is kept on the server
function askCheats(){ const c = V?.cheats;
  if (cheatsAsked || !c || c.problem || c.auto !== null || !c.missing.length || $("popwin") || !tourSeen() || document.hidden) return;
  cheatsAsked = true; const n = c.missing.length;
  const w = popup("cheats", "Your mods' commands", `<div class="nm-w"><div class="us-sum">You have ${cheatN(n)} whose commands iSaya does not know yet: ${esc(c.missing.join(", "))}. Shall your agent list them, with a short explanation for each?</div>
    <div class="us-note">A small helper does it in the next session you start, about 15 seconds per new or updated mod. It uses a little of your usage and opens or changes nothing else. You can switch this off in the Mods panel.</div>
    <div class="sf-foot"><button class="btn" id="chNo">Not now</button><button class="btn on" id="chYes">Yes, keep it up to date</button></div></div>`);
  w.querySelector("#chNo").onclick = () => { closePopup(); cheatDo({auto: false}); };
  w.querySelector("#chYes").onclick = () => { closePopup(); cheatDo({auto: true}).then(() => note("The next session you start adds them", 4000)); }; }
// one line per command; its options are small buttons beside it: a click copies the command with that option
const cmdText = s => s.split(" / ")[0].split("<")[0].trim();
const cmdRow = c => `<div class="mc" data-copy="${esc(cmdText(c.cmd))}" title="Click to copy"><div><code>${esc(c.cmd)}</code>${(c.opts || []).map(o =>
  `<button class="mopt" data-copy="${esc(o[0] === "<" ? cmdText(c.cmd) : `${c.cmd} ${o}`)}" title="Copy ${esc(c.cmd)} ${esc(o)}">${esc(o)}</button>`).join("")}</div><span>${esc(c.desc)}</span></div>`;
const modCmds = m => `<div class="mcmds">${(m.cmds || []).length ? m.cmds.map(cmdRow).join("") : `<div class="mc"><span>${V.cheats?.missing.includes(m.name) ? "Its commands are not listed yet." : "No slash commands."}</span></div>`}${
  m.sheet === "ai" ? `<div class="mc by">Written by a small model from the mod's own texts. Your changes in the cheat sheet stay.</div>` : ""}</div>`;
function renderVault(){
  if (!V) return;
  $("deck").innerHTML = V.skills.length ? V.skills.map(s => `<div class="card" data-copy="/${esc(s.name)}" title="${esc(s.desc)}"><span class="play">▶</span>
    <button class="flow" data-flow="${esc(s.name)}" title="Show this skill as a flow (its steps + token use)">⌥</button>
    <div class="nm">/${esc(s.name)}</div><div class="src">${esc(s.source)}</div><div class="d">${esc(s.desc)}</div></div>`).join("")
    : `<div class="empty">No skills found. Skills live in ~/.claude/skills/&lt;name&gt;/SKILL.md, in a project's .claude/skills, or come with a mod.</div>`;
  document.querySelectorAll(".card").forEach(c => c.onclick = () => copy(c.dataset.copy));
  document.querySelectorAll(".card .flow").forEach(b => b.onclick = ev => { ev.stopPropagation(); openSkillFlow(b.dataset.flow); });
  const pend = V.pending || {}, npend = Object.keys(pend).length;
  $("modMeta").textContent = `${V.mods.filter(m => m.enabled).length} on · ${V.hooks} hooks${npend ? ` · ${npend} queued` : ""}`;
  $("mods").innerHTML = (isOpen("mods") ? `<div class="more" style="display:block;margin-bottom:8px">Switches turn a mod on or off. While an agent is working, changes wait until every session is idle.</div>` : "")
    + (npend ? `<div class="modwait">⏳ ${npend} change${npend > 1 ? "s" : ""} queued — applied when your agent is idle${V.busy?.length ? ` (busy: ${esc([...new Set(V.busy)].join(", "))})` : ""}</div>` : "")
    + (V.modlog?.[0] && Date.now() / 1000 - V.modlog[0].ts < 120 ? `<div class="modwait ok">${esc(V.modlog[0].msg)}</div>` : "")
    + cheatBar()
    + V.mods.map(m => { const q = m.id in pend, want = q ? pend[m.id] : m.enabled;
    return `<div class="mod" title="${esc(m.desc)}"><span class="dot ${want ? "on" : ""} ${q ? "queued" : ""}"></span><button class="tog ${want ? "on" : ""} ${q ? "queued" : ""}" data-id="${esc(m.id)}" data-want="${!want}"
      title="${q ? "Queued: click again to cancel" : want ? "Turn off" : "Turn on"}"><i></i></button>
    <span class="nm">${isOpen("mods") ? `<button class="mexp ${modOpen.has(m.id) ? "on" : ""}" data-m="${esc(m.id)}" title="Show its slash commands">▸</button>` : ""}${esc(m.name)}<small>v${esc(m.version)}</small></span><span class="mono" style="color:var(--dim);font-size:10px">${m.skills.length ? m.skills.length+" skill" : ""}</span>
    ${m.commands.length ? `<div class="cm">${m.commands.slice(0, isOpen("mods") ? 40 : 6).map(c => `<span>/${esc(c)}</span>`).join("")}</div>` : ""}
    <div class="more" style="grid-column:2/4">${esc(m.desc) || "No description."}${m.skills.length ? `<br>Skills: ${m.skills.map(s => "/" + esc(s)).join(", ")}` : ""}</div>${isOpen("mods") && modOpen.has(m.id) ? modCmds(m) : ""}</div>`; }).join("");
  document.querySelectorAll("#mods .tog").forEach(b => b.onclick = ev => { ev.stopPropagation(); toggleMod(b.dataset.id, b.dataset.want === "true"); });
  document.querySelectorAll(".mexp").forEach(b => b.onclick = ev => { ev.stopPropagation(); const id = b.dataset.m; modOpen.has(id) ? modOpen.delete(id) : modOpen.add(id); renderVault(); });
  document.querySelectorAll("#mods [data-cheat]").forEach(b => b.onclick = ev => { ev.stopPropagation(); cheatDo(b.dataset.cheat === "auto" ? {auto: !V.cheats.auto} : {action: b.dataset.cheat, id: b.dataset.id}); });
  document.querySelectorAll(".mc[data-copy], .mopt").forEach(c => c.onclick = ev => { ev.stopPropagation(); copy(c.dataset.copy); });
  // one row per project (the server rolls Claude's folders up through the project registry); sessions without a
  // project add up in one Scratch row, which has no point in the design and so is not clickable
  const projs = [...V.projects].sort((a,b) => b.last - a.last), sc = V.scratch || {sessions: 0, memories: 0};
  $("projMeta").textContent = `${projs.length} · ${V.memories.length} memories`;
  $("projects").innerHTML = projs.length || sc.sessions ? "" : `<div class="empty">No projects yet. Every folder you run an agent in becomes a project here.</div>`;
  if (projs.length) $("projects").innerHTML = projs.map(p => { const all = p.paths || [p.path], more = all.length > 1 ? ` +${all.length - 1} path${all.length > 2 ? "s" : ""}` : "";
    return `<div class="proj ${focusProj === p.name ? "on" : ""}" data-proj="${esc(p.name)}" title="Click: highlight this project's files in the design&#10;${esc(all.join("\n"))}"><span class="nm">${esc(p.name)}</span>
    <span class="c">${p.sessions} sess</span><span class="c" style="color:var(--green)">${p.memories ? p.memories+" mem" : ""}</span>
    <div class="more" style="grid-column:1/4">${esc(p.path) || "no path recorded"}${more}</div></div>`; }).join("");
  if (sc.sessions || sc.memories) $("projects").innerHTML += `<div class="proj" title="Sessions without a project (scratch and temp folders). They have no point in the design."><span class="nm" style="color:var(--dim)">Scratch</span>
    <span class="c">${sc.sessions} sess</span><span class="c" style="color:var(--green)">${sc.memories ? sc.memories+" mem" : ""}</span>
    <div class="more" style="grid-column:1/4">Sessions without a project: they have no point in the design.</div></div>`;
  if (isOpen("projects")) $("projects").innerHTML += `<div class="ph" style="margin-top:18px"><h2>Memories</h2></div>` + V.memories.map(m =>
    `<div class="proj"><span class="nm">${esc(m.name)}</span><span class="c">${esc(m.project)}</span><span></span><div class="more" style="grid-column:1/4">${esc(m.desc)}</div></div>`).join("");
  $("legend").innerHTML = Object.entries(TYPE).map(([k,[label,col]]) => `<span class="chip ${focusType===k?"on":""}" data-t="${k}"><i style="background:${col}"></i>${label} ${counts[k]||0}</span>`).join("");
  if (focusProj) $("legend").innerHTML += `<span class="chip on" data-clear="1" title="Show everything again"><i style="background:var(--accent)"></i>${esc(focusProj)} ✕</span>`;
  document.querySelectorAll(".chip").forEach(c => c.onclick = () => { if (c.dataset.clear) focusProj = null; else focusType = focusType === c.dataset.t ? null : c.dataset.t; renderVault(); });
  // a project in the Projects panel: its files, memories and the project itself stay bright, the rest dims (4-engine.js dimNode)
  document.querySelectorAll("#projects .proj[data-proj]").forEach(r => r.onclick = () => { focusProj = focusProj === r.dataset.proj ? null : r.dataset.proj; renderVault(); });
}

function renderStatus(){
  const live = Object.values(S).filter(s => status(s) === "working").length;
  $("by").textContent = `Live Desk | ${live ? live + " working" : "standing by"}`;
  $("status").innerHTML = `<b>●</b> synced ${new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})} · ${events.length} actions · ${V ? V.files.length : 0} files${filesHidden ? ` (${filesHidden} not shown)` : ""} · ${V ? V.mods.length : 0} mods · ${V ? V.skills.length : 0} skills`;
  document.querySelectorAll(".rb[data-k]").forEach(b => b.querySelector(".n").textContent = kindCount[b.dataset.k] || 0);
}
function renderAll(){ renderLeft(); renderRight(); renderVault(); renderStatus(); }

