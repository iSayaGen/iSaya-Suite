// Golden tests for the parser: split, blocks, toHTML. No DOM: DOMPurify's part is in page-safe.test.mjs.
import assert from "node:assert/strict";
import {test} from "node:test";

import {OWN_CLASSES, RAW_TAGS, blocks, classifyUrl, esc, hl, inlineHTML, linkFor, parseWiki, parser, renderInline, renderTable, slug, split, tableHTML, toHTML}
  from "../../static/js/markdown.js";

const brief = text => blocks(text).map(b => [b.kind, b.from, b.to, b.line]);
const strip = html => html.replace(/ data-(block|from|to)="\d+"/g, "").replace(/ class="blk"/g, "");
const render = (text, ctx) => strip(toHTML(text, ctx));
const ctxLinks = table => ({link: ({kind, target}) => table[`${kind}|${target}`] ?? {status: "missing"}});

// ---- split

test("split: no front matter", () => {
  assert.deepEqual(split("# Hi\n"), {front: null, from: 0, line: 1, body: "# Hi\n"});
});

test("split: keeps offsets, with LF and CRLF", () => {
  const lf = split("---\na: 1\n---\nbody\n");
  assert.deepEqual([lf.front.from, lf.front.to, lf.from, lf.line, lf.body], [0, 13, 13, 4, "body\n"]);
  assert.equal(lf.front.text, "---\na: 1\n---\n");
  const crlf = split("---\r\na: 1\r\n---\r\nbody");
  assert.deepEqual([crlf.from, crlf.line, crlf.body], [16, 4, "body"]);
});

test("split: follows frontmatter.py at the edges", () => {
  assert.equal(split("---\na: 1\n").front, null); // no closing line: all of it is body
  assert.equal(split("\n---\na\n---\n").front, null); // must start on the first line
  assert.equal(split("---  \na: 1\n---\t\nx").from, 16); // trailing space is fine
  const end = split("---\na: 1\n---");
  assert.deepEqual([end.from, end.body, end.line], [12, "", 4]);
  assert.equal(split("").front, null);
});

// ---- blocks

test("blocks: an empty file has none", () => {
  assert.deepEqual(blocks(""), []);
  assert.deepEqual(blocks("\n\n"), []);
  assert.deepEqual(blocks("---\na: 1\n---\n"), []);
});

test("blocks: every kind, with exact fields", () => {
  const text = "# T\n\nOne\ntwo\n\n- a\n- b\n\n> q\n\n> [!TIP]\n> t\n\n```js\nx\n```\n\n    indented\n\n| a |\n|---|\n\n---\n\n<div>x</div>\n\n<!-- c -->\n\n[r]: https://a.b\n";
  const found = blocks(text);
  assert.deepEqual(found.map(b => b.kind), ["heading", "paragraph", "list", "quote", "callout", "code", "code", "table", "rule", "html", "comment", "reference"]);
  assert.deepEqual(found.map(b => b.index), [...found.keys()]);
  for (const b of found) {
    assert.deepEqual(Object.keys(b), ["index", "kind", "from", "to", "line", "text"]);
    assert.equal(b.text, text.slice(b.from, b.to));
  }
  assert.deepEqual(found[1], {index: 1, kind: "paragraph", from: 5, to: 12, line: 3, text: "One\ntwo"});
});

test("blocks: front matter is no block, and offsets and lines stay those of the file", () => {
  assert.deepEqual(brief("---\na: 1\n---\n\n# T\n\nx\n"), [["heading", 14, 17, 5], ["paragraph", 19, 20, 7]]);
});

test("blocks: CRLF keeps the file's offsets and finds tables", () => {
  const text = "---\r\na: 1\r\n---\r\n# Hi\r\n\r\npara\r\nmore\r\n\r\n| a |\r\n|---|\r\n| 1 |\r\n\r\n```\r\nx\r\n\r\ny\r\n```\r\n";
  const found = blocks(text);
  assert.deepEqual(found.map(b => [b.kind, b.line]), [["heading", 4], ["paragraph", 6], ["table", 9], ["code", 13]]);
  assert.equal(found[0].text, "# Hi");
  assert.equal(found[1].text, "para\r\nmore");
  assert.equal(found[2].text, "| a |\r\n|---|\r\n| 1 |");
  assert.equal(found[3].text, "```\r\nx\r\n\r\ny\r\n```");
  for (const b of found) assert.equal(b.text, text.slice(b.from, b.to));
});

test("blocks: a lone CR is a line end, as on the server", () => {
  const found = blocks("# Hi\rpara\r\r- a\r");
  assert.deepEqual(found.map(b => [b.kind, b.text, b.line]), [["heading", "# Hi", 1], ["paragraph", "para", 2], ["list", "- a", 4]]);
});

test("blocks: mixed line ends map back exactly", () => {
  const text = "a\r\n\nb\r\r\nc\n";
  for (const b of blocks(text)) assert.equal(text.slice(b.from, b.to), b.text.trim());
  assert.deepEqual(blocks(text).map(b => b.text), ["a", "b", "c"]);
});

test("blocks: a [[link]] in a fence is code, and a fence with no end runs to the end", () => {
  assert.deepEqual(blocks("```\n[[x]]").map(b => [b.kind, b.text]), [["code", "```\n[[x]]"]]);
});

// ---- toHTML: structure

test("toHTML: each block carries its index and offsets, and a heading its line", () => {
  const html = toHTML("---\na: 1\n---\n# T\n\nx\r\n");
  assert.equal(html, '<h1 class="blk" data-block="0" data-from="13" data-to="16" data-line="4" data-slug="t">T</h1>\n<p class="blk" data-block="1" data-from="18" data-to="19">x</p>');
});

test("toHTML: data-block skips what shows nothing, so it stays the index in blocks()", () => {
  const html = toHTML("a\n\n<!-- c -->\n\n[r]: https://a.b\n\nb\n");
  assert.deepEqual([...html.matchAll(/data-block="(\d+)"/g)].map(m => m[1]), ["0", "3"]);
});

test("toHTML: empty file", () => {
  assert.equal(toHTML(""), "");
});

test("toHTML: data-line equals the server's numbering, for both kinds of heading", () => {
  const html = toHTML("---\r\nt: x\r\n---\r\n\r\n# One\r\n\r\nTwo\r\n===\r\n\r\n## Three\r\n");
  assert.deepEqual([...html.matchAll(/data-line="(\d+)"/g)].map(m => Number(m[1])), [5, 7, 10]);
});

test("toHTML: slugs follow GitHub, and repeats count up", () => {
  const html = toHTML("# Hello, *World*!\n\n## Hello, World\n\n## `a_b` c-d\n");
  assert.deepEqual([...html.matchAll(/data-slug="([^"]*)"/g)].map(m => m[1]), ["hello-world", "hello-world-1", "a_b-c-d"]);
  assert.equal(slug("  Über uns 2 "), "über-uns-2");
});

test("toHTML: nested lists, tight and loose, with a start number", () => {
  assert.equal(render("- a\n  - b\n    - c\n- d\n"), "<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li><li>d</li></ul>");
  assert.equal(render("- a\n\n  b\n- c\n"), "<ul><li><p>a</p><p>b</p></li><li><p>c</p></li></ul>");
  assert.equal(render("3. a\n4. b\n"), '<ol start="3"><li>a</li><li>b</li></ol>');
  assert.equal(render("- a\n\n  ```py\n  x\n  ```\n").includes('<span class="lang">py</span>'), true);
});

test("toHTML: task lists are read-only marks, not inputs", () => {
  const html = render("- [ ] a\n- [x] b *c*\n");
  assert.equal(html.includes("<input"), false);
  assert.match(html, /<span class="chk" role="checkbox" aria-checked="false" aria-disabled="true"[^>]*><\/span>a/);
  assert.match(html, /<span class="chk on" role="checkbox" aria-checked="true"[^>]*><\/span>b <em>c<\/em>/);
});

test("toHTML: inline marks, breaks and escapes", () => {
  assert.equal(render("*a* **b** ~~c~~ `d` a\\*b &amp; &#60;i&#62; x  \ny\\\nz\n"),
    "<p><em>a</em> <strong>b</strong> <del>c</del> <code>d</code> a*b &amp; &#60;i&#62; x<br>\ny<br>\nz</p>");
  assert.equal(render("`` a`b ``\n"), "<p><code>a`b</code></p>");
});

test("toHTML: tables, with alignment, short rows and empty cells", () => {
  assert.equal(render("| a | b | c |\n|:--|:-:|--:|\n| 1 |  | 3 |\n| 4 |\n"),
    '<div class="tw blk"><table><thead><tr><th align="left">a</th><th align="center">b</th><th align="right">c</th></tr></thead><tbody>'
    + '<tr><td align="left">1</td><td align="center"></td><td align="right">3</td></tr><tr><td align="left">4</td><td align="center"></td><td align="right"></td></tr></tbody></table></div>');
});

test("toHTML: a pipe in code splits a cell unless it is escaped, as on GitHub", () => {
  const escaped = render("| a | b |\n|---|---|\n| `x\\|y` | z\\|w |\n");
  assert.match(escaped, /<td><code>x\|y<\/code><\/td><td>z\|w<\/td>/);
  const bare = render("| a | b |\n|---|---|\n| `x|y` |\n");
  assert.match(bare, /<td>`x<\/td><td>y`<\/td>/);
  assert.match(render("`x\\|y`\n"), /<code>x\\\|y<\/code>/); // outside a table the backslash is code
});

test("toHTML: a table with no rows has no body", () => {
  assert.equal(render("| a |\n|---|\n"), '<div class="tw blk"><table><thead><tr><th>a</th></tr></thead></table></div>');
});

test("toHTML: the five callouts, any case, and their titles", () => {
  const style = {NOTE: "call", TIP: "call tip", IMPORTANT: "call important", WARNING: "call warn", CAUTION: "call caution"};
  for (const [name, cls] of Object.entries(style)) {
    const words = name[0] + name.slice(1).toLowerCase();
    assert.equal(render(`> [!${name}]\n> Body *x*\n`), `<div class="${cls} blk"><div class="ct">${words}</div><p>Body <em>x</em></p></div>`);
  }
  assert.match(render("> [!note] Read *this*\n> b\n"), /<div class="ct">Read <em>this<\/em><\/div><p>b<\/p>/);
  assert.equal(render("> [!TIP]\n"), '<div class="call tip blk"><div class="ct">Tip</div></div>');
  assert.match(render("> [!TIP]\n> a\n>\n> - b\n"), /<p>a<\/p><ul><li>b<\/li><\/ul><\/div>$/);
  assert.equal(render("> [!OTHER]\n> x\n").startsWith("<blockquote"), true);
});

test("toHTML: code boxes show their language, and [[x]] in a fence stays text", () => {
  const html = render("```python title=x\nimport a # [[x]]\ny = \"<b>\"\n```\n");
  assert.equal(html, '<div class="code blk" data-lang="python"><span class="lang">python</span><pre><code><span class="kw">import</span> a '
    + '<span class="cm"># [[x]]</span>\ny = <span class="st">&quot;&lt;b&gt;&quot;</span></code></pre></div>');
  assert.equal(render("    # plain\n"), '<div class="code blk"><pre><code># plain</code></pre></div>');
  assert.match(render("> ```\n> a\n>\n> b\n> ```\n"), /<pre><code>a\n\nb<\/code>/);
});

test("hl: unknown languages are only escaped, aliases work", () => {
  assert.equal(hl("<a>", "go"), "&lt;a&gt;");
  assert.equal(hl("$env:X", "PS1"), '<span class="vr">$env:X</span>');
  assert.equal(hl("<", "constructor"), "&lt;");
});

// ---- links

test("parseWiki reads a link as markdown.py does", () => {
  assert.deepEqual(parseWiki("a|b"), {name: "a", heading: "", label: "b"});
  assert.deepEqual(parseWiki("a#b"), {name: "a", heading: "b", label: "a#b"});
  assert.deepEqual(parseWiki(" a # b | c "), {name: "a", heading: "b", label: "c"});
  assert.deepEqual(parseWiki("a\\|b"), {name: "a", heading: "", label: "b"});
  assert.deepEqual(parseWiki("#b"), {name: "", heading: "b", label: "#b"});
});

test("[[links]]: ok, ambiguous, missing, alias and heading", () => {
  const ctx = ctxLinks({"wiki|a": {status: "ok", to: "1"}, "wiki|b": {status: "ambiguous", candidates: ["2", "3"]}});
  assert.equal(render("[[a]]\n", ctx), '<p><a class="wl" href="#" data-file="1">a</a></p>');
  assert.equal(render("[[a|shown]]\n", ctx), '<p><a class="wl" href="#" data-file="1">shown</a></p>');
  assert.equal(render("[[a#My Part]]\n", ctx), '<p><a class="wl" href="#" data-file="1" data-heading="my-part">a#My Part</a></p>');
  assert.equal(render("[[b]]\n", ctx), '<p><a class="wl" href="#" data-cand="2 3">b</a></p>');
  assert.equal(render("[[c]]\n", ctx), '<p><span class="wl miss">c</span></p>');
  assert.equal(render("[[#top]]\n", ctx), '<p><a class="wl" href="#" data-jump="top">#top</a></p>');
});

test("[[links]]: not in code, not across lines, and fine in a table", () => {
  const ctx = ctxLinks({"wiki|a": {status: "ok", to: "1"}});
  assert.equal(render("`[[a]]`\n", ctx), "<p><code>[[a]]</code></p>");
  assert.equal(render("[[a\nb]]\n", ctx).includes("wl"), false);
  assert.equal(render("[[]] [[a]b]]\n", ctx).includes("wl"), false);
  assert.match(render("| x |\n|---|\n| [[a\\|b]] |\n", ctx), /<td><a class="wl" href="#" data-file="1">b<\/a><\/td>/);
  assert.match(render("![[a]]\n", ctx), /^<p>!<a class="wl"/);
});

test("[[links]]: hostile names stay text", () => {
  const html = render(`[[<img src=x onerror="a('b')">|"><script>x</script>]]\n`);
  assert.equal(html, '<p><span class="wl miss">&quot;&gt;&lt;script&gt;x&lt;/script&gt;</span></p>');
});

test("relative .md links use the row, with and without a heading", () => {
  const ctx = ctxLinks({"md|docs/a b.md": {status: "ok", to: "9"}});
  assert.equal(render("[x](docs/a%20b.md)\n", ctx), '<p><a class="wl" href="#" data-file="9">x</a></p>');
  assert.equal(render("[x](<docs/a b.md#Part 2>)\n", ctx), '<p><a class="wl" href="#" data-file="9" data-heading="part-2">x</a></p>');
  assert.equal(render("[x](nope.md)\n", ctx), '<p><span class="wl miss">x</span></p>');
});

test("a path in backticks the server found is a mention: code that can be followed", () => {
  const ctx = ctxLinks({"path|docs/b.md": {status: "ok", to: "9"}, "path|c.md": {status: "ambiguous", candidates: ["2", "3"]}});
  assert.equal(render("`docs/b.md`\n", ctx), '<p><code class="lp" data-file="9">docs/b.md</code></p>');
  assert.equal(render("` docs/b.md `\n", ctx), '<p><code class="lp" data-file="9">docs/b.md</code></p>', "looked up trimmed");
  assert.equal(render("`c.md` `x.md`\n", ctx), "<p><code>c.md</code> <code>x.md</code></p>", "only an ok one");
  assert.equal(render("`docs/b.md`\n"), "<p><code>docs/b.md</code></p>", "no ctx: plain code");
  assert.match(render("| `docs/b.md` |\n|---|\n", ctx), /<th><code class="lp" data-file="9">docs\/b.md<\/code><\/th>/);
  assert.equal(render("```\ndocs/b.md\n```\n", ctx).includes("lp"), false, "a fence is no mention");
});

test("a mention inside a link's label stays code: the link wins", () => {
  const ctx = ctxLinks({"path|b.md": {status: "ok", to: "9"}, "md|x.md": {status: "ok", to: "1"}});
  assert.equal(render("[`b.md`](x.md)\n", ctx), '<p><a class="wl" href="#" data-file="1"><code>b.md</code></a></p>');
  assert.equal(render("[`b.md`](https://a.b) `b.md`\n", ctx).match(/class="lp"/g)?.length, 1, "the one outside the link is a mention");
});

test("a mention's target cannot break out of its attribute", () => {
  const ctx = {link: ({kind}) => kind === "path" ? {status: "ok", to: '"><img src=x onerror=x>'} : {status: "missing"}};
  assert.equal(render("`a.md`\n", ctx), '<p><code class="lp" data-file="&quot;&gt;&lt;img src=x onerror=x&gt;">a.md</code></p>');
  const odd = {link: () => ({status: "ok", to: 7})};
  assert.equal(render("`a.md`\n", odd), "<p><code>a.md</code></p>", "a target that is no string is not followed");
});

test("web links open apart, mailto stays, #heading stays in the page", () => {
  assert.equal(render('[x](https://a.b "T")\n'), '<p><a href="https://a.b" target="_blank" rel="noopener noreferrer" title="T">x</a></p>');
  assert.equal(render("[x](HTTP://a.b)\n"), '<p><a href="HTTP://a.b" target="_blank" rel="noopener noreferrer">x</a></p>');
  assert.equal(render("[x](mailto:a@b.c)\n"), '<p><a href="mailto:a@b.c">x</a></p>');
  assert.equal(render("[x](#Some-Part)\n"), '<p><a href="#" data-jump="some-part">x</a></p>');
});

test("autolinks", () => {
  assert.match(render("<https://a.b> https://c.d www.e.f g@h.i\n"), /href="https:\/\/a.b".*href="https:\/\/c.d".*href="https:\/\/www.e.f".*href="mailto:g@h.i"/);
});

test("reference links use their definition, and a bracket with none stays text", () => {
  assert.equal(render('[x][r] [R] [y][]\n\n[r]: https://a.b "T"\n[y]: https://c.d\n').split("\n")[0],
    '<p><a href="https://a.b" target="_blank" rel="noopener noreferrer" title="T">x</a> <a href="https://a.b" target="_blank" rel="noopener noreferrer" title="T">R</a> '
    + '<a href="https://c.d" target="_blank" rel="noopener noreferrer">y</a></p>');
  assert.equal(render("see [1] and [a][b]\n"), "<p>see [1] and [a][b]</p>");
});

// Every way of writing a scheme that is not allowed: only the words remain.
const REFUSED = ["javascript:alert(1)", "JaVaScRiPt:alert(1)", " javascript:alert(1)", "java&#115;cript:alert(1)", "&#x6A;avascript:alert(1)", "&#106;avascript:alert(1)",
  "java\\:script:alert(1)", "javascript&colon;alert(1)", "vbscript:x", "data:text/html,x", "file:///c:/x", "//host/x", "/abs/path", "C:\\x.txt", "LICENSE", "docs/", "ftp://a.b"];

test("links: anything not allowed becomes plain text", () => {
  for (const url of REFUSED) {
    assert.equal(linkFor(url), null, url);
    assert.equal(render(`[x](<${url}>)\n`), "<p>x</p>", url);
  }
  assert.equal(render("[x][r]\n\n[r]: javascript:alert(1)\n").split("\n")[0], "<p>x</p>");
  assert.equal(render("<javascript:alert(1)>\n"), "<p>javascript:alert(1)</p>");
  assert.equal(render("<data:text/html,x>\n"), "<p>data:text/html,x</p>");
});

test("classifyUrl sees through what browsers skip", () => {
  assert.equal(classifyUrl("java\tscript:x"), null);
  assert.equal(classifyUrl("java\nscript:x"), null);
  assert.equal(classifyUrl("\u0001javascript:x"), null);
  assert.equal(classifyUrl("&#9;javascript:x"), null);
  assert.deepEqual(classifyUrl("ht\ntps://a.b"), {type: "web", href: "https://a.b"});
  assert.equal(classifyUrl("#"), null);
  assert.equal(classifyUrl(""), null);
  assert.equal(classifyUrl("C:\\x.md"), null);
});

// ---- images

test("images: what ctx allows shows, the rest is a dim line, and alt text has no markup", () => {
  const ctx = {image: src => src === "ok.png" ? {src: "/api/asset?path=x"} : src.startsWith("https:") ? {href: src} : {}};
  assert.equal(render('![a *b* <i>](ok.png "T")\n', ctx), '<p><img src="/api/asset?path=x" alt="a b " title="T"></p>');
  assert.equal(render("![badge](https://shields.test/a.svg?x=1)\n", ctx),
    '<p><span class="imgoff">badge <a href="https://shields.test/a.svg?x=1" target="_blank" rel="noopener noreferrer" title="https://shields.test/a.svg?x=1">shields.test</a></span></p>');
  assert.equal(render("![a](other.png)\n", ctx), '<p><span class="imgoff">a</span></p>');
  assert.equal(render("![](other.png)\n", ctx), '<p><span class="imgoff">Image</span></p>');
  assert.equal(render('![x"><script>](javascript:alert(1))\n', ctx), '<p><span class="imgoff">x&quot;&gt;</span></p>');
});

test("images: one from another server gets the renderer's lazy attributes, a local one none", () => {
  const ctx = {image: src => ({src})};
  assert.equal(render('![a](https://a.b/c.svg "T")\n', ctx), '<p><img src="https://a.b/c.svg" alt="a" title="T" loading="lazy" decoding="async"></p>');
  assert.equal(render("![a](/api/asset?path=x)\n", ctx), '<p><img src="/api/asset?path=x" alt="a"></p>');
});

test("images: without a ctx nothing loads", () => {
  assert.equal(render("![a](b.png)\n").includes("<img"), false);
});

// ---- raw HTML, without a sanitizer: it must fail closed, and this is what node sees

const HOSTILE = ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<svg onload=alert(1)>", "<iframe src=x></iframe>", '<a href="javascript:alert(1)">x</a>',
  "<form action=x></form>", "<style>*{}</style>", "<base href=//x>", "<meta http-equiv=refresh content=0>"];

test("raw HTML: with no sanitizer every tag stays text", () => {
  for (const raw of HOSTILE) {
    for (const text of [raw, `a ${raw} b`, `| x |\n|---|\n| ${raw} |`, `> ${raw}`, `- ${raw}`, `# ${raw}`]) {
      assert.equal(/<(script|img|svg|iframe|form|style|base|meta)\b/i.test(toHTML(text)), false, text);
      assert.equal(/<a [^>]*javascript/i.test(toHTML(text)), false, text);
    }
  }
});

test("raw HTML: it reaches ctx.sanitize on its own, once per piece, and that answer is what joins", () => {
  const seen = [];
  const sanitize = html => { seen.push(html); return ""; };
  assert.equal(render("<div onclick=x>a</div>\n\nb\n", {sanitize}), '<div class="raw blk"></div>\n<p>b</p>');
  assert.deepEqual(seen, ["<div onclick=x>a</div>"]);
});

test("raw tags in running text: cleaned one by one, closed by us, kept in balance", () => {
  const sanitize = html => {
    const name = /^<(\w+)/.exec(html)[1];
    return name === "br" ? "<br>" : `<${name}></${name}>`;
  };
  assert.equal(render("a <kbd>K</kbd> b<br>c <sub>1</sub>\n", {sanitize}), "<p>a <kbd>K</kbd> b<br>c <sub>1</sub></p>");
  assert.equal(render("a <kbd>K\n", {sanitize}), "<p>a <kbd>K</kbd></p>"); // never closed in the file
  assert.equal(render("a </kbd></div></p> b\n", {sanitize}), "<p>a  b</p>"); // closes nothing of ours
  assert.equal(render("<span><kbd>a</span>b</kbd>\n", {sanitize}), "<p><span><kbd>a</kbd></span>b</p>");
  assert.equal(render("*<kbd>a* b</kbd>\n", {sanitize}), "<p><em><kbd>a</kbd></em> b</p>");
  assert.equal(render("a <b onclick=x>c</b> <script>d</script> <svg>e</svg>\n", {sanitize}), "<p>a c d e</p>"); // not on the list: the words stay
  assert.equal(render("x <!-- c --> <?pi?> y\n", {sanitize}), "<p>x   y</p>");
});

test("raw tags: an unsafe answer from the sanitizer that drops a tag leaves no closer behind", () => {
  assert.equal(render('<a href="javascript:x">y</a>\n', {sanitize: () => ""}), "<p>y</p>");
});

test("raw tags that name a block in running text are left out", () => {
  const sanitize = () => assert.fail("must not be asked");
  assert.equal(render("a <div>b</div> <table> c\n", {sanitize}), "<p>a b  c</p>");
});

// ---- text is escaped everywhere

test("every kind of text is escaped", () => {
  const evil = `<x y='"&'>`;
  const flat = text => toHTML(text).includes("<x");
  for (const text of [`\`${evil}\``, `\`\`\`\n${evil}\n\`\`\``, `\`\`\`${evil}\nx\n\`\`\``, `| ${evil.replaceAll("|", "")} |\n|---|`, `[${evil}](#x)`, `[[a|${evil}]]`,
    `![${evil}](x.png)`, `> [!NOTE] ${evil}`, `[a](https://a.b "${evil.replaceAll('"', "")}")`, `# ${evil}`]) {
    assert.equal(flat(text), false, text);
  }
  assert.equal(esc(`<>&"'`), "&lt;&gt;&amp;&quot;&#39;");
  assert.equal(toHTML("```\" onx=\"\nx\n```\n").includes('data-lang="&quot;'), true);
});

test("the renderer uses only its own classes, and raw tags stay a short list", () => {
  const html = toHTML("# a\n\n> [!TIP]\n> x\n\n> [!WARNING]\n\n> [!CAUTION]\n\n> [!IMPORTANT]\n\n- [x] a\n\n```py\nimport a # \"x\"\n```\n\n| a |\n|---|\n\n[[m]] ![i](x.png)\n", {sanitize: h => h});
  const used = new Set([...html.matchAll(/class="([^"]*)"/g)].flatMap(m => m[1].split(" ")));
  assert.deepEqual([...used].filter(name => !OWN_CLASSES.includes(name)), []);
  for (const banned of ["script", "style", "svg", "math", "form", "input", "iframe", "object", "embed", "base", "meta", "link"]) assert.equal(RAW_TAGS.includes(banned), false);
});

// ---- pieces on their own, for the editor's widgets

test("inlineHTML and tableHTML work on a piece of source", () => {
  assert.equal(inlineHTML("# *a* - [[b]]"), '# <em>a</em> - <span class="wl miss">b</span>');
  assert.equal(inlineHTML("`a`\r\nb"), "<code>a</code>\nb");
  assert.match(tableHTML("| a |\r\n|---|\r\n| `b\\|c` |\r\n"), /<td><code>b\|c<\/code><\/td>/);
  assert.equal(tableHTML("no table"), "");
});

test("renderInline and renderTable take a node from the shared parser", () => {
  const text = "a *b*\n\n| c |\n|---|\n";
  const top = parser.parse(text).topNode;
  assert.equal(renderInline(top.firstChild, text), "a <em>b</em>");
  assert.match(renderTable(top.lastChild, text), /<th>c<\/th>/);
});

test("deep nesting and long runs of signs finish", () => {
  assert.doesNotThrow(() => toHTML(">".repeat(200) + " x\n"));
  assert.ok(toHTML("[".repeat(20000) + "\n").length > 0);
  assert.ok(toHTML("*a ".repeat(5000) + "\n").length > 0);
  assert.ok(toHTML("<".repeat(20000) + "\n").length > 0);
});
