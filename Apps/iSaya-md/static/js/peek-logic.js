// What the Peek needs that has no DOM of its own: which links may be peeked, where the card sits, and the token that drops a stale answer.
// Pure, so tests run in node.
//
// peekTarget(el)   {file, heading} when `el` (an <a class="wl"> or a <code class="lp">) points at one listed file; else null.
//                  A link that names several candidates (data-cand) or a heading in the same file (data-jump) is not peeked.
// wantsPeek(e)     true for a plain left click with Ctrl (or Cmd) held, and nothing else.
// cardBox(panel, stacked)  {left, top, width, height, veil} in px: the card from the bottom of the Page panel, ~74 % high and at most 560 wide;
//                  stacked (panels under each other, the window scrolls) the window is the panel, and the card is 100 % wide and 82 % high.
// createLatest()   {next(), is(token), cancel()}: only the newest request may show its answer; cancel() makes every one stale.
export function peekTarget(el) {
  const data = el?.dataset;
  if (!data?.file || data.cand !== undefined || data.jump !== undefined) return null;
  const tag = String(el.tagName ?? "").toUpperCase();
  const has = name => !!el.classList?.contains(name);
  if (!(tag === "A" && has("wl")) && !(tag === "CODE" && has("lp"))) return null;
  return {file: data.file, heading: data.heading || null};
}

export const wantsPeek = e => (e.button ?? 0) === 0 && !!(e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey;

export function cardBox(panel, narrow) {
  const width = narrow ? panel.width : Math.min(560, Math.max(0, panel.width - 24));
  const height = Math.round(panel.height * (narrow ? 0.82 : 0.74));
  return {
    left: panel.left + (panel.width - width) / 2,
    top: panel.top + panel.height - height,
    width, height,
    veil: {left: panel.left, top: panel.top, width: panel.width, height: panel.height},
  };
}

export function createLatest() {
  let n = 0;
  return {
    next: () => ++n,
    is: token => token === n,
    cancel: () => { n++; },
  };
}
