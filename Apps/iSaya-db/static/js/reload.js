// Reload (F1 and F2): watches the open source's change token every 2 s and, when the database changed on disk, refreshes the
// table counts and the shown page in place (View → On change: Auto-refresh) or shows a banner that asks first (Ask).
// Polling pauses while the window is hidden and stops when the file is gone. Our own reads never move the token.
import {api} from "./api.js";
import {el} from "./dom.js";
import {state} from "./state.js";
import {onChangeMode} from "./viewmenu.js";

const POLL_MS = 2000;

const two = (n) => String(n).padStart(2, "0");
const clock = (d) => `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`;

// statusHost: the top bar's status place; bannerHost: the place under the top bar; grid: {refresh()} from grid.js.
export function install({statusHost, bannerHost, grid}) {
  const dot = el("span", {class: "dot"}, "●");
  const updated = el("span", {});
  const pause = el("button", {class: "btn", type: "button", hidden: true, "aria-pressed": "false", onclick: () => setPaused(!paused)}, "Pause");
  statusHost.replaceChildren(el("span", {class: "status", role: "status"}, dot, " read-only", updated), pause);

  let sourceId = null;
  let baseline; // the token of what is on screen; undefined until the first answer after a source opened
  let pending = null; // Ask: the newest token the banner stands for
  let paused = false;
  let stopped = false; // the file is gone
  let timer = null;
  let seq = 0; // every poll and refresh takes a number; an answer whose number is old is dropped
  let banner = null;

  function schedule(ms = POLL_MS) {
    clearTimeout(timer);
    timer = setTimeout(poll, ms);
  }

  const live = () => sourceId !== null && !stopped && !paused && !document.hidden;

  async function poll() {
    timer = null;
    if (!live()) return;
    const mine = ++seq;
    const id = sourceId;
    let answer;
    try {
      answer = await api.get(`/api/s/${id}/token`);
    } catch (e) {
      if (mine !== seq) return;
      const code = e.body?.error;
      if (code === "gone" || code === "unknown_source") return gone(id);
      return schedule(); // locked, unreachable, a restarted server's new token: next tick
    }
    if (mine !== seq) return;
    const token = answer?.token ?? null;
    if (baseline === undefined) baseline = token;
    else if (token !== baseline) {
      if (onChangeMode() === "ask") { pending = token; showBanner(); }
      else await refresh(token, mine);
    }
    if (mine === seq) schedule();
  }

  // Refreshes the counts and the page; the token moves on only when the view really caught up.
  async function refresh(token, mine) {
    state.emit("tables:recount");
    const result = await grid.refresh();
    if (mine !== seq) return false;
    if (result === "gone") { gone(sourceId); return false; }
    if (result === "locked") return false; // the old view stays; the next tick tries again
    baseline = token;
    markUpdated();
    return true;
  }

  async function reloadNow() {
    if (pending === null) return hideBanner();
    const mine = ++seq;
    if (await refresh(pending, mine)) { pending = null; hideBanner(); }
    if (mine === seq && live()) schedule();
  }

  function markUpdated() {
    updated.textContent = ` · updated ${clock(new Date())}`;
    dot.classList.remove("pulse");
    void dot.offsetWidth; // restarts the one pulse
    dot.classList.add("pulse");
  }

  function showBanner() {
    if (banner) return; // several changes: one banner
    banner = el("div", {class: "banner", role: "status"},
      el("b", {}, "Changed"), el("span", {}, "The database changed on disk."),
      el("button", {class: "btn", type: "button", onclick: reloadNow}, "Reload"));
    bannerHost.replaceChildren(banner);
  }

  function hideBanner() {
    banner = null;
    bannerHost.replaceChildren();
  }

  function gone(id) {
    if (id !== sourceId || stopped) return;
    stopped = true;
    seq++;
    clearTimeout(timer);
    hideBanner();
    showPause();
    state.emit("source:gone", {id});
  }

  function setPaused(on) {
    paused = on;
    pause.textContent = on ? "Resume" : "Pause";
    pause.setAttribute("aria-pressed", String(on));
    if (on) { seq++; clearTimeout(timer); } else schedule(0);
  }

  function showPause() {
    pause.hidden = sourceId === null || stopped || onChangeMode() !== "auto";
  }

  state.on("source:open", ({source}) => {
    sourceId = source?.id ?? null;
    baseline = undefined;
    pending = null;
    stopped = false;
    seq++;
    hideBanner();
    updated.textContent = "";
    if (paused) setPaused(false);
    showPause();
    if (sourceId !== null) schedule(0);
  });

  state.on("view:change", ({onChange}) => {
    if (onChange === undefined) return;
    if (paused) setPaused(false); // Pause belongs to Auto-refresh: Ask always watches
    showPause();
    if (onChange === "auto" && banner) reloadNow();
  });

  // Hidden: polls stop (live() is false). Visible again: one poll at once, so a change while hidden is one refresh.
  document.addEventListener("visibilitychange", () => { if (live()) schedule(0); });
}
