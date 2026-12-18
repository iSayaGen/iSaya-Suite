// Follows iSaya Terminal's live design, as iSaya-md does: GET /api/design once a second (the next call only after the last one
// ended; every 3 s while the server cannot be reached), the 7 tokens on :root, the design's background on #bgNow, and during a
// morph `to.background` fading in on #bgNext. The maths is in design_math.js.
//
// - Tokens move every 400 ms during a morph, never per frame.
// - prefers-reduced-motion: what shows stays until the end of the morph, then it switches; a morph not started yet shows its own colours.
// - default: true (the server has no design at all): the page keeps its own tokens and background (accent glow, dot grid).
// - live: false is still drawn, so a page opened while the Terminal is off shows the last design.
// - Background values were validated by the server and are set through `style`, never through an HTML string.
// - The Matrix designs' falling letters are not drawn (as in iSaya-md, where they are switched off).
import {api} from "./api.js";
import {TOKENS, catchUp, look} from "./design_math.js";

const STEP_MS = 400;
const POLL_MS = 1000;
const RETRY_MS = 3000;

let record = null; // the last answer's design
let shown = null; // the tokens on the page now
let timer = null;
let reduced = false;
let onTop = null; // the picture on the top background layer
let joined = null; // the change now on the page, as catchUp() first saw it

function paintTokens(tokens) {
  const root = document.documentElement.style;
  for (const n of TOKENS) root.setProperty(`--${n}`, tokens[n]);
}

// The page's own look: the tokens now on :root, which come from /core/tokens.css (no copy of the values here).
function ownTokens() {
  const style = getComputedStyle(document.documentElement);
  return Object.fromEntries(TOKENS.map((n) => [n, style.getPropertyValue(`--${n}`).trim()]));
}

function paintBackground({base, next, fade}) {
  const now = document.getElementById("bgNow");
  const top = document.getElementById("bgNext");
  if (!now || !top) return;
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

function paint() {
  if (!record) return;
  const now = Date.now();
  const step = catchUp(record, now, record.default ? null : shown, joined);
  joined = step.seen;
  const view = look(step.rec, now, shown, reduced);
  if (record.default) {
    shown ||= ownTokens(); // no design from the Terminal: what shows now stays, and the page's own background too
  } else {
    shown = view.tokens;
    paintTokens(shown);
    paintBackground(view);
  }
  const moving = !!view.morph;
  if (moving && !timer) timer = setInterval(paint, STEP_MS);
  if (!moving && timer) { clearInterval(timer); timer = null; }
}

// Feeds one design record (what /api/design answers).
export function follow(next) {
  record = next;
  paint();
}

async function poll() {
  let wait = POLL_MS;
  try {
    const answer = await api.get("/api/design");
    if (answer && answer.tokens) follow(answer);
  } catch (e) {
    if (e.status === 403) await api.renewToken(); // a restarted server has a new token
    else if (e.status === 0) wait = RETRY_MS;
  }
  setTimeout(poll, wait);
}

// Once, from main.js, at page load.
export function start() {
  const query = matchMedia("(prefers-reduced-motion: reduce)");
  reduced = query.matches;
  query.addEventListener("change", (e) => { reduced = e.matches; paint(); });
  poll();
}
