// iSaya Terminal · part 2 of 7. The parts share one global scope and load in order (see index.html).
/* ---------- 3D point designs: shared engine (drawCloud), each design = shapes + where vault items sit ---------- */
const G3 = {
  fib: n => Array.from({length: n}, (_, i) => { const y = 1 - 2 * (i + .5) / n, r = Math.sqrt(1 - y * y), p = i * Math.PI * (3 - Math.sqrt(5)); return [Math.cos(p) * r, y, Math.sin(p) * r]; }),
  gauss: r => (r() + r() + r() - 1.5) / 1.5,
  mix: (a, b, k) => a.map((v, i) => Math.round(v + (b[i] - v) * k)),
  rgb: c => `rgb(${c[0]},${c[1]},${c[2]})`,
  line: (a, b, n, col, s = 1) => Array.from({length: n}, (_, i) => { const k = i / (n - 1); return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k, col, s]; }),
  rot: ([x, y, z], tx, tz) => { [y, z] = [y * Math.cos(tx) - z * Math.sin(tx), y * Math.sin(tx) + z * Math.cos(tx)];
    return [x * Math.cos(tz) - y * Math.sin(tz), x * Math.sin(tz) + y * Math.cos(tz), z]; },
  ring: (r, n, col, s = 1, tx = 0, tz = 0) => Array.from({length: n}, (_, i) => { const a = i / n * 6.283; return [...G3.rot([Math.cos(a) * r, 0, Math.sin(a) * r], tx, tz), col, s]; }),
  dir: h => { const y = 1 - 2 * ((h % 997) / 997), r = Math.sqrt(1 - y * y), p = (h % 3607) / 3607 * 6.283; return [Math.cos(p) * r, y, Math.sin(p) * r]; },
  norm: v => { const l = Math.hypot(...v) || 1; return v.map(c => c / l); },
  lerp: (a, b, k) => a.map((v, i) => v + (b[i] - v) * k),
};
const ICO = (() => { const g = (1 + Math.sqrt(5)) / 2, V = [[-1, g, 0], [1, g, 0], [-1, -g, 0], [1, -g, 0], [0, -1, g], [0, 1, g], [0, -1, -g], [0, 1, -g], [g, 0, -1], [g, 0, 1], [-g, 0, -1], [-g, 0, 1]].map(v => v.map(c => c / 1.9)), E = [];
  for (let i = 0; i < 12; i++) for (let j = i + 1; j < 12; j++) if (Math.hypot(V[i][0] - V[j][0], V[i][1] - V[j][1], V[i][2] - V[j][2]) < 1.1) E.push([i, j]); return {V, E}; })();
function tesseract(t){ // 16 corners of a 4D cube, turned in two 4D planes, projected to 3D
  const a = t * .000085, b = t * .00006, P = [];
  for (let i = 0; i < 16; i++) { let x = i & 1 ? 1 : -1, y = i & 2 ? 1 : -1, z = i & 4 ? 1 : -1, w = i & 8 ? 1 : -1;
    [x, w] = [x * Math.cos(a) - w * Math.sin(a), x * Math.sin(a) + w * Math.cos(a)]; [y, w] = [y * Math.cos(b) - w * Math.sin(b), y * Math.sin(b) + w * Math.cos(b)];
    const k = 1.6 / (2.6 - w); P.push([x * k, y * k, z * k]); }
  return P;
}
const T_EDGES = []; for (let i = 0; i < 16; i++) for (let j = i + 1; j < 16; j++) if ([1, 2, 4, 8].includes(i ^ j)) T_EDGES.push([i, j]);
const CLOUD_ARM = [[1.15, .00015, "#c9a24a"], [.95, -.000225, "#f1d68b"], [.75, .000325, "#c9a24a"], [.55, -.00045, "#e9eef8"]];
const armRing = (i, t) => [t * CLOUD_ARM[i][1] + i, i * .7];
const NEB = [[-.4, 0, 0], [.45, .15, .2], [0, -.3, -.35], [.1, .4, -.1]];
const RING_TILT = .38; // the planet's ring plane leans, so it rises over the planet on one side
const ringPt = (x, y, z) => G3.rot([x, y, z], 0, RING_TILT);
const orbit = (r, a, incl) => [Math.cos(a) * r, Math.sin(a) * r * Math.sin(incl), Math.sin(a) * r * Math.cos(incl)];
let floaters = [];

const CLOUD = {
  planet: {name:"Ringed Planet", desc:"A banded gas giant inside a sparkling, tilted ring.", tilt:.5, scale:.15, spin:.25,
    vars:{bg:"#05060b", panel:"#0b0c14", panel2:"#10121c", line:"#1d2030", line2:"#2a2e44", accent:"#e8b46a", accent2:"#f4ead6"},
    body:"radial-gradient(circle at 50% 45%,rgba(232,180,106,.07),transparent 55%),radial-gradient(circle,#0c0e18,#030306)",
    type:{file:"#f4ead6", skill:"#9fc8e8", mod:"#ff8a4c", memory:"#e8b46a", project:"#ffffff"},
    about:"Files are bright grains in the ring, memories sit in the inner ring, mods are storms on the planet, skills are moons and projects the outer moons. Sessions are probes orbiting on tilted paths.",
    decor: () => { const r = rng(3), PR = 1.35; return [...G3.fib(1900).map(([x, y, z]) => [x * PR, y * PR, z * PR, G3.rgb(G3.mix([201, 123, 60], [244, 234, 214], Math.sin(y * 13) * .5 + .5)), 1.2]),
      ...Array.from({length: 2200}, () => { const rr = 1.75 + r() * .85, a = r() * 6.283; return rr > 2.15 && rr < 2.23 ? null
        : [...ringPt(Math.cos(a) * rr, G3.gauss(r) * .01, Math.sin(a) * rr), G3.rgb(G3.mix([232, 180, 106], [159, 200, 232], r() * .6)), .9]; }).filter(Boolean)]; },
    core: (c, x, y, s) => glowAt(c, x, y, s * 1.6, "rgba(232,180,106,.12)"),
    pos: (n, t) => { const u = n.u, v = n.v;
      if (n.t === "file") { let r = 1.8 + u * .78; if (r > 2.14 && r < 2.24) r += .1; return ringPt(Math.cos(v * 6.283) * r, 0, Math.sin(v * 6.283) * r); }
      if (n.t === "memory") { const r = 1.52 + u * .14; return ringPt(Math.cos(v * 6.283) * r, 0, Math.sin(v * 6.283) * r); }
      if (n.t === "mod") { const lat = (u - .5) * 1.6, lon = v * 6.283; return [Math.cos(lat) * Math.cos(lon) * 1.39, Math.sin(lat) * 1.39, Math.cos(lat) * Math.sin(lon) * 1.39]; }
      return orbit(n.t === "skill" ? 2.8 + n.gi % 3 * .1 : 3.05, n.gi / n.gn * 6.283 + t * .00004, n.t === "skill" ? .12 : .25); },
    sess: (i, n, st, t) => orbit(2.05 + i * .1, t * (st === "working" ? .0007 : .00015) + i * 2, .35 + i * .15)},

  helix: {name:"Double Helix", desc:"A turning DNA strand: your work as the vault's genetic code.", tilt:.15, scale:.25, spin:2,
    vars:{bg:"#020c09", panel:"#061410", panel2:"#0a1c16", line:"#13302a", line2:"#1d473d", accent:"#2de2a6", accent2:"#9dff57"},
    body:"radial-gradient(circle,#04241c,#010806)",
    type:{file:"#e6fff4", skill:"#2de2a6", mod:"#9dff57", memory:"#5fd3ff", project:"#ffffff"},
    about:"Files are the base pairs (rungs) along the strand, skills sit on one strand and mods on the other, memories float just outside it and projects line the axis. Sessions are enzymes climbing the helix.",
    decor: () => { const out = []; for (let i = 0; i < 900; i++) { const y = -1.5 + i / 900 * 3, a = y * 3.4, A = [Math.cos(a) * .6, y, Math.sin(a) * .6], B = [-A[0], y, -A[2]];
      out.push([...A, "#2de2a6", 1.6], [...B, "#9dff57", 1.6]); if (i % 18 === 0) out.push(...G3.line(A, B, 14, "rgba(230,255,244,.5)", .7)); } return out; },
    pos: (n, t) => { const y = -1.42 + (n.gi + .5) / n.gn * 2.84, a = y * 3.4;
      if (n.t === "file") { const f = 1 - 2 * n.u; return [Math.cos(a) * .6 * f, y, Math.sin(a) * .6 * f]; }
      if (n.t === "skill") return [Math.cos(a) * .6, y, Math.sin(a) * .6];
      if (n.t === "mod") return [-Math.cos(a) * .6, y, -Math.sin(a) * .6];
      if (n.t === "memory") return [Math.cos(a + 1.2) * .82, y, Math.sin(a + 1.2) * .82];
      return [0, y, 0]; },
    sess: (i, n, st, t) => { const y = ((t * (st === "working" ? .00012 : .00003) + i / Math.max(n, 1)) % 1) * 3 - 1.5, a = y * 3.4 + .8; return [Math.cos(a) * .85, y, Math.sin(a) * .85]; }},

  earth: {name:"Night Earth", desc:"A wireframe globe at night; cities light up where your agent works.", tilt:.35, scale:.32, spin:.7,
    vars:{bg:"#020814", panel:"#06101f", panel2:"#0a172b", line:"#12233d", line2:"#1c3458", accent:"#ffcf6b", accent2:"#3b82f6"},
    body:"radial-gradient(circle,#06183a,#01040b)",
    type:{file:"#ffcf6b", skill:"#7fd4ff", mod:"#ff8f3d", memory:"#b48cff", project:"#ffffff"},
    about:"Each project is a city region on the globe and its files are the city lights around it. Skills and mods are satellites on two orbits, memories glow as an aurora near the pole. Sessions are flights arcing between projects.",
    decor: () => { const out = [], c = "#3172c4";
      for (let lat = -75; lat <= 75; lat += 15) { const L = lat * Math.PI / 180; out.push(...G3.ring(Math.cos(L), 110, c, .8).map(p => [p[0], Math.sin(L), p[2], p[3], p[4]])); }
      for (let lon = 0; lon < 180; lon += 15) { const a = lon * Math.PI / 180; out.push(...G3.ring(1, 110, c, .8, Math.PI / 2).map(p => [p[0] * Math.cos(a), p[1], p[0] * Math.sin(a), p[3], p[4]])); }
      return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * 1.3, "rgba(59,130,246,.12)"),
    pos: (n, t) => {
      if (n.t === "file" || n.t === "project") { const ctr = G3.dir(hash(n.proj || n.label)); if (n.t === "project") return ctr.map(c => c * 1.02);
        return G3.norm([ctr[0] + (n.u - .5) * .4, ctr[1] + (n.v - .5) * .4, ctr[2] + ((n.u * 7 + n.v * 3) % 1 - .5) * .4]).map(c => c * 1.01); }
      if (n.t === "memory") { const L = (70 + n.u * 15) * Math.PI / 180, a = n.v * 6.283; return [Math.cos(L) * Math.cos(a) * 1.06, Math.sin(L) * 1.06, Math.cos(L) * Math.sin(a) * 1.06]; }
      return orbit(1.38, n.gi / n.gn * 6.283 + t * (n.t === "skill" ? .00022 : -.00018), n.t === "skill" ? .5 : 1.1); },
    sess: (i, n, st, t) => { const ps = Object.keys(projDirs()); if (ps.length < 2) return orbit(1.25, t * .0004 + i, .6);
      const a = G3.dir(hash(ps[i % ps.length])), b = G3.dir(hash(ps[(i + 1) % ps.length])), k = (t * (st === "working" ? .00025 : .00006) + i * .3) % 1;
      return G3.norm(G3.lerp(a, b, k)).map(c => c * (1.02 + .3 * Math.sin(Math.PI * k))); }},

  horizon: {name:"Event Horizon", desc:"A black hole in a blazing accretion disc.", tilt:.22, scale:.29, spin:.25,
    vars:{bg:"#000000", panel:"#0a0705", panel2:"#120c08", line:"#231811", line2:"#35241a", accent:"#ffb347", accent2:"#fff4dc"},
    body:"radial-gradient(circle,#120700,#000)",
    type:{file:"#ffe2b0", skill:"#9ad8ff", mod:"#ffd36e", memory:"#ff8a5c", project:"#ffffff"},
    about:"Files are matter in the disc: the most recently edited ones circle closest to the black hole, the hottest part. Skills and mods are stars on tilted orbits, memories glow at the disc's edge, projects are the outer stars. Sessions are bright points racing around the hole.",
    decor: () => { const r = rng(5); return Array.from({length: 3400}, () => { const rr = .5 + Math.pow(r(), 1.8) * 1.5, a = r() * 6.283, k = Math.min(1, (rr - .5) / 1.3);
      return [Math.cos(a) * rr, G3.gauss(r) * .02, Math.sin(a) * rr, G3.rgb(k < .5 ? G3.mix([255, 244, 220], [255, 179, 71], k * 2) : G3.mix([255, 94, 26], [122, 18, 0], (k - .5) * 2)), 1]; }); },
    core: (c, x, y, s) => { glowAt(c, x, y, s * .95, "rgba(255,150,60,.25)"); c.fillStyle = "#000"; c.beginPath(); c.arc(x, y, s * .42, 0, 6.283); c.fill();
      c.strokeStyle = "rgba(255,230,190,.75)"; c.lineWidth = 1.3; c.beginPath(); c.arc(x, y, s * .43, 0, 6.283); c.stroke(); c.lineWidth = 1; },
    pos: (n, t) => {
      if (n.t === "file") { const r = .6 + n.gi / Math.max(n.gn - 1, 1) * 1.3; return [Math.cos(n.u * 6.283) * r, 0, Math.sin(n.u * 6.283) * r]; }
      if (n.t === "memory") { const r = 2.0 + n.u * .1; return [Math.cos(n.v * 6.283) * r, 0, Math.sin(n.v * 6.283) * r]; }
      return orbit(n.t === "project" ? 2.75 : 2.3 + n.gi % 3 * .12, n.gi / n.gn * 6.283 + t * .000075, n.t === "skill" ? .5 : n.t === "mod" ? -.6 : .9); },
    sess: (i, n, st, t) => orbit(.85 + i * .14, t * (st === "working" ? .0005 : .0001) + i * 2, .04)},

  crystal: {name:"Prism Crystal", desc:"A floating icosahedron of light that shifts colour like a prism.", tilt:.5, scale:.36, spin:1,
    vars:{bg:"#070a12", panel:"#0c1120", panel2:"#111828", line:"#1d2640", line2:"#2a3658", accent:"#7ef9ff", accent2:"#c49bff"},
    body:"radial-gradient(circle,#141a30,#04060c)",
    type:{file:"#7ef9ff", skill:"#c49bff", mod:"#ff9bd2", memory:"#fff9c4", project:"#ffffff"},
    about:"Projects are the crystal's corners and files run along its edges. Skills sit on the corners of the inner crystal and mods on its edges, memories glow at the heart. Sessions are rays of light running along the edges.",
    dyn: t => { const out = [], hue = (x, y) => `hsl(${(x * 80 + y * 60 + t * .03) % 360},90%,75%)`;
      for (const [i, j] of ICO.E) { const A = ICO.V[i], B = ICO.V[j]; out.push(...G3.line(A, B, 30, hue(A[0], B[1]), 1.3), ...G3.line(A.map(c => c * .45), B.map(c => c * .45), 12, "rgba(255,249,196,.8)", .9)); }
      return out; },
    pos: (n, t) => {
      if (n.t === "project") return ICO.V[n.gi % 12];
      if (n.t === "skill") return ICO.V[n.gi % 12].map(c => c * .45);
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .12);
      const [i, j] = ICO.E[n.gi % ICO.E.length], f = n.t === "mod" ? .5 : .12 + n.u * .76, s = n.t === "mod" ? .45 : 1;
      return G3.lerp(ICO.V[i], ICO.V[j], f).map(c => c * s); },
    sess: (i, n, st, t) => { const [a, b] = ICO.E[(i * 7) % ICO.E.length], k = (t * (st === "working" ? .0006 : .00012) + i * .2) % 1; return G3.lerp(ICO.V[a], ICO.V[b], k); }},

  nebula: {name:"Nebula Cloud", desc:"One soft cloud of glowing gas, its colours slowly flowing into each other.", tilt:.3, scale:.36, spin:.5,
    grad: (() => { const stops = [[31, 209, 193], [106, 92, 255], [255, 111, 168], [255, 210, 122], [31, 209, 193]], out = [];
      for (let i = 0; i < 64; i++) { const k = i / 64 * 4, a = stops[k | 0], b = stops[(k | 0) + 1]; out.push(G3.rgb(G3.mix(a, b, k % 1))); } return out; })(),
    vars:{bg:"#04050b", panel:"#0a0c16", panel2:"#0f1220", line:"#1b1f33", line2:"#272c48", accent:"#1fd1c1", accent2:"#ff6fa8"},
    body:"radial-gradient(circle,#0b1020,#030409)",
    type:{file:"#ffd27a", skill:"#1fd1c1", mod:"#ff6fa8", memory:"#ffffff", project:"#8f84ff"},
    about:"One cloud of gas whose colours flow from teal through violet and rose to gold. Files are golden dust, skills teal sparks, mods rose sparks, projects violet stars and memories young white stars, all inside the same cloud. Sessions are stars being born, bright while working.",
    decor: () => { const r = rng(8), out = [];
      // colour = a number into the gradient, chosen by position, so neighbouring gas has neighbouring colours
      for (let i = 0; i < 5200; i++) { const x = G3.gauss(r) * .75, y = G3.gauss(r) * .45, z = G3.gauss(r) * .75, sw = Math.atan2(z, x) * .15;
        const g = ((x * .55 + y * .9 + z * .35 + sw) * .5 + .5) * 64; out.push([x, y, z, Math.max(0, g) % 64, 1.35]); }
      return out.concat(Array.from({length: 70}, () => [G3.gauss(r) * .9, G3.gauss(r) * .6, G3.gauss(r) * .9, "#ffffff", 2.2])); },
    pos: (n, t) => { const w = (n.u * 7 + n.v * 3) % 1; return [(n.u - .5) * 1.25, (n.v - .5) * .75, (w - .5) * 1.25]; },
    sess: (i, n, st, t) => { const c = NEB[i % 4].map(v => v * .8); return [c[0] + Math.sin(t / 3000 + i) * .2, c[1] + Math.cos(t / 3700 + i) * .15, c[2]]; }},

  armillary: {name:"Armillary", desc:"A brass astronomer's sphere: nested rings turning around a small sun.", tilt:.25, scale:.29, spin:.1,
    vars:{bg:"#070b16", panel:"#0c1222", panel2:"#121a2e", line:"#1e2a44", line2:"#2c3c5e", accent:"#c9a24a", accent2:"#f1d68b"},
    body:"radial-gradient(circle,#14203f,#05070f)",
    type:{file:"#f1d68b", skill:"#9fc8e8", mod:"#ff9f6b", memory:"#e9eef8", project:"#fff1b8"},
    about:"Each ring holds one kind: the outer ring files, then skills, mods and memories on the innermost ring. Beads ride their ring as it turns. Projects circle close to the sun, and sessions are comets on a wide orbit.",
    dyn: t => CLOUD_ARM.flatMap(([r, , c], i) => { const [tx, tz] = armRing(i, t); return G3.ring(r, 200, c, 1.1, tx, tz); }),
    core: (c, x, y, s) => { glowAt(c, x, y, s * .38, "rgba(255,225,140,.5)"); c.fillStyle = "#fff1b8"; c.beginPath(); c.arc(x, y, s * .05, 0, 6.283); c.fill(); },
    pos: (n, t) => { const ri = {file: 0, skill: 1, mod: 2, memory: 3}[n.t];
      if (ri === undefined) return orbit(.2, n.gi / n.gn * 6.283 + t * .0005, .6);
      const [tx, tz] = armRing(ri, t), a = n.gi / n.gn * 6.283, r = CLOUD_ARM[ri][0]; return G3.rot([Math.cos(a) * r, 0, Math.sin(a) * r], tx, tz); },
    sess: (i, n, st, t) => orbit(1.4 + i * .08, t * (st === "working" ? .0007 : .00015) + i * 1.7, .9 + i * .3)},

  tesseract: {name:"Tesseract", desc:"A four-dimensional cube folding through itself, Matrix green.", tilt:.4, scale:.23, spin:.075,
    vars:{bg:"#000000", panel:"#020a06", panel2:"#04120b", line:"#0b2618", line2:"#123a25", accent:"#00ff9c", accent2:"#d6ffe9"},
    body:"radial-gradient(circle,#001a10,#000)",
    type:{file:"#00ff9c", skill:"#7fffd4", mod:"#b6ff6b", memory:"#d6ffe9", project:"#ffffff"},
    about:"Files run along the edges of the 4D cube, projects, skills and mods sit on its corners, memories on the inner cube's corners. As it folds, inner and outer swap places. Sessions are signals running along the edges.",
    bgDraw: (c, w, h, t) => { c.fillStyle = "rgba(0,255,156,.07)"; c.font = "11px monospace";
      for (let i = 0; i < 70; i++) c.fillText(String.fromCharCode(0x30a0 + (i * 7 % 90)), (i * 37) % w, (i * 53 + t * .02) % h); },
    dyn: t => { const P = tesseract(t), out = []; for (const [i, j] of T_EDGES) out.push(...G3.line(P[i], P[j], 20, (i ^ j) === 8 ? "#00b86b" : "#00ff9c", 1)); return out; },
    pos: (n, t) => { const P = tesseract(t);
      if (n.t === "file") { const [i, j] = T_EDGES[n.gi % T_EDGES.length]; return G3.lerp(P[i], P[j], .12 + n.u * .76); }
      if (n.t === "memory") return P[8 + n.gi % 8];
      return P[(n.gi * 3 + (n.t === "skill" ? 1 : n.t === "mod" ? 4 : 0)) % 8]; },
    sess: (i, n, st, t) => { const P = tesseract(t), [a, b] = T_EDGES[(i * 5) % T_EDGES.length], k = (t * (st === "working" ? .0004 : .00008) + i * .25) % 1; return G3.lerp(P[a], P[b], k); }},

  dandelion: {name:"Dandelion", desc:"A seed head at dusk; finished tasks drift away on the wind.", tilt:.2, scale:.34, spin:.5,
    vars:{bg:"#1c1530", panel:"#221a3a", panel2:"#2a2146", line:"#3a2f5c", line2:"#4d4078", accent:"#ffd9a8", accent2:"#b6e3c6"},
    body:"linear-gradient(#6b5a8a,#3a2c58 55%,#1c1530)",
    type:{file:"#f6efe2", skill:"#ffd9a8", mod:"#ffb38a", memory:"#b6e3c6", project:"#ffffff"},
    about:"Every seed tip is something in your vault: files are pale seeds, skills and mods golden ones, projects the brightest, and memories glow mint near the core. When a task finishes, a seed lets go and floats away. Sessions are fireflies around the head.",
    decor: () => G3.fib(220).flatMap(([x, y, z], i) => [...G3.line([x * .14, y * .14, z * .14], [x, y, z], 7, "rgba(246,239,226,.85)", .7),
      ...Array.from({length: 6}, (_, k) => { const a = k / 6 * 6.283; return [x + Math.cos(a) * .1 * (1 - Math.abs(y)), y + Math.sin(a) * .06, z + Math.sin(a) * .1 * (1 - Math.abs(x)), i % 17 ? "#f6efe2" : "#ffd9a8", 1.1]; })]),
    dyn: t => { floaters = floaters.filter(f => t - f.t0 < 9000);
      return [...Array.from({length: 5}, (_, i) => { const k = (t * .00008 + i / 5) % 1; return [1.1 + k * 1.6, -.2 - Math.sin(k * 3 + i) * .5 + k * .3, -.2 + i * .1, "#ffffff", 2.4]; }),
        ...floaters.map(f => { const k = (t - f.t0) / 9000; return [f.d[0] * (1 + k * 2.2) + k * 1.2, f.d[1] * (1 + k * 2.2) - k * .8, f.d[2] * (1 + k * 2.2), "#fff6e0", 3.2]; })]; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .28, "rgba(255,217,168,.5)"),
    pos: (n, t) => n.t === "memory" ? G3.dir(n.h).map(c => c * .2) : G3.fib(220)[n.slot],
    sess: (i, n, st, t) => orbit(1.4 + i * .1, t * (st === "working" ? .0006 : .00012) + i * 2, .5 + i * .2)},
};
/* ---------- Matrix designs: 3D volumes built from glyphs, calm code rain behind, vault items as glowing nodes linked per project ---------- */
const GLYPHS = Array.from({length: 24}, (_, i) => String.fromCharCode(0x30a2 + i * 2)).join("") + "0123456789ABCDEF";
function makeAtlas(cols){ // every glyph pre-drawn once per colour, so thousands of letters per frame stay cheap (drawImage instead of fillText)
  const a = document.createElement("canvas"); a.width = 40 * 32; a.height = cols.length * 32; const c = a.getContext("2d");
  c.font = "bold 22px 'JetBrains Mono', monospace"; c.textAlign = "center"; c.textBaseline = "middle";
  cols.forEach((col, r) => { c.fillStyle = col; c.shadowColor = col; c.shadowBlur = 7; for (let i = 0; i < 40; i++) c.fillText(GLYPHS[i], i * 32 + 16, r * 32 + 17); });
  return a; }
const gpt = cols => (x, y, z, row, s = 1, k = 0) => [x, y, z, cols[row], s, row * 40 + (Math.abs(k | 0) % 40)]; // a point drawn as a letter; row 0 = bright head
const sph = (lat, lon, r) => [Math.cos(lat) * Math.cos(lon) * r, Math.sin(lat) * r, Math.cos(lat) * Math.sin(lon) * r];
const torusPt = (u, v, R, r) => [(R + r * Math.cos(v)) * Math.cos(u), r * Math.sin(v), (R + r * Math.cos(v)) * Math.sin(u)];
// each project gets a slice of the shape; bigger projects get wider slices. Returns [centre, width], both 0..1
const pSlot = n => { const G = vgroups();
  if (G.slotFor !== G.for) { G.slotFor = G.for; G.slot = {}; const w = G.projs.map(p => Math.sqrt(G.byP[p].length) + 1), tot = w.reduce((a, b) => a + b, 0) || 1; let acc = 0;
    G.projs.forEach((p, i) => { G.slot[p] = [(acc + w[i] / 2) / tot, w[i] / tot]; acc += w[i]; }); }
  return G.slot[n.t === "project" ? n.label : n.proj] || [.5, .05]; };
const heat = n => Math.min(1, Math.log1p(n.edits || 1) / 3.2); // edited more often = higher up
const rainCols = {}; let RAIN_MUL = 1;
function matrixRain(c, w, h, t, D, mini){ // falling code in the background: slow columns, a bright head and a fading tail
  const own = !mini && D === CLOUD[THEME], sch = own && GRAD(), A = own && NEG() ? negAtlas(D) : sch ? schemeAtlas() : D.atlas ??= makeAtlas(D.glyphCols), fs = mini ? 8 : 15, n = Math.ceil(w / (fs * 1.25)), tt = t / 1000;
  for (let i = 0; i < n; i++) { const hs = rainCols[i] ??= hash("rain" + i), sp = 22 + hs % 40, y0 = (tt * sp + hs % 997) % (h + fs * 16) - fs * 4, x = i * fs * 1.25;
    for (let j = 0; j < 12; j++) { const y = y0 - j * fs; if (y < -fs || y > h) continue;
      c.globalAlpha = (j ? .45 * (1 - j / 12) : .8) * (mini ? .45 : .3) * (mini ? 1 : RAIN_MUL);
      c.drawImage(A, ((hs + j * 7 + (tt * 2.5 + j | 0)) % 40) * 32, (sch ? (j ? (i * 2 + (tt * 3 | 0)) & 63 : 64) : j ? 1 : 0) * 32, 32, 32, x, y, fs, fs); } }
  c.globalAlpha = 1; }
function glyphStorm(e, t, D){ // zooming in: big letters fall past the camera in the design's colour
  if (!MXO.rain) return; // part of the "code rain" switch
  const sch = GRAD(), A = NEG() ? negAtlas(D) : sch ? schemeAtlas() : D.atlas ??= makeAtlas(D.glyphCols), cols = 26, fs = 14 + e * 26;
  for (let i = 0; i < cols; i++) { const sp = 40 + (i * 37 % 60) + e * 110, y = (t * sp / 1000 + i * 173) % (H + 200) - 100;
    for (let j = 0; j < 5; j++) { ctx.globalAlpha = e * (.5 - j * .09); ctx.drawImage(A, ((i * 7 + j * 13 + (t / 350 | 0)) % 40) * 32, (sch ? (j ? (i * 2.4 + (t / 300 | 0)) & 63 : 64) : j ? 1 : 0) * 32, 32, 32, i * W / cols, y - j * fs * 1.1, fs, fs); } }
  ctx.globalAlpha = 1; }
function codeLinks(items, e, col){ // dotted lines: project node -> its files, in a chain
  const by = {}; for (const [n, q] of items) if (n.t === "file" || n.t === "project") (by[n.t === "project" ? n.label : n.proj] ??= []).push([n.t === "project" ? -1 : n.h, q[0], q[1]]);
  ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.globalAlpha = .12 + e * .25; ctx.setLineDash([2, 4]); ctx.beginPath();
  for (const l of Object.values(by)) { l.sort((a, b) => a[0] - b[0]); for (let i = 1; i < l.length; i++) { ctx.moveTo(l[i-1][1], l[i-1][2]); ctx.lineTo(l[i][1], l[i][2]); } }
  ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1; }
function scanLine(e, t, rgb){ const y = (t * .00006 % 1) * H, g = ctx.createLinearGradient(0, y - 40, 0, y + 40);
  g.addColorStop(0, `rgba(${rgb},0)`); g.addColorStop(.5, `rgba(${rgb},${e * .18})`); g.addColorStop(1, `rgba(${rgb},0)`); ctx.fillStyle = g; ctx.fillRect(0, y - 40, W, 80);
  ctx.fillStyle = `rgba(${rgb},${e * .6})`; ctx.fillRect(0, y, W, 1); }
function beams(e, t, rgb){ for (let i = 0; i < 6; i++) { const x = (i + .5) / 6 * W + Math.sin(t * .0003 + i) * 40, g = ctx.createLinearGradient(x - 30, 0, x + 30, 0);
  g.addColorStop(0, `rgba(${rgb},0)`); g.addColorStop(.5, `rgba(${rgb},${e * .12 * (.6 + .4 * Math.sin(t * .001 + i))})`); g.addColorStop(1, `rgba(${rgb},0)`); ctx.fillStyle = g; ctx.fillRect(x - 30, 0, 60, H); } }
function gridFloor(e, t, rgb){ ctx.strokeStyle = `rgba(${rgb},${e * .35})`; ctx.lineWidth = 1; ctx.beginPath(); const hy = H * .55;
  for (let i = -12; i <= 12; i++) { ctx.moveTo(W / 2 + i * 20, hy); ctx.lineTo(W / 2 + i * W * .12, H); }
  for (let k = 0; k < 10; k++) { const f = ((k + t * .0004) % 10) / 10, y = hy + (H - hy) * f * f; ctx.moveTo(0, y); ctx.lineTo(W, y); } ctx.stroke(); }
function tunnelRings(e, t, v, rgb){ for (let k = 0; k < 7; k++) { const f = (k / 7 + t * .00012) % 1, r = Math.hypot(W, H) * .6 * f * f;
  ctx.strokeStyle = `rgba(${rgb},${e * .4 * (1 - f)})`; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.ellipse(v.ox, v.oy, r, r * .6, 0, 0, 6.283); ctx.stroke(); } ctx.lineWidth = 1; }
const MX = {cipher: ["#eafff0", "#00ff66", "#0a8f3e", "#7dffb0"], spire: ["#fff0fb", "#ff3cac", "#7b2fd6", "#ffd1f0"],
  firewall: ["#fff3e0", "#ffb000", "#c2380f", "#ffd27a"], torus: ["#f0f6ff", "#4dc3ff", "#2f4fd6", "#b7c8ff"]};
Object.assign(CLOUD, {
  cipher: {name:"Cipher Globe", group:"matrix", desc:"A globe woven from Matrix glyphs, data streams running down its meridians, code rain behind.", tilt:.3, scale:.3, spin:.35, links:"#00ff66",
    glyphCols: MX.cipher, vars:{bg:"#000805", panel:"#020d07", panel2:"#04140b", line:"#0b2a17", line2:"#124026", accent:"#00ff66", accent2:"#eafff0"},
    body:"radial-gradient(circle at 50% 45%,#00240f,#000)",
    type:{file:"#00ff66", skill:"#00e5ff", mod:"#ffe14d", memory:"#eafff0", project:"#ff3c7d"},
    about:"The globe's shell is made of letters. Each project owns a slice of the globe (its pink node sits on the equator) and its files are green nodes in that slice, linked by dotted lines. Skills (cyan) and mods (yellow) circle on two rings, memories glow in the core. Sessions orbit outside. Zoom in to fly through the cipher.",
    camNear:.3, lensNear:1.4, phases:["Orbit", "Approach", "Through the cipher", "Raw code"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.cipher, mini),
    decor: () => { const g = gpt(MX.cipher), out = []; for (let b = 0; b < 13; b++) { const lat = -1.2 + b / 12 * 2.4, n = Math.round(64 * Math.cos(lat)) + 6;
        for (let i = 0; i < n; i++) out.push(g(...sph(lat, i / n * 6.283, 1), (b * n + i) % 9 ? 2 : 1, .9, b * 7 + i)); }
      for (const p of G3.fib(140)) out.push(g(p[0] * .32, p[1] * .32, p[2] * .32, 3, .7, p[0] * 99)); return out; },
    dyn: t => { const g = gpt(MX.cipher), out = []; for (let m = 0; m < 12; m++) { const lon = m / 12 * 6.283, k0 = (t * .00007 + m * .37) % 1;
        for (let j = 0; j < 9; j++) { const k = k0 - j * .025; if (k < 0) continue; out.push(g(...sph(1.35 - k * 2.7, lon, 1.02), j ? 1 : 0, j ? 1 : 1.25, m * 5 + j + (t / 500 | 0))); } } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .5, "rgba(0,255,102,.22)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), lon = ps * 6.283;
      if (n.t === "file") return sph((n.v - .5) * 2.2, lon + (n.u - .5) * pw * 6.283 * .85, 1.06);
      if (n.t === "project") return sph(0, lon, 1.22);
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .3);
      if (n.t === "skill") return orbit(1.38, n.gi / n.gn * 6.283 + t * .00005, .5);
      return orbit(1.52, n.gi / n.gn * 6.283 - t * .00004, -.7); },
    sess: (i, n, st, t) => orbit(1.75 + i * .08, t * (st === "working" ? .0005 : .0001) + i * 2, .3 + i * .25),
    zoomFx: (e, t) => { vignette("rgba(0,30,10,A)", e * .6); glyphStorm(e, t, CLOUD.cipher); scanLine(e, t, "0,255,102"); }},

  spire: {name:"Neon Spire", group:"matrix", desc:"A tower of falling neon code: each project is a column of glyphs wrapping the spire.", tilt:.12, scale:.27, spin:.3, links:"#ff3cac",
    glyphCols: MX.spire, vars:{bg:"#08020c", panel:"#100515", panel2:"#170820", line:"#2a0f38", line2:"#3d1652", accent:"#ff3cac", accent2:"#ffd1f0"},
    body:"radial-gradient(circle at 50% 45%,#2a0630,#050008)",
    type:{file:"#ff3cac", skill:"#3cf0ff", mod:"#ffd23c", memory:"#c49bff", project:"#ffffff"},
    about:"Code streams fall down the tower's walls. Each project owns a side of the spire (its white node crowns the top) and its files sit on that side: the more often a file was edited, the higher it climbs. Skills ring the top, mods the base, memories run up the core. Sessions spiral around the tower.",
    camNear:.35, lensNear:1.4, phases:["Skyline", "Approach", "Inside the spire", "The stream"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.spire, mini),
    decor: () => { const g = gpt(MX.spire), out = []; for (let ci = 0; ci < 30; ci++) { const a = ci / 30 * 6.283; for (let r = 0; r < 24; r++) out.push(g(Math.cos(a) * .7, -1.3 + r / 23 * 2.6, Math.sin(a) * .7, 2, .75, ci * 3 + r)); }
      for (const [y, rr] of [[1.42, .95], [-1.42, .95], [1.55, .6]]) for (let i = 0; i < 48; i++) { const a = i / 48 * 6.283; out.push(g(Math.cos(a) * rr, y, Math.sin(a) * rr, 1, .8, i)); } return out; },
    dyn: t => { const g = gpt(MX.spire), out = []; for (let ci = 0; ci < 30; ci++) { const a = ci / 30 * 6.283, k0 = (t * .00009 * (.6 + (ci * 7 % 5) * .12) + ci * .37) % 1;
        for (let j = 0; j < 8; j++) { const y = 1.3 - k0 * 2.9 + j * .1; if (y > 1.32 || y < -1.32) continue; out.push(g(Math.cos(a) * .71, y, Math.sin(a) * .71, j ? 1 : 0, j ? 1 : 1.3, ci + j + (t / 450 | 0))); } } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .6, "rgba(255,60,172,.18)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), a = ps * 6.283;
      if (n.t === "file") { const aa = a + (n.u - .5) * pw * 6.283 * .8; return [Math.cos(aa) * .78, -1.2 + heat(n) * 2.3, Math.sin(aa) * .78]; }
      if (n.t === "project") return [Math.cos(a) * .95, 1.62, Math.sin(a) * .95];
      if (n.t === "memory") return [Math.cos(n.u * 6.283) * .15, -1.1 + n.v * 2.2, Math.sin(n.u * 6.283) * .15];
      const top = n.t === "skill", aa = n.gi / n.gn * 6.283 + t * (top ? .00005 : -.00005); return [Math.cos(aa) * 1.05, top ? 1.42 : -1.42, Math.sin(aa) * 1.05]; },
    sess: (i, n, st, t) => { const a = i * 1.3 + t * (st === "working" ? .0004 : .0001); return [Math.cos(a) * 1.25, -1 + ((t * (st === "working" ? .00006 : .00002) + i * .23) % 1) * 2.4, Math.sin(a) * 1.25]; },
    zoomFx: (e, t) => { vignette("rgba(40,0,40,A)", e * .6); glyphStorm(e, t, CLOUD.spire); beams(e, t, "255,60,172"); }},

  firewall: {name:"Firewall Cube", group:"matrix", desc:"A voxel block of amber code with a scanning plane sweeping through it; your files are the lit voxels.", tilt:.45, scale:.25, spin:.25, links:"#ffb000",
    glyphCols: MX.firewall, vars:{bg:"#0a0400", panel:"#120802", panel2:"#1a0c04", line:"#331a08", line2:"#4d270c", accent:"#ffb000", accent2:"#fff3e0"},
    body:"radial-gradient(circle at 50% 45%,#2a0e00,#050100)",
    type:{file:"#ffb000", skill:"#3cd2ff", mod:"#ff4d1a", memory:"#fff3e0", project:"#ffffff"},
    about:"A cube of letters. Files snap to voxels: left to right = project (white nodes on the roof), height = how often the file was edited, depth = its own slot. Memories line the left wall, skills (blue) and mods (red) the right. A scan plane sweeps up and down and packets run along the grid. Sessions circle the cube.",
    camNear:.3, lensNear:1.4, phases:["Perimeter", "Approach", "Inside the firewall", "Packet level"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.firewall, mini),
    decor: () => { const g = gpt(MX.firewall), out = [], L = 8;
      for (let x = 0; x <= L; x++) for (let y = 0; y <= L; y++) for (let z = 0; z <= L; z++) { const edge = [x, y, z].filter(v => v === 0 || v === L).length;
        if (edge < 2 && (x + y + z) % 2) continue; out.push(g(x / L * 2 - 1, y / L * 2 - 1, z / L * 2 - 1, edge >= 2 ? 1 : 2, edge >= 2 ? .85 : .6, x * 9 + y * 3 + z)); } return out; },
    dyn: t => { const g = gpt(MX.firewall), out = [], L = 8, sy = Math.sin(t * .00025);
      for (let x = 0; x <= L; x++) for (let z = 0; z <= L; z++) out.push(g(x / L * 2 - 1, sy, z / L * 2 - 1, (x + z) % 3 ? 1 : 0, .8, x * 5 + z + (t / 400 | 0)));
      for (let p = 0; p < 10; p++) { const k = (t * .00015 + p * .1) % 1, b = [((p * 3) % 9) / 4 - 1, ((p * 5) % 9) / 4 - 1, ((p * 7) % 9) / 4 - 1]; b[p % 3] = k * 2 - 1; out.push(g(...b, 0, 1.3, p + (t / 300 | 0))); } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .5, "rgba(255,140,0,.14)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), sn = v => Math.round(v * 4) / 4;
      if (n.t === "file") return [sn(-1 + (ps + (n.v - .5) * pw * .8) * 2), sn(-1 + heat(n) * 2), sn(-1 + n.u * 2)];
      if (n.t === "project") return [-1 + ps * 2, 1.3, 0];
      if (n.t === "memory") return [-1.3, sn(-1 + n.u * 2), sn(-1 + n.v * 2)];
      return [1.3, sn(-1 + n.gi / Math.max(1, n.gn - 1) * 2), n.t === "skill" ? .5 : -.5]; },
    sess: (i, n, st, t) => { const a = ((t * (st === "working" ? .0002 : .00005) + i * .3) % 1) * 6.283; return [Math.cos(a) * 1.6, -1 + i * .25, Math.sin(a) * 1.6]; },
    zoomFx: (e, t) => { vignette("rgba(40,10,0,A)", e * .6); glyphStorm(e, t, CLOUD.firewall); gridFloor(e, t, "255,176,0"); }},

  torus: {name:"Ghost Torus", group:"matrix", desc:"Ice-blue code streams flowing endlessly around a torus; zoom in to fly through its tube.", tilt:.75, scale:.29, spin:.3, links:"#4dc3ff",
    glyphCols: MX.torus, vars:{bg:"#01040c", panel:"#050a18", panel2:"#081022", line:"#111f3c", line2:"#1a2d56", accent:"#4dc3ff", accent2:"#f0f6ff"},
    body:"radial-gradient(circle at 50% 45%,#061a3a,#000208)",
    type:{file:"#4dc3ff", skill:"#ff5ad1", mod:"#ffd23c", memory:"#f0f6ff", project:"#9dff8a"},
    about:"A ring of letters with code streaming around it. Each project owns a sector of the ring (its green node floats above) and its files sit around the tube in that sector, linked by dotted lines. Skills (pink) circle inside the ring, mods (yellow) outside, memories glow in the centre. Sessions ride around the tube.",
    camNear:.2, lensNear:1.3, zoomTilt:.6, phases:["Orbit", "Approach", "Into the ring", "Inside the tube"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.torus, mini),
    decor: () => { const g = gpt(MX.torus), out = []; for (let i = 0; i < 72; i++) for (let j = 0; j < 14; j++) out.push(g(...torusPt(i / 72 * 6.283, j / 14 * 6.283, 1, .38), 2, .7, i * 3 + j)); return out; },
    dyn: t => { const g = gpt(MX.torus), out = []; for (let j = 0; j < 14; j++) { const v = j / 14 * 6.283, k0 = (t * .00005 * (1 + (j % 3) * .15) + j * .29) % 1;
        for (let q = 0; q < 10; q++) out.push(g(...torusPt((k0 - q * .012) * 6.283, v, 1, .39), q ? 1 : 0, q ? 1 : 1.3, j * 4 + q + (t / 450 | 0))); } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .35, "rgba(77,195,255,.25)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), u = ps * 6.283;
      if (n.t === "file") return torusPt(u + (n.u - .5) * pw * 6.283 * .85, n.v * 6.283, 1, .46);
      if (n.t === "project") return [Math.cos(u), .62, Math.sin(u)];
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .22);
      const outer = n.t === "mod", a = n.gi / n.gn * 6.283 + t * (outer ? -.00004 : .00006), r = outer ? 1.62 : .42; return [Math.cos(a) * r, 0, Math.sin(a) * r]; },
    sess: (i, n, st, t) => torusPt(t * (st === "working" ? .0003 : .00006) + i * .8, i * 1.1, 1, .7),
    zoomFx: (e, t, v) => { vignette("rgba(0,10,40,A)", e * .6); glyphStorm(e, t, CLOUD.torus); tunnelRings(e, t, v, "77,195,255"); }},
});

/* four more Matrix volumes: pyramid, Möbius loop, spiral vortex, octahedron */
const gline = (g, a, b, n, row, sz, k0 = 0) => Array.from({length: n}, (_, i) => { const k = i / (n - 1); return g(a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k, row, sz, k0 + i); });
const sqPt = (u, half) => { const k = ((u % 1) + 1) % 1 * 4, side = k | 0, f = k - side, a = -half + f * 2 * half; // a point on a square's outline, u = 0..1 around it
  return [[a, -half], [half, a], [-a, half], [-half, -a]][side]; };
const mobius = (u, v) => [(1 + v / 2 * Math.cos(u / 2)) * Math.cos(u), v / 2 * Math.sin(u / 2), (1 + v / 2 * Math.cos(u / 2)) * Math.sin(u)];
const OCT = [[1.1, 0, 0], [-1.1, 0, 0], [0, 1.25, 0], [0, -1.25, 0], [0, 0, 1.1], [0, 0, -1.1]];
const OCT_F = [[0, 2, 4], [4, 2, 1], [1, 2, 5], [5, 2, 0], [0, 3, 4], [4, 3, 1], [1, 3, 5], [5, 3, 0]];
const OCT_E = [[0, 2], [0, 3], [0, 4], [0, 5], [1, 2], [1, 3], [1, 4], [1, 5], [2, 4], [4, 3], [3, 5], [5, 2]];
const spinY = (p, a) => [p[0] * Math.cos(a) - p[2] * Math.sin(a), p[1], p[0] * Math.sin(a) + p[2] * Math.cos(a)];
Object.assign(MX, {pyramid: ["#effffb", "#2fffd0", "#0e8f8a", "#ffd86b"], mobius: ["#fff0f2", "#ff2a4d", "#8f1030", "#ff9ab0"],
  vortex: ["#fffbea", "#ffd23c", "#b8781a", "#ffffff"], octa: ["#f6f0ff", "#b48cff", "#5a3cc8", "#7fe7ff"]});
Object.assign(CLOUD, {
  pyramid: {name:"Glyph Pyramid", group:"matrix", desc:"A stepped pyramid of aqua code with a light beam rising through its core.", tilt:.35, scale:.27, spin:.25, links:"#2fffd0",
    glyphCols: MX.pyramid, vars:{bg:"#00080a", panel:"#021012", panel2:"#04181b", line:"#0b3036", line2:"#11454d", accent:"#2fffd0", accent2:"#effffb"},
    body:"radial-gradient(circle at 50% 45%,#002a2a,#000506)",
    type:{file:"#2fffd0", skill:"#ff6ad5", mod:"#ffd86b", memory:"#effffb", project:"#ff8a3c"},
    about:"A pyramid built from rings of letters. Each project owns a side of the pyramid (its orange node rests on the ground in front of it) and its files sit on that side: the more often a file was edited, the higher it climbs. Memories glow in the inner chamber, skills circle above the tip, mods around the base. A beam of code rises through the core.",
    camNear:.3, lensNear:1.4, phases:["Desert", "Approach", "Into the chamber", "The beam"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.pyramid, mini),
    decor: () => { const g = gpt(MX.pyramid), out = []; for (let l = 0; l < 14; l++) { const y = -.85 + l / 13 * 2, half = 1.05 * (1 - l / 13.5), n = Math.max(4, Math.round(half * 64));
        for (let i = 0; i < n; i++) { const [x, z] = sqPt(i / n, half); out.push(g(x, y, z, l % 4 ? 2 : 1, .8, l * 5 + i)); } }
      for (const [x, z] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) out.push(...gline(g, [x * 1.05, -.85, z * 1.05], [0, 1.15, 0], 22, 1, .9, x * 3 + z)); return out; },
    dyn: t => { const g = gpt(MX.pyramid), out = []; for (let j = 0; j < 12; j++) { const y = -.85 + ((t * .00012 + j / 12) % 1) * 2.4; out.push(g(0, y, 0, j % 3 ? 3 : 0, 1.2, j + (t / 400 | 0))); }
      [[1, 1], [1, -1], [-1, 1], [-1, -1]].forEach(([x, z], e) => { const k0 = (t * .00008 + e * .25) % 1; for (let j = 0; j < 7; j++) { const k = k0 - j * .03; if (k < 0) continue; out.push(g(x * 1.05 * k, 1.15 - k * 2, z * 1.05 * k, j ? 1 : 0, j ? 1 : 1.3, e * 9 + j + (t / 450 | 0))); } }); return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .45, "rgba(47,255,208,.2)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n);
      if (n.t === "file") { const hh = heat(n) * .85, y = -.8 + hh * 1.9, half = 1.1 * (1 - hh * .9) + .04, [x, z] = sqPt(ps + (n.u - .5) * pw * .85, half); return [x, y, z]; }
      if (n.t === "project") { const [x, z] = sqPt(ps, 1.45); return [x, -.85, z]; }
      if (n.t === "memory") return G3.dir(n.h).map((c, i) => i === 1 ? c * .2 - .35 : c * .25);
      const top = n.t === "skill"; return orbit(top ? .45 : 1.65, n.gi / n.gn * 6.283 + t * (top ? .00008 : -.00004), 0).map((c, i) => i === 1 ? (top ? 1.45 : -.85) : c); },
    sess: (i, n, st, t) => orbit(1.9 + i * .08, t * (st === "working" ? .0004 : .0001) + i * 2, .35 + i * .2),
    zoomFx: (e, t) => { vignette("rgba(0,30,30,A)", e * .6); glyphStorm(e, t, CLOUD.pyramid); beams(e, t, "47,255,208"); }},

  mobius: {name:"Möbius Loop", group:"matrix", desc:"A crimson strip of code with only one side: streams flow around it forever.", tilt:.55, scale:.33, spin:.25, links:"#ff2a4d",
    glyphCols: MX.mobius, vars:{bg:"#0a0003", panel:"#120207", panel2:"#1a040b", line:"#3a0c18", line2:"#561226", accent:"#ff2a4d", accent2:"#fff0f2"},
    body:"radial-gradient(circle at 50% 45%,#2a0010,#050001)",
    type:{file:"#ff2a4d", skill:"#3cf0ff", mod:"#ffd23c", memory:"#fff0f2", project:"#b48cff"},
    about:"A Möbius strip made of letters: follow it around and you end up on the other side. Each project owns a stretch of the strip (its violet node floats beside it) and its files lie across it: edited more often = closer to the outer edge. Skills and mods orbit on two rings, memories glow in the centre. Sessions ride along the strip.",
    camNear:.25, lensNear:1.3, zoomTilt:.5, phases:["Orbit", "Approach", "Onto the strip", "One side only"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.mobius, mini),
    decor: () => { const g = gpt(MX.mobius), out = []; for (let i = 0; i < 110; i++) for (let j = 0; j < 7; j++) out.push(g(...mobius(i / 110 * 6.283, -.5 + j / 6), j === 0 || j === 6 ? 1 : 2, .75, i * 3 + j)); return out; },
    dyn: t => { const g = gpt(MX.mobius), out = []; for (let lane = 0; lane < 5; lane++) { const v = -.4 + lane * .2, k0 = t * .00004 * (1 + lane * .12) + lane * .7;
        for (let q = 0; q < 12; q++) out.push(g(...mobius((k0 - q * .015) * 6.283, v), q ? 1 : 0, q ? 1 : 1.3, lane * 6 + q + (t / 450 | 0))); } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .4, "rgba(255,42,77,.18)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), u = ps * 6.283;
      if (n.t === "file") return mobius(u + (n.u - .5) * pw * 6.283 * .85, -.45 + heat(n) * .9).map(c => c * 1.02);
      if (n.t === "project") return mobius(u, 0).map((c, i) => i === 1 ? c + .45 : c * 1.25);
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .25);
      const outer = n.t === "mod"; return orbit(outer ? 1.75 : .5, n.gi / n.gn * 6.283 + t * (outer ? -.00004 : .00007), outer ? .9 : -.4); },
    sess: (i, n, st, t) => mobius(t * (st === "working" ? .0003 : .00006) + i * .9, .7),
    zoomFx: (e, t, v) => { vignette("rgba(40,0,10,A)", e * .6); glyphStorm(e, t, CLOUD.mobius); tunnelRings(e, t, v, "255,42,77"); }},

  vortex: {name:"Code Vortex", group:"matrix", desc:"A golden spiral galaxy of code; letters drift along its arms into the bright core.", tilt:.9, scale:.31, spin:.3, links:"#ffd23c",
    glyphCols: MX.vortex, vars:{bg:"#070500", panel:"#0f0a02", panel2:"#161004", line:"#33260a", line2:"#4d3a0f", accent:"#ffd23c", accent2:"#fffbea"},
    body:"radial-gradient(circle at 50% 45%,#2a1d00,#050300)",
    type:{file:"#ffd23c", skill:"#4dc3ff", mod:"#ff6a3c", memory:"#fffbea", project:"#ff4dc4"},
    about:"A spiral galaxy of letters. Each project owns one spiral arm (its pink node sits at the arm's tip) and its files lie along that arm: the more often a file was edited, the closer it is to the bright core. Memories glow in the core, skills and mods circle in a tilted halo. Code drifts slowly along the arms towards the centre.",
    camNear:.25, lensNear:1.4, zoomTilt:-.4, phases:["Deep space", "Approach", "Into the arms", "The core"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.vortex, mini),
    decor: () => { const g = gpt(MX.vortex), r = rng(17), out = [];
      for (let i = 0; i < 900; i++) { const arm = i % 3, rr = .18 + Math.pow(r(), .7) * 1.3, a = arm / 3 * 6.283 + rr * 2.6 + G3.gauss(r) * .18; out.push(g(Math.cos(a) * rr, G3.gauss(r) * .05 * (1.5 - rr), Math.sin(a) * rr, rr < .5 ? 3 : i % 5 ? 2 : 1, .75, i)); }
      for (const p of G3.fib(120)) out.push(g(p[0] * .2, p[1] * .14, p[2] * .2, 0, .7, p[1] * 77)); return out; },
    dyn: t => { const g = gpt(MX.vortex), out = []; for (let k = 0; k < 36; k++) { const arm = k % 3, f = 1 - ((t * .00004 + k / 36) % 1), rr = .2 + f * 1.25, a = arm / 3 * 6.283 + rr * 2.6 + (k % 4 - 1.5) * .06;
        out.push(g(Math.cos(a) * rr, 0, Math.sin(a) * rr, k % 4 ? 1 : 0, k % 4 ? 1 : 1.3, k + (t / 450 | 0))); } return out; },
    core: (c, x, y, s) => { glowAt(c, x, y, s * .6, "rgba(255,210,60,.25)"); glowAt(c, x, y, s * .18, "rgba(255,251,234,.7)"); },
    pos: (n, t) => { const [ps, pw] = pSlot(n), arm = ps * 6.283;
      if (n.t === "file") { const rr = 1.4 - heat(n) * 1.05, a = arm + rr * 2.6 + (n.u - .5) * pw * 2.2; return [Math.cos(a) * rr, (n.v - .5) * .08, Math.sin(a) * rr]; }
      if (n.t === "project") { const a = arm + 1.5 * 2.6; return [Math.cos(a) * 1.5, 0, Math.sin(a) * 1.5]; }
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .16);
      return orbit(n.t === "skill" ? 1.7 : 1.85, n.gi / n.gn * 6.283 + t * (n.t === "skill" ? .00005 : -.00004), n.t === "skill" ? 1.1 : -1.2); },
    sess: (i, n, st, t) => orbit(1.2 + i * .06, t * (st === "working" ? .0004 : .0001) + i * 2.1, .15),
    zoomFx: (e, t, v) => { vignette("rgba(30,20,0,A)", e * .6); glyphStorm(e, t, CLOUD.vortex); tunnelRings(e, t, v, "255,210,60"); }},

  octa: {name:"Octa Core", group:"matrix", desc:"A lavender octahedron of code with a second, inner one turning the other way.", tilt:.3, scale:.3, spin:.25, links:"#b48cff",
    glyphCols: MX.octa, vars:{bg:"#05020c", panel:"#0b0616", panel2:"#110a20", line:"#241740", line2:"#35225c", accent:"#b48cff", accent2:"#f6f0ff"},
    body:"radial-gradient(circle at 50% 45%,#1c0a3a,#030008)",
    type:{file:"#b48cff", skill:"#7fe7ff", mod:"#ffd23c", memory:"#f6f0ff", project:"#ff6ad5"},
    about:"Two octahedrons of letters, one inside the other, turning in opposite directions. Projects sit on the outer corners (pink) and each project's files cover its own faces: edited more often = closer to the centre of the face. Memories ride on the inner octahedron's corners, skills and mods circle on two rings. Streams of code run along the edges.",
    camNear:.3, lensNear:1.4, phases:["Distance", "Approach", "Through the face", "Inner core"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.octa, mini),
    decor: () => { const g = gpt(MX.octa), out = []; for (const [a, b] of OCT_E) out.push(...gline(g, OCT[a], OCT[b], 22, 1, .9, a * 5 + b));
      for (const [a, b, c] of OCT_F) for (let i = 1; i < 9; i++) for (let j = 1; j < 9 - i; j++) { const k = 1 - (i + j) / 9; out.push(g(...[0, 1, 2].map(d => OCT[a][d] * i / 9 + OCT[b][d] * j / 9 + OCT[c][d] * k), 2, .65, a + i * 3 + j)); }
      return out; },
    dyn: t => { const g = gpt(MX.octa), out = [], ang = -t * .00012;
      for (const [a, b] of OCT_E) out.push(...gline(g, spinY(OCT[a].map(c => c * .45), ang), spinY(OCT[b].map(c => c * .45), ang), 8, 3, .8, a + b));
      OCT_E.forEach(([a, b], e) => { const k0 = (t * .0001 + e * .19) % 1; for (let j = 0; j < 5; j++) { const k = k0 - j * .04; if (k < 0) continue; out.push(g(...G3.lerp(OCT[a], OCT[b], k), j ? 1 : 0, j ? 1 : 1.3, e * 7 + j + (t / 450 | 0))); } });
      return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .4, "rgba(180,140,255,.22)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n);
      if (n.t === "file") { const fi = Math.min(7, Math.floor((ps - pw / 2 + n.v * pw) * 8)), [a, b, c] = OCT_F[(fi + 8) % 8], h = heat(n) * .6, i = (1 - h) * n.u, j = (1 - h) * (1 - n.u), k = 1 - i - j;
        return [0, 1, 2].map(d => (OCT[a][d] * i + OCT[b][d] * j + OCT[c][d] * k) * 1.04); }
      if (n.t === "project") return OCT[[0, 4, 1, 5, 2, 3][Math.floor(ps * 6) % 6]].map(c => c * 1.12);
      if (n.t === "memory") return spinY(OCT[n.gi % 6].map(c => c * .45), -t * .00012);
      return orbit(n.t === "skill" ? 1.55 : 1.7, n.gi / n.gn * 6.283 + t * (n.t === "skill" ? .00005 : -.00004), n.t === "skill" ? .3 : -.8); },
    sess: (i, n, st, t) => orbit(1.9 + i * .07, t * (st === "working" ? .0004 : .0001) + i * 2, .5 + i * .2),
    zoomFx: (e, t) => { vignette("rgba(20,0,40,A)", e * .6); glyphStorm(e, t, CLOUD.octa); scanLine(e, t, "180,140,255"); }},
});

/* ---------- two more 3D Space designs ---------- */
const WH_R = y => .32 + .55 * y * y; // wormhole: narrow throat in the middle, wide mouths at both ends
const projOrbit = (n, t) => { const G = vgroups(), i = Math.max(0, G.projs.indexOf(n.t === "project" ? n.label : n.proj)), r = .62 + i * .26, a = t * .00004 / (1 + i * .4) + i * 2.4;
  return [Math.cos(a) * r, 0, Math.sin(a) * r]; };
Object.assign(CLOUD, {
  wormhole: {name:"Wormhole", desc:"A tunnel through space-time: rings narrow into a glowing throat and widen again on the other side.", tilt:.25, scale:.27, spin:.25,
    vars:{bg:"#02030c", panel:"#070a1a", panel2:"#0b1024", line:"#161d3e", line2:"#222c58", accent:"#7ef0ff", accent2:"#c49bff"},
    body:"radial-gradient(circle at 50% 45%,#0d1a3a,#010208)",
    type:{file:"#7ef0ff", skill:"#ff9ad5", mod:"#ffd36e", memory:"#c49bff", project:"#ffffff"},
    about:"Rings of light narrow into the wormhole's throat. Each project owns a slice of the tunnel (its white node sits at the mouth) and its files ride the rings: the more often a file was edited, the deeper it sits, near the throat. Skills and mods orbit around the mouths, memories glow in the throat. Stardust drifts through the tunnel.",
    camNear:.2, lensNear:1.3, zoomTilt:-.3, phases:["Distance", "Approach", "Event mouth", "The throat"],
    decor: () => { const out = [], r = rng(31);
      for (let j = 0; j < 34; j++) { const y = -1.5 + j / 33 * 3, rr = WH_R(y), n = Math.round(rr * 90) + 12, c = G3.rgb(G3.mix([126, 240, 255], [196, 155, 255], Math.abs(y) / 1.5));
        for (let i = 0; i < n; i++) { const a = i / n * 6.283; out.push([Math.cos(a) * rr, y, Math.sin(a) * rr, c, .9]); } }
      for (let i = 0; i < 400; i++) out.push([G3.gauss(r) * 2.4, G3.gauss(r) * 1.6, G3.gauss(r) * 2.4, "rgba(220,230,255,.6)", .6]); return out; },
    dyn: t => Array.from({length: 90}, (_, i) => { const k = (t * .00005 + i / 90) % 1, y = 1.5 - k * 3, a = i * 2.39 + k * 9, rr = WH_R(y) * .92; return [Math.cos(a) * rr, y, Math.sin(a) * rr, "#ffffff", 1.6]; }),
    core: (c, x, y, s) => glowAt(c, x, y, s * .45, "rgba(150,200,255,.25)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), a = ps * 6.283;
      if (n.t === "file") { const side = n.v < .5 ? -1 : 1, y = side * (1.35 - heat(n) * 1.2), aa = a + (n.u - .5) * pw * 6.283 * .85, rr = WH_R(y) + .04; return [Math.cos(aa) * rr, y, Math.sin(aa) * rr]; }
      if (n.t === "project") return [Math.cos(a) * WH_R(1.5) * 1.12, -1.5, Math.sin(a) * WH_R(1.5) * 1.12];
      if (n.t === "memory") { const a2 = n.u * 6.283; return [Math.cos(a2) * .2, (n.v - .5) * .3, Math.sin(a2) * .2]; }
      const top = n.t === "skill", a2 = n.gi / n.gn * 6.283 + t * (top ? .00005 : -.00005); return [Math.cos(a2) * 1.75, top ? -1.6 : 1.6, Math.sin(a2) * 1.75]; },
    sess: (i, n, st, t) => { const k = (t * (st === "working" ? .00008 : .00002) + i * .17) % 1, y = 1.4 - k * 2.8, a = i * 1.7 + k * 7; return [Math.cos(a) * WH_R(y) * .7, y, Math.sin(a) * WH_R(y) * .7]; },
    zoomFx: (e, t, v) => { vignette("rgba(10,0,40,A)", e * .6); tunnelRings(e, t, v, "126,240,255"); flow("wormhole", e, t, {ox: v.ox, oy: v.oy, cols: ["#7ef0ff", "#c49bff", "#ffffff"], size: 1.3, alpha: .8}); }},

  solar: {name:"Solar System", desc:"A sun with planets on calm orbits: every project is a planet, its files are its moons.", tilt:.45, scale:.3, spin:.2,
    vars:{bg:"#030308", panel:"#0a0a14", panel2:"#10101e", line:"#1c1c34", line2:"#2a2a4c", accent:"#ffb347", accent2:"#ffe8b0"},
    body:"radial-gradient(circle at 50% 45%,#1a1206,#020205)",
    type:{file:"#9fd8ff", skill:"#c9b8a0", mod:"#ff8a5c", memory:"#e8f4ff", project:"#ffb347"},
    about:"The sun sits in the middle. Each project is a planet on its own orbit (bigger projects get rings), and its files circle it as a cloud of moons. Skills and mods form the asteroid belt, memories are comets on long tilted orbits. Sessions are probes travelling between the planets.",
    camNear:.3, lensNear:1.5, phases:["Deep space", "The system", "Planet approach", "Among the moons"],
    decor: () => { const out = [], r = rng(41);
      for (let k = 0; k < 7; k++) { const rr = .62 + k * .26; for (let i = 0; i < 150; i++) { const a = i / 150 * 6.283; out.push([Math.cos(a) * rr, 0, Math.sin(a) * rr, "rgba(255,220,170,.25)", .6]); } }
      for (let i = 0; i < 700; i++) { const rr = 2.45 + r() * .2, a = r() * 6.283; out.push([Math.cos(a) * rr, G3.gauss(r) * .03, Math.sin(a) * rr, G3.rgb(G3.mix([140, 120, 100], [220, 200, 170], r())), .8]); }
      for (let i = 0; i < 500; i++) out.push([G3.gauss(r) * 3.5, G3.gauss(r) * 2.5, G3.gauss(r) * 3.5, "rgba(230,235,255,.55)", .55]); return out; },
    dyn: t => { const G = vgroups(), out = []; G.projs.forEach((pname, i) => { const c = projOrbit({t: "project", label: pname}, t), big = (G.byP[pname] || []).length > 40;
        for (const q of G3.fib(60)) out.push([c[0] + q[0] * .07, c[1] + q[1] * .07, c[2] + q[2] * .07, "#ffcf8a", 1.1]);
        if (big) for (let k = 0; k < 70; k++) { const a = k / 70 * 6.283; out.push([c[0] + Math.cos(a) * .13, c[1] + Math.sin(a) * .03, c[2] + Math.sin(a) * .13, "rgba(255,230,180,.7)", .7]); } }); return out; },
    core: (c, x, y, s) => { glowAt(c, x, y, s * .7, "rgba(255,170,60,.3)"); glowAt(c, x, y, s * .2, "rgba(255,240,200,.95)"); },
    pos: (n, t) => { if (n.t === "project") return projOrbit(n, t);
      if (n.t === "file") { const c = projOrbit(n, t), a = n.u * 6.283 + t * .0003 * (.6 + n.v), rr = .1 + n.v * .12; return [c[0] + Math.cos(a) * rr, c[1] + Math.sin(a * 1.3) * rr * .35, c[2] + Math.sin(a) * rr]; }
      if (n.t === "memory") { const a = n.u * 6.283 + t * .00003; return [Math.cos(a) * 2.9, Math.sin(a) * .9 * (n.v - .5), Math.sin(a) * 1.6]; }
      const a = n.gi / n.gn * 6.283 + t * .00002; return [Math.cos(a) * 2.55, (n.t === "skill" ? .04 : -.04), Math.sin(a) * 2.55]; },
    sess: (i, n, st, t) => orbit(1.2 + i * .15, t * (st === "working" ? .0003 : .00008) + i * 2, .4),
    zoomFx: (e, t, v) => { vignette("rgba(20,10,0,A)", e * .5); flow("solar", e, t, {ox: v.ox, oy: v.oy, cols: ["#ffe8b0", "#9fd8ff"], size: 1.2, alpha: .6, n: 80}); }},
});

/* ---------- four more Matrix volumes: Ember Core (Vault Sphere colours), trefoil knot, wave sea, gyroscope ---------- */
// Ember Core palette: row 0 = bright head, row 1 = rain tail, rows 2-13 = the Vault Sphere shell gradient (grey top -> ember bottom)
const EC_ROW = y => 2 + Math.round(Math.min(1, Math.max(0, (1 - y) / 2)) * 11); // y up: +1 grey, -1 ember
const knot = u => [(Math.sin(u) + 2 * Math.sin(2 * u)) / 2.6, (Math.cos(u) - 2 * Math.cos(2 * u)) / 2.6, -Math.sin(3 * u) / 2.6];
function knotTube(u, v, r){ const a = knot(u), b = knot(u + .01), T = G3.norm([b[0] - a[0], b[1] - a[1], b[2] - a[2]]);
  let N = [T[1] * 0 - T[2] * 1, T[2] * 0 - T[0] * 0, T[0] * 1 - T[1] * 0]; N = G3.norm(Math.hypot(...N) < .1 ? [1, 0, 0] : N);
  const B = [T[1] * N[2] - T[2] * N[1], T[2] * N[0] - T[0] * N[2], T[0] * N[1] - T[1] * N[0]];
  return [0, 1, 2].map(d => a[d] + (N[d] * Math.cos(v) + B[d] * Math.sin(v)) * r); }
const wave = (x, z, t) => .16 * Math.sin(x * 3 + t * .0006) + .11 * Math.cos(z * 3.6 - t * .0005);
const GYRO = [[1.05, 1.571, 0, .00004], [.92, 0, 1.571, -.00003], [.8, .8, .8, .000025]]; // radius, tilt X, tilt Z, turn speed
const gyroPt = (i, a, t, rr) => { const [R, tx, tz, w] = GYRO[i]; return G3.rot([Math.cos(a + t * w * 6) * (rr ?? R), 0, Math.sin(a + t * w * 6) * (rr ?? R)], tx + t * w, tz); };
Object.assign(MX, {embercore: ["#fff6ec", "#9a3a1a", ...Array.from({length: 12}, (_, i) => { const k = i / 11; return `rgb(${230 - k * 10 | 0},${225 - k * 150 | 0},${220 - k * 190 | 0})`; })], knot: ["#f8ffe8", "#c6ff3c", "#5a8f14", "#3cf0c8"],
  sea: ["#fff0f5", "#ff6f91", "#8f2a52", "#ffc1d3"], gyro: ["#ffffff", "#d8deff", "#5a6290", "#ff3c3c"]});
Object.assign(CLOUD, {
  // Ember Core (replaced Code Hourglass 2026-10-28): the Vault Sphere rebuilt from code letters, in its own colours
  embercore: {name:"Ember Core", group:"matrix", desc:"The Vault Sphere rebuilt from code letters: pale at the top, burning ember at the bottom, with code running down its meridians like molten metal.", tilt:.32, scale:.3, spin:.35, links:"#ff8a4c",
    glyphCols: MX.embercore, vars:{bg:"#0a0a0b", panel:"#111114", panel2:"#16161a", line:"#232327", line2:"#303036", accent:"#ff5a2c", accent2:"#ffd2b8"},
    body:"radial-gradient(circle at 50% 45%,rgba(255,90,44,.10),transparent 60%),#0a0a0b",
    type:{file:"#ff5a2c", skill:"#4aa3ff", mod:"#ffc93c", memory:"#3ccf8e", project:"#ecebe8"},
    about:"The Vault Sphere as a globe of code letters, grey at the top melting into ember at the bottom. Like the Vault Sphere, your files are spread evenly over the whole shell; projects glow as white points inside the globe. Skills and mods circle on two tilted orbits, memories glow in the core. Code streams run down the meridians.",
    camNear:.3, lensNear:1.4, phases:["Orbit", "Approach", "Through the shell", "The ember core"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.embercore, mini),
    decor: () => { const g = gpt(MX.embercore), out = [], N = 1100, G = Math.PI * (3 - Math.sqrt(5));
      for (let i = 0; i < N; i++) { const y = 1 - 2 * (i + .5) / N, r = Math.sqrt(1 - y * y), a = i * G; out.push(g(Math.cos(a) * r, y, Math.sin(a) * r, EC_ROW(y), .75, i)); } return out; },
    dyn: t => { const g = gpt(MX.embercore), out = []; for (let m = 0; m < 26; m++) { const a = m / 26 * 6.283, k = (t * .00006 + m * .37) % 1;
        for (let j = 0; j < 6; j++) { const th = (k - j * .035) * Math.PI; if (th < 0) continue; const y = Math.cos(th), r = Math.sin(th) * 1.02;
          out.push(g(Math.cos(a) * r, y, Math.sin(a) * r, j ? EC_ROW(y) : 0, j ? .85 : 1.1, m * 9 + j + (t / 450 | 0))); } } return out; },
    core: (c, x, y, s) => { glowAt(c, x, y, s * .35, "rgba(255,225,190,.5)"); glowAt(c, x, y, s * .9, "rgba(255,90,44,.12)"); },
    pos: (n, t) => { const [ps, pw] = pSlot(n), a = ps * 6.283;
      // like the Vault Sphere: files spread evenly over the whole shell (same golden-angle spiral, so the top is covered too)
      if (n.t === "file") return mul3(fibDir(n.i, 2400), 1.04);
      // projects glow inside the globe, on a smaller inner shell
      if (n.t === "project") return mul3(fibDir(n.i, 2400), .55);
      if (n.t === "memory") return [(n.u - .5) * .22, (n.v - .5) * .22, ((n.u * 7) % 1 - .5) * .22];
      const sk = n.t === "skill", a2 = n.gi / n.gn * 6.283 + t * (sk ? .00005 : -.00004), rr = sk ? 1.28 : 1.42;
      return G3.rot([Math.cos(a2) * rr, 0, Math.sin(a2) * rr], sk ? .4 : -.5, 0); },
    sess: (i, n, st, t) => orbit(1.65 + i * .08, t * (st === "working" ? .0004 : .0001) + i * 2, .25 + i * .2),
    zoomFx: (e, t) => { vignette("rgba(40,12,0,A)", e * .6); glyphStorm(e, t, CLOUD.embercore); beams(e, t, "255,138,76"); }},

  knot: {name:"Code Knot", group:"matrix", desc:"A lime-green trefoil knot: a tube of letters that loops through itself with code racing along it.", tilt:.3, scale:.34, spin:.3, links:"#c6ff3c",
    glyphCols: MX.knot, vars:{bg:"#040800", panel:"#091004", panel2:"#0e1806", line:"#1c300c", line2:"#2a4812", accent:"#c6ff3c", accent2:"#f8ffe8"},
    body:"radial-gradient(circle at 50% 45%,#162a00,#020400)",
    type:{file:"#c6ff3c", skill:"#ff6ad5", mod:"#ffd23c", memory:"#3cf0c8", project:"#ffffff"},
    about:"A trefoil knot built from a tube of letters, with code streams racing along it. Each project owns a stretch of the knot (its white node floats beside it) and its files sit around the tube there. Skills and mods circle on two rings, memories glow in the centre where the loops cross.",
    camNear:.25, lensNear:1.3, phases:["Distance", "Approach", "Along the knot", "Inside the tube"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.knot, mini),
    decor: () => { const g = gpt(MX.knot), out = []; for (let i = 0; i < 170; i++) for (let j = 0; j < 6; j++) out.push(g(...knotTube(i / 170 * 6.283, j / 6 * 6.283, .12), j % 3 ? 2 : 1, .7, i * 2 + j)); return out; },
    dyn: t => { const g = gpt(MX.knot), out = []; for (let lane = 0; lane < 4; lane++) { const v = lane / 4 * 6.283, k0 = t * .00004 * (1 + lane * .15) + lane * .5;
        for (let q = 0; q < 12; q++) out.push(g(...knotTube((k0 - q * .012) * 6.283, v, .13), q ? 1 : 0, q ? 1 : 1.3, lane * 7 + q + (t / 450 | 0))); } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .35, "rgba(198,255,60,.2)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), u = ps * 6.283;
      if (n.t === "file") return knotTube(u + (n.u - .5) * pw * 6.283 * .85, n.v * 6.283, .17 + heat(n) * .08);
      if (n.t === "project") return knot(u).map(c => c * 1.3);
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .15);
      const outer = n.t === "mod"; return orbit(outer ? 1.55 : 1.4, n.gi / n.gn * 6.283 + t * (outer ? -.00004 : .00006), outer ? .9 : -.3); },
    sess: (i, n, st, t) => knotTube(t * (st === "working" ? .0003 : .00006) + i * .8, i * 1.4, .3),
    zoomFx: (e, t, v) => { vignette("rgba(10,30,0,A)", e * .6); glyphStorm(e, t, CLOUD.knot); tunnelRings(e, t, v, "198,255,60"); }},

  sea: {name:"Signal Sea", group:"matrix", desc:"A rose-coloured sea of letters rolling in slow waves; your files float on it like buoys.", tilt:.55, scale:.3, spin:.15, links:"#ff6f91",
    glyphCols: MX.sea, vars:{bg:"#0a0206", panel:"#12060c", panel2:"#1a0a12", line:"#361426", line2:"#501e38", accent:"#ff6f91", accent2:"#fff0f5"},
    body:"radial-gradient(circle at 50% 45%,#2a0816,#050002)",
    type:{file:"#ff6f91", skill:"#7ef0ff", mod:"#ffd23c", memory:"#fff0f5", project:"#b48cff"},
    about:"A sea of letters rolling in slow waves. Files float on it like buoys: left to right = project (violet markers at the front edge), and the more often a file was edited, the higher it rides above the waves. Skills and mods drift on rings above the sea, memories glow beneath the surface.",
    camNear:.3, lensNear:1.4, zoomTilt:-.25, phases:["Horizon", "Approach", "Over the waves", "Surface"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.sea, mini),
    decor: () => [],
    dyn: t => { const g = gpt(MX.sea), out = [], N = 26; for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) { const x = -1.3 + i / (N - 1) * 2.6, z = -1.3 + j / (N - 1) * 2.6, y = wave(x, z, t);
        out.push(g(x, y, z, y > .2 ? 0 : y > .05 ? 1 : 2, .75, i * 3 + j)); } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .6, "rgba(255,111,145,.12)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), x0 = -1.2 + ps * 2.4;
      if (n.t === "file") { const x = x0 + (n.v - .5) * pw * 2.4 * .85, z = -1.2 + n.u * 2.4; return [x, wave(x, z, t) + .08 + heat(n) * .45, z]; }
      if (n.t === "project") return [x0, .25, -1.45];
      if (n.t === "memory") return [-1.1 + n.u * 2.2, -.45 - n.v * .2, -1.1 + ((n.u * 13) % 1) * 2.2];
      const a = n.gi / n.gn * 6.283 + t * (n.t === "skill" ? .00005 : -.00004), rr = n.t === "skill" ? .7 : 1.1; return [Math.cos(a) * rr, n.t === "skill" ? .85 : .7, Math.sin(a) * rr]; },
    sess: (i, n, st, t) => { const a = t * (st === "working" ? .0003 : .00006) + i * 1.3, x = Math.cos(a) * (.5 + i * .1), z = Math.sin(a) * (.5 + i * .1); return [x, wave(x, z, t) + .3, z]; },
    zoomFx: (e, t) => { vignette("rgba(40,0,15,A)", e * .6); glyphStorm(e, t, CLOUD.sea); gridFloor(e, t, "255,111,145"); }},

  gyro: {name:"Gyro Core", group:"matrix", desc:"Three silver rings of letters turning on different axes around a glyph core, with red signal heads.", tilt:.3, scale:.3, spin:.1, links:"#d8deff",
    glyphCols: MX.gyro, vars:{bg:"#04040a", panel:"#0a0a14", panel2:"#10101e", line:"#1e2036", line2:"#2c3050", accent:"#ff3c3c", accent2:"#d8deff"},
    body:"radial-gradient(circle at 50% 45%,#141838,#020205)",
    type:{file:"#d8deff", skill:"#7ef0ff", mod:"#ffd23c", memory:"#ff9ad5", project:"#ff3c3c"},
    about:"A gyroscope: three rings of letters turn on different axes around a core of glyphs. Each project owns the same sector on all three rings (its red node rides the outer ring) and its files are spread over the rings in that sector. Skills and mods orbit outside, memories sit in the core. Red signal heads run around the rings.",
    camNear:.3, lensNear:1.4, phases:["Distance", "Approach", "Between the rings", "The core"],
    bgDraw: (c, w, h, t, mini) => matrixRain(c, w, h, t, CLOUD.gyro, mini),
    decor: () => { const g = gpt(MX.gyro), out = []; for (const q of G3.fib(240)) out.push(g(q[0] * .38, q[1] * .38, q[2] * .38, 2, .7, q[0] * 50)); return out; },
    dyn: t => { const g = gpt(MX.gyro), out = []; for (let i = 0; i < 3; i++) { for (let k = 0; k < 96; k++) out.push(g(...gyroPt(i, k / 96 * 6.283, t), k % 12 ? 1 : 2, .8, i * 9 + k));
        const h0 = (t * .00005 * (i + 1)) % 6.283; for (let q = 0; q < 6; q++) out.push(g(...gyroPt(i, h0 - q * .06, t), q ? 3 : 0, q ? 1 : 1.3, q + (t / 450 | 0))); } return out; },
    core: (c, x, y, s) => glowAt(c, x, y, s * .4, "rgba(216,222,255,.2)"),
    pos: (n, t) => { const [ps, pw] = pSlot(n), a = ps * 6.283;
      if (n.t === "file") return gyroPt(n.h % 3, a + (n.u - .5) * pw * 6.283 * .85, t, GYRO[n.h % 3][0] + .05);
      if (n.t === "project") return gyroPt(0, a, t, GYRO[0][0] * 1.15);
      if (n.t === "memory") return G3.dir(n.h).map(c => c * .25);
      return orbit(n.t === "skill" ? 1.45 : 1.6, n.gi / n.gn * 6.283 + t * (n.t === "skill" ? .00005 : -.00004), n.t === "skill" ? .4 : -.9); },
    sess: (i, n, st, t) => orbit(1.85 + i * .07, t * (st === "working" ? .0004 : .0001) + i * 2, .5 + i * .2),
    zoomFx: (e, t, v) => { vignette("rgba(10,10,30,A)", e * .6); glyphStorm(e, t, CLOUD.gyro); tunnelRings(e, t, v, "216,222,255"); }},
});

/* ---------- colour schemes for the 3D designs: original colours or one of three slowly drifting rainbow gradients ---------- */
const SCHEMES = {
  spectrum: {name: "Spectrum", stops: ["#ff3b3b", "#ff9a3c", "#ffe14d", "#5cff7a", "#3cf0ff", "#4d7cff", "#b45cff", "#ff4dc4"]},
  aurora:   {name: "Aurora",   stops: ["#00ffa3", "#00e5ff", "#3c7bff", "#8a5cff", "#d65cff", "#3cffd0"]},
  sunset:   {name: "Sunset",   stops: ["#ff2a6d", "#ff5c3c", "#ff9a3c", "#ffd23c", "#ff7ab8", "#c13cff"]},
  pastel:   {name: "Pastel",   stops: ["#ffb3d9", "#ffd6a5", "#fdffb6", "#caffbf", "#9bf6ff", "#bdb2ff"]},
  negative: {name: "Negative", neg: true}, // every colour turned to its opposite hue, brightness kept
};
for (const sc of Object.values(SCHEMES)) { if (sc.neg) continue; const st = sc.stops.map(h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16))); // 64 steps, wrapping round, so the drift never jumps
  sc.rgb = Array.from({length: 64}, (_, i) => { const f = i / 64 * st.length, a = st[f | 0], b = st[((f | 0) + 1) % st.length], k = f % 1; return a.map((v, j) => Math.round(v + (b[j] - v) * k)); });
  sc.css = sc.rgb.map(c => `rgb(${c})`); }
const schemeKey = k => "isaya-scheme-" + k;
let SCHEME = (() => { try { return SCHEMES[localStorage.getItem(schemeKey(THEME))] ? localStorage.getItem(schemeKey(THEME)) : null; } catch { return null; } })();
const schemeOK = k => k in ORBS || k in CLOUD; // Orb, 3D Space and Matrix designs
const schemeIdx = (p, t) => ((p[1] * 18 + Math.atan2(p[2], p[0]) * 6 + t * .0025) | 0) & 63; // colour step from a point's place in 3D + slow drift
// opposite hue with the same lightness: for each channel, (max + min) - value. Greys and white stay as they are.
const negRGB = c => { const m = Math.max(c[0], c[1], c[2]) + Math.min(c[0], c[1], c[2]); return [m - c[0] | 0, m - c[1] | 0, m - c[2] | 0]; };
const negCache = new Map();
function negCol(c){ let v = negCache.get(c); if (v) return v; let rgb, a = null;
  if (c[0] === "#") { const h = c.length === 4 ? "#" + [...c.slice(1)].map(x => x + x).join("") : c; rgb = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)); }
  else { const m = (c.match(/[\d.]+/g) || []).map(Number); if (m.length < 3 || c.startsWith("hsl")) return c; rgb = m.slice(0, 3); a = m[3] ?? null; }
  const o = negRGB(rgb); v = a === null ? `rgb(${o})` : `rgba(${o},${a})`; negCache.set(c, v); return v; }
const NEG = () => SCHEME === "negative", GRAD = () => SCHEME && SCHEME !== "negative"; // which kind of scheme is on
const SPHERE_ITEMS = {schemeItems: true};
const negAtlas = D => D.atlasNeg ??= makeAtlas(D.glyphCols.map(negCol));
// vault items: their type colour, or (designs with schemeItems) a colour from the gradient, offset per type so kinds stay apart
const TOFF = {file: 0, project: 10, skill: 22, mod: 36, memory: 50};
const itemCol = (n, ci, D) => NEG() ? negCol(TYPE[n.t][1]) : GRAD() && D.schemeItems ? SCHEMES[SCHEME].css[(ci + TOFF[n.t]) & 63] : TYPE[n.t][1];
for (const k of ["tesseract", "crystal", "octa"]) CLOUD[k].schemeItems = true;
function schemeAtlas(){ const S = SCHEMES[SCHEME]; return S.atlas ??= makeAtlas([...S.css, "#ffffff"]); } // rows 0-63 = gradient, 64 = white heads
const baseKC = {edit:"#ff5a2c",run:"#b48cff",read:"#4aa3ff",search:"#4aa3ff",web:"#3ccf8e",agent:"#ff5c8a",plan:"#ffc93c",done:"#3ccf8e",
  prompt:"#ecebe8",fail:"#ff5c8a",stop:"#5d5c59",artifact:"#ff8a4c",wait:"#ffc93c",skill:"#4aa3ff",tool:"#8b8a86",browser:"#3ccf8e",start:"#8b8a86",other:"#5d5c59"};
for (const [k, d] of Object.entries(CLOUD)) DESIGNS[k] = {...d, kc: {...baseKC, edit: d.vars.accent, done: d.vars.accent2, artifact: d.vars.accent}};

/* ---------- Orb designs: the Vault Sphere's own renderer (far camera, halo, glowing core, orbit ring, fly-in) ----------
   Each Orb is a description the renderer reads: shell points + colours, halo, core, rings and where vault items sit.
   The Vault Sphere keeps all items on its shell; the newer Orbs separate them by layer:
   files on the shell (clustered per project), projects as bright anchors just outside, skills on the inner ring,
   mods on a second tilted ring, memories in the core, sessions circling outside. */
const ORB_LAYERS = {ring1: .5, ring2: .7, tilt2: .5, sessR: 1.3};
const orbShell = (pts, top, bottom) => pts.map(p => { const k = (1 - p[1]) / 2; return [p[0], p[1], p[2], ...top.map((v, i) => v + (bottom[i] - v) * k)]; });
const ORBS = {
  sphere: {name: "Vault Sphere", desc: "Futuristic particle sphere, ember orange on black. Default.", // colours: the shared tokens from isaya-core's /core/tokens.css
    type: {file: "#ff5a2c", skill: "#4aa3ff", mod: "#ffc93c", memory: "#3ccf8e", project: "#ecebe8"},
    build: () => ({shell: P.map(p => { const k = (1 - p[1]) / 2; return [p[0], p[1], p[2], 230 - k * 10, 225 - k * 150, 220 - k * 190]; })}),
    halo: [255, 90, 44], coreIn: [255, 200, 160], coreA: [255, 150, 70], coreB: [255, 250, 230], coreR: 1, link: "255,138,76", sessR: .6,
    rings: [{r: 1, tx: 0, dir: 1, c1: [74, 163, 255], c2: [255, 138, 76]}], pos: n => P[n.i]},
};
/* ---- helpers for placing vault items in the Orb designs (they run while drawing, so later-defined functions are fine) ---- */
const fibDir = (k, n) => { const y = 1 - 2 * (k + .5) / n, r = Math.sqrt(Math.max(0, 1 - y * y)), p = k * 2.39996; return [Math.cos(p) * r, y, Math.sin(p) * r]; };
const fibR = (n, r) => G3.fib(n).map(p => p.map(v => v * r));
const add3 = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], mul3 = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const mixC = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
// colour points by height (top colour -> bottom colour); an optional 4th value of a point is its own spin speed
const gradY = (pts, top, bottom, lo = -1, hi = 1) => pts.map(p => { const k = Math.min(1, Math.max(0, (p[1] - lo) / (hi - lo))); return [p[0], p[1], p[2], ...mixC(top, bottom, k), p[3]]; });
function capDir(c, k, cnt){ // k-th of cnt points clustered around the unit direction c (a project's region)
  const d = .05 + Math.sqrt((k + .5) / cnt) * Math.min(.95, .22 + cnt * .004), a = k * 2.39996;
  const u = G3.norm(Math.abs(c[1]) < .9 ? [c[2], 0, -c[0]] : [1, 0, 0]), v = [c[1] * u[2] - c[2] * u[1], c[2] * u[0] - c[0] * u[2], c[0] * u[1] - c[1] * u[0]];
  return G3.norm([0, 1, 2].map(i => c[i] * Math.cos(d) + (u[i] * Math.cos(a) + v[i] * Math.sin(a)) * Math.sin(d))); }
const projName = n => n.t === "project" ? n.label : n.proj || "?";
const pIndex = n => { const G = vgroups(), i = G.projs.indexOf(projName(n)); return i < 0 ? G.projs.length : i; };
const REC = {for: null};
function recRank(n){ // 0 = most recently edited file, 1 = oldest
  if (REC.for !== nodes) { REC.for = nodes; const f = nodes.filter(x => x.t === "file").sort((a, b) => (b.last || 0) - (a.last || 0)); REC.m = new Map(f.map((x, i) => [x, i / Math.max(1, f.length - 1)])); }
  return REC.m.get(n) ?? 1; }
const gaussAt = (seed, s) => { const r = rng(seed % 2147483646 + 1); return [G3.gauss(r) * s, G3.gauss(r) * s, G3.gauss(r) * s]; };
const tools = n => n.t === "skill" || n.t === "mod" || n.t === "memory";
const ORB_V = (bg, panel, panel2, line, line2, accent, accent2) => ({bg, panel, panel2, line, line2, accent, accent2});

// Moon System: every project is a moon (size = number of files), circling a central orb
const MOONC = [[140, 200, 255], [160, 255, 200], [255, 170, 220], [255, 220, 140], [190, 160, 255], [130, 240, 255], [255, 150, 120], [220, 255, 150]];
const MOON = {t: -1};
function moonsOf(t){ if (MOON.t === t && MOON.for === nodes) return MOON.list; MOON.t = t; MOON.for = nodes;
  const G = vgroups(), ps = G.projs.slice(0, 8), max = Math.max(1, ...ps.map(p => (G.byP[p] || []).length));
  return MOON.list = ps.map((p, i) => { const r = .82 + i * .13, a = t * .00005 / (1 + i * .35) + i * 2.4, c = G3.rot([Math.cos(a) * r, 0, Math.sin(a) * r], (i % 3 - 1) * .3, 0);
    return {p, i, c, rad: .07 + .13 * Math.sqrt((G.byP[p] || []).length / max)}; }); }
// Donut
const TOR = {R: .74, r: .3}, torPt = (u, v, r = TOR.r) => [(TOR.R + r * Math.cos(v)) * Math.cos(u), r * Math.sin(v), (TOR.R + r * Math.cos(v)) * Math.sin(u)];
// Pulsar: a tilted magnetic axis with two jets and dipole field loops
const PUL = {tilt: .45}, pulAxis = p => G3.rot(p, 0, PUL.tilt);
const pulLoop = (j, s) => { const ph = j / 10 * 6.283, th = .3 + s * (Math.PI - .6), r = 1.1 * Math.sin(th) ** 2; return pulAxis([r * Math.sin(th) * Math.cos(ph), r * Math.cos(th), r * Math.sin(th) * Math.sin(ph)]); };
// Seed: twisted strands of a lemon-shaped spindle
const seedRad = y => .62 * Math.pow(Math.max(0, 1 - Math.pow(Math.abs(y) / 1.25, 1.7)), .9), seedPt = (ph, y, k = 1) => { const r = seedRad(y) * k, a = ph + y * .9; return [Math.cos(a) * r, y, Math.sin(a) * r]; };
// Dice: a rounded cube
const superP = (dd, s = .78, n = 6) => { const q = Math.pow(Math.abs(dd[0]) ** n + Math.abs(dd[1]) ** n + Math.abs(dd[2]) ** n, 1 / n) || 1; return dd.map(v => v / q * s); };
const FACES = [[[1, 0, 0], [0, 1, 0], [0, 0, 1]], [[-1, 0, 0], [0, 1, 0], [0, 0, 1]], [[0, -1, 0], [1, 0, 0], [0, 0, 1]], [[0, 1, 0], [1, 0, 0], [0, 0, 1]], [[0, 0, 1], [1, 0, 0], [0, 1, 0]], [[0, 0, -1], [1, 0, 0], [0, 1, 0]]];

// Star Chart: a celestial globe; every project is a constellation whose stars are its files, joined by faint lines
const STAR = {for: null};
function starChart(){ // star positions per file + the lines of each constellation (rebuilt when the vault changes)
  if (STAR.for === nodes) return STAR; STAR.for = nodes; const G = vgroups(); STAR.pos = new Map(); STAR.lines = []; STAR.anchor = new Map();
  for (const p of G.projs) { const c = G3.dir(hash(p)), L = (G.byP[p] || []).slice().sort((a, b) => a.h - b.h); let prev = null;
    L.forEach((f, k) => { const s = mul3(capDir(c, k, L.length), 1.01); STAR.pos.set(f, s); if (prev && k % 7) STAR.lines.push([prev, s]); prev = s; });
    STAR.anchor.set(p, mul3(c, 1.16)); }
  return STAR; }
// Resonance: a sphere whose surface vibrates with slow standing waves; each project is a band ("track") riding the waves
const resR = (p, t) => 1 + .07 * Math.sin(5 * Math.atan2(p[2], p[0]) + t * .0006) * Math.sin(4 * Math.acos(Math.max(-1, Math.min(1, p[1]))) - t * .00045);
const RES = G3.fib(2200);
// Nautilus: a logarithmic spiral tube; newest files at the mouth, oldest deep inside
const NAU = {a: .055, b: .205, turns: 4 * Math.PI}, nauPt = (th, ph, k = 1) => { const r = NAU.a * Math.exp(NAU.b * th), tr = r * .42 * k, c = [Math.cos(th) * r, 0, Math.sin(th) * r];
  const out = [Math.cos(th), 0, Math.sin(th)]; return [c[0] + out[0] * Math.cos(ph) * tr, Math.sin(ph) * tr, c[2] + out[2] * Math.cos(ph) * tr]; };
// Yarn Ball: great-circle threads at different tilts; each project is one thread
const YARN = Array.from({length: 14}, (_, i) => ({tx: (i * 1.13) % 3.14, tz: (i * 2.07) % 3.14, c: [[255, 120, 120], [255, 190, 110], [255, 235, 140], [170, 230, 120], [110, 210, 200], [120, 170, 255], [190, 140, 255], [255, 140, 210]][i % 8]}));
const yarnPt = (i, a, k = 1) => G3.rot([Math.cos(a) * k, 0, Math.sin(a) * k], YARN[i].tx, YARN[i].tz);
// Bloom: petals around a golden centre; each project is a petal
const PET = 12, petDir = i => fibDir(i, PET), petPt = (i, s, w) => { const dd = petDir(i), u = G3.norm(Math.abs(dd[1]) < .9 ? [dd[2], 0, -dd[0]] : [1, 0, 0]), v = [dd[1] * u[2] - dd[2] * u[1], dd[2] * u[0] - dd[0] * u[2], dd[0] * u[1] - dd[1] * u[0]];
  const cup = Math.sin(Math.PI * s) * .18 * w; return add3(mul3(dd, .16 + s * .84 + Math.abs(w) * .05 * s), add3(mul3(u, cup), mul3(v, -Math.abs(w) * .06 * Math.sin(Math.PI * s)))); };

Object.assign(ORBS, {
  orb_moons: {name: "Moon System", desc: "A central orb with moons circling it. Every project is a moon sized by its file count, with its files on the moon's surface.",
    vars: ORB_V("#05060c", "#0b0d18", "#101422", "#1c2238", "#2a3352", "#ffb347", "#9fd8ff"), body: "radial-gradient(circle at 50% 45%,#141a30,#020308)",
    type: {file: "#9fd8ff", skill: "#ffd36e", mod: "#ff8a5c", memory: "#ffffff", project: "#ffb347"},
    build: () => ({shell: gradY(fibR(1000, .42), [255, 225, 160], [255, 120, 60], -.42, .42)}),
    dyn: t => moonsOf(t).flatMap(m => G3.fib(150).map(q => [...add3(m.c, mul3(q, m.rad)), ...MOONC[m.i % 8].map(v => v * (.75 + .25 * (1 - q[1]) / 2))])),
    glows: t => moonsOf(t).map(m => [...m.c, m.rad * 2.2, MOONC[m.i % 8]]),
    halo: [255, 150, 70], coreIn: [255, 210, 150], coreA: [255, 140, 60], coreB: [255, 250, 220], coreR: .7, link: "160,210,255", sessR: 2, L: {ring1: .5, ring2: .64, tilt2: .5},
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [255, 170, 90]}, {r: 1.15, tx: .5, dir: -2 / 3, c1: [255, 138, 92], c2: [200, 160, 255]}],
    pos: (n, t) => { const m = moonsOf(t).find(x => x.p === projName(n));
      if (n.t === "project") return m ? m.c : layerPos(n, t, ORBS.orb_moons.L);
      if (n.t === "file" && m) { const [k, cnt] = fileSlot(n); return add3(m.c, mul3(fibDir(k, cnt), m.rad * 1.06)); }
      return layerPos(n, t, ORBS.orb_moons.L); }},

  orb_torus: {name: "Donut", desc: "A glowing torus. Files wrap around the ring by project, skills circle inside the hole, mods on a ring that loops around the donut.",
    vars: ORB_V("#0a0410", "#130818", "#1a0c22", "#30163e", "#47205a", "#ff8ad0", "#ffe08a"), body: "radial-gradient(circle at 50% 45%,#2e0c34,#060108)",
    type: {file: "#ff8ad0", skill: "#7fe7ff", mod: "#ffe08a", memory: "#ffffff", project: "#c49bff"},
    build: () => { const pts = []; for (let i = 0; i < 100; i++) for (let j = 0; j < 20; j++) pts.push(torPt(i / 100 * 6.283, j / 20 * 6.283)); return {shell: gradY(pts, [255, 150, 210], [120, 70, 200], -.3, .3)}; },
    halo: [255, 120, 200], coreIn: [255, 200, 240], coreA: [200, 120, 255], coreB: [255, 240, 250], coreR: .5, link: "255,150,220", sessR: 1.55, L: {ring1: .34, ring2: 1.3, tilt2: 1.571},
    rings: [{r: .6, tx: 0, dir: 1, c1: [127, 231, 255], c2: [190, 160, 255]}, {r: 2.3, tx: 1.571, dir: -2 / 3, c1: [255, 224, 138], c2: [255, 160, 90]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t, ORBS.orb_torus.L); const [ps, pw] = pSlot(n);
      if (n.t === "project") return torPt(ps * 6.283, -1.571, TOR.r + .12);
      return torPt(ps * 6.283 + (n.u - .5) * pw * 6.283 * .85, n.v * 6.283, TOR.r * 1.06); }},

  orb_atom: {name: "Atom", desc: "A nucleus inside an electron cloud with three tilted orbits. Files float in the cloud, projects are the electrons, memories sit in the nucleus.",
    vars: ORB_V("#040509", "#0a0c14", "#0f121e", "#1c2236", "#2a3250", "#5fd3ff", "#ff7a5c"), body: "radial-gradient(circle at 50% 45%,#101a30,#020306)",
    type: {file: "#8fc8ff", skill: "#ffd36e", mod: "#c49bff", memory: "#ffffff", project: "#ff7a5c"},
    build: () => { const r = rng(77), out = [];
      for (const q of fibR(450, .16)) out.push([...q, 255, 120 + (q[1] + .16) * 300, 80, 3]);
      for (let i = 0; i < 1300; i++) { const p = [G3.gauss(r) * .55, G3.gauss(r) * .55, G3.gauss(r) * .55], d = Math.hypot(...p); out.push([...p, ...mixC([120, 190, 255], [60, 80, 180], Math.min(1, d)).map(v => v * .8), .5]); }
      for (let o = 0; o < 3; o++) for (let i = 0; i < 220; i++) { const a = i / 220 * 6.283; out.push([...G3.rot([Math.cos(a) * 1.05, 0, Math.sin(a) * .45], o * 1.05, o * .6), 95, 211, 255, 1]); }
      return {shell: out}; },
    halo: [90, 180, 255], coreIn: [255, 170, 120], coreA: [255, 120, 60], coreB: [255, 240, 200], coreR: .35, link: "120,200,255", sessR: 1.3, rings: [],
    pos: (n, t) => { const orbitPt = (o, a) => G3.rot([Math.cos(a) * 1.05, 0, Math.sin(a) * .45], o * 1.05, o * .6);
      if (n.t === "file") return inFrame(gaussAt(n.h, .5), rot * .5);
      if (n.t === "project") { const i = pIndex(n); return orbitPt(i % 3, t * .0004 * (1 + i * .2) + i * 2); }
      if (n.t === "memory") return inFrame(mul3(fibDir(n.gi, Math.max(1, n.gn)), .12), rot * 3);
      return orbitPt(n.t === "skill" ? 1 : 2, n.gi / Math.max(1, n.gn) * 6.283 + t * .00008); }},

  orb_dice: {name: "Dice", desc: "A rounded cube of light. Each project gets its own face with its files laid out on it; skills and mods circle on two rings, memories in the core.",
    vars: ORB_V("#06070a", "#0d0f14", "#13161e", "#232836", "#343b50", "#e8ecf6", "#7fd4ff"), body: "radial-gradient(circle at 50% 45%,#1a1f2c,#030405)",
    type: {file: "#e8ecf6", skill: "#ffd36e", mod: "#ff8a5c", memory: "#7fd4ff", project: "#ff6ec7"},
    build: () => ({shell: gradY(G3.fib(2200).map(p => superP(p)), [245, 248, 255], [110, 140, 200], -.78, .78)}),
    halo: [200, 215, 255], coreIn: [200, 230, 255], coreA: [127, 212, 255], coreB: [255, 255, 255], coreR: .6, link: "220,230,255", sessR: 1.3,
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [127, 212, 255]}, {r: 1.25, tx: .5, dir: -2 / 3, c1: [255, 138, 92], c2: [200, 160, 255]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t); const F = FACES[pIndex(n) % 6];
      if (n.t === "project") return mul3(F[0], .78 * 1.18);
      const [k, cnt] = fileSlot(n), g = Math.ceil(Math.sqrt(cnt)), u = ((k % g) + .5) / g * 1.5 - .75, v = (Math.floor(k / g) + .5) / g * 1.5 - .75;
      return mul3(superP(G3.norm(add3(F[0], add3(mul3(F[1], u), mul3(F[2], v))))), 1.04); }},

  orb_pulsar: {name: "Pulsar", desc: "A small star with two sweeping jets and magnetic field loops. Your most recent files ride the jets, the rest sit on the field loops.",
    vars: ORB_V("#04030a", "#0a0814", "#0f0c1e", "#1e1836", "#2c2450", "#7fe7ff", "#c49bff"), body: "radial-gradient(circle at 50% 45%,#160f30,#020106)",
    type: {file: "#c49bff", skill: "#ffd36e", mod: "#ff8a5c", memory: "#ffffff", project: "#7fe7ff"},
    build: () => { const out = gradY(fibR(700, .28), [255, 255, 255], [170, 220, 255], -.28, .28);
      for (let j = 0; j < 10; j++) for (let i = 0; i < 60; i++) out.push([...pulLoop(j, i / 59), 170, 120, 255]); return {shell: out}; },
    dyn: t => { const out = []; for (const sg of [1, -1]) for (let i = 0; i < 450; i++) { const s = (i / 450 + t * .0001) % 1, a = i * 2.39996, sp = .03 + s * .18;
        out.push([...pulAxis([Math.cos(a) * sp, sg * (.3 + s * 1.5), Math.sin(a) * sp]), ...mixC([255, 255, 255], [90, 200, 255], s).map(v => v * (1 - s * .6))]); } return out; },
    halo: [140, 200, 255], coreIn: [200, 240, 255], coreA: [127, 231, 255], coreB: [255, 255, 255], coreR: .5, link: "190,160,255", sessR: 1.45,
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [127, 231, 255]}, {r: 1.25, tx: .5, dir: -2 / 3, c1: [255, 138, 92], c2: [196, 155, 255]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t);
      if (n.t === "project") return mul3(pulLoop((pIndex(n) * 3) % 10, .5), 1.05);
      const rr = recRank(n); if (rr < .08) { const s = rr / .08, a = n.h % 628 / 100; return pulAxis([Math.cos(a) * .1, (n.h % 2 ? 1 : -1) * (.35 + s * 1.3), Math.sin(a) * .1]); }
      const [k] = fileSlot(n); return mul3(pulLoop((pIndex(n) * 3 + k) % 10, (k * .618) % 1), 1.02); }},

  orb_seed: {name: "Seed", desc: "A twisted, lemon-shaped seed of light. Each project grows along its own strand with its files on it; skills and mods ring the middle.",
    vars: ORB_V("#050803", "#0b1208", "#10190b", "#1e3014", "#2c461d", "#b8ff6a", "#ffd36e"), body: "radial-gradient(circle at 50% 45%,#162a0c,#020401)",
    type: {file: "#b8ff6a", skill: "#ffd36e", mod: "#ff9a5c", memory: "#ffffff", project: "#7fe7ff"},
    build: () => { const pts = []; for (let s = 0; s < 26; s++) for (let i = 0; i < 80; i++) pts.push(seedPt(s / 26 * 6.283, -1.25 + i / 79 * 2.5)); return {shell: gradY(pts, [230, 255, 140], [80, 160, 60], -1.25, 1.25)}; },
    halo: [150, 230, 90], coreIn: [230, 255, 180], coreA: [180, 255, 120], coreB: [255, 255, 230], coreR: .6, link: "190,255,120", sessR: 1.35,
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [184, 255, 106]}, {r: 1.25, tx: .5, dir: -2 / 3, c1: [255, 154, 92], c2: [127, 231, 255]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t); const [ps] = pSlot(n);
      if (n.t === "project") return seedPt(ps * 6.283, 0, 1.18);
      const [k, cnt] = fileSlot(n); return seedPt(ps * 6.283 + ((k % 3) - 1) * .07, -1.12 + (k + .5) / cnt * 2.24, 1.05); }},


  orb_stars: {name: "Star Chart", desc: "A celestial globe with a faint star-chart grid: every project is a constellation, its files are the stars joined by thin lines; skills and mods orbit, memories in the core.",
    vars: ORB_V("#03040a", "#080b16", "#0c1020", "#161e38", "#222c52", "#ffe9a8", "#8fb8ff"), body: "radial-gradient(circle at 50% 45%,#0e1636,#010207)",
    type: {file: "#fff4d6", skill: "#ffd36e", mod: "#ff8a5c", memory: "#8fb8ff", project: "#ffe9a8"}, perVault: true,
    build: () => { const out = [], grid = [60, 80, 120];
      for (let la = -60; la <= 60; la += 30) { const L = la * Math.PI / 180; for (let i = 0; i < 120; i++) { const a = i / 120 * 6.283; out.push([Math.cos(L) * Math.cos(a), Math.sin(L), Math.cos(L) * Math.sin(a), ...grid]); } }
      for (let lo = 0; lo < 180; lo += 30) { const a = lo * Math.PI / 180; for (let i = 0; i < 100; i++) { const L = i / 100 * 6.283; out.push([Math.cos(L) * Math.cos(a), Math.sin(L), Math.cos(L) * Math.sin(a), ...grid]); } }
      const r = rng(5); for (let i = 0; i < 500; i++) { const q = G3.dir(Math.floor(r() * 1e9)); out.push([...q, ...mixC([255, 255, 255], [150, 180, 255], r())]); }   // background stars
      for (const [a, b] of starChart().lines) for (let i = 1; i < 10; i++) out.push([...G3.norm(G3.lerp(a, b, i / 10)).map(v => v * 1.01), 170, 190, 255]);  // constellation lines
      return {shell: out}; },
    halo: [120, 150, 255], coreIn: [200, 210, 255], coreA: [140, 160, 255], coreB: [255, 255, 255], coreR: .3, link: "255,233,168", sessR: 1.35,
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [143, 184, 255]}, {r: 1.25, tx: .5, dir: -2 / 3, c1: [255, 138, 92], c2: [255, 233, 168]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t); const S2 = starChart();
      if (n.t === "project") return S2.anchor.get(n.label) || mul3(G3.dir(hash(n.label)), 1.16);
      return S2.pos.get(n) || mul3(G3.dir(n.h), 1.01); }},

  orb_sound: {name: "Resonance", desc: "A sphere whose surface vibrates with slow standing waves, like a speaker cone: every project is a track, a band around the sphere with its files riding the waves.",
    vars: ORB_V("#03060a", "#081016", "#0c1720", "#162a38", "#203e52", "#4dc3ff", "#ff6ec7"), body: "radial-gradient(circle at 50% 45%,#0c2236,#010306)",
    type: {file: "#4dc3ff", skill: "#ffd36e", mod: "#ff8a5c", memory: "#ffffff", project: "#ff6ec7"},
    build: () => ({shell: []}),
    dyn: t => RES.map(p => { const r = resR(p, t), k = Math.min(1, Math.max(0, (r - .93) / .14)); return [...mul3(p, r), ...mixC([40, 90, 200], [190, 240, 255], k)]; }),
    halo: [77, 195, 255], coreIn: [200, 230, 255], coreA: [100, 180, 255], coreB: [255, 255, 255], coreR: .5, link: "120,210,255", sessR: 1.35,
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [77, 195, 255]}, {r: 1.25, tx: .5, dir: -2 / 3, c1: [255, 138, 92], c2: [255, 110, 199]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t); const G = vgroups(), np = Math.max(1, G.projs.length), i = pIndex(n) % np, lat = -.75 + (i + .5) / np * 1.5;
      const a = n.t === "project" ? 0 : (() => { const [k, cnt] = fileSlot(n); return (k + .5) / cnt * 6.283 + (k % 2) * .05; })(), lt = n.t === "project" ? lat : lat + (((n.h % 7) - 3) * .025);
      const p = [Math.cos(a) * Math.cos(lt), Math.sin(lt), Math.sin(a) * Math.cos(lt)]; return mul3(p, resR(p, t) * (n.t === "project" ? 1.12 : 1.02)); }},

  orb_nautilus: {name: "Nautilus", desc: "A spiral shell of pearl light: the newest files sit at the open mouth, older ones deeper in the spiral; skills and mods circle above it.",
    vars: ORB_V("#0a0605", "#140c0a", "#1c120e", "#36221a", "#503226", "#ffb38a", "#fff1e0"), body: "radial-gradient(circle at 50% 45%,#2a1810,#050201)",
    type: {file: "#ffb38a", skill: "#7fd4ff", mod: "#c49bff", memory: "#ffffff", project: "#fff1e0"},
    build: () => { const pts = []; for (let i = 0; i < 160; i++) for (let j = 0; j < 14; j++) pts.push(nauPt(i / 159 * NAU.turns, j / 14 * 6.283));
      return {shell: pts.map(p => { const r = Math.hypot(p[0], p[2]); return [...p, ...mixC([255, 245, 235], [235, 120, 90], Math.min(1, r / .8))]; })}; },
    halo: [255, 160, 120], coreIn: [255, 230, 210], coreA: [255, 170, 130], coreB: [255, 250, 240], coreR: .3, link: "255,190,150", sessR: 1.2, L: {ring1: .9, ring2: 1.0, tilt2: .9},
    rings: [{r: 1.6, tx: 0, dir: 1, c1: [127, 212, 255], c2: [255, 179, 138]}, {r: 1.8, tx: .9, dir: -2 / 3, c1: [196, 155, 255], c2: [255, 241, 224]}],
    pos: (n, t) => { if (n.t === "skill" || n.t === "mod") return layerPos(n, t, ORBS.orb_nautilus.L);
      if (n.t === "memory") return nauPt(.4 + n.gi * .25, n.gi * 2.1, .5);
      if (n.t === "project") { const i = pIndex(n); return [Math.cos(i * 2.39996) * .3, -.35, Math.sin(i * 2.39996) * .3]; }
      return nauPt(NAU.turns * (1 - recRank(n) * .9), (n.h % 628) / 100, 1.08); }},

  orb_yarn: {name: "Yarn Ball", desc: "A ball wound from coloured threads: every project is one thread with its files strung along it; skills and mods on two rings, memories in the core.",
    vars: ORB_V("#08050a", "#100b14", "#16101c", "#2a2034", "#3c2e4c", "#ff9a8a", "#9fe0ff"), body: "radial-gradient(circle at 50% 45%,#22142c,#040206)",
    type: {file: "#fff1d6", skill: "#ffd36e", mod: "#ff8a5c", memory: "#ffffff", project: "#ff6ec7"},
    build: () => ({shell: YARN.flatMap((y, i) => Array.from({length: 160}, (_, k) => [...yarnPt(i, k / 160 * 6.283), ...y.c.map(v => v * (.75 + .25 * Math.sin(k / 8)))]))}),
    halo: [255, 160, 180], coreIn: [255, 220, 230], coreA: [255, 160, 200], coreB: [255, 250, 250], coreR: .5, link: "255,200,180", sessR: 1.3,
    rings: [{r: .9, tx: 0, dir: 1, c1: [255, 211, 110], c2: [255, 160, 200]}, {r: 1.25, tx: .5, dir: -2 / 3, c1: [255, 138, 92], c2: [159, 224, 255]}],
    pos: (n, t) => { if (tools(n)) return layerPos(n, t); const i = pIndex(n) % YARN.length;
      if (n.t === "project") return yarnPt(i, 0, 1.1);
      const [k, cnt] = fileSlot(n); return yarnPt(i, .15 + (k + .5) / cnt * 6, 1.04); }},

  orb_bloom: {name: "Bloom", desc: "A round flower of petals around a golden centre: every project is a petal with its files on it; skills and mods sit in the pollen, memories in the heart.",
    vars: ORB_V("#0a0408", "#140a10", "#1c0e16", "#36182a", "#50223e", "#ff8ac8", "#ffd36e"), body: "radial-gradient(circle at 50% 45%,#2e0c22,#050104)",
    type: {file: "#ffd0ea", skill: "#ffd36e", mod: "#ff9a5c", memory: "#ffffff", project: "#ff6ec7"},
    build: () => { const out = []; for (let i = 0; i < PET; i++) for (let a = 0; a < 16; a++) for (let b = 0; b < 9; b++) { const s = a / 15, w = b / 4 - 1;
        out.push([...petPt(i, s, w), ...mixC([255, 240, 250], [255, 110, 190], s).map(v => v * (.8 + .2 * (1 - Math.abs(w))))]); }
      for (const q of fibR(300, .15)) out.push([...q, 255, 210, 100]); return {shell: out}; },
    halo: [255, 120, 190], coreIn: [255, 220, 140], coreA: [255, 180, 80], coreB: [255, 250, 220], coreR: .4, link: "255,170,220", sessR: 1.3, rings: [],
    pos: (n, t) => { if (n.t === "memory") return mul3(fibDir(n.gi, Math.max(1, n.gn)), .06);
      if (n.t === "skill" || n.t === "mod") { const dd = fibDir(n.gi, Math.max(1, n.gn) * 2 + 1); return mul3([dd[0], Math.abs(dd[1]) * (n.t === "skill" ? -1 : 1), dd[2]], .17); }
      const i = pIndex(n) % PET; if (n.t === "project") return petPt(i, 1.02, 0);
      const [k, cnt] = fileSlot(n); return mul3(petPt(i, .3 + .65 * (k + .5) / cnt, ((k * 7) % 5 - 2) / 2.5), 1.03); }}
});
for (const k of Object.keys(ORBS)) if (k !== "sphere") ORBS[k].about = ORBS[k].desc + " Hover an orb to see what it is; zoom in to fly inside.";
for (const [k, o] of Object.entries(ORBS)) DESIGNS[k] = {name: o.name, desc: o.desc, type: o.type, vars: o.vars, body: o.body, about: o.about, group: "orb",
  kc: o.vars ? {...baseKC, edit: o.vars.accent, done: o.vars.accent2, artifact: o.vars.accent} : {...baseKC}}; // the Vault Sphere has no vars: it keeps the base colours
/* Ember Sphere: the Vault Sphere's look, built for the 3D Space engine (layered items, Space zoom flight, Space morphs) */
Object.assign(CLOUD, {ember: {name: "Ember Sphere", desc: "The Vault Sphere's ember shell rebuilt for 3D Space: files spread over the shell, skills and mods in orbit, memories inside.",
  tilt: -.32, scale: .3, spin: .3,
  vars: {bg: "#0a0a0b", panel: "#111114", panel2: "#16161a", line: "#232327", line2: "#303036", accent: "#ff5a2c", accent2: "#ffd2b8"},
  body: "radial-gradient(circle at 50% 45%,rgba(255,90,44,.08),transparent 60%),#0a0a0b",
  type: {file: "#ff5a2c", skill: "#4aa3ff", mod: "#ffc93c", memory: "#3ccf8e", project: "#ecebe8"},
  about: "The Vault Sphere's ember shell in the 3D Space engine. Files (orange) and projects (white) are spread evenly over the shell like in the Vault Sphere, skills (blue) and mods (yellow) orbit on two tilted paths, memories (green) glow inside. Sessions circle outside.",
  camNear: .3, lensNear: 1.4, phases: ["Orbit", "Approach", "Through the shell", "The core"],
  decor: () => G3.fib(2200).map(p => { const k = (1 - p[1]) / 2; return [...p, `rgb(${230 - k * 10 | 0},${225 - k * 150 | 0},${220 - k * 190 | 0})`, .9]; }),
  dyn: t => Array.from({length: 90}, (_, i) => { const a = i / 90 * 6.283 + t * .00012; return [...G3.rot([Math.cos(a) * .6, 0, Math.sin(a) * .6], .6, 0), i % 2 ? "#4aa3ff" : "#ff8a4c", 1.2]; }),
  core: (c, x, y, s) => { glowAt(c, x, y, s * .45, "rgba(255,200,160,.35)"); glowAt(c, x, y, s * .14, "rgba(255,255,255,.9)"); },
  pos: (n, t) => { // spread evenly over the shell like the Vault Sphere: each item has its own slot (n.i) on a 2400-point sphere
    if (n.t === "file") return mul3(fibDir(n.i, 2400), 1.02);
    if (n.t === "project") return mul3(fibDir(n.i, 2400), 1.12);
    if (n.t === "memory") return mul3(fibDir(n.gi, Math.max(1, n.gn)), .3);
    return orbit(n.t === "skill" ? 1.35 : 1.5, n.gi / Math.max(1, n.gn) * 6.283 + t * (n.t === "skill" ? .00005 : -.00004), n.t === "skill" ? .5 : -.7); },
  sess: (i, n, st, t) => orbit(1.75 + i * .08, t * (st === "working" ? .0005 : .0001) + i * 2, .3 + i * .25),
  zoomFx: (e, t, v) => { vignette("rgba(40,10,0,A)", e * .5); flow("ember", e, t, {ox: v.ox, oy: v.oy, cols: ["#ff8a4c", "#ffd2b8", "#ff5a2c"], size: 1.3, alpha: .7}); }}});
DESIGNS.ember = {...CLOUD.ember, kc: {...baseKC, edit: "#ff5a2c", done: "#ffd2b8", artifact: "#ff8a4c"}};

let CLOUDY = THEME in CLOUD, VARD = CLOUD[THEME] || ORBS[THEME]?.vars && ORBS[THEME];
if (VARD) { for (const [k, v] of Object.entries(VARD.vars)) document.documentElement.style.setProperty("--" + k, v); document.body.style.background = VARD.body; }
function glowAt(c, x, y, r, col){ const g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, col); g.addColorStop(1, "rgba(0,0,0,0)"); c.fillStyle = g; c.fillRect(x - r, y - r, r * 2, r * 2); }
function projDirs(){ const o = {}; for (const n of nodes) if (n.t === "project") o[n.label] = 1; return o; }

const TYPE_LABEL = {file:"Files", skill:"Skills", mod:"Mods", memory:"Memory", project:"Projects"};
let TYPE = Object.fromEntries(Object.entries(DESIGNS[THEME].type).map(([k, c]) => [k, [TYPE_LABEL[k], c]]));
let KC = DESIGNS[THEME].kc;
// every CSS colour a design may set; cleared before the next design sets its own
const VAR_NAMES = [...new Set(Object.values(CLOUD).flatMap(d => Object.keys(d.vars)))];
/* switch the design live, without reloading the page (Orb, 3D Space + Matrix designs) */
function applyTheme(k){
  if (!(k in ORBS || k in CLOUD) || k === THEME) return;
  THEME = k; CLOUDY = k in CLOUD; VARD = CLOUD[k] || (ORBS[k]?.vars ? ORBS[k] : null);
  const root = document.documentElement; root.dataset.theme = k; if (VARD) root.dataset.cloud = "1"; else delete root.dataset.cloud;
  for (const v of VAR_NAMES) root.style.removeProperty("--" + v); document.body.style.background = "";
  if (VARD) { for (const [n, v] of Object.entries(VARD.vars)) root.style.setProperty("--" + n, v); document.body.style.background = VARD.body; }
  TYPE = Object.fromEntries(Object.entries(DESIGNS[k].type).map(([t, c]) => [t, [TYPE_LABEL[t], c]])); KC = DESIGNS[k].kc;
  try { SCHEME = SCHEMES[localStorage.getItem(schemeKey(k))] ? localStorage.getItem(schemeKey(k)) : null; localStorage.setItem("isaya-theme", k); } catch { SCHEME = null; }
  $("tColor").style.display = schemeOK(k) ? "" : "none"; toggleColorPop(false);
  resize(); renderAll(); publishDesign();
}

/* line icons for the ring (24x24 paths) */
const IC = {
  prompt:'<path d="M4 5h16v11H9l-5 4z"/>', edit:'<path d="M4 20h4L19 9l-4-4L4 16z"/>', read:'<path d="M3 5h7a3 3 0 013 3v12a2 2 0 00-2-2H3zM21 5h-7a3 3 0 00-3 3"/>',
  run:'<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>', search:'<circle cx="11" cy="11" r="7"/><path d="M21 21l-5-5"/>',
  web:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 010 18M12 3a14 14 0 000 18"/>',
  agent:'<rect x="5" y="8" width="14" height="11" rx="2"/><path d="M12 4v4M9 13h.01M15 13h.01"/>', browser:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
  artifact:'<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5"/>', plan:'<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  skill:'<path d="M12 2l3 6 6 1-4.5 4.5 1 6.5L12 17l-5.5 3 1-6.5L3 9l6-1z"/>', tool:'<path d="M14 7l3-3 3 3-3 3M4 20l9-9"/>',
  wait:'<path d="M7 11V6a2 2 0 014 0v5M11 10V4a2 2 0 014 0v7M15 10V6a2 2 0 014 0v8a6 6 0 01-12 0v-3"/>', fail:'<path d="M12 3l9 16H3zM12 10v4M12 17v.01"/>',
  done:'<path d="M4 21V4h12l-2 4 2 4H4"/>',
};
const RING = ["prompt","plan","read","search","edit","run","web","browser","agent","skill","artifact","tool","wait","fail","done"];
const RING_LABEL = {prompt:"Your prompts",plan:"Plans",read:"Files read",search:"Searches",edit:"Files written",run:"Commands",web:"Web",
  browser:"Browser",agent:"Helper agents",skill:"Skills used",artifact:"Artifacts",tool:"Other tools",wait:"Needs you",fail:"Errors",done:"Tasks finished"};

const IDLE_KINDS = new Set(["start", "stop", "done"]); // the session's last event of this kind means no turn is running
function session(e){ if (!S[e.session]) topicCache.clear(); return S[e.session] ??= {id:e.session, cwd:e.cwd, last:e.ts, kind:"start", now:"", plan:[], recaps:[], count:0}; }
function applyPlan(s, e){
  if (e.plan) { s.plan = e.plan.map(p => ({...p})); return; }
  const p = s.plan;
  if (e.advance) { const i = p.findIndex(x => x.s === "in_progress"); if (i >= 0) p[i].s = "completed";
    const j = p.findIndex(x => x.s === "pending"); if (j >= 0) p[j].s = "in_progress"; }
  (e.done || []).forEach(n => p[n-1] && (p[n-1].s = "completed"));
  if (e.start && p[e.start-1]) p[e.start-1].s = "in_progress";
}
function ingest(e){
  const s = session(e);
  // a session start (opening a finished session resumes it) or a helper's event after the turn ended is not work:
  // an idle session (turn over, or silent for 2 min before this event) stays idle, keeps its time, state and last line
  const quiet = (e.kind === "start" || e.sub) && (IDLE_KINDS.has(s.kind) || e.ts - s.last > 120);
  if (s.old && !quiet) { s.old = false; topicCache.clear(); } // an old session from the all-time list came back to life
  s.cwd = e.cwd || s.cwd; s.count++;
  if (!quiet) { s.last = e.ts; s.kind = e.kind; }
  kindCount[e.kind] = (kindCount[e.kind] || 0) + 1;
  if (!quiet && !["stop","plan"].includes(e.kind)) s.now = e.summary;
  if (e.kind === "plan") applyPlan(s, e);
  if (e.kind === "done") { s.recaps.unshift(e); s.plan.forEach(p => p.s = "completed"); if (!firstLoad) celebrate(e); }
  if (e.preview) previews.set(e.preview, e);
  if (!firstLoad) { flashRing(e.kind); orbEvent(e); if (e.kind === "wait") needsYou(e); }
}
function status(s){
  const age = Date.now()/1000 - s.last;
  if (s.kind === "wait") return "waiting";
  if (IDLE_KINDS.has(s.kind) || age > 120) return "idle";
  return "working";
}

