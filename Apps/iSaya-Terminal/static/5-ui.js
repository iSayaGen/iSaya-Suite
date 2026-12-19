// iSaya Terminal · part 5 of 7. The parts share one global scope and load in order (see index.html).
/* ---------- interaction ---------- */
let mouse = null;
let mouseEv = null;
cv.addEventListener("mousemove", ev => { const r = cv.getBoundingClientRect(); mouse = [ev.clientX - r.left, ev.clientY - r.top]; mouseEv = ev; });
function updateTip(){ // called from frame(), after hover is known
  if (!mouse) return;
  if (hover) return showTip(mouseEv, hover.label, `${TYPE[hover.t][0].slice(0,-1)} · ${hover.sub}`);
  const s = Object.values(S).find(s => s._sx && Math.hypot(mouse[0]-s._sx, mouse[1]-s._sy) < 9);
  s ? showTip(mouseEv, topic(s.cwd), `session · ${status(s)}`) : hideTip();
  cv.style.cursor = s ? "pointer" : "default";
}
cv.addEventListener("mouseleave", () => { mouse = null; hideTip(); });
/* zoom flight + drag to turn (Vault Sphere) */
let drag = null, dragMoved = false;
cv.addEventListener("wheel", ev => {
  ev.preventDefault();
  const r = cv.getBoundingClientRect(), d = ev.deltaY * (ev.ctrlKey ? .006 : .0011); // ctrl = touchpad pinch
  if (d < 0 && zoomT < .02) anchorT = [ev.clientX - r.left - CX, ev.clientY - r.top - CY];
  zoomT = Math.max(0, Math.min(1, zoomT - d));
  if (zoomT === 0) anchorT = [0, 0];
}, {passive: false});
cv.addEventListener("dblclick", () => { zoomT = 0; tiltOff = 0; anchorT = [0, 0]; });
cv.addEventListener("mousedown", ev => { drag = [ev.clientX, ev.clientY]; dragMoved = false; });
addEventListener("mousemove", ev => { if (!drag) return; const dx = ev.clientX - drag[0], dy = ev.clientY - drag[1];
  if (Math.abs(dx) + Math.abs(dy) > 3) { dragMoved = true; $("stage").classList.add("dragging"); }
  rot += dx * .006; tiltOff = Math.max(-1.1, Math.min(1.1, tiltOff + dy * .004)); // turn the design
  drag = [ev.clientX, ev.clientY]; });
addEventListener("mouseup", () => { drag = null; $("stage").classList.remove("dragging"); setTimeout(() => dragMoved = false, 0); });
addEventListener("keydown", ev => { if (ev.ctrlKey || ev.metaKey || $("dlg").open) return;
  if (ev.key === "+" || ev.key === "=") zoomT = Math.min(1, zoomT + .1);
  else if (ev.key === "-") zoomT = Math.max(0, zoomT - .1);
  else if (ev.key === "0") { zoomT = 0; tiltOff = 0; anchorT = [0, 0]; } });
cv.addEventListener("click", () => {
  if (dragMoved || !hover) return;
  if (hover.t === "file" && previews.has(hover.desc)) { const e = previews.get(hover.desc);
    return openPreview({url:"/file?id=" + encodeURIComponent(e.pid || ""), ext:e.preview.split(".").pop().toLowerCase(), name:base(e.preview), pid:e.pid || ""}); }
  if (hover.t === "skill") copy(hover.label);
  inspect(TYPE[hover.t][0].slice(0,-1), hover.label, `${hover.sub}${hover.desc ? " — " + hover.desc : ""}`);
});
function showTip(ev, title, sub){ const t = $("tip"); t.innerHTML = `<small>${esc(sub)}</small>${esc(title)}`; t.style.display = "block";
  t.style.left = Math.min(ev.clientX + 14, innerWidth - 310) + "px"; t.style.top = ev.clientY + 14 + "px"; }
function hideTip(){ $("tip").style.display = "none"; }
function inspect(k, title, desc){ $("inK").textContent = k; $("inT").textContent = title; $("inD").textContent = desc; $("inspect").style.display = "block"; }
function note(text, ms = 2600){ const d = document.createElement("div"); d.className = "copied"; d.textContent = text;
  document.body.appendChild(d); setTimeout(() => d.remove(), ms); }
async function toggleMod(id, enabled){
  try {
    const r = await fetch("/mods/toggle", {method: "POST", body: JSON.stringify({id, enabled}),
      headers: {"Content-Type": "application/json", "X-Isaya-Token": document.querySelector('meta[name="isaya-token"]').content}});
    if (!r.ok) return note(`Could not change ${id.split("@")[0]} (${r.status})`);
    const d = await r.json(), name = id.split("@")[0];
    note(d.applied ? `${name} ${enabled ? "on" : "off"} — new sessions use it, running ones after /reload-plugins`
      : id in d.pending ? `${name} queued — your agent is working, applies when idle` : `${name}: change cancelled`, 4200);
  } catch { note("Server not reachable"); }
  loadVault();
}
function copy(text){ navigator.clipboard?.writeText(text).catch(() => {}); const d = document.createElement("div"); d.className = "copied";
  d.textContent = `Copied ${text}`; document.body.appendChild(d); setTimeout(() => d.remove(), 1400); }

/* ---------- Markdown -> HTML. Everything is escaped first, so a file can never inject HTML or scripts;
   links only become clickable for http(s), and remote images are shown as their alt text, never loaded. ---------- */
function mdInline(s){
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => `\u0000${codes.push(c) - 1}\u0000`);
  s = s.replace(/!\[([^\]]*)\]\([^)]*\)/g, (_, alt) => `<span class="mdimg">🖼 ${alt || "image"}</span>`)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<span class="mdref" title="$2">$1</span>')
    .replace(/\*\*([^*]+)\*\*|__([^_]+)__/g, (_, a, b) => `<strong>${a || b}</strong>`)
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>").replace(/(^|\W)_([^_\s][^_]*)_(?=\W|$)/g, "$1<em>$2</em>")
    .replace(/~~([^~]+)~~/g, "<del>$1</del>");
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
}
function mdToHtml(src){
  const lines = esc(src.replace(/\r\n?/g, "\n")).split("\n"), out = [];
  let i = 0;
  if (lines[0] === "---") { const end = lines.indexOf("---", 1); if (end > 0) {
    out.push(`<table class="mdfront">${lines.slice(1, end).filter(l => l.includes(":")).map(l => { const k = l.indexOf(":");
      return `<tr><th>${l.slice(0, k)}</th><td>${mdInline(l.slice(k + 1).trim())}</td></tr>`; }).join("")}</table>`); i = end + 1; } }
  const isTableSep = l => /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/.test(l);
  const cells = l => l.trim().replace(/\\\|/g, "\u0001").replace(/^\||\|$/g, "").split("|").map(c => mdInline(c.trim().replace(/\u0001/g, "|")));
  while (i < lines.length) {
    const l = lines[i];
    if (/^```/.test(l)) { const lang = l.slice(3).trim(), buf = []; i++; while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]); i++;
      out.push(`<pre class="mdcode">${lang ? `<span class="lang">${lang}</span>` : ""}<code>${buf.join("\n")}</code></pre>`); continue; }
    const h = l.match(/^(#{1,6})\s+(.*)$/); if (h) { out.push(`<h${h[1].length}>${mdInline(h[2])}</h${h[1].length}>`); i++; continue; }
    if (/^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(l)) { out.push("<hr>"); i++; continue; }
    if (/^&gt;\s?/.test(l)) { const buf = []; while (i < lines.length && /^&gt;\s?/.test(lines[i])) buf.push(lines[i++].replace(/^&gt;\s?/, ""));
      out.push(`<blockquote>${mdToHtmlEscaped(buf)}</blockquote>`); continue; }
    if (l.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) { const head = cells(l); i += 2; const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
      out.push(`<table><thead><tr>${head.map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`); continue; }
    const li = l.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
    if (li) { const ordered = /\d/.test(li[2]), items = [];
      while (i < lines.length) { const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/); if (!m) { if (/^\s{2,}\S/.test(lines[i]) && items.length) { items[items.length - 1].t += " " + lines[i].trim(); i++; continue; } break; }
        const task = m[3].match(/^\[( |x|X)\]\s+(.*)$/); items.push({d: Math.floor(m[1].length / 2), t: task ? task[2] : m[3], task: task && (task[1] === " " ? "open" : "done")}); i++; }
      out.push(`<${ordered ? "ol" : "ul"}>${items.map(it => `<li class="d${Math.min(it.d, 3)} ${it.task ? "task " + it.task : ""}">${it.task ? `<span class="box">${it.task === "done" ? "✓" : ""}</span>` : ""}${mdInline(it.t)}</li>`).join("")}</${ordered ? "ol" : "ul"}>`); continue; }
    if (!l.trim()) { i++; continue; }
    const buf = []; while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|&gt;|\s*([-*+]|\d+[.)])\s)/.test(lines[i]) && !(lines[i].includes("|") && isTableSep(lines[i + 1] || ""))) buf.push(lines[i++]);
    out.push(`<p>${mdInline(buf.join(" "))}</p>`);
  }
  return out.join("\n");
}
function mdToHtmlEscaped(lines){ // blockquote content is already escaped: unescape, then render again
  return mdToHtml(lines.join("\n").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&amp;/g, "&"));
}
// A .md preview is split into blocks by isaya-core's parser (static/md-comments.js), so iSaya-md's comments sit on the same
// blocks as in iSaya-md; without the core's bundle the whole file is drawn as before and the comments are listed unplaced.
let MDC_MOD = null; // static/md-comments.js once loaded
async function openPreview({url, ext, name, pid}){
  $("dlgTitle").textContent = name;
  let md = null;
  // no allow-same-origin: the page runs in an origin of its own (the server's /file answer says the same), so it can never
  // read this dashboard or its token; pins=1 adds the small bridge the comment pins talk to (6-tools.js)
  if (["html","htm"].includes(ext)) $("dlgBody").innerHTML = `<iframe src="${url}&pins=1" sandbox="allow-scripts"></iframe>`;
  else if (ext === "md") { const text = await (await fetch(url)).text(); let core = null, body;
    try { MDC_MOD ??= await import("/static/md-comments.js"); core = await MDC_MOD.loadCore(); body = MDC_MOD.renderHTML(core, text, mdToHtml); }
    catch { core = null; body = mdToHtml(text); }
    $("dlgBody").innerHTML = `<div class="mdv"><div class="mdbar"><button class="btn" id="mdRaw">Show source</button></div><article>${body}</article><pre class="mdsrc" hidden>${esc(text)}</pre></div>`;
    $("mdRaw").onclick = () => { const a = $("dlgBody").querySelector("article"), s = $("dlgBody").querySelector(".mdsrc"); a.hidden = !a.hidden; s.hidden = !s.hidden; $("mdRaw").textContent = a.hidden ? "Show formatted" : "Show source"; };
    md = {core, text}; }
  else $("dlgBody").innerHTML = `<img src="${url}">`;
  $("dlgTools").innerHTML = ""; $("dlg").showModal();
  if (ext !== "md") pinsAttach(url, ext); // comment pins (6-tools.js)
  else if (md && pid && MDC_MOD) MDC_MOD.show({...md, pid, article: $("dlgBody").querySelector(".mdv article"), tools: $("dlgTools"), openApp,
    appFound: ringApps.find(a => a.id === "isaya-md")?.found !== false}); // iSaya-md's comments, read only
}

/* ---------- celebration ---------- */
let sound = false;
function needsYou(e){
  const t = document.createElement("div"); t.className = "toast wait";
  t.innerHTML = `<b>Needs you · ${esc(topic(e.cwd))}</b><div>${esc(e.summary || "Your agent is waiting for your answer")}</div>`;
  t.onclick = () => { selected = e.session; renderAll(); t.remove(); };
  document.body.appendChild(t); setTimeout(() => t.remove(), 12000);
  if (sound) try { chime(); } catch {}
  if ("Notification" in window && Notification.permission === "granted" && (document.hidden || !document.hasFocus())) {
    const n = new Notification(`Needs you · ${topic(e.cwd)}`, {body: e.summary || "Your agent is waiting for your answer", icon: themeIcon(), tag: "isaya-wait-" + e.session});
    n.onclick = () => { focus(); selected = e.session; renderAll(); n.close(); };
  }
}
// a small round icon in the current design's colours, used for system notifications
function themeIcon(){ const c = document.createElement("canvas"); c.width = c.height = 96; const g = c.getContext("2d"), cs = getComputedStyle(document.documentElement);
  const a = cs.getPropertyValue("--accent").trim() || "#ff5a2c", b = cs.getPropertyValue("--bg").trim() || "#0a0a0b";
  g.fillStyle = b; g.beginPath(); g.arc(48, 48, 46, 0, 6.283); g.fill(); const gr = g.createRadialGradient(48, 48, 4, 48, 48, 40); gr.addColorStop(0, "#fff"); gr.addColorStop(.35, a); gr.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = gr; g.beginPath(); g.arc(48, 48, 40, 0, 6.283); g.fill(); return c.toDataURL(); }
// ask once (the browser only allows it after a click); the answer is remembered by the browser
addEventListener("pointerdown", () => { if ("Notification" in window && Notification.permission === "default") Notification.requestPermission(); }, {once: true});
function celebrate(e){
  const t = document.createElement("div"); t.className = "toast";
  t.innerHTML = `<b>Task finished · ${esc(topic(e.cwd))}</b><div>${esc(e.summary)}</div>`;
  document.body.appendChild(t); setTimeout(() => t.remove(), 7000);
  const colors = VARD ? [VARD.vars.accent, VARD.vars.accent2, ...Object.values(VARD.type)]
    : ["#ff5a2c","#ff8a4c","#ffc93c","#4aa3ff","#3ccf8e","#ecebe8"];
  if (THEME === "dandelion") { const now = performance.now(); for (let i = 0; i < 3; i++) floaters.push({t0: now + i * 400, d: G3.fib(220)[Math.random() * 220 | 0]}); }
  if (CLOUDY) cpulses.push({node: null, t0: performance.now(), c: CLOUD[THEME].vars.accent2});
  for (let i = 0; i < 46; i++) { const c = document.createElement("i"); c.className = "confetti";
    c.style.left = Math.random()*100 + "vw"; c.style.background = colors[i % colors.length]; c.style.animationDelay = Math.random()*.4 + "s";
    document.body.appendChild(c); setTimeout(() => c.remove(), 2400); }
  if (sound) chime();
}
function chime(){
  try { const a = new AudioContext();
  [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => { const o = a.createOscillator(), g = a.createGain();
    o.frequency.value = f; o.type = "sine"; o.connect(g); g.connect(a.destination); const t = a.currentTime + i * .1;
    g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.12, t + .02); g.gain.exponentialRampToValueAtTime(.0001, t + .7); o.start(t); o.stop(t + .75); }); } catch {} }

/* ---------- Designs panel ---------- */
/* Designs panel: live moving previews, favourites (stars) and a folder for the rest */
let othersOpen = false, miniRAF = null;
const getFavs = () => { try { const f = JSON.parse(localStorage.getItem("isaya-favs") || "null"); return Array.isArray(f) && f.length ? f : null; } catch { return null; } };
const setFavs = f => { try { localStorage.setItem("isaya-favs", JSON.stringify(f)); } catch {} };
const MINI_BG = {sphere: "radial-gradient(circle,#141416,#0a0a0b)"};
const miniBg = k => `background:${CLOUD[k]?.body || MINI_BG[k]}`;
const MINIS = {}; // drawing state per preview card
function toggleThemes(on){
  if (on) closeDrawer();
  $("themes").classList.toggle("on", on); $("scrim").classList.toggle("on", on || !!document.querySelector(".panel.drawer:not(.closing)"));
  if (on) renderThemes();
}
const DGROUPS = [["orb", "Orb"], ["space", "3D Space"], ["matrix", "Matrix"]];
const GROUP_NAME = Object.fromEntries(DGROUPS);
const dGroup = k => DESIGNS[k].group || "space";
let dFilter = (() => { try { return localStorage.getItem("isaya-dfilter") || "all"; } catch { return "all"; } })();
const miniVis = new Set(), miniIO = new IntersectionObserver(es => es.forEach(e => e.isIntersecting ? miniVis.add(e.target) : miniVis.delete(e.target)));
function renderThemes(){
  if (J.keys.length) J.keys = J.keys.filter(k => styleOf(k) === styleOf(J.keys[0])); // one style per journey
  const jStyle = J.keys.length ? styleOf(J.keys[0]) : null;
  const keys = Object.keys(DESIGNS).filter(k => dGroup(k) in GROUP_NAME), favs = (getFavs() || []).filter(k => keys.includes(k)), isFav = k => favs.includes(k);
  if ((dFilter === "fav" && !favs.length) || !["all", "fav", ...DGROUPS.map(g => g[0])].includes(dFilter)) dFilter = "all"; // a saved filter may point at an archived group
  const card = k => { const d = DESIGNS[k], fav = isFav(k);
    return `<div class="opt ${k === THEME ? "cur" : ""}" data-k="${k}">
      <div class="sw" style="${miniBg(k)}"><canvas class="mini" data-k="${k}"></canvas>
        <button class="star ${fav ? "on" : ""}" data-star="${k}" title="${fav ? "Remove from favourites" : "Add to favourites"}">${fav ? "★" : "☆"}</button>
        ${k === THEME ? '<span class="badge">ACTIVE</span>' : ""}
        ${J.on ? (jStyle && styleOf(k) !== jStyle ? `<button class="jadd off" disabled title="A journey stays within one style (${GROUP_NAME[jStyle]}), so its shapes can morph into each other">+</button>`
          : `<button class="jadd ${J.keys.includes(k) ? "on" : ""}" data-j="${k}" title="${J.keys.includes(k) ? "Remove from the journey" : "Add to the journey"}">${J.keys.includes(k) ? J.keys.indexOf(k) + 1 : "+"}</button>`) : ""}</div>
      <b>${esc(d.name)}</b><span>${esc(d.desc)}</span></div>`; };
  const opt = (v, list) => list.map(m => `<option value="${m}" ${Math.abs(v - m) < 1e-6 ? "selected" : ""}>${m < 1 ? Math.round(m * 60) + " s" : m + " min"}</option>`).join("");
  const journey = `<div class="journey"><label title="Slowly morph through designs you choose"><input type="checkbox" id="jOn" ${J.on ? "checked" : ""}>Design journey</label>
    <span class="jinfo">${!J.on ? "Pick several designs; the terminal stays on each for a while, then slowly morphs into the next." : J.keys.length < 2 ? `No designs picked: wandering randomly through all ${GROUP_NAME[styleOf(THEME)]} designs. Click + on 2 or more to choose your own.` : J.keys.map(k => k === THEME ? `<b>${esc(DESIGNS[k].name)}</b>` : esc(DESIGNS[k].name)).join(" → ") + " → …"}</span>
    ${J.on ? `stay <select id="jHold">${opt(J.hold, [2, 5, 10, 20, 30, 60])}</select> morph <select id="jBlend">${opt(J.blend, [7 / 60, .25, .5, 1, 2, 5, 10, 15])}</select>
    <button id="jNext">Morph now</button>${J.keys.length ? `<button id="jClear">Clear</button>` : ""}` : ""}</div>`;
  const inG = g => keys.filter(k => dGroup(k) === g), section = (label, list) => list.length ? `<div class="themesep">${label} · ${list.length}</div>` + list.map(card).join("") : "";
  const chipList = [["all", `All ${keys.length}`], ...(favs.length ? [["fav", `★ Favourites ${favs.length}`]] : []), ...DGROUPS.map(([g, l]) => [g, `${l} ${inG(g).length}`])];
  const chips = `<div class="dchips">${chipList.map(([g, l]) => `<button class="dchip ${dFilter === g ? "on" : ""}" data-g="${g}">${l}</button>`).join("")}</div>`;
  // "All" shows favourites first, then every group (a favourite also appears in its own group)
  const body = dFilter === "all" ? section("★ Favourites", keys.filter(isFav)) + DGROUPS.map(([g, l]) => section(l, inG(g))).join("")
    : dFilter === "fav" ? keys.filter(isFav).map(card).join("") : inG(dFilter).map(card).join("");
  $("othersLink").style.display = $("othersSep").style.display = "none";
  // Matrix letter switches: shown with the Matrix designs (and in "All")
  const tg = (id, on, label, tip) => `<label class="mxsw" title="${tip}"><button class="tog ${on ? "on" : ""}" id="${id}"><i></i></button>${label}</label>`;
  const mx = ["all", "matrix"].includes(dFilter) ? `<div class="mxopt"><span>Matrix letters</span>${tg("mxRain", MXO.rain, "Code rain", "The code falling in the background (and the letters raining past you when you zoom in)")}${tg("mxFly", MXO.fly, "Flying letters", "The streams of letters moving around and through the shape")}</div>` : "";
  $("themeGrid").innerHTML = journey + chips + mx +  (favs.length ? "" : `<div class="themehint">Tip: click ☆ on a design to add it to your favourites.</div>`) + body;
  for (const [id, key] of [["mxRain", "rain"], ["mxFly", "fly"]]) $(id)?.addEventListener("click", ev => { ev.stopPropagation(); MXO[key] = !MXO[key]; mxSave(); ev.currentTarget.classList.toggle("on", MXO[key]); });
  $("jOn").onchange = ev => { J.on = ev.target.checked; anchorJ(); renderThemes(); };
  $("jHold")?.addEventListener("change", ev => { J.hold = +ev.target.value; anchorJ(); });
  $("jBlend")?.addEventListener("change", ev => { J.blend = +ev.target.value; anchorJ(); });
  $("jNext")?.addEventListener("click", ev => { ev.stopPropagation(); anchorJ(THEME, Date.now() - Math.round(J.hold * 60000)); toggleThemes(false); });
  $("jClear")?.addEventListener("click", ev => { ev.stopPropagation(); J.keys = []; anchorJ(); renderThemes(); });
  document.querySelectorAll("#themeGrid .jadd").forEach(b => b.onclick = ev => { ev.stopPropagation(); const k = b.dataset.j;
    J.keys = J.keys.includes(k) ? J.keys.filter(x => x !== k) : [...J.keys, k];
    if (J.keys.length >= 2 && !J.keys.includes(THEME)) applyTheme(J.keys[0]); // a picked journey starts on one of its designs
    anchorJ(); renderThemes(); });
  document.querySelectorAll("#themeGrid .dchip").forEach(b => b.onclick = ev => { ev.stopPropagation(); dFilter = b.dataset.g; try { localStorage.setItem("isaya-dfilter", dFilter); } catch {} renderThemes(); });
  document.querySelectorAll("#themeGrid .opt").forEach(o => o.onclick = () => {
    if (location.pathname !== "/") { try { localStorage.setItem("isaya-theme", o.dataset.k); } catch {} anchorJ(o.dataset.k); location.href = "/"; return; }
    if (MORPH) { document.getElementById("bgMorph")?.remove(); MORPH = null; } applyTheme(o.dataset.k); anchorJ(o.dataset.k); renderThemes();
  });
  document.querySelectorAll("#themeGrid .star").forEach(b => b.onclick = ev => { ev.stopPropagation();
    const f = getFavs() || [], k = b.dataset.star; setFavs(f.includes(k) ? f.filter(x => x !== k) : [...f, k]); renderThemes(); });
  // only cards you can actually see get animated
  miniIO.disconnect(); miniVis.clear(); document.querySelectorAll("#themeGrid canvas.mini").forEach(m => miniIO.observe(m));
  if (!miniRAF) miniRAF = requestAnimationFrame(miniLoop);
}

/* mini renderers: each card draws a small live version of its design, with your real vault items in it */
let miniLast = 0;
function miniLoop(t){
  if (!$("themes").classList.contains("on")) { miniRAF = null; return; }
  miniRAF = requestAnimationFrame(miniLoop);
  if (t - miniLast < 45) return; miniLast = t; // previews are small: ~20 fps is plenty
  assignCloud();
  const dpr = Math.min(1.5, devicePixelRatio || 1);
  miniVis.forEach(m => {
    const r = m.getBoundingClientRect(); if (!r.width) return;
    if (m.width !== Math.round(r.width * dpr)) { m.width = r.width * dpr; m.height = r.height * dpr; }
    const c = m.getContext("2d"); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, r.width, r.height);
    try { miniRender(c, r.width, r.height, t, m.dataset.k); } catch {}
  });
}
const MINI_SPHERE = P.filter((_, i) => i % 3 === 0).map(p => { const [r, g, b] = lerpColor(-p[1]); return [...p, `rgb(${r},${g},${b})`, 1]; });
function miniRender(c, w, h, t, k){
  if (ORBS[k] && k !== "sphere") return miniOrb(c, w, h, t, k);
  const D = CLOUD[k], cx = w / 2, cy = h / 2, sphere = k === "sphere";
  if (D?.glyphCols && rainOn(D)) D.bgDraw(c, w, h, t, true);
  let pts;
  if (sphere) pts = MINI_SPHERE;
  else { D._pts ??= D.decor ? D.decor() : []; D._mini ??= D._pts.filter((_, i) => i % Math.max(1, Math.ceil(D._pts.length / 1100)) === 0); const df = dynOf(D); pts = df ? D._mini.concat(df(t)) : D._mini; }
  const ang = t * .0004 * (sphere ? 1 : D.spin), tl = sphere ? -.32 : D.tilt, sc = Math.min(w, h) * (sphere ? .4 : D.scale * 1.2);
  const cR = Math.cos(ang), sR = Math.sin(ang), cT = Math.cos(tl), sT = Math.sin(tl), f = 3.2, shift = t * .004 | 0, fy = D?.group === "matrix" ? -1 : 1;
  const pj = p => { const py = fy * p[1], x1 = p[0] * cR + p[2] * sR, z1 = -p[0] * sR + p[2] * cR, y1 = py * cT - z1 * sT, z2 = py * sT + z1 * cT, kk = f / (f + (sphere ? -z2 : z2));
    return [cx + x1 * sc * kk, cy + y1 * sc * kk, sphere ? -z2 : z2, kk]; };
  const back = [], front = [];
  for (const p of pts) { const q = pj(p); q.push(p[3], p[4] || 1); (q[2] > 0 ? back : front).push(q); }
  const dot = q => { c.globalAlpha = Math.max(.08, Math.min(1, .55 - q[2] * .45)); c.fillStyle = typeof q[4] === "number" ? D.grad[(q[4] + shift) & 63] : q[4];
    const s = Math.max(.8, q[5] * q[3] * .9); c.fillRect(q[0] - s / 2, q[1] - s / 2, s, s); };
  const col = DESIGNS[k].type, items = nodes.map(n => pj(sphere ? P[n.i] : D.pos(n, t)).concat(col[n.t]));
  const item = q => { c.globalAlpha = Math.max(.25, Math.min(1, .8 - q[2] * .5)); c.fillStyle = q[4]; c.beginPath(); c.arc(q[0], q[1], 1.6 * q[3], 0, 6.283); c.fill(); };
  back.forEach(dot); items.filter(q => q[2] > 0).forEach(item); c.globalAlpha = 1;
  if (sphere) glowAt(c, cx, cy, sc * .35, "rgba(255,210,170,.75)"); else if (D.core) D.core(c, cx, cy, sc, t);
  front.forEach(dot); items.filter(q => q[2] <= 0).forEach(item); c.globalAlpha = 1;
}
function miniOrb(c, w, h, t, k){ // small live preview of an Orb: its shell, moving parts, glows and your items
  const O = ORBS[k], st = orbState(k, t, null), cx = w / 2, cy = h / 2, sc = Math.min(w, h) * .36, ang = t * .0004, tl = -.32, cT = Math.cos(tl), sT = Math.sin(tl);
  const pj = (p, f = 1) => { const a = ang * f, cR = Math.cos(a), sR = Math.sin(a), x1 = p[0] * cR + p[2] * sR, z1 = -p[0] * sR + p[2] * cR, y1 = p[1] * cT - z1 * sT, z2 = p[1] * sT + z1 * cT, kk = 3.2 / (3.2 - z2);
    return [cx + x1 * sc * kk, cy + y1 * sc * kk, z2]; };
  glowAt(c, cx, cy, sc * 1.2, `rgba(${O.halo},.12)`);
  for (let i = 0; i < st.shell.length; i += 2) { const p = st.shell[i], q = pj(p, p[7]); c.globalAlpha = .12 + .75 * Math.pow((q[2] + 1) / 2, 1.4); c.fillStyle = `rgb(${p[3] | 0},${p[4] | 0},${p[5] | 0})`; c.fillRect(q[0], q[1], 1.2, 1.2); }
  c.globalAlpha = 1; for (const g of st.glows) { const q = pj(g, g[5]); glowAt(c, q[0], q[1], sc * g[3] * .8, `rgba(${g[4].map(v => v | 0)},.35)`); }
  if (O.coreR > .01) glowAt(c, cx, cy, sc * .3 * O.coreR, `rgba(${O.coreIn},.8)`);
  const col = DESIGNS[k].type; for (const n of nodes) { const q = pj(O.pos(n, t)); c.globalAlpha = Math.max(.25, Math.min(1, .6 + q[2] * .4)); c.fillStyle = col[n.t]; c.beginPath(); c.arc(q[0], q[1], 1.5, 0, 6.283); c.fill(); }
  c.globalAlpha = 1; }

$("tTheme").onclick = () => toggleThemes(!$("themes").classList.contains("on"));
/* ---------- popup window (timeline, daily summary, shortcuts): themed, closes with ✕, Esc or a click outside ---------- */
function popup(kind, title, html){
  let w = $("popwin");
  if (w?.dataset.kind !== kind) { // the same window already open keeps its place: only title and content change, no new entry animation
    closePopup(); w = document.createElement("div"); w.className = "popwin"; w.id = "popwin"; w.dataset.kind = kind;
    w.innerHTML = `<div class="pw-h"><b></b><button class="pw-x" title="Close (Esc)">✕</button></div><div class="pw-b"></div>`;
    document.body.appendChild(w); w.querySelector(".pw-x").onclick = closePopup;
  }
  w.querySelector(".pw-h b").innerHTML = title; const body = w.querySelector(".pw-b"); body.innerHTML = html; body.scrollTop = 0; return w; }
function closePopup(){ const w = $("popwin"); w?.remove(); if (w?.dataset.kind === "tour") { tourLit(null); note("ⓘ at the top shows the quick look again", 3200); } }
addEventListener("pointerdown", ev => { if ($("popwin") && !ev.target.closest("#popwin, .sess .tl, #tDay, #tInfo, #tUsage, #tBoard, #tHealth, .card .flow, .toast, #grpPick, .sess .grp")) closePopup(); });
const dur = sec => sec < 60 ? `${Math.round(sec)} s` : sec < 3600 ? `${Math.round(sec / 60)} min` : `${Math.floor(sec / 3600)} h ${Math.round(sec % 3600 / 60)} min`;
const fileList = list => { const u = [...new Set(list.map(e => base(e.file || e.preview || "")).filter(Boolean))]; return u.slice(0, 6).map(esc).join(", ") + (u.length > 6 ? ` +${u.length - 6} more` : ""); };

/* session timeline: each prompt starts a step; what happened until the next prompt, and how long it took */
const cleanPrompt = s => (s || "").replace(/<system-reminder>[\s\S]*?(<\/system-reminder>|$)/g, "").replace(/<[^>]+>/g, "").trim() || "(message from another session or the app)";
function openTimeline(id){ // what the page holds at once, then the whole session from the server (old ones, or past the feed's 3000)
  const s = S[id]; if (!s) return;
  const local = events.filter(e => e.session === id);
  showTimeline(s, local, true);
  const done = d => { const w = $("popwin"); if (w && w.dataset.kind === "timeline" && w.dataset.sid === id) showTimeline(s, d ? d.events : local, false); };
  fetch("/session/events?id=" + encodeURIComponent(id)).then(r => r.ok ? r.json() : null).then(done, () => done(null));
}
function showTimeline(s, all, loading){
  const id = s.id, evs = all.filter(e => e.kind !== "other");
  const turns = []; let cur = null;
  for (const e of evs) { if (e.kind === "prompt" || !cur) { cur = {start: e.ts, end: e.ts, prompt: e.kind === "prompt" ? e : null, list: []}; turns.push(cur); } cur.list.push(e); cur.end = e.ts; }
  const row = (kind, text) => `<div class="tl-r"><i style="background:${KC[kind] || "var(--muted)"}"></i><span>${text}</span></div>`;
  const html = turns.length ? turns.map(t => { const L = t.list, by = k => L.filter(e => e.kind === k), done = by("done").at(-1), plan = by("plan").find(e => e.plan);
      return `<div class="tl-turn"><div class="tl-t">${whenAt(t.start)}<small>${dur(t.end - t.start)}</small></div><div class="tl-body">
        ${t.prompt ? `<div class="tl-p">${esc(cleanPrompt(t.prompt.summary))}</div>` : `<div class="tl-p dim">Session start</div>`}
        ${plan ? row("plan", `Plan: ${plan.plan.length} steps`) : ""}
        ${by("edit").length ? row("edit", `Edited ${new Set(by("edit").map(e => e.file)).size} file(s): ${fileList(by("edit"))}`) : ""}
        ${by("run").length ? row("run", `${by("run").length} command(s)`) : ""}
        ${by("read").length + by("search").length ? row("read", `${by("read").length} read · ${by("search").length} searches`) : ""}
        ${by("agent").length ? row("agent", `${by("agent").length / 2 | 0 || 1} helper agent(s)`) : ""}
        ${by("fail").length ? row("fail", `${by("fail").length} error(s)`) : ""}
        ${by("wait").map(e => row("wait", `Needed you: ${esc(e.summary)}`)).join("")}
        ${done ? row("done", `<b>Finished:</b> ${esc(done.recap || done.summary)}`) : ""}</div></div>`; }).reverse().join("")
    : `<div class="empty">${loading ? "Loading…" : "No steps recorded for this session yet."}</div>`;
  const w = popup("timeline", `Timeline · ${esc(topic(s.cwd))}`, `<div class="tl-meta">${evs.length} actions · ${turns.length} steps · newest first</div>${html}`);
  w.dataset.sid = id;
}

/* daily summary: what happened on one day, across all projects; arrows step through earlier days */
let dayOffset = 0;
function openDay(off = 0){
  dayOffset = off; const d0 = new Date(); d0.setHours(0, 0, 0, 0); d0.setDate(d0.getDate() + off);
  const from = d0 / 1000, to = from + 86400, evs = events.filter(e => e.ts >= from && e.ts < to && e.kind !== "other");
  const label = off === 0 ? "Today" : off === -1 ? "Yesterday" : d0.toLocaleDateString([], {weekday: "long", day: "numeric", month: "long"});
  // active time: gaps between a session's actions, counted up to 5 minutes each
  let active = 0; const bySess = {}; for (const e of evs) (bySess[e.session] ??= []).push(e.ts);
  for (const ts of Object.values(bySess)) for (let i = 1; i < ts.length; i++) active += Math.min(300, ts[i] - ts[i - 1]);
  const byTopic = {}; for (const e of evs) (byTopic[topic(e.cwd)] ??= []).push(e);
  const stat = (n, l) => `<div class="dy-s"><b>${n}</b><span>${l}</span></div>`;
  const edits = evs.filter(e => e.kind === "edit");
  const html = `<div class="dy-nav"><button id="dyPrev">← earlier</button><span>${label}</span><button id="dyNext" ${off >= 0 ? "disabled" : ""}>later →</button></div>
    <div class="dy-stats">${stat(Object.keys(bySess).length, "sessions")}${stat(dur(active), "active")}${stat(evs.filter(e => e.kind === "prompt").length, "prompts")}
      ${stat(new Set(edits.map(e => e.file)).size, "files edited")}${stat(evs.filter(e => e.kind === "done").length, "tasks done")}${stat(evs.filter(e => e.kind === "fail").length, "errors")}</div>
    ${Object.entries(byTopic).sort((a, b) => b[1].length - a[1].length).map(([tp, L]) => { const dn = L.filter(e => e.kind === "done");
      return `<div class="dy-p"><h4>${esc(tp)}<small>${L.length} actions</small></h4>
        ${dn.length ? dn.map(e => `<div class="dy-d"><span>${hhmm(e.ts)}</span>${esc(e.recap || e.summary)}</div>`).join("") : `<div class="dy-d dim">No finished tasks.</div>`}
        ${L.some(e => e.kind === "edit") ? `<div class="dy-f">Files: ${fileList(L.filter(e => e.kind === "edit"))}</div>` : ""}</div>`; }).join("") || `<div class="empty">Nothing happened on this day.</div>`}`;
  const w = popup("day", "Daily summary", html);
  w.querySelector("#dyPrev").onclick = () => openDay(dayOffset - 1); w.querySelector("#dyNext").onclick = () => dayOffset < 0 && openDay(dayOffset + 1);
}
/* music visualizer popup: on/off and strength; the design keeps moving behind it */
function renderMusicPop(){
  const p = $("musicPop");
  p.innerHTML = `<h4>Music visualizer</h4><label class="msw"><input type="checkbox" id="musOn" ${MUS.on ? "checked" : ""}> React to music on this computer</label>
    <div class="mnote">${MUS_NOTE}</div>
    <label class="msw" style="margin-top:8px"><input type="checkbox" id="musGlit" ${MUS.glitter ? "checked" : ""}> Glitter: soft sparkles with the mids and highs</label>
    <div class="mrow">strength <input type="range" id="musStr" min="0.3" max="2" step="0.1" value="${MUS.strength}"><b>${Math.round(MUS.strength * 100)}%</b></div>
    <div class="mstat">${esc(MUS.status || "Off")}</div><div class="mnote">Sound is analysed on this computer only (bass to treble levels), never recorded or sent anywhere.</div>`;
  $("musOn").onchange = ev => musicConnect(ev.target.checked);
  $("musGlit").onchange = ev => { MUS.glitter = ev.target.checked; musicSave(); };
  $("musStr").oninput = ev => { MUS.strength = +ev.target.value; musicSave(); p.querySelector(".mrow b").textContent = Math.round(MUS.strength * 100) + "%"; };
}
function toggleMusicPop(on){ const p = $("musicPop"); p.classList.toggle("on", on); if (!on) return; renderMusicPop();
  const r = $("tMusic").getBoundingClientRect(); p.style.top = (r.bottom + 10) + "px"; p.style.left = Math.max(12, Math.min(innerWidth - p.offsetWidth - 12, r.left + r.width / 2 - p.offsetWidth / 2)) + "px"; }
$("tMusic").onclick = ev => { ev.stopPropagation(); toggleMusicPop(!$("musicPop").classList.contains("on")); };
$("musicPop").onclick = ev => ev.stopPropagation();
addEventListener("click", () => toggleMusicPop(false));
setInterval(() => { if ($("musicPop").classList.contains("on")) { const s = $("musicPop").querySelector(".mstat"); if (s) s.textContent = MUS.status || "Off"; } }, 1000);
if (MUS.on) musicConnect(true);
$("tDay").onclick = ev => { ev.stopPropagation(); $("popwin")?.dataset.kind === "day" ? closePopup() : openDay(0); };

/* keyboard shortcuts (ignored while typing in a text box) */
const KEYS = [["F", "Focus mode: fold both sides"], ["[", "Fold / unfold the left side"], ["]", "Fold / unfold the right side"], ["D", "Designs panel"], ["C", "Colour schemes (3D designs)"],
  ["M", "Morph now (4 s): next journey design, or a random one of the same style"], ["V", "Music visualizer on / off"], ["Y", "Today's summary"], ["T", "Timeline of the selected session"], ["G", "Group of the selected session"], ["A", "Show all sessions"], ["S", "Sound on / off"], ["Space", "Pause / resume rotation"],
  ["0", "Fly back out (reset zoom)"], ["/", "Search previews"], ["?", "This list"], ["Esc", "Close popups and drawers"]];
addEventListener("keydown", ev => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest("input, textarea, [contenteditable]")) return;
  const k = ev.key, sel = selected && S[selected];
  const act = {f: foldBoth, "[": () => foldCols([document.querySelector(".col.left")]), "]": () => foldCols([document.querySelector(".col.right")]),
    d: () => toggleThemes(!$("themes").classList.contains("on")), c: () => schemeOK(THEME) && toggleColorPop(!$("colorPop").classList.contains("on")),
    y: () => $("popwin")?.dataset.kind === "day" ? closePopup() : openDay(0), t: () => sel ? openTimeline(selected) : null,
    g: () => !sel ? null : $("grpPick") ? closeGrpPick() : openGrpPick(selected, true),
    a: () => { selected = null; renderAll(); }, m: quickMorph, v: () => musicConnect(!MUS.on), s: () => $("tSound").click(), " ": () => { spinning = !spinning; note(spinning ? "Rotation on" : "Rotation paused (Space)", 1400); }, "0": () => { zoomT = 0; },
    "/": () => { if ($("pvQ").offsetParent) $("pvQ").focus(); }, "?": () => $("popwin")?.dataset.kind === "keys" ? closePopup()
      : popup("keys", "Keyboard shortcuts", `<div class="keys">${KEYS.map(([a, b]) => `<kbd>${a}</kbd><span>${b}</span>`).join("")}</div>`),
    Escape: closePopup}[k.length === 1 ? k.toLowerCase() : k];
  if (act) { if (k !== "Escape") ev.preventDefault(); act(); }
});

/* colour popup: small, no dimming, so the design stays visible while you try the schemes */
const SCHEME_NOTE = {"": "The design's own colours", spectrum: "Balanced rainbow, soft fades", aurora: "Cool: mint, cyan, blue, violet", sunset: "Warm: magenta, orange, gold",
  pastel: "Soft pastels: rose, peach, mint, sky", negative: "The original colours turned to their opposites"};
function renderColorPop(){
  const pop = $("colorPop"), d = DESIGNS[THEME];
  const own = Object.values(d.type), bar = k => k === "negative" ? own.map(negCol) : k ? SCHEMES[k].stops : own;
  pop.innerHTML = `<h4>Colours · ${esc(d.name)}</h4><div class="row">` + [["", "Original"], ...Object.entries(SCHEMES).map(([k, v]) => [k, v.name])].map(([k, l]) =>
    `<button class="${(SCHEME || "") === k ? "on" : ""}" data-s="${k}" title="${SCHEME_NOTE[k]}"><i style="background:linear-gradient(90deg,${bar(k).join(",")})"></i>${l}</button>`).join("") + "</div>";
  pop.querySelectorAll("button").forEach(b => b.onclick = ev => { ev.stopPropagation(); SCHEME = b.dataset.s || null;
    try { SCHEME ? localStorage.setItem(schemeKey(THEME), SCHEME) : localStorage.removeItem(schemeKey(THEME)); } catch {} renderColorPop(); anchorJ(); });
}
function toggleColorPop(on){
  const pop = $("colorPop"); pop.classList.toggle("on", on); $("tColor").classList.toggle("on", on); if (!on) return;
  renderColorPop(); const r = $("tColor").getBoundingClientRect();
  pop.style.top = (r.bottom + 10) + "px"; pop.style.left = Math.max(12, Math.min(innerWidth - pop.offsetWidth - 12, r.left + r.width / 2 - pop.offsetWidth / 2)) + "px";
}
if (schemeOK(THEME)) $("tColor").style.display = "";
$("tColor").onclick = ev => { ev.stopPropagation(); toggleColorPop(!$("colorPop").classList.contains("on")); };
$("colorPop").onclick = ev => ev.stopPropagation();
addEventListener("click", () => toggleColorPop(false));
addEventListener("keydown", ev => { if (ev.key === "Escape") toggleColorPop(false); });

/* ---------- loop ---------- */
// The server counts the open pages by this id and stops with the last one, so a closing page says goodbye. keepalive lets the
// request outlive the page; a reload is a new page that reports at once. It also says where the window is: the next one opens there.
const PAGE = crypto.randomUUID(); let serverRun = "", pastRun = 0;
addEventListener("pagehide", () => {
  const place = {x: screenX, y: screenY, w: outerWidth, h: outerHeight, screen: {w: screen.width, h: screen.height}};
  isayaPost("/api/bye", {page: PAGE, place}, {keepalive: true}).catch(() => {}); });
async function newToken(){ const m = (await (await fetch("/")).text()).match(/name="isaya-token" content="([^"]+)"/);
  if (m) document.querySelector('meta[name="isaya-token"]').content = m[1]; return !!m; }
async function poll(){
  try {
    const d = await (await fetch("/events?since=" + next + "&app=main&page=" + PAGE)).json();
    if (serverRun && d.run !== serverRun && d.past !== pastRun) return location.reload(); // older sessions came in: every event has a new id
    pastRun = d.past; if (serverRun && d.run !== serverRun) await newToken(); serverRun = d.run; // the server was replaced: its POSTs need its own token
    if (firstLoad) dropEarlySessions(); // the placeholders from /sessions give way to the real sessions
    d.events.forEach(e => { events.push(e); ingest(e); });
    if (events.length > 4000) events = events.slice(-3000);
    next = d.next;
    if (d.events.length || firstLoad) { renderLeft(); renderRight(); renderStatus(); }
    if (d.events.some(e => e.kind === "edit") || (V && Object.keys(V.pending || {}).length)) loadVault();
    if (firstLoad) loadOldSessions();
    firstLoad = false; offFails = 0; if (typeof setOffline === "function") setOffline(false);
  } catch { $("status").innerHTML = `<span style="color:var(--rose)">● server offline</span>`;
    if (++offFails >= 2 && typeof setOffline === "function") setOffline(true); } // one missed poll is not worth a screen
}
let offFails = 0;
let vaultBusy = false;
// previews from months that were moved to events-archive/ stay visible
fetch("/archived-previews").then(r => r.json()).then(d => { for (const e of d.events) if (!previews.has(e.preview)) previews.set(e.preview, e); renderRight(); }).catch(() => {});async function loadVault(){
  if (vaultBusy) return; vaultBusy = true;
  try { V = await (await fetch("/vault")).json(); applyCaps(); buildNodes(); renderVault(); renderStatus(); askPast(); askCheats(); } catch {} finally { vaultBusy = false; }
}
// panels and buttons the harness cannot fill are hidden (V.caps from the server's provider, see providers.py)
function applyCaps(){
  const caps = V.caps ? new Set(V.caps) : null;
  for (const [cap, el] of [["skills", $("deck")?.closest(".panel")], ["mods", $("mods")?.closest(".panel")], ["usage", $("tUsage")]])
    if (el) el.style.display = !caps || caps.has(cap) ? "" : "none";
}

/* ---------- slide-open drawers: every side panel gets an Expand button ---------- */
function isOpen(id){ const p = $(id)?.closest(".panel"); return !!p && p.classList.contains("drawer") && !p.classList.contains("closing"); }
function closeDrawer(){
  const p = document.querySelector(".panel.drawer:not(.closing)"); if (!p) return;
  p.classList.add("closing"); $("scrim").classList.remove("on");
  setTimeout(() => { p.classList.remove("drawer", "closing"); p.querySelector(".xp").textContent = "Expand"; renderAll(); }, 240);
}
function openDrawer(p){
  closeDrawer();
  setTimeout(() => { p.classList.add("drawer"); p.querySelector(".xp").textContent = "Close"; $("scrim").classList.add("on"); renderAll(); },
    document.querySelector(".panel.drawer") ? 250 : 0);
}
/* each side panel can fold away to a vertical tab on the window edge; click the tab to slide it back */
const getMin = () => { try { return new Set(JSON.parse(localStorage.getItem("isaya-min") || "[]")); } catch { return new Set(); } };
function layoutMin(){
  const os = document.querySelector(".os"), mins = [];
  for (const col of document.querySelectorAll(".os > .col")) {
    const ps = [...col.querySelectorAll(":scope > .panel")], m = ps.filter(p => p.classList.contains("min"));
    col.classList.toggle("hasmin", m.length > 0); col.classList.toggle("allmin", m.length === ps.length);
    col.querySelector(".rail").innerHTML = m.map(p => `<button class="vtab" data-p="${p.dataset.p}" title="Open ${p.dataset.p}">${p.querySelector(".ico").outerHTML}<span>${p.dataset.p}</span></button>`).join("");
    col.querySelectorAll(".vtab").forEach(t => t.onclick = () => setMin(col.querySelector(`.panel[data-p="${t.dataset.p}"]`), false));
    mins.push(...m.map(p => p.dataset.p)); }
  os.classList.toggle("lmin", document.querySelector(".col.left").classList.contains("allmin"));
  os.classList.toggle("rmin", document.querySelector(".col.right").classList.contains("allmin"));
  try { localStorage.setItem("isaya-min", JSON.stringify(mins)); } catch {}
  document.querySelectorAll(".foldh").forEach(h => h.classList.toggle("folded", h.parentNode.classList.contains("allmin")));
  resize();
}
let layoutAnim = null;
function animateLayout(change){
  const os = document.querySelector(".os"), cols = [...os.children].filter(e => e.matches(".col, .centre"));
  if (layoutAnim) { cancelAnimationFrame(layoutAnim); layoutAnim = null; }
  os.style.gridTemplateColumns = "";
  if (getComputedStyle(os).gridTemplateColumns.split(" ").length !== 3) { change(); return; } // stacked (narrow) layout: nothing to glide
  const from = cols.map(c => c.getBoundingClientRect().width);
  VIEW.ease = null; VIEW.lock ??= viewNow(); // the picture stays exactly where it is on screen while the panels glide
  change();
  const to = cols.map(c => c.getBoundingClientRect().width), t0 = performance.now(), dur = 520;
  const set = e => os.style.gridTemplateColumns = from.map((f, i) => (f + (to[i] - f) * e).toFixed(1) + "px").join(" ");
  // panels are done: release the pin and let the picture settle into the new centre (only moves if the centre changed)
  const finish = () => { os.style.gridTemplateColumns = ""; layoutAnim = null; VIEW.ease = {from: VIEW.lock, t0: performance.now()}; VIEW.lock = null; settleView(); };
  const step = now => { const k = Math.min(1, (now - t0) / dur), e = k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; // ease in-out
    set(e); resize(); if (k < 1) layoutAnim = requestAnimationFrame(step); else finish(); };
  set(0); resize(); layoutAnim = requestAnimationFrame(step);
  // a hidden window pauses animation frames: make sure the layout still ends up in its final place
  setTimeout(() => { if (layoutAnim && performance.now() - t0 >= dur) { cancelAnimationFrame(layoutAnim); finish(); } }, dur + 400);
}
function setMin(p, on){
  const right = !!p.closest(".col.right");
  if (on) { p.style.animation = `${right ? "slideROut" : "slideLOut"} .22s ease-in forwards`;
    setTimeout(() => { p.style.animation = ""; p.classList.add("min"); animateLayout(layoutMin); renderAll(); }, 220); }
  else { animateLayout(() => { p.classList.remove("min"); layoutMin(); }); p.style.animation = `${right ? "slideR" : "slideL"} .25s ease-out`; renderAll(); setTimeout(() => p.style.animation = "", 260); }
}
// fold buttons in the top bar: one side, or both. If everything there is already folded, they unfold it again.
// Folding remembers which panels were open; unfolding opens only those again (all, if none were remembered).
const getWasOpen = () => { try { return JSON.parse(localStorage.getItem("isaya-wasopen") || "{}"); } catch { return {}; } };
function foldCols(cols){
  let ps = cols.flatMap(c => [...c.querySelectorAll(":scope > .panel")]);
  const on = ps.some(p => !p.classList.contains("min")), was = getWasOpen();
  closeDrawer();
  for (const c of cols) { const side = c.classList.contains("right") ? "r" : "l", cp = [...c.querySelectorAll(":scope > .panel")];
    const open = cp.filter(p => !p.classList.contains("min")).map(p => p.dataset.p);
    if (on && open.length) was[side] = open; } // a side that is already folded keeps its earlier memory
  if (on) { try { localStorage.setItem("isaya-wasopen", JSON.stringify(was)); } catch {} }
  else ps = cols.flatMap(c => { const cp = [...c.querySelectorAll(":scope > .panel")], keep = was[c.classList.contains("right") ? "r" : "l"] || [];
    const sel = cp.filter(p => keep.includes(p.dataset.p)); return sel.length ? sel : cp; });
  if (on) { ps.forEach(p => { if (!p.classList.contains("min")) p.style.animation = `${p.closest(".col.right") ? "slideROut" : "slideLOut"} .22s ease-in forwards`; });
    setTimeout(() => { animateLayout(() => { ps.forEach(p => { p.style.animation = ""; p.classList.add("min"); }); layoutMin(); }); renderAll(); }, 220); }
  else { animateLayout(() => { ps.forEach(p => p.classList.remove("min")); layoutMin(); });
    ps.forEach(p => p.style.animation = `${p.closest(".col.right") ? "slideR" : "slideL"} .25s ease-out`); renderAll(); setTimeout(() => ps.forEach(p => p.style.animation = ""), 260); }
}
// both sides in ONE call, so they glide together and the sphere stays centred:
// folds everything if any panel is open, otherwise opens everything
function foldBoth(){ foldCols([...document.querySelectorAll(".os > .col")]); }
/* hover handle on each sidebar's inner edge: fold this side, or both sides */
const CHEV = d => `<svg viewBox="0 0 24 24"><path d="${d}"/></svg>`;
for (const col of document.querySelectorAll(".os > .col")) {
  const right = col.classList.contains("right"), h = document.createElement("div"); h.className = "foldh";
  h.innerHTML = `<button class="fside" title="Fold / unfold this side">${CHEV(right ? "M10 7l5 5-5 5" : "M14 7l-5 5 5 5")}</button>
    <button class="fboth" title="Fold / unfold both sides (focus mode, key F)">${CHEV("M7 7l-4 5 4 5M17 7l4 5-4 5")}</button>`;
  h.querySelector(".fside").onclick = ev => { ev.stopPropagation(); foldCols([col]); };
  h.querySelector(".fboth").onclick = ev => { ev.stopPropagation(); foldBoth(); };
  col.appendChild(h); }
for (const col of document.querySelectorAll(".os > .col")) { const r = document.createElement("div"); r.className = "rail"; col.prepend(r); }
const startMin = getMin();
document.querySelectorAll(".col .panel").forEach(p => {
  p.dataset.p = p.querySelector(".ph h2").textContent;
  const mn = document.createElement("button"); mn.className = "btn mn"; mn.textContent = "–"; mn.title = "Fold this panel to the side";
  mn.onclick = ev => { ev.stopPropagation(); setMin(p, true); };
  p.querySelector(".ph").appendChild(mn);
  if (startMin.has(p.dataset.p)) p.classList.add("min");
  const b = document.createElement("button"); b.className = "btn xp"; b.textContent = "Expand";
  b.onclick = ev => { ev.stopPropagation(); p.classList.contains("drawer") ? closeDrawer() : openDrawer(p); };
  p.querySelector(".ph").appendChild(b);
});
layoutMin();
$("scrim").onclick = () => { toggleThemes(false); closeDrawer(); };
addEventListener("keydown", ev => { if (ev.key === "Escape" && !$("dlg").open) { toggleThemes(false); closeDrawer(); } });

try { sound = localStorage.getItem("ld-sound") === "1"; } catch {}
$("tSound").classList.toggle("on", sound);
$("tSound").onclick = () => { sound = !sound; $("tSound").classList.toggle("on", sound); try { localStorage.setItem("ld-sound", sound ? "1" : "0"); } catch {} if (sound) chime(); };
$("tInfo").onclick = ev => { ev.stopPropagation(); $("popwin")?.dataset.kind === "tour" ? closePopup() : openTour(); }; // the quick look (7-board.js)

$("tRing").onclick = () => setRingMode(ringMode === "apps" ? "tools" : "apps");
buildRing(); addEventListener("resize", resize); resize(); loadApps();
// polling: every 1.5 s while visible, every 6 s while the window is hidden or minimised
loadEarlySessions(); // the session list before the first poll lands (placeholders, see 3-panels.js)
(function pollLoop(){ poll().finally(() => setTimeout(pollLoop, document.hidden ? 6000 : 1500)); })();
loadVault(); setInterval(() => { if (!document.hidden) loadVault(); }, 30000); setInterval(() => { if (!document.hidden) { renderLeft(); renderStatus(); } }, 15000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { loadVault(); renderAll(); } });
requestAnimationFrame(frame);

// Hide preview cards whose file no longer exists (deleted after it was shown).
async function loadGone(){ try { const g = (await (await fetch("/gone")).json()).gone.map(x => x.toLowerCase()); if (g.length !== gone.size || g.some(x => !gone.has(x))) { gone.clear(); g.forEach(x => gone.add(x)); renderRight(); } } catch {} }
loadGone(); setInterval(loadGone, 15000);
