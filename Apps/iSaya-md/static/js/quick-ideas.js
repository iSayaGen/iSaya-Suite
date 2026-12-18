// Quick ideas: the Terminal's Later notes, in a popup that Pick up opens from a button in its bar (decision 0012).
//
// The notes are read through GET /api/later and ticked through POST /api/later; this app keeps no copy. They are read when Pick up
// opens and when the heartbeat's `later` stamp moves, while Pick up or the popup is open; never by polling.
//
// const quick = createQuickIdeas({active, onChange})
//   active()    true while Pick up is open and showing notes: the notes are worth reading then
//   onChange()  the count or availability changed: the button must be drawn again
// quick.available()  true once the server answered that the Terminal's notes are there
// quick.count()      how many open notes
// quick.button()     a new "Quick ideas" button with its count; a click opens the popup
// quick.refresh()    read the notes now.   quick.onTick(tick)  the heartbeat: reads when the stamp moved.
//
// Text goes in as text only. Several notes may be unfolded at once; they stay unfolded and the scroll stays when the list is drawn again.
import {api} from "./api.js";
import {countNotes, groupNotes} from "./quick-ideas-logic.js";
import {formatChanged} from "./tree-logic.js";
import {note, popup, undo} from "./ui.js";

const TITLE = "Quick ideas";
const EMPTY = "No quick ideas. Park one with /note, or + New → Idea.";

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// One try again after a restarted server's new token.
async function call(fn) {
  try {
    return await fn();
  } catch (e) {
    if (e.status !== 403 || !await api.renewToken()) throw e;
    return fn();
  }
}

export function createQuickIdeas({active, onChange}) {
  let items = [];
  let available = false;
  let gen = 0; // moves with every change of ours and every new stamp: an answer asked for before it is out of date
  let asking = false;
  let stamp;
  let body = null; // the popup's body while it is open
  const unfolded = new Set();
  const buttons = new Set();

  const popupOpen = () => !!body?.isConnected;
  const count = () => items.length;

  function paint(b) {
    const badge = b.querySelector(".badge");
    badge.textContent = count() ? String(count()) : "";
    badge.hidden = !count();
  }

  function syncButtons() {
    for (const b of [...buttons]) {
      if (b.isConnected) paint(b);
      else buttons.delete(b); // drawn again since: the page makes a new one each time
    }
  }

  function changed() {
    syncButtons();
    if (popupOpen()) draw();
    onChange();
  }

  async function refresh() {
    if (asking || !(active() || popupOpen())) return;
    asking = true;
    const mine = gen;
    let next = [];
    let there = false;
    try {
      const answer = await call(() => api.get("/api/later"));
      there = !!answer?.available && Array.isArray(answer.items);
      next = there ? answer.items : [];
    } catch { /* the server is away or has no Terminal: the button stays out */ }
    asking = false;
    if (mine !== gen) return refresh(); // something happened meanwhile: this answer may be old
    if (there === available && JSON.stringify(next) === JSON.stringify(items)) return;
    available = there;
    items = next;
    changed();
  }

  function onTick(tick) {
    if (tick?.later === stamp) return;
    stamp = tick?.later;
    gen++;
    refresh();
  }

  async function tickNote(item) { // ✓ Done: out at once, back with the reason when the Terminal says no
    const before = items;
    gen++;
    items = items.filter(n => n.id !== item.id);
    unfolded.delete(item.id);
    changed();
    try {
      await call(() => api.post("/api/later", {id: item.id, done: true}));
    } catch (e) {
      gen++;
      items = before;
      changed();
      note(e.body?.reason || e.message);
      return;
    }
    undo("Quick idea marked done", async () => {
      try {
        await call(() => api.post("/api/later", {id: item.id, done: false}));
      } catch (e) {
        note(e.body?.reason || e.message);
      }
      gen++;
      refresh();
    });
  }

  function row(n) {
    const wrap = make("div", "qi-wrap");
    const open = unfolded.has(n.id);
    wrap.classList.toggle("open", open);
    const main = make("button", "qi-row");
    main.type = "button";
    main.setAttribute("aria-expanded", String(open));
    const car = make("span", "qi-car", open ? "▾" : "▸");
    car.setAttribute("aria-hidden", "true");
    const top = make("span", "qi-top");
    top.append(car, make("span", "qi-text", n.text));
    main.append(top, make("span", "qi-meta", formatChanged(n.ts, Date.now())));
    main.addEventListener("click", () => {
      const now = !unfolded.has(n.id);
      if (now) unfolded.add(n.id); else unfolded.delete(n.id);
      wrap.classList.toggle("open", now);
      main.setAttribute("aria-expanded", String(now));
      car.textContent = now ? "▾" : "▸";
    });
    const done = make("button", "qi-done", "✓ Done");
    done.type = "button";
    done.title = "Mark this quick idea done";
    done.addEventListener("click", () => tickNote(n));
    wrap.append(main, done);
    return wrap;
  }

  function draw() {
    const scroller = body.parentElement;
    const at = scroller?.scrollTop ?? 0;
    const groups = groupNotes(items);
    const ids = new Set(items.map(n => n.id));
    for (const id of [...unfolded]) if (!ids.has(id)) unfolded.delete(id);
    if (!groups.length) {
      body.replaceChildren(make("div", "qi-empty", EMPTY));
    } else {
      body.replaceChildren(...groups.map(g => {
        const section = make("section", "qi-group");
        const head = make("div", "ksh qi-gh", g.group);
        head.append(make("span", "", String(g.notes.length)));
        section.append(head, ...g.notes.map(row));
        return section;
      }));
    }
    if (scroller) scroller.scrollTop = at;
  }

  function open() {
    if (popupOpen()) return;
    body = make("div", "qi-body");
    popup({title: TITLE, body});
    draw();
    syncButtons();
    refresh();
  }

  function button() {
    const b = make("button", "mini-btn qibtn");
    b.type = "button";
    b.title = "The Terminal's quick notes";
    b.append(make("span", "", TITLE), make("b", "badge"));
    b.addEventListener("click", open);
    buttons.add(b);
    paint(b);
    return b;
  }

  return {available: () => available, count, button, refresh, onTick, popupOpen};
}
