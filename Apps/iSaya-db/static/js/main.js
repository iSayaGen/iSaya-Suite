// Boot, and the one module that starts anything: builds the page frame, opens sources, keeps the heartbeat the launcher relies on
// (a tick once a second, a bye when the page closes). Other tasks plug in through registerTab, registerPanel and the state events.
import {api} from "./api.js";
import * as design from "./design.js";
import * as diagram from "./diagram.js";
import {el, stateCard} from "./dom.js";
import * as chips from "./chips.js";
import * as copy from "./copy.js";
import {describeError} from "./format.js";
import {createGrid} from "./grid.js";
import * as query from "./query.js";
import * as relations from "./relations.js";
import * as colpanel from "./colpanel.js";
import * as rowpanel from "./rowpanel.js";
import * as tablepanel from "./tablepanel.js";
import * as router from "./router.js";
import {state} from "./state.js";
import {fillNothingOpen, mountRecent} from "./recent.js";
import * as reload from "./reload.js";
import {mountTables} from "./tables.js";
import {mountViewMenu} from "./viewmenu.js";

const SOURCE_ID = /^[0-9a-f]{16}$/;
const GONE_TEXT = (name) => `${name || "The file"} was moved or deleted. The last view stays visible, greyed.`;
const NOTHING_OPEN = "Paste a path to a .db or .sqlite file above, or pick one from Recent. iSaya db only reads it.";
const APP = document.title; // "iSaya db", or the person's own name: the server writes it into the page
const cur = state.current;

// A source id in the address must not stay there, so a reload does not open it again.
const wanted = new URL(location.href).searchParams.get("open");
if (wanted !== null) history.replaceState(null, "", location.pathname + location.hash);

// ---- registries (other tasks fill these in)

const tabs = new Map(); // name -> {label: string | () => string, mount(el), unmount(), visible?()}
const panels = new Map(); // name -> {mount(el, {setMeta, setTitle})}
const PANEL_TABS = [["row", "Row"], ["column", "Column"], ["table", "Table"]]; // the right column's tabs, in order
let activePanel = "row";
const metas = {}; // tab name -> the text at the right of the tab bar
let active = "diagram";
let ui = null; // the frame's elements once built
let openError = null; // {kind, title, text}: shown in place of the tab while set

// registerTab("diagram", {label, mount(el), unmount()}): a tab in the centre. Registering a name again replaces it.
export function registerTab(name, spec) {
  if (active === name) tabs.get(name)?.unmount?.();
  tabs.set(name, spec);
  if (ui) { renderTabs(); if (active === name) refreshPane(); }
}

// registerPanel("row" | "column" | "table", {mount(el, {setMeta, setTitle})}): fills one tab of the right column.
export function registerPanel(name, spec) {
  panels.set(name, spec);
  if (ui && ui.panels[name]) mountPanel(name);
}

// Shows a right-column tab by name. Each tab keeps its content while another is shown.
export function showPanel(name) {
  if (!ui?.panels[name] || name === activePanel) return;
  activePanel = name;
  renderPanelTabs();
}

// Shows a tab by name.
export function showTab(name) {
  if (!tabs.has(name) || name === active) return;
  tabs.get(active)?.unmount?.();
  active = name;
  renderTabs();
  refreshPane();
}

// Opens a table's rows (pushes a history entry). view: {sort, filters, search, limit}. For the diagram, row panel and foreign keys.
export function openTable(table, view = {}) {
  if (!cur.source) return;
  showTable(table, {sort: view.sort || [], filters: view.filters || [], search: view.search || "", limit: view.limit || cur.limit}, true);
}

const label = (tab) => (typeof tab.label === "function" ? tab.label() : tab.label);

// ---- the frame

// Windows "Copy as path" puts the path in double quotes.
export function unquote(text) {
  const t = text.trim();
  return t.length >= 2 && t.startsWith('"') && t.endsWith('"') ? t.slice(1, -1).trim() : t;
}

function build() {
  const path = el("input", {
    class: "in", type: "text", placeholder: "Paste a path to a .db or .sqlite file", "aria-label": "Database path",
    autocomplete: "off", spellcheck: "false", "aria-describedby": "pathmsg",
    onkeydown: (e) => { if (e.key === "Enter") openPath(); },
    onpaste: () => setTimeout(() => { const plain = unquote(path.value); if (plain !== path.value) path.value = plain; }, 0),
  });
  const pathMsg = el("div", {class: "pathmsg", id: "pathmsg", role: "alert", hidden: true});
  const pathRow = el("div", {class: "path"}, path, el("button", {class: "btn", type: "button", onclick: () => openPath()}, "Open"));
  const statusHost = el("div", {class: "statusbox"});
  const bannerHost = el("div", {class: "bannerhost"});
  const viewbox = el("div", {class: "viewbox"});
  const left = el("div", {class: "col left"});
  const back = el("button", {class: "btn", type: "button", title: "Back", "aria-label": "Back", onclick: () => state.emit("nav:back")}, "‹");
  const tabBar = el("span", {class: "seg"});
  const meta = el("span", {class: "meta"});
  const drawerHost = el("span", {class: "qdrawerbtn"});
  const progress = el("div", {class: "progress", role: "progressbar", "aria-label": "Loading"});
  const noticeHost = el("div", {});
  const pane = el("div", {class: "pane"});
  const stage = el("div", {class: "stage"}, noticeHost, pane);
  const panelTabs = el("div", {class: "ptabs"});
  const panelUi = {};
  for (const [name, heading] of PANEL_TABS) {
    const title = el("h2", {}, heading);
    const meta = el("span", {class: "meta"});
    const body = el("div", {class: "panel-body"});
    const box = el("div", {class: "panel", hidden: name !== activePanel}, el("div", {class: "ph"}, title, meta), body);
    panelUi[name] = {box, title, meta, body, heading};
  }
  const shell = document.querySelector(".shell");
  shell.replaceChildren(
    el("div", {class: "top"},
      el("div", {class: "brand"}, APP.replace(/db$/, ""), el("span", {}, "db")),
      el("div", {class: "pathcol"}, pathRow, pathMsg),
      statusHost,
      viewbox),
    bannerHost,
    el("div", {class: "cols3"},
      left,
      el("div", {class: "col mid"}, el("div", {class: "tabs"}, back, tabBar, meta, drawerHost), progress, stage),
      el("div", {class: "col right"}, panelTabs, ...Object.values(panelUi).map((p) => p.box))));
  ui = {drawerHost, path, pathMsg, statusHost, bannerHost, tabBar, meta, progress, noticeHost, pane, stage, panelTabs, panels: panelUi};
  renderPanelTabs();
  mountRecent(pathRow, {onOpen: openFromRecent, onError: showPathError, onChange: () => { if (!cur.source && !openError) refreshPane(); }});
  mountViewMenu(viewbox);
  // A click in the table list fills the right column's Table tab and nothing else; a double click or Enter opens the rows;
  // Alt+click puts the name in the query editor (a drag of a row does too, by dropping its text there).
  mountTables(left, {
    onPick: (table) => state.emit("table:pick", {table}),
    onOpen: (table) => { state.emit("table:pick", {table}); openTable(table); },
    onInsert: (table) => state.queryBox?.insert(table.schema, table.name),
  });
}

function mountPanel(name) {
  const p = ui.panels[name];
  p.body.replaceChildren();
  p.title.textContent = p.heading;
  p.meta.textContent = "";
  panels.get(name).mount(p.body, {setMeta: (text) => { p.meta.textContent = text; }, setTitle: (text) => { p.title.textContent = text || p.heading; }});
}

function renderPanelTabs() {
  ui.panelTabs.replaceChildren(...PANEL_TABS.map(([name, heading]) =>
    el("button", {class: `btn${name === activePanel ? " on" : ""}`, type: "button", "aria-pressed": String(name === activePanel), onclick: () => showPanel(name)}, heading)));
  for (const [name, p] of Object.entries(ui.panels)) p.box.hidden = name !== activePanel;
}

function renderTabs() {
  const buttons = [];
  if (cur.source) {
    for (const [name, tab] of tabs) {
      if (tab.visible && !tab.visible()) continue;
      buttons.push(el("button", {class: `btn${name === active ? " on" : ""}`, type: "button", onclick: () => showTab(name)}, label(tab)));
    }
  }
  ui.tabBar.replaceChildren(...buttons);
  ui.meta.textContent = cur.source ? metas[active] || "" : "";
}

function firstLook() {
  return el("section", {class: "firstlook"}, el("h2", {}, "Open a database to look inside"),
    el("p", {}, "Paste a path to a .db or .sqlite file above, or click a database in iSaya Terminal's Previews. iSaya db only reads: nothing here can change your file."),
    el("dl", {}, ...[["Diagram", "all tables and how they are connected"], ["Rows", "sort, filter and search, then export to CSV"],
      ["Query", "your own SQL, with suggestions while you type"]].flatMap(([name, text]) => [el("dt", {}, name), el("dd", {}, text)])));
}

function refreshPane() {
  tabs.get(active)?.unmount?.();
  ui.pane.replaceChildren();
  if (openError) ui.pane.append(stateCard(openError.kind, openError.title, openError.text));
  else if (!cur.source) {
    const recent = el("div", {});
    const line = el("p", {class: "pane-text empty"}, NOTHING_OPEN);
    ui.pane.append(line, recent);
    fillNothingOpen(recent, {onOpen: openFromRecent, onError: showPathError})
      .then((count) => { if (count === 0 && line.isConnected) line.replaceWith(firstLook()); }); // no file opened yet: say what is here
  }
  else tabs.get(active)?.mount(ui.pane);
  renderTabs();
}

const stageTools = {
  setMeta(text) { metas.rows = text; if (active === "rows") ui.meta.textContent = text; },
  notice(kind, title, text, ...nodes) { ui.noticeHost.replaceChildren(stateCard(kind, title, text, ...nodes)); },
  clearNotice() { ui.noticeHost.replaceChildren(); },
  setGone(gone) { ui.stage.classList.toggle("gone", gone); },
  busy(on) { ui.progress.classList.toggle("on", on); },
};

// ---- sources and tables

let opening = null;
let openGeneration = 0;

// Opens a source by id. Opening the one already open (or being opened) does nothing; true when it is open afterwards.
async function openSource(id) {
  if (cur.source?.id === id) return true;
  if (opening === id) return false;
  opening = id;
  const mine = ++openGeneration;
  stageTools.busy(true);
  stageTools.clearNotice();
  stageTools.setGone(false);
  try {
    const [schema, listed] = await Promise.all([api.get(`/api/s/${id}/schema`), api.get("/api/sources")]);
    if (mine !== openGeneration) return false;
    const found = (Array.isArray(listed) ? listed : listed.sources || []).find((s) => s.id === id);
    openError = null;
    stageTools.clearNotice();
    stageTools.setGone(false);
    Object.assign(cur, {
      source: {id, name: found?.name ?? "", folder: found?.folder ?? "", capabilities: schema.capabilities, tables: schema.tables},
      table: null, sort: [], filters: [], search: "", cursor: null, cursorStack: [], selected: null,
    });
    metas.rows = "";
    active = "diagram";
    activePanel = "row";
    renderPanelTabs();
    document.title = found?.name ? `${found.name} · ${APP}` : APP;
    state.emit("source:open", {source: cur.source});
    refreshPane();
    return true;
  } catch (e) {
    if (mine === openGeneration) showOpenError(e);
    return false;
  } finally {
    if (mine === openGeneration) { opening = null; stageTools.busy(false); }
  }
}

function showOpenError(e) {
  openError = describeError(e);
  refreshPane();
}

function showTable(table, view, push) {
  if (!cur.source.tables.some((t) => t.schema === table.schema && t.name === table.name)) {
    openError = {kind: "bad", title: "No such table", text: `${table.name} is not in this file.`};
    return refreshPane();
  }
  openError = null;
  Object.assign(cur, {table, sort: view.sort, filters: view.filters, search: view.search, limit: view.limit, cursor: null, cursorStack: [], selected: null});
  if (push) router.push({source: cur.source.id, table, sort: cur.sort, filters: cur.filters, search: cur.search, limit: cur.limit});
  active = "rows";
  refreshPane();
  state.emit("table:open", {table});
}

// The address said so (first load, back, forward).
async function applyRoute(route) {
  if (!route.source) return;
  if (!(await openSource(route.source))) return;
  if (route.table) showTable(route.table, route, false);
  else if (cur.table) {
    cur.table = null;
    active = "diagram";
    refreshPane();
  }
}

// A source arrived by id (the path box, ?open=, the tick): open it and put it in the address.
async function openAndRoute(id) {
  if (typeof id !== "string" || !SOURCE_ID.test(id)) return;
  if (!(await openSource(id))) return;
  if (router.parse().source !== id) router.push({source: id, table: null, sort: [], filters: [], search: "", limit: cur.limit});
}

// The path box: Enter or Open. A refusal shows the server's reason under the box and keeps the typed text.
async function openPath() {
  const raw = unquote(ui.path.value);
  if (!raw) return;
  if (raw !== ui.path.value) ui.path.value = raw;
  stageTools.busy(true);
  try {
    const {id} = await api.post("/api/open", {path: raw});
    showPathError(null);
    await openAndRoute(id);
  } catch (e) {
    showPathError(e);
  } finally {
    stageTools.busy(false);
  }
}

function openFromRecent(id) {
  showPathError(null);
  return openAndRoute(id);
}

// One rose line under the path box; null clears it.
function showPathError(e) {
  ui.pathMsg.textContent = e ? e.body?.reason || describeError(e).text : "";
  ui.pathMsg.hidden = !e;
}

// ---- heartbeat

const PAGE = crypto.randomUUID(); // this page's id: the server counts the open pages and stops with the last one

async function tick() {
  try {
    const answer = await api.get("/api/tick", {page: PAGE});
    if (answer?.open) openAndRoute(answer.open);
  } catch (e) {
    if (e.status === 403) await api.renewToken(); // a restarted server has a new token
  }
}

// ---- boot

build();
const grid = createGrid(stageTools);
registerTab("diagram", {
  label: "Diagram",
  mount(host) { host.append(el("p", {class: "pane-text empty"}, "The schema diagram comes here.")); },
  unmount() {},
});
registerTab("rows", {
  label: () => `${cur.source?.tables.find((t) => t.schema === cur.table?.schema && t.name === cur.table?.name)?.kind === "view" ? "◫" : "▦"} ${cur.table?.name ?? ""}`,
  visible: () => cur.table !== null,
  mount(host) { host.append(grid.root); },
  unmount() { grid.root.remove(); },
});
reload.install({statusHost: ui.statusHost, bannerHost: ui.bannerHost, grid});
// The file is gone (reload.js): the grid shows its gone state; without a table, the same card over the diagram.
state.on("source:gone", async () => {
  if (cur.table && (await grid.refresh()) === "gone") return;
  stageTools.setGone(true);
  stageTools.notice("bad", "File gone", GONE_TEXT(cur.source?.name));
});
diagram.install({registerTab, showTab, openTable, state});
relations.install({state, openTable});
rowpanel.install({registerPanel, showPanel, openTable, state});
colpanel.install({registerPanel, showPanel, openTable, state});
tablepanel.install({registerPanel, showPanel, openTable, state});
query.install({registerTab, state, stage: ui.stage, drawerHost: ui.drawerHost});
// The query box moved between its tab and its drawer: the tab bar follows; a shown Query tab gives way.
state.on("view:change", (e) => {
  if (e.querybox === undefined) return;
  if (active === "query" && tabs.get("query")?.visible?.() === false) showTab(cur.table ? "rows" : "diagram");
  else renderTabs();
});
copy.install({state, gridRoot: grid.root});
chips.install({state});
state.on("nav:back", () => router.back());
router.start(applyRoute);
refreshPane();
if (wanted !== null) openAndRoute(wanted);
else applyRoute(router.parse());
design.start(); // follows the Terminal's design from page load
tick();
setInterval(tick, 1000);
// The page is closing or reloading: with the last one the server stops a moment later; a reloaded page is a new one and ticks
// before that. keepalive lets the request outlive the page.
addEventListener("pagehide", () => { // the goodbye also says where the window is, so the next one opens there
    const place = {x: screenX, y: screenY, w: outerWidth, h: outerHeight, screen: {w: screen.width, h: screen.height}};
    api.post("/api/bye", {page: PAGE, place}, {keepalive: true}).catch(() => {});
  });
