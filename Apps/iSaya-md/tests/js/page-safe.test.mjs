// The two DOMPurify nets, on a real DOM from jsdom (a dev package: without node_modules these skip, and the app needs none of it).
import assert from "node:assert/strict";
import {test} from "node:test";

import {toHTML} from "../../static/js/markdown.js";
import {pageContext} from "../../static/js/page-links.js";
import {makeSafe} from "../../static/js/page-safe.js";

let window;
try {
  window = new (await import("jsdom")).JSDOM("<!doctype html><body>").window;
} catch { /* the tests below say skip */ }
const skip = window ? false : "jsdom is not installed";

const row = {path: "D:\\work\\proj\\a.md", root: "D:\\work\\proj", links: [{kind: "md", target: "b.md", status: "ok", to: "f00d", candidates: []}]};

// opts.remote: the reader clicked Load remote images for this file (decision 0020). box.held: how many remote images the ctx held back.
function shown(text, opts = {}) {
  const safe = makeSafe(window);
  const ctx = pageContext(row, opts);
  ctx.sanitize = html => safe.raw(html, ctx);
  const box = window.document.createElement("div");
  box.innerHTML = safe.final(toHTML(text, ctx), opts);
  box.held = ctx.held();
  return box;
}
const allowed = {remote: true};

const BANNED = "script,style,svg,math,form,input,iframe,object,embed,base,meta,link,textarea,select,button,noscript,template,video,audio";
const ALLOWED_ATTRS = /^(href|src|alt|title|align|width|height|clear|class|target|rel|start|role|loading|decoding|aria-(checked|disabled|label)|data-(block|from|to|line|slug|jump|file|heading|cand|lang))$/;

function check(box, label) {
  assert.equal(box.querySelector(BANNED), null, `${label}: ${box.innerHTML}`);
  for (const el of box.querySelectorAll("*")) {
    for (const {name} of el.attributes) assert.match(name, ALLOWED_ATTRS, `${label}: ${el.outerHTML}`);
    const href = el.getAttribute("href");
    if (href !== null) assert.match(href, /^(https?:|mailto:|#$)/i, `${label}: ${el.outerHTML}`);
    const src = el.getAttribute("src");
    if (src !== null) assert.match(src, /^(\/api\/asset\?path=|https:\/\/)/, `${label}: ${el.outerHTML}`);
    if (src?.startsWith("https://")) {
      assert.doesNotMatch(src, /^https:\/\/(127\.|localhost|\[)/, `${label}: ${el.outerHTML}`);
      assert.deepEqual([el.getAttribute("loading"), el.getAttribute("decoding")], ["lazy", "async"], `${label}: ${el.outerHTML}`);
    }
    if (el.getAttribute("target")) assert.equal(el.rel, "noopener noreferrer", label);
  }
}

const ATTACKS = [
  "<script>window.__pwned=1</script>", "<ScRiPt src=x></sCrIpT>", "<img src=x onerror=window.__pwned=1>", "<svg onload=window.__pwned=1></svg>", "<svg><script>x</script></svg>",
  "<math><mi><style><img src=x onerror=x></style></mi></math>", '<a href="javascript:alert(1)">x</a>', '<a href="JaVaScRiPt:alert(1)">x</a>', '<a href=" java&#10;script:alert(1)">x</a>',
  '<a href="data:text/html,<script>x</script>">x</a>', '<a href="vbscript:x">x</a>', '<a href="file:///c:/x">x</a>', "<iframe src=javascript:alert(1)></iframe>", "<iframe srcdoc='<script>x</script>'></iframe>",
  "<form action=x><input name=a><button>b</button></form>", "<style>*{display:none}</style>", "<base href=https://evil.test/>", "<meta http-equiv=refresh content='0;url=https://evil.test'>",
  "<link rel=stylesheet href=https://evil.test/a.css>", "<object data=x></object>", "<embed src=x>", "<div style=position:fixed onclick=x id=a class=blk data-file=f00d>y</div>", "<details open ontoggle=x>y</details>",
  '<img src="data:image/svg+xml,<svg onload=x>">', "<img src=https://evil.test/track.png>", "<noscript><p title=\"</noscript><img src=x onerror=x>\">", "<select><template><img src=x onerror=x></template></select>",
  "<table><td background=x onclick=x>a</td></table>", "<p title='<img src=x onerror=x>'>a</p>", "<!--<img src=x onerror=x>--><img src=x onerror=x>", "<![CDATA[<img src=x onerror=x>]]>", "<?xml <img src=x onerror=x>?>",
  "<img src=https://evil.test/a.png onerror=window.__pwned=1>", "<img src=https://evil.test/a.png onload=window.__pwned=1 style=position:fixed>", "<img srcset='https://evil.test/a.png 1x'>",
  "<img src=https://evil.test/a.png srcset='http://127.0.0.1:9/a.png 2x' loading=eager decoding=sync>", "<img src=javascript:alert(1)>", "<img src=JaVaScRiPt:alert(1) onerror=x>", "<img src=http://127.0.0.1:9/a.png>",
  "<img src=https://127.0.0.1:9/a.png>", "<img src=https://localhost/a.png>", "<img src=//evil.test/a.png>", "<img src='data:image/png;base64,AAAA'>", "<picture><source srcset=https://evil.test/a.png><img src=https://evil.test/b.png></picture>",
  "![a](http://127.0.0.1:9/a.png)", "![a](https://localhost/a.png)", "![a](javascript:alert(1))", "![a](data:image/png;base64,AAAA)",
];

test("hostile HTML leaves nothing behind, wherever it stands", {skip}, () => {
  for (const attack of ATTACKS) {
    for (const text of [attack, `text ${attack} text`, `| a |\n|---|\n| ${attack} |`, `> ${attack}`, `- ${attack}`, `# ${attack}`, `[${attack}](#x)`, `<div>${attack}</div>`, `> [!NOTE] ${attack}`]) {
      check(shown(text), text);
    }
  }
});

test("hostile HTML in code stays visible as text", {skip}, () => {
  for (const attack of ATTACKS) {
    check(shown(`\`\`\`\n${attack}\n\`\`\``), attack);
    assert.equal(shown(`\`\`\`\n${attack}\n\`\`\``).querySelector("code").textContent, attack);
  }
  assert.equal(shown("`<img src=x onerror=x>`").querySelector("code").textContent, "<img src=x onerror=x>");
});

test("a file cannot use the renderer's classes or data- attributes", {skip}, () => {
  const box = shown('<div class="wl" data-file="f00d" data-cand="a" id="pageBody" name="x">y</div>\n\n<a class="wl" data-file="f00d" href="https://a.b">z</a>');
  assert.equal(box.querySelector("[id],[name],[data-file],[data-cand]"), null);
  assert.equal(box.querySelector(".wl"), null);
});

test("a task box keeps its place through the net; a file cannot make one in raw HTML", {skip}, () => {
  const box = shown('- [ ] real\n\n<div><span class="chk" role="checkbox" data-task="2">x</span></div>\n');
  assert.deepEqual([...box.querySelectorAll("[data-task], .chk")].map(el => [el.className, el.dataset.task]), [["chk", "2"]]);
});

test("a mention passes both nets; a file cannot make one in raw HTML", {skip}, () => {
  const safe = makeSafe(window);
  const ctx = pageContext({...row, mentions: [{target: "b.md", line: 1, to: "beef"}]});
  ctx.sanitize = html => safe.raw(html, ctx);
  const box = window.document.createElement("div");
  box.innerHTML = safe.final(toHTML('`b.md`\n\n<div><code class="lp" data-file="f00d">x.md</code></div>\n\n<span class="lp" data-file="f00d">y</span>', ctx));
  const found = [...box.querySelectorAll(".lp, [data-file]")];
  assert.equal(found.length, 1, box.innerHTML);
  assert.equal(found[0].outerHTML, '<code class="lp" data-file="beef">b.md</code>');
  check(box, "mention");
});

test("the second net drops what the first let through", {skip}, () => {
  const safe = makeSafe(window);
  assert.equal(safe.final('<p class="evil blk" onclick="x" data-evil="1" style="x">a</p>'), '<p class="blk">a</p>');
  assert.equal(safe.final('<a href="javascript:x">a</a>'), "<a>a</a>");
  assert.equal(safe.final('<a href="https://a.b" target="_blank" rel="opener">a</a>'), '<a href="https://a.b" target="_blank" rel="noopener noreferrer">a</a>');
  assert.equal(safe.final('<img src="data:image/png;base64,AAAA"><img src="http://a.b/c.png"><img src="//a.b/c.png"><img src="/api/file?path=x"><img src="c.png"><img>x'), "x");
  assert.equal(safe.final("<script>x</script><input><form></form>"), "");
});

test("the final net keeps this server's assets, and remote https images only once allowed", {skip}, () => {
  const safe = makeSafe(window);
  assert.equal(safe.final('<img src="/api/asset?path=a.png" alt="x">'), '<img src="/api/asset?path=a.png" alt="x">');
  assert.equal(safe.final('<img src="https://a.b/c.png" alt="x">x'), "x");
  assert.equal(safe.final('<img src="https://a.b/c.png" alt="x">x', {remote: "yes"}), "x", "only true allows");
  assert.equal(safe.final('<img src="https://a.b/c.png" alt="x" loading="lazy" decoding="async">', allowed), '<img src="https://a.b/c.png" alt="x" loading="lazy" decoding="async">');
  assert.equal(safe.final('<img src="https://a.b/c.png" alt="x">x'), "x", "the allowance does not stay for the next call");
  assert.equal(safe.final('<img src="https://127.0.0.1/c.png"><img src="https://localhost/c.png"><img src="https://[::1]/c.png"><img src="https://printer.local/c.png">x', allowed), "x");
  assert.equal(safe.final('<img src="https://a.b/c.png" srcset="https://a.b/d.png 2x" onerror="x">', allowed), '<img src="https://a.b/c.png">');
});

test("a remote image waits for the click: a placeholder with its host as plain text, and nothing loads", {skip}, () => {
  for (const text of ["![Build](https://shields.test/x.svg)", '<img src="https://shields.test/x.svg" alt="Build">', 'a <img src="https://shields.test/x.svg" alt="Build"> b']) {
    const box = shown(text);
    assert.equal(box.querySelector("img"), null, text);
    assert.equal(box.querySelector(".imgoff").textContent, "Build shields.test", text);
    assert.equal(box.querySelector(".imgoff a"), null, text);
    assert.equal(box.held, 1, text);
  }
  assert.equal(shown("![a](https://a.test/1.png) ![b](https://a.test/1.png) ![c](https://b.test/2.png)").held, 2, "one address counts once");
  assert.equal(shown("![a](https://printer.local/1.png) ![b](http://a.test/1.png) ![c](p.png)").held, 0, "what never loads is not held");
  assert.equal(shown("![Build](https://shields.test/x.svg)", allowed).held, 0);
});

test("a held badge inside a link stays one link, with no link inside it", {skip}, () => {
  for (const text of ["[![CI](https://shields.test/x.svg)](https://a.test/)", '<a href="https://a.test/"><img src="https://shields.test/x.svg" alt="CI"></a>']) {
    const box = shown(text);
    assert.equal(box.querySelectorAll("a").length, 1, `${text}: ${box.innerHTML}`);
    const a = box.querySelector("a");
    assert.equal(a.getAttribute("href"), "https://a.test/", text);
    assert.equal(a.querySelector(".imgoff").textContent, "CI shields.test", text);
  }
});

test("once allowed, a remote https image loads from Markdown and from raw HTML, with the renderer's own attributes", {skip}, () => {
  for (const text of ["![Build](https://shields.test/x.svg)", '<img src="https://shields.test/x.svg" alt="Build">', 'a <img src="https://shields.test/x.svg" alt="Build"> b']) {
    const img = shown(text, allowed).querySelector("img");
    assert.deepEqual([img.getAttribute("src"), img.alt, img.getAttribute("loading"), img.getAttribute("decoding")], ["https://shields.test/x.svg", "Build", "lazy", "async"], text);
  }
  const local = shown("![a](p.png)").querySelector("img");
  assert.equal(local.hasAttribute("loading") || local.hasAttribute("decoding"), false);
});

test("once allowed, a badge inside a link stays a link around a loaded image", {skip}, () => {
  for (const text of ["[![CI](https://shields.test/x.svg)](https://a.test/)", '<a href="https://a.test/"><img src="https://shields.test/x.svg" alt="CI"></a>']) {
    const a = shown(text, allowed).querySelector("a");
    assert.deepEqual([a.getAttribute("href"), a.target, a.rel], ["https://a.test/", "_blank", "noopener noreferrer"], text);
    const img = a.querySelector("img");
    assert.deepEqual([img.getAttribute("src"), img.getAttribute("loading"), img.getAttribute("decoding")], ["https://shields.test/x.svg", "lazy", "async"], text);
  }
});

test("a hostile remote image keeps no handler and no second address", {skip}, () => {
  for (const text of ['<img src=https://x.test/a.png onerror=alert(1)>', '<img src=https://x.test/a.png onerror="window.__pwned=1" onload="x" srcset="https://y.test/b.png 2x" style=x loading=eager decoding=sync>']) {
    const img = shown(text, allowed).querySelector("img");
    assert.deepEqual(img.getAttributeNames().sort(), ["decoding", "loading", "src"], text);
    assert.deepEqual([img.getAttribute("loading"), img.getAttribute("decoding")], ["lazy", "async"], text);
  }
});

test("what is still refused shows its placeholder and loads nothing", {skip}, () => {
  for (const [text, words] of [["![a](http://a.test/c.png)", "a a.test"], ['<img src="http://a.test/c.png" alt="a">', "a a.test"], ["![a](//a.test/c.png)", "a a.test"], ["![a](https://127.0.0.1:9/c.png)", "a 127.0.0.1:9"],
    ['<img src="https://localhost/c.png" alt="a">', "a localhost"], ['<img src="data:image/png;base64,AAAA" alt="a">', "a"], ['<img srcset="https://a.test/c.png 1x" alt="a">', "a"], ['<img src="javascript:alert(1)" alt="a">', "a"]]) {
    const box = shown(text, allowed);
    assert.equal(box.querySelector("img"), null, text);
    assert.equal(box.querySelector(".imgoff").textContent, words, text);
  }
});

test("the raw net: words of removed tags stay", {skip}, () => {
  assert.equal(shown("<div><form>one</form><b>two</b></div>").textContent, "onetwo");
  assert.equal(shown("<script>one</script>").textContent, "");
});

test("friendly HTML survives", {skip}, () => {
  const a = shown("Press <kbd>Ctrl</kbd> + <kbd>K</kbd>, H<sub>2</sub>O, x<sup>2</sup>,<br>next");
  assert.deepEqual([...a.querySelectorAll("kbd")].map(k => k.textContent), ["Ctrl", "K"]);
  assert.equal(a.querySelector("sub").textContent, "2");
  assert.equal(a.querySelector("sup").textContent, "2");
  assert.ok(a.querySelector("br"));
  const b = shown('<p align="center"><img src="logo.png" alt="Logo" width="80"><img src="https://shields.test/x.svg" alt="Build"></p>', allowed);
  assert.equal(b.querySelector("p").getAttribute("align"), "center");
  const img = b.querySelector("img");
  assert.equal(img.getAttribute("src"), `/api/asset?path=${encodeURIComponent("D:\\work\\proj\\logo.png")}`);
  assert.equal(img.getAttribute("width"), "80");
  assert.equal(b.querySelectorAll("img").length, 2);
  assert.equal(b.querySelectorAll("img")[1].getAttribute("src"), "https://shields.test/x.svg");
  assert.equal(b.querySelector(".imgoff"), null);
  const c = shown("<details>\n<summary>More</summary>\ninside\n</details>");
  assert.equal(c.querySelector("details summary").textContent, "More");
  assert.match(c.querySelector("details").textContent, /inside/);
  const d = shown("<table>\n<thead><tr><th>a</th></tr></thead>\n<tbody><tr><td>b</td></tr></tbody>\n</table>");
  assert.equal(d.querySelector("table td").textContent, "b");
});

test("a README header: raw headings with align and an svg logo (decision 0023)", {skip}, () => {
  const box = shown('<p align="center"><img src="icon.svg" alt="Logo" width="96"></p>\n<h1 align="center">iSaya</h1>\n<h3 align="right">tag</h3>\n\n# Real\n');
  check(box, "readme header");
  const h1 = box.querySelector("h1");
  assert.deepEqual([h1.textContent, h1.getAttribute("align")], ["iSaya", "center"]);
  assert.equal(box.querySelector("h3").getAttribute("align"), "right");
  assert.equal(box.querySelector("img").getAttribute("src"), `/api/asset?path=${encodeURIComponent("D:\\work\\proj\\icon.svg")}`);
  assert.deepEqual([...box.querySelectorAll("[data-slug]")].map(h => h.textContent), ["Real"]); // raw headings stay out of the outline
  const hostile = shown('<h2 align="center" class="blk" style="color:red" id="x" data-slug="x" data-jump="1" onclick="x">T</h2>').querySelector("h2");
  assert.deepEqual([...hostile.attributes].map(a => a.name), ["align"]);
  assert.equal(shown('<h1 align="center"><svg onload="x"><circle r="1"/></svg>T</h1>').querySelector("svg"), null);
});

test("a floated README image and the <br clear> that ends it keep align and clear through both nets", {skip}, () => {
  const box = shown('<img src="docs/panel.png" width="320" align="right" alt="Panel">\n\n## Features\n\n- one\n\n<br clear="right">\n\n## Install\n');
  check(box, "floated image");
  assert.equal(box.querySelector("img").getAttribute("align"), "right");
  assert.equal(box.querySelector("br").getAttribute("clear"), "right");
  const hostile = shown('<br clear="all" class="blk" style="clear:none" id="x" onclick="x">').querySelector("br");
  assert.deepEqual([...hostile.attributes].map(a => a.name), ["clear"]);
});

test("raw links follow the same rules as Markdown links", {skip}, () => {
  const web = shown('<a href="https://a.b" title="T">x</a>').querySelector("a");
  assert.deepEqual([web.getAttribute("href"), web.target, web.rel, web.title], ["https://a.b", "_blank", "noopener noreferrer", "T"]);
  const file = shown('<a href="b.md#Part">x</a>').querySelector("a");
  assert.deepEqual([file.dataset.file, file.dataset.heading, file.getAttribute("href")], ["f00d", "part", "#"]);
  assert.equal(shown('<a href="missing.md">x</a>').querySelector("a"), null);
  assert.equal(shown('<a href="missing.md">x</a>').querySelector(".wl.miss").textContent, "x");
  assert.equal(shown('<a href="LICENSE">x</a>').querySelector("a"), null);
  assert.equal(shown('<a href="LICENSE">x</a>').textContent, "x");
  assert.equal(shown('<a name="top">x</a>').querySelector("a"), null);
  assert.equal(shown('text <a href="missing.md">x</a> y').querySelector(".wl.miss").textContent, "x");
});

test("the raw parts keep the block map intact", {skip}, () => {
  const box = shown("<div>\n\na\n\n</div>\n\n</div></div></p>\n\nb </div></p> c\n\n<p>d\n");
  const seen = [...box.querySelectorAll("[data-block]")].map(el => Number(el.dataset.block));
  assert.deepEqual(seen, [...seen].sort((a, b) => a - b));
  assert.equal(seen.length, 6);
  assert.equal(box.querySelectorAll("[data-block] [data-block]").length, 0);
  for (const el of box.children) assert.ok(el.hasAttribute("data-block"), el.outerHTML);
});

test("no DOM, no page: a window that cannot clean refuses to run", {skip}, () => {
  assert.throws(() => makeSafe({}), /cannot clean/);
});
