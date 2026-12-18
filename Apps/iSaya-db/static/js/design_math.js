// The maths of following iSaya Terminal's design (its contract: docs/design-state.md in the Terminal repo). Pure, no DOM.
//
// Each answer of /api/design is the record of that moment. During a morph its tokens are already mixed and the first colours
// are not sent, so the answer's tokens M and eased value e0 are the new starting point, and between answers the page moves
// from M to `to` on its own clock. At k = 1 it holds on `to` until the server sends something new, and never guesses.

export const TOKENS = ["bg", "panel", "panel2", "line", "line2", "accent", "accent2"];

export const smooth = (k) => k * k * (3 - 2 * k);
const clamp = (v) => Math.min(1, Math.max(0, v));
export const progress = (morph, now) => clamp((now - morph.start) / morph.duration);

const channels = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

export function mix(a, b, t) {
  const to = channels(b);
  return "#" + channels(a).map((v, i) => Math.round(v + (to[i] - v) * t).toString(16).padStart(2, "0")).join("");
}

// M + (to - M) * (e - e0) / (1 - e0), for all tokens.
export function blend(M, to, e, e0) {
  const t = e0 >= 1 ? 1 : clamp((e - e0) / (1 - e0));
  return Object.fromEntries(TOKENS.map((n) => [n, mix(M[n], to[n], t)]));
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

// What should show at this moment: the record, the time, the tokens on the page now, and reduced motion.
// {side, tokens, morph, eased, base, next, fade}: `base` goes on #bgNow, `next` on #bgNext with opacity `fade`.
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
