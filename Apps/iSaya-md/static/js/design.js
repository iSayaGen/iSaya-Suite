// Follows iSaya Terminal's live design (its contract: docs/design-state.md in the Terminal repo).
//
// onDesign(fn) calls fn({id, name, group, tokens, scheme, morph, eased, live, isDefault}) at once if a design is known, then on
// every change, and every 400 ms during a morph. Returns a function that stops listening.
//
// Each tick brings the record of that moment. During a morph its tokens are already mixed and the first colours are not sent,
// so the tick's tokens M and eased value e0 are the new starting point, and between ticks this page moves from M to `to` on its
// own clock. At k = 1 it holds on `to` until the server sends something new, and never guesses the next step.
import {store} from "./store.js";

const TOKENS = ["bg", "panel", "panel2", "line", "line2", "accent", "accent2"];
const STEP_MS = 400;
const RAIN_ON = false; // the falling letters are off for now; a later version may bring them back behind the map sphere only
const RAIN_MS = 140;
const RAIN_SIGNS = "アカサタナハマヤラワ0123456789<>/{}#=";

let record = null; // the last tick's design
let shown = null; // the tokens on the page now
let timer = null;
let listeners = [];
let lastSent = "";
let reduced = false;
let onTop = null; // the picture on the top background layer
let joined = null; // the change now on the page, as catchUp() first saw it

export const smooth = k => k * k * (3 - 2 * k);
const clamp = v => Math.min(1, Math.max(0, v));
export const progress = (morph, now) => clamp((now - morph.start) / morph.duration);

const channels = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));

export function mix(a, b, t) {
  const to = channels(b);
  return "#" + channels(a).map((v, i) => Math.round(v + (to[i] - v) * t).toString(16).padStart(2, "0")).join("");
}

// M + (to - M) * (e - e0) / (1 - e0), for all tokens.
export function blend(M, to, e, e0) {
  const t = e0 >= 1 ? 1 : clamp((e - e0) / (1 - e0));
  return Object.fromEntries(TOKENS.map(n => [n, mix(M[n], to[n], t)]));
}

// A change first seen when it is already under way (the Terminal's M key, a page that slept) starts from the colours on the page,
// not with a jump, and still ends with the others. `seen` is what the last call returned. -> {rec: what look() takes, seen}
export function catchUp(rec, now, tokensNow, seen) {
  const m = rec.morph;
  if (!m) return {rec, seen: null};
  if (seen?.start !== m.start) seen = {start: m.start, k: progress(m, now), from: tokensNow};
  if (!seen.from || seen.k <= 0) return {rec, seen};
  return {rec: {...rec, tokens: seen.from, morph: {...m, progress: seen.k}}, seen};
}

// What should show at this moment. Pure: the record, the time, the tokens on the page now, and reduced motion.
export function look(rec, now, tokensNow, calm) {
  const m = rec.morph;
  const k = m ? progress(m, now) : 0;
  if (m && k >= 1) {
    return {side: m.to, tokens: m.to.tokens, morph: null, eased: 0, base: rec.background, next: m.to.background, fade: 1};
  }
  if (!m) return {side: rec, tokens: rec.tokens, morph: null, eased: 0, base: rec.background, next: null, fade: 0};
  const e = smooth(k);
  const tokens = calm && k > 0 ? tokensNow || rec.tokens : // a change not started yet shows its own colours, also with reduced motion
     blend(rec.tokens, m.to.tokens, e, smooth(m.progress ?? 0));
  return {side: rec, tokens, morph: m, eased: e, base: rec.background, next: m.to.background, fade: calm ? 0 : e};
}

function paintTokens(tokens) {
  const root = document.documentElement.style;
  for (const n of TOKENS) root.setProperty(`--${n}`, tokens[n]);
}

function paintBackground({base, next, fade}) {
  const now = document.getElementById("bgNow");
  const top = document.getElementById("bgNext");
  now.style.background = base;
  // A new picture goes on only while the top layer is unseen: swapped while it still shows (the end of a change, or the next one
  // following at once), the new colour appears at that strength for a moment. With nothing to fade it hides at once.
  if (next !== null && next !== onTop) {
    top.style.transition = "none";
    top.style.opacity = 0;
    top.style.background = onTop = next;
    void top.offsetWidth; // the hidden state takes effect before the fade starts again
  }
  top.style.transition = fade ? "" : "none";
  top.style.opacity = fade;
}

function summary(view) {
  const {id, name, group} = view.side.design;
  return {id, name, group, tokens: shown, scheme: view.side.scheme, morph: view.morph, eased: view.eased, live: record.live === true, isDefault: record.default === true, onward: !!record.morph};
}

function tell(view) {
  const state = summary(view);
  const text = JSON.stringify(state);
  if (text === lastSent) return;
  lastSent = text;
  for (const fn of [...listeners]) fn(state);
}

function paint() {
  if (!record) return;
  const now = Date.now();
  const step = catchUp(record, now, record.default ? null : shown, joined);
  joined = step.seen;
  const view = look(step.rec, now, shown, reduced);
  if (record.default) { // no design from the Terminal: what shows now stays, and the page's own background too
    shown ||= view.tokens;
    tell(view);
  } else {
    shown = view.tokens;
    paintTokens(shown);
    paintBackground(view);
    tell(view);
  }
  rain.set(RAIN_ON && view.side.design.group === "matrix" && !reduced);
  const moving = !!view.morph;
  if (moving && !timer) timer = setInterval(paint, STEP_MS);
  if (!moving && timer) { clearInterval(timer); timer = null; }
}

// Feeds one tick's design record. store.js calls this each heartbeat; a test can too.
export function follow(next) {
  record = next;
  paint();
}

export function onDesign(fn) {
  listeners.push(fn);
  if (record) fn(summary(look(record, Date.now(), shown, reduced)));
  return () => { listeners = listeners.filter(f => f !== fn); };
}

// The falling letters of the Matrix designs: behind everything, slow and quiet.
const rain = {
  on: false, drops: [], last: 0, frame: 0,

  size() {
    const canvas = document.getElementById("rain");
    canvas.width = innerWidth;
    canvas.height = innerHeight;
    this.drops = Array.from({length: Math.ceil(innerWidth / 22)}, () => Math.random() * innerHeight / 18);
  },

  set(on) {
    if (on === this.on) return;
    this.on = on;
    if (on) {
      this.size();
      this.frame = requestAnimationFrame(t => this.draw(t));
    } else {
      cancelAnimationFrame(this.frame);
      const canvas = document.getElementById("rain");
      canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
    }
  },

  draw(t) {
    if (!this.on) return;
    if (t - this.last > RAIN_MS) {
      this.last = t;
      const canvas = document.getElementById("rain");
      const x = canvas.getContext("2d");
      x.clearRect(0, 0, canvas.width, canvas.height);
      x.font = `13px ${getComputedStyle(document.documentElement).getPropertyValue("--mono")}`;
      x.fillStyle = shown.accent;
      this.drops.forEach((y, i) => {
        for (let k = 0; k < 7; k++) {
          x.globalAlpha = .07 * (1 - k / 7);
          x.fillText(RAIN_SIGNS[(i * 7 + k + Math.floor(y)) % RAIN_SIGNS.length], i * 22 + 6, (y - k) * 18);
        }
        this.drops[i] = y > canvas.height / 18 + 8 && Math.random() > .97 ? 0 : y + .35;
      });
      x.globalAlpha = 1;
    }
    this.frame = requestAnimationFrame(next => this.draw(next));
  },
};

// Once, from main.js.
export function start() {
  const query = matchMedia("(prefers-reduced-motion:reduce)");
  reduced = query.matches;
  query.addEventListener("change", e => { reduced = e.matches; paint(); });
  addEventListener("resize", () => { if (rain.on) rain.size(); });
  store.on("tick", tick => follow(tick.design));
}
