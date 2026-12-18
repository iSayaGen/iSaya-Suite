// The Peek: a read-only card over the Page panel that shows one linked file without leaving the one on the page.
// Opened by Ctrl click (or Cmd click) on a link or mention.
//
// createPeek({host, read, html, canPeek, openHere})
//   host      the Page panel: the card sits over its rectangle (over the window when the panels are stacked, as the window scrolls then)
//   read(row) the file's {text}; html(row, text) the cleaned HTML (page.js's own path, both nets)
//   canPeek() false while Edit is on or the Page is away; openHere(id, heading) a normal open in the Page
// peek.open(id, heading, opener), peek.close(restoreFocus = true), peek.isOpen()
// The card is built with text nodes; only the file's text goes in as HTML, after the same two nets as the Page. It records no look.
// While open, focus.peek is the file id (the Map rings it and does not turn). Ctrl K (window event isaya-md:close-peek), opening any
// file, Edit and the pop-out close it. It listens to nothing else of focus.peek: Ctrl K's arrow keys set that too.
import {onFocus, setFocus} from "./focus.js";
import {bindKey} from "./keys.js";
import {cardBox, createLatest, peekTarget} from "./peek-logic.js";
import {addShortcut} from "./shortcuts.js";
import {store} from "./store.js";

const STACKED = "(max-width:1100px)";
const NARROW = "(max-width:860px)";
const FAILED = "This file could not be read.";

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

export function createPeek({host, read, html, canPeek, openHere}) {
  const latest = createLatest();
  const veil = make("div", "peekveil");
  const card = make("section", "peekcard");
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", "Peek");
  const where = make("span", "f");
  const here = make("button", "btn", "Open here");
  here.type = "button";
  const x = make("button", "x", "✕");
  x.type = "button";
  x.title = "Close (Esc)";
  x.setAttribute("aria-label", "Close");
  const bar = make("div", "ph");
  bar.append(make("span", "h", "Peek"), where, make("span", "sp"), here, x);
  const md = make("div", "md");
  const body = make("div", "pb");
  body.append(md);
  const foot = make("div", "pf");
  foot.append(make("span", "", "Esc close · a click inside peeks that file"));
  card.append(bar, body, foot);
  veil.hidden = card.hidden = true;
  document.body.append(veil, card);

  let id = null;
  let heading = null;
  let opener = null;
  let timer = 0;

  const place = () => { // over the Page panel; stacked, the panel is as tall as the file, so the window is the panel
    const r = host.getBoundingClientRect();
    const panel = matchMedia(STACKED).matches ? {left: 0, top: 0, width: innerWidth, height: innerHeight} : {left: r.left, top: r.top, width: r.width, height: r.height};
    const box = cardBox(panel, matchMedia(NARROW).matches);
    const px = o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, `${v}px`]));
    Object.assign(veil.style, px(box.veil));
    Object.assign(card.style, px({left: box.left, top: box.top, width: box.width, height: box.height}));
  };

  const isOpen = () => id !== null;

  const close = (restoreFocus = true) => {
    if (!isOpen()) return;
    latest.cancel();
    clearTimeout(timer);
    id = heading = null;
    veil.classList.remove("on");
    card.classList.remove("on");
    timer = setTimeout(() => { veil.hidden = card.hidden = true; md.replaceChildren(); }, 320);
    setFocus({peek: null});
    const back = opener;
    opener = null;
    if (restoreFocus && back?.isConnected) {
      if (back.tabIndex < 0 && !back.hasAttribute("tabindex")) back.tabIndex = -1; // a mention (code) is not focusable by itself
      back.focus?.();
    }
  };

  const say = text => md.replaceChildren(make("div", "empty", text));

  const goToHeading = slug => {
    const hit = slug ? [...md.querySelectorAll("[data-slug]")].find(h => h.dataset.slug === slug) : null;
    if (hit) hit.scrollIntoView({block: "start"});
  };

  const show = async (file, slug, from) => {
    if (!isOpen()) {
      opener = from;
      clearTimeout(timer);
      place();
      veil.hidden = card.hidden = false;
      void card.offsetWidth; // so the fade and the rise start from where they were hidden
      veil.classList.add("on");
      card.classList.add("on");
    }
    const token = latest.next();
    id = file;
    heading = slug;
    const row = store.byId.get(file);
    where.textContent = where.title = row?.path ?? "";
    here.disabled = !row;
    body.scrollTop = 0;
    setFocus({peek: file});
    say(row ? "Reading…" : FAILED);
    here.focus();
    if (!row) return;
    const fail = () => { here.disabled = true; say(FAILED); };
    let answer;
    try {
      answer = await read(row);
    } catch {
      if (latest.is(token)) fail();
      return;
    }
    if (!latest.is(token)) return; // peek A, then B before A came back: only B shows
    try {
      md.innerHTML = html(row, answer.text);
    } catch {
      return fail();
    }
    goToHeading(slug);
  };

  const open = (file, slug, from) => {
    if (file && canPeek()) show(file, slug ?? null, from);
  };

  here.addEventListener("click", () => {
    const [file, slug] = [id, heading];
    if (!file) return;
    close(false);
    openHere(file, slug);
  });
  x.addEventListener("click", () => close());
  veil.addEventListener("pointerdown", e => { e.preventDefault(); close(); });
  addEventListener("resize", () => { if (isOpen()) place(); });

  // Inside the card: a link or mention peeks that file, a heading link scrolls here, an external link goes out as usual.
  md.addEventListener("click", e => {
    const a = e.target.closest?.("a, code.lp");
    if (!a) return;
    if (a.target === "_blank" || a.protocol === "mailto:") return;
    e.preventDefault();
    const t = peekTarget(a);
    if (t) show(t.file, t.heading, opener);
    else if (a.dataset.jump !== undefined) goToHeading(a.dataset.jump);
  });

  bindKey("escape", () => close(), {when: isOpen, typing: true});
  addEventListener("isaya-md:close-peek", () => close(false)); // Ctrl K opened
  onFocus((_, keys) => { if (keys.includes("file") && isOpen()) close(false); });
  addShortcut({section: "Reading and the app", keys: "Ctrl click", text: "Peek at a linked file"});

  return {open, close, isOpen};
}
