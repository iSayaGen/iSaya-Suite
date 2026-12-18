// + New: the menu under the + in the search field, and the small panel after it.
//
// The menu lists the five templates, each saying where it goes. A click or Enter opens the panel: a title (a text box for an idea), one
// line that says exactly where the file will land, and a select only when the home is unclear (see new-logic.js destination()).
// Create asks the server (POST /api/new) with a template name, the title and a home key the server offered, never a path. The new file
// opens in Edit with the cursor at the end (the window event isaya-md:new, which page.js listens for). An idea goes to the Terminal's
// Later inbox (POST /api/idea) and the page stays as it is.
// Before Create takes the Page, confirmLeave() asks about unsaved work, and that comes before anything is written: Stay leaves nothing.
//
// initNew()  once, from main.js, after the Tree is mounted.
import {api} from "./api.js";
import {confirmLeave} from "./editor-page.js";
import {getFocus} from "./focus.js";
import {actionLabel, canCreate, contextProject, destination, landingLine, menuEntries} from "./new-logic.js";
import {store} from "./store.js";
import {onNewClick} from "./tree.js";
import {note, popup} from "./ui.js";

const LISTED_WAIT_MS = 6000;
let menu = null;
let stopMenu = () => {};

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const plus = () => document.querySelector(".tsearch .newbtn");
const reasonOf = e => e.body?.reason || (e.status === 0 ? "The server cannot be reached." : e.message);

// ---- the menu

export function closeMenu({refocus = true} = {}) {
  if (!menu) return;
  menu.remove();
  menu = null;
  stopMenu();
  plus()?.setAttribute("aria-expanded", "false");
  if (refocus) plus()?.focus();
}

function openMenu(offers) {
  closeMenu({refocus: false});
  for (const stale of document.querySelectorAll(".nmenu")) stale.remove(); // never two menus
  const project = contextProject(store.byId.get(getFocus().file), getFocus().arm, store.visible());
  const entries = menuEntries(offers, project);
  const box = make("div", "nmenu");
  box.setAttribute("role", "menu");
  box.setAttribute("aria-label", "New");
  const items = entries.map(entry => {
    const item = make("button", "nitem");
    item.type = "button";
    item.setAttribute("role", "menuitem");
    item.append(make("span", "nl", entry.label), make("span", "nto", `→ ${entry.to}`));
    item.addEventListener("click", () => {
      const template = offers.templates.find(t => t.name === entry.name);
      closeMenu({refocus: false});
      openPanel(offers, template, project);
    });
    return item;
  });
  box.append(...items);
  document.body.append(box);
  menu = box;
  const anchor = plus().getBoundingClientRect();
  plus().setAttribute("aria-expanded", "true");
  const width = box.offsetWidth;
  box.style.left = `${Math.max(8, Math.min(anchor.left, innerWidth - width - 8))}px`;
  box.style.top = `${anchor.bottom + 4}px`;
  items[0].focus();

  const move = (from, step) => items[(from + step + items.length) % items.length].focus();
  box.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const at = items.indexOf(document.activeElement);
    if (e.key === "Escape") closeMenu();
    else if (e.key === "ArrowDown") move(at, 1);
    else if (e.key === "ArrowUp") move(at, -1);
    else if (e.key === "Home") move(-1, 1);
    else if (e.key === "End") move(0, -1);
    else if (e.key === "Tab") { closeMenu({refocus: false}); return; }
    else if (e.key === "Enter" || e.key === " ") { e.stopPropagation(); return; } // the button's own click does the rest
    else return;
    e.preventDefault();
    e.stopPropagation(); // the page's single-key shortcuts must not fire from inside the menu
  });
  const outside = e => { if (!e.target.closest?.(".nmenu, .newbtn")) closeMenu({refocus: false}); };
  document.addEventListener("pointerdown", outside, true);
  stopMenu = () => document.removeEventListener("pointerdown", outside, true);
}

let asking = false;

async function begin() {
  if (menu) return closeMenu();
  if (asking) return;
  asking = true;
  try {
    openMenu(await api.get("/api/new"));
  } catch (e) {
    note(reasonOf(e));
  } finally {
    asking = false;
  }
}

// ---- the panel

function listed(id) {
  if (store.byId.has(id)) return Promise.resolve(true);
  return new Promise(resolve => {
    const timer = setTimeout(() => { off(); resolve(false); }, LISTED_WAIT_MS);
    const off = store.on("files", () => { if (store.byId.has(id)) { clearTimeout(timer); off(); resolve(true); } });
  });
}

async function openCreated(made) {
  if (await listed(made.id)) dispatchEvent(new CustomEvent("isaya-md:new", {detail: {id: made.id}}));
  else note(`${made.name} was made, but it is not in the list yet.`);
}

function openPanel(offers, template, project) {
  const idea = template.kind === "idea";
  const dest = destination(template, offers, project);
  let key = dest.pick;
  let busy = false;

  const body = make("div", "npanel");
  const fieldRow = make("label", "nrow");
  fieldRow.append(make("span", "lbl", idea ? "Idea" : "Title"));
  const field = idea ? make("textarea") : make("input");
  field.setAttribute("aria-label", idea ? "Idea" : "Title");
  field.placeholder = idea ? "One or two lines…" : "A short title, it becomes the heading";
  field.autocomplete = "off";
  field.spellcheck = false;
  if (idea) field.rows = 3; else field.maxLength = 200;
  fieldRow.append(field);
  body.append(fieldRow);

  let select = null;
  if (dest.ask && dest.choices.length) {
    const row = make("label", "nrow");
    row.append(make("span", "lbl", idea ? "Group in the dashboard's Later panel" : "Project"));
    select = make("select");
    select.setAttribute("aria-label", idea ? "Group" : "Project");
    if (!key) {
      const hint = make("option", "", "Choose a project…");
      hint.value = "";
      select.append(hint);
    }
    for (const c of dest.choices) {
      const option = make("option", "", c.label);
      option.value = c.key;
      select.append(option);
    }
    select.value = key ?? "";
    row.append(select);
    body.append(row);
    select.addEventListener("change", () => { key = select.value || null; refresh(); });
  }

  const line = make("div", "nline");
  const error = make("div", "nerr");
  error.setAttribute("role", "alert");
  error.hidden = true;
  const cancel = make("button", "btn", "Cancel");
  const go = make("button", "btn nbtn", "Create");
  cancel.type = go.type = "button";
  const actions = make("div", "nact");
  actions.append(make("span", "sp"), cancel, go);
  body.append(line, error, actions);

  const home = () => (offers.homes ?? []).find(h => h.key === key);
  const filled = () => field.value.trim().length > 0;

  function refresh() {
    const text = !dest.choices.length ? (idea ? "There is no place to park an idea." : "There is no project to put a decision record in yet.")
      : key ? landingLine(template, offers, key) : "Choose a project to see where the file will go.";
    line.textContent = text;
    go.textContent = actionLabel(template, home());
    go.disabled = busy || !filled() || !key || (!idea && !canCreate(home()));
    cancel.disabled = false;
  }

  function fail(text) {
    error.textContent = text;
    error.hidden = !text;
  }

  async function submit() {
    if (go.disabled) return;
    busy = true;
    fail("");
    refresh();
    try {
      if (idea) {
        await api.post("/api/idea", {text: field.value, project: key});
        close();
        note("Parked in Later");
        return;
      }
      if (!await confirmLeave()) return; // unsaved work and the person said Stay: nothing has been written
      const made = await api.post("/api/new", {template: template.name, title: field.value, home: key});
      close();
      openCreated(made);
    } catch (e) {
      fail(reasonOf(e)); // the text stays in the panel
    } finally {
      busy = false;
      if (body.isConnected) refresh();
    }
  }

  field.addEventListener("input", refresh);
  if (!idea) field.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); submit(); } });
  go.addEventListener("click", submit);
  cancel.addEventListener("click", () => close());

  const close = popup({title: `New · ${template.label}`, body});
  // Esc, the cross and a click outside close the popup inside ui.js: when it goes, the focus goes back to the +
  const watcher = new MutationObserver(() => {
    if (body.isConnected) return;
    watcher.disconnect();
    if (!document.querySelector(".popwin")) plus()?.focus();
  });
  watcher.observe(document.getElementById("popups"), {childList: true});
  refresh();
  field.focus();
}

export function initNew() {
  onNewClick(begin);
}
