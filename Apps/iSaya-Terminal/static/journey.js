/* ---------- the design journey's clock: which design shows at a moment ----------
   The same arithmetic as isaya_core.design.position, so the other iSaya apps and this page agree (the rules are in the
   core's formats/design.md; shared examples in the core's tests/journey-vectors.json). Pure, no page state. Loaded in
   index.html's head, so the first paint already shows the right design. */
const J_MODULUS = 2147483647, J_FACTOR = 48271, J_ROUND_STEP = 1000003; // every product stays below 2^53: exact here and in Python

function journeyShuffle(seed, round, count){
  let x = 1 + (seed + round % (J_MODULUS - 1) * J_ROUND_STEP) % (J_MODULUS - 1);
  for (let i = 0; i < 4; i++) x = x * J_FACTOR % J_MODULUS;
  const places = [...Array(count).keys()];
  for (let i = count - 1; i > 0; i--) { x = x * J_FACTOR % J_MODULUS; const k = x % (i + 1); [places[i], places[k]] = [places[k], places[i]]; }
  return places;
}

// one round's order: round 0 starts on `at`; no round starts on the design the one before ended on (3 designs or more)
function journeyRound(j, r){
  const order = journeyShuffle(j.seed, r, j.designs.length);
  if (r === 0) { const first = order.indexOf(j.at); [order[0], order[first]] = [order[first], order[0]]; }
  else if (order[0] === (r === 1 ? journeyRound(j, 0) : journeyShuffle(j.seed, r - 1, j.designs.length)).at(-1)) [order[0], order[1]] = [order[1], order[0]];
  return order;
}

// j: {designs (only its length counts), at, hold, blend, start (ms), mode, seed}
// -> {from, to, start}: showing designs[from]; the change to designs[to] starts at `start` (in the past while it runs)
function journeyPosition(j, now){
  const count = j.designs.length, period = j.hold + j.blend, n = Math.max(0, Math.floor((now - j.start) / period));
  const place = step => j.mode === "order" || count === 2 ? (j.at + step) % count : journeyRound(j, Math.floor(step / count))[step % count];
  return {from: place(n), to: place(n + 1), start: j.start + n * period + j.hold};
}

// the saved journey settings (stay and change in minutes) over a list of design keys, as journeyPosition reads them
function journeyOf(J, list){
  return {designs: list, at: Math.max(0, list.indexOf(J.at)), hold: Math.round(J.hold * 60000), blend: Math.round(J.blend * 60000),
    start: J.t0, mode: J.keys.length >= 2 ? "order" : "random", seed: J.seed};
}

if (typeof module !== "undefined") module.exports = {journeyShuffle, journeyPosition, journeyOf};
