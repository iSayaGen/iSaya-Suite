/* iSaya Terminal: the settings window, and the questions asked once (older sessions, the session vault). Each question comes back as a row in
   Settings, the one place to change the answer. What you use while looking at the screen (designs, colours, music) keeps its own icon. */
const many = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
async function postFor(url, body){ // the answer, or an Error whose sentence is meant for the person
  let r; try { r = await isayaPost(url, body); } catch { throw new Error("The server is not answering."); }
  const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || "That did not work."); return d; }

/* ---------- Settings ---------- */
const tog = (id, on) => `<button class="tog ${on ? "on" : ""}" id="${id}" role="switch" aria-checked="${!!on}"><i></i></button>`;
function pastText(p){
  if (p.phase === "reading") return `Reading them now: ${p.read} so far.`;
  if (p.phase === "ready") return `${many(p.read, "session")} come in the next time you open iSaya Terminal.`;
  const n = [p.found && many(p.found, "session"), p.archived && `${p.archived} archived`].filter(Boolean).join(" and ");
  return `Adds sessions from before iSaya. ${n ? `Found: ${n}.` : "None left to add here."}`; }
function openSettings(){
  const name = $("myName").textContent, c = V?.copies, p = V?.past, s = V?.cheats, rows = [];
  const row = (label, text, control) => rows.push(`<div class="set"><div><b>${label}</b><p>${text}</p></div>${control}</div>`);
  row("Your name", "Shown at the top of every iSaya app.", `<button class="btn" id="seName">${esc(name)} · Change</button>`);
  if (c && !c.none) row("Keep a copy of every session", `Your agent deletes old sessions after a while. <b>On:</b> they stay searchable. <b>Off:</b> no new copies; the ones you have stay.${
    c.on ? `<small>${esc(c.folder)}</small>` : c.reason ? `<small>${esc(c.reason)}</small>` : ""}`, tog("seVault", c.on));
  if (p) row("Older sessions", esc(pastText(p)), `<button class="btn" id="sePast" ${["reading", "ready"].includes(p.phase) ? "disabled" : ""}>Add…</button>`);
  if (s && !s.problem) row("Keep the cheat sheet up to date", "<b>On:</b> a small helper lists the commands of new mods. Each run uses about 13,000 tokens of a small model. <b>Off:</b> you add them with a button in the Mods panel.", tog("seCheat", s.auto));
  row("Sound when a task is finished", "Plays a short sound.", tog("seSound", sound));
  const w = popup("settings", "Settings", `<div class="sets">${rows.join("")}</div><div class="nm-err" id="seErr" role="alert"></div>`), on = (id, f) => { const b = w.querySelector(id); if (b) b.onclick = f; };
  const tell = e => { const el = $("seErr"); if (el) el.textContent = e.message; }, again = () => { if ($("popwin")?.dataset.kind === "settings") openSettings(); };
  on("#seName", () => openName());
  on("#seVault", async () => { if (!c.on) return openVaultOn();
    try { V.copies = await postFor("/vault/off", {}); again(); note("Off. Your copies stay where they are", 4000); } catch (e) { tell(e); } });
  on("#sePast", () => openPast());
  on("#seCheat", async () => { await cheatDo({auto: !s.auto}); again(); });
  on("#seSound", () => { toggleSound(); again(); });
}
function toggleSound(){ sound = !sound; try { localStorage.setItem("ld-sound", sound ? "1" : "0"); } catch {} if (sound) chime(); note(`Sound ${sound ? "on" : "off"}`, 1400); }
$("tSettings").onclick = ev => { ev.stopPropagation(); $("popwin")?.dataset.kind === "settings" ? closePopup() : openSettings(); };

/* ---------- asked once, one question at a time: older sessions, the mods' commands (3-panels.js), the vault ---------- */
const mayAsk = () => !$("popwin") && tourSeen() && !document.hidden;
function askOnce(){ askPast(); askCheats(); askVault(); }

// sessions from before the install (server: pastsessions.py)
let pastAsked = false;
function askPast(){ if (pastAsked || V?.past?.phase !== "ask" || !mayAsk()) return; pastAsked = true; openPast(); }
function openPast(){
  const w = popup("past", "Your older sessions", `<div class="nm-w"><div class="us-sum" id="paN"></div>
    <div class="us-note">iSaya reads them on this computer, slowly in the background. No AI, no tokens. It keeps what it keeps of new sessions: prompts, commands, file names and finished tasks, never file contents. They show up the next time you open iSaya Terminal.</div>
    <label class="pa-arch" id="paArch"><input type="checkbox" id="paA"><span></span></label>
    <div class="us-note"><label for="paIn">Are there more in another folder?</label></div><input id="paIn" type="text" spellcheck="false" placeholder="Full path of a .claude folder">
    <div class="nm-err" id="paErr" role="alert"></div>
    <div class="sf-foot"><button class="btn" id="paNo">Not now</button><button class="btn on" id="paYes"></button></div></div>`);
  const input = w.querySelector("#paIn"), yes = w.querySelector("#paYes"), arch = w.querySelector("#paA"), folder = () => input.value.trim();
  let there = V.past.folder || null;
  const show = () => { const {found, archived} = V.past;
    w.querySelector("#paN").textContent = found ? `Found ${many(found, "session")} from before iSaya. Add them?` : archived ? "Every session from before iSaya is archived." : "No sessions from before iSaya here.";
    w.querySelector("#paArch").hidden = !archived; w.querySelector("#paArch span").textContent = `${found ? "Also add" : "Add"} ${archived} archived one${archived === 1 ? "" : "s"}`;
    yes.textContent = folder() ? "Look there" : "Yes, add them"; yes.disabled = !folder() && !found && !(archived && arch.checked); };
  const send = async body => { try { V.past = await postFor("/past", body); return true; } catch (e) { w.querySelector("#paErr").textContent = e.message; return false; } };
  arch.onchange = show; input.oninput = show; show();
  input.onkeydown = ev => { if (ev.key !== "Escape") ev.stopPropagation(); if (ev.key === "Enter") yes.click(); };
  w.querySelector("#paNo").onclick = async () => { if (await send({answer: "no"})) { closePopup(); note("You find them in Settings", 3200); } };
  yes.onclick = async () => {
    if (folder()) { const f = folder(); if (await send({folder: f})) { there = f; input.value = ""; w.querySelector("#paErr").textContent = ""; show(); } return; }
    if (await send({answer: "yes", archived: arch.checked, ...(there ? {folder: there} : {})})) { closePopup(); note("Reading them in the background", 4000); } };
  yes.focus(); }

// the session vault: asked once while it is off, because an install without a person at the keyboard could not ask
const VAULT_ASKED = "isaya-vault-asked";
function askVault(){ let asked = true; try { asked = localStorage.getItem(VAULT_ASKED) === "1"; } catch {} // no storage: never nag
  if (asked || V?.copies?.on !== false || !mayAsk()) return; openVaultOn(); }
function openVaultOn(){ const c = V.copies; try { localStorage.setItem(VAULT_ASKED, "1"); } catch {}
  const w = popup("vaulton", "Keep a copy of every session", `<div class="nm-w"><div class="us-sum">Your agent deletes old sessions after a while. The vault keeps them, so you can still search them later.</div>
    <div class="us-note">The copies stay on this computer, in the folder below. They hold whole conversations and take about as much space again as your agent's own history.</div>
    <div class="us-note"><label for="vaIn">Folder</label></div><input id="vaIn" type="text" spellcheck="false" value="${esc(c.folder)}" placeholder="Full path of a new folder">
    <div class="nm-err" id="vaErr" role="alert">${esc(c.reason)}</div>
    <div class="sf-foot"><button class="btn" id="vaNo">Not now</button><button class="btn on" id="vaYes">Turn on</button></div></div>`);
  const input = w.querySelector("#vaIn"), yes = w.querySelector("#vaYes");
  input.onkeydown = ev => { if (ev.key !== "Escape") ev.stopPropagation(); if (ev.key === "Enter") yes.click(); };
  w.querySelector("#vaNo").onclick = () => { closePopup(); note("You can turn it on in Settings", 3200); };
  yes.onclick = async () => { yes.disabled = true;
    try { V.copies = await postFor("/vault/on", {folder: input.value.trim()}); closePopup(); note("On. The first copy is being made", 4000); }
    catch (e) { w.querySelector("#vaErr").textContent = e.message; yes.disabled = false; } };
  yes.focus(); }
