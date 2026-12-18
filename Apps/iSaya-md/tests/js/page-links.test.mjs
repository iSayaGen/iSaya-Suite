// How links and images resolve for one row of the file list. Paths are made up.
import assert from "node:assert/strict";
import {test} from "node:test";

import {imageFor, pageContext, remoteImage} from "../../static/js/page-links.js";

const row = {path: "D:\\work\\proj\\docs\\a.md", root: "D:\\work\\proj", links: [
  {kind: "wiki", target: "b", status: "ok", to: "1", candidates: []},
  {kind: "wiki", target: "c", status: "ambiguous", to: null, candidates: ["2", "3"]},
  {kind: "md", target: "x/y.md", status: "missing", to: null, candidates: []},
]};
const asked = src => decodeURIComponent(imageFor(src, row).src?.replace("/api/asset?path=", "") ?? "");

test("a local image becomes an absolute path through /api/asset", () => {
  assert.equal(asked("p.png"), "D:\\work\\proj\\docs\\p.png");
  assert.equal(asked("./img/p.JPG"), "D:\\work\\proj\\docs\\img\\p.JPG");
  assert.equal(asked("../p.webp"), "D:\\work\\proj\\p.webp");
  assert.equal(asked("../../../../../p.gif"), "D:\\p.gif");
  assert.equal(asked("../icon.SVG"), "D:\\work\\proj\\icon.SVG"); // svg too, only ever as an <img> (decision 0023)
  assert.equal(asked("my%20pic.png?raw=true#x"), "D:\\work\\proj\\docs\\my pic.png");
  assert.equal(asked("E:\\pics\\..\\p.png"), "E:\\p.png");
  assert.equal(asked("E:/pics/p.png"), "E:\\pics\\p.png".replace("\\pics\\p.png", "/pics/p.png"));
  assert.equal(asked("/assets/p.png"), "D:\\work\\proj\\assets\\p.png");
  assert.equal(imageFor("a&b.png", row).src, "/api/asset?path=D%3A%5Cwork%5Cproj%5Cdocs%5Ca%26b.png");
});

test("slashes follow the file's own path", () => {
  assert.deepEqual(imageFor("../p.png", {path: "/srv/proj/docs/a.md"}), {src: `/api/asset?path=${encodeURIComponent("/srv/proj/p.png")}`});
});

const allowed = {remote: true}; // the reader clicked Load remote images for this file (decision 0020)

test("once allowed, a remote https image loads, as the parser writes its address", () => {
  assert.deepEqual(imageFor("https://a.b/c.png", row, allowed), {src: "https://a.b/c.png"});
  assert.deepEqual(imageFor(" HTTPS://A.B/c d.svg?x=1&y=2 ", row, allowed), {src: "https://a.b/c%20d.svg?x=1&y=2"});
  assert.deepEqual(imageFor("https://img.shields.io/badge/a-b-green", row, allowed), {src: "https://img.shields.io/badge/a-b-green"}); // no file ending needed
  assert.deepEqual(imageFor("https://a.b:8443/c.png", row, allowed), {src: "https://a.b:8443/c.png"});
  assert.deepEqual(imageFor("https://127.example.test/c.png", row, allowed), {src: "https://127.example.test/c.png"});
  assert.deepEqual(imageFor("https://notlocalhost.test/c.png", row, allowed), {src: "https://notlocalhost.test/c.png"});
});

test("before the click a remote image is held: no address to load, its own address kept", () => {
  assert.deepEqual(imageFor("https://a.b/c.png", row), {href: "https://a.b/c.png", held: true});
  assert.deepEqual(imageFor(" HTTPS://A.B/c.png ", row), {href: "HTTPS://A.B/c.png", held: true});
  assert.deepEqual(imageFor("https://a.b/c.png", row, {remote: false}), {href: "https://a.b/c.png", held: true});
});

test("names that reach the local network: nothing loads before the click, and only a public name like nip.io loads after it", () => {
  const cases = ["https://192-168-178-1.nip.io/x.png", "https://fritz.box/x.png", "https://printer.local/x.png", "https://router.home.arpa/a.png", "https://100.100.1.1/x.png"];
  for (const src of cases) assert.equal(imageFor(src, row).src, undefined, src);
  assert.deepEqual(imageFor(cases[0], row, allowed), {src: cases[0]}, "nip.io answers with a local address the page cannot see: the click is the guard");
  for (const src of cases.slice(1)) {
    assert.equal(remoteImage(src), null, src);
    assert.deepEqual(imageFor(src, row, allowed), {href: src}, src);
    assert.deepEqual(imageFor(src, row), {href: src}, `${src}: refused, not held`);
  }
});

test("pageContext: images wait for the click, and held() counts each held address once", () => {
  const ctx = pageContext(row);
  assert.deepEqual(ctx.image("https://a.b/c.png"), {href: "https://a.b/c.png", held: true});
  ctx.image("https://a.b/c.png");
  ctx.image("https://a.b/d.png");
  ctx.image("https://printer.local/e.png");
  ctx.image("http://a.b/f.png");
  ctx.image("p.png");
  assert.equal(ctx.held(), 2);
  const open = pageContext(row, allowed);
  assert.deepEqual(open.image("https://a.b/c.png"), {src: "https://a.b/c.png"});
  assert.equal(open.held(), 0);
});

test("plain http and //host are not asked for, and keep their address", () => {
  assert.deepEqual(imageFor("http://a.b/c.png", row), {href: "http://a.b/c.png"});
  assert.deepEqual(imageFor("HTTP://a.b/c.png", row), {href: "HTTP://a.b/c.png"});
  assert.deepEqual(imageFor("http://127.0.0.1:9/c.png", row), {href: "http://127.0.0.1:9/c.png"});
  assert.deepEqual(imageFor("//a.b/c.png", row), {href: "https://a.b/c.png"});
});

test("https to this computer is not asked for, however it is spelled", () => {
  for (const src of ["https://localhost/c.png", "https://LOCALHOST/c.png", "https://localhost./c.png", "https://localhost:9/c.png", "https://a.localhost/c.png", "https://a.b.localhost./c.png",
    "https://\uff4c\uff4f\uff43\uff41\uff4c\uff48\uff4f\uff53\uff54/c.png", "https://127.0.0.1/c.png", "https://127.0.0.1:9/c.png", "https://127.9.8.7/c.png", "https://127.1/c.png", "https://2130706433/c.png",
    "https://0x7f.1/c.png", "https://0177.0.0.1/c.png", "https://127.0.0.1./c.png", "https://0.0.0.0/c.png", "https://0/c.png", "https://[::1]/c.png", "https://[0:0:0:0:0:0:0:1]/c.png", "https://[::]/c.png",
    "https://[::ffff:127.0.0.1]/c.png", "https://[::ffff:7f00:1]/c.png", "https://a.b@127.0.0.1/c.png", "https:\\\\127.0.0.1\\c.png", "https:/127.0.0.1/c.png", "https:127.0.0.1/c.png"]) {
    assert.deepEqual(imageFor(src, row), {href: src}, src);
    assert.equal(remoteImage(src), null, src);
  }
});

test("an address with a name and password in it is not asked for", () => {
  assert.deepEqual(imageFor("https://me:pw@a.b/c.png", row), {href: "https://me:pw@a.b/c.png"});
  assert.deepEqual(imageFor("https://me@a.b/c.png", row), {href: "https://me@a.b/c.png"});
});

test("an https address that cannot be parsed is not asked for", () => {
  assert.deepEqual(imageFor("https://", row), {href: "https://"});
  assert.deepEqual(imageFor("https://[bad/c.png", row), {href: "https://[bad/c.png"});
});

test("remoteImage: https only", () => {
  assert.equal(remoteImage("https://a.b/c.png"), "https://a.b/c.png");
  for (const src of ["http://a.b/c.png", "//a.b/c.png", "data:image/png;base64,AAAA", "javascript:alert(1)", "file:///c:/a.png", "c.png", "", "/api/asset?path=x"]) assert.equal(remoteImage(src), null, src);
});

test("nothing else is asked for", () => {
  for (const src of ["", "x", "a.svgz", "a.svg.exe", "a.txt", "a.png.exe", "data:image/png;base64,AAAA", "data:image/svg+xml,<svg/>", "file:///c:/a.png", "javascript:alert(1)", "\\\\host\\share\\a.png", "ms-appx:a.png"]) {
    assert.deepEqual(imageFor(src, row), {}, src);
  }
});

test("links come from the row, by kind and target, and an unknown one is missing", () => {
  const ctx = pageContext(row);
  assert.equal(ctx.link({kind: "wiki", target: "b"}).to, "1");
  assert.deepEqual(ctx.link({kind: "wiki", target: "c"}).candidates, ["2", "3"]);
  assert.equal(ctx.link({kind: "md", target: "x/y.md"}).status, "missing");
  assert.equal(ctx.link({kind: "md", target: "b"}).status, "missing");
  assert.equal(pageContext({path: "D:\\a.md"}).link({kind: "wiki", target: "b"}).status, "missing");
});

test("mentions come from the row under kind path, resolved ones only", () => {
  const ctx = pageContext({...row, mentions: [{target: "docs/b.md", line: 3, to: "7"}, {target: "c.md", line: 4, to: null}, {target: 5, to: "8"}]});
  assert.deepEqual(ctx.link({kind: "path", target: "docs/b.md"}), {status: "ok", to: "7"});
  assert.equal(ctx.link({kind: "path", target: "c.md"}).status, "missing");
  assert.equal(ctx.link({kind: "md", target: "docs/b.md"}).status, "missing", "a mention is no md link");
  assert.equal(ctx.link({kind: "wiki", target: "b"}).to, "1", "links stay as they were");
  assert.equal(pageContext(row).link({kind: "path", target: "docs/b.md"}).status, "missing", "a row without mentions");
});

test("remoteImage: the local network is refused too", () => {
  for (const src of ["https://192.168.1.1/a.png", "https://10.0.0.5/a.png", "https://172.16.0.1/a.png", "https://172.31.255.1/a.png",
    "https://169.254.169.254/a.png", "https://router/a.png", "https://printer./a.png", "https://192.168.1.1./a.png"]) assert.equal(remoteImage(src), null, src);
  for (const src of ["https://172.32.0.1/a.png", "https://11.0.0.1/a.png", "https://example.com/a.png"]) assert.equal(remoteImage(src), src, src);
});

test("remoteImage: 100.64.0.0/10 and the local name endings are refused, their neighbours are not", () => {
  for (const src of ["https://100.64.0.1/a.png", "https://100.100.1.1/a.png", "https://100.127.255.254/a.png", "https://printer.local/a.png", "https://PRINTER.LOCAL./a.png",
    "https://nas.lan/a.png", "https://db.internal/a.png", "https://router.home.arpa/a.png", "https://home.arpa/a.png", "https://fritz.box/a.png", "https://www.fritz.box/a.png"]) {
    assert.equal(remoteImage(src), null, src);
  }
  for (const src of ["https://100.63.255.1/a.png", "https://100.128.0.1/a.png", "https://a.box/a.png", "https://notfritz.box/a.png", "https://example.local.com/a.png",
    "https://local.example/a.png", "https://home.arpa.example/a.png", "https://192-168-178-1.nip.io/a.png"]) {
    assert.equal(remoteImage(src), src, src);
  }
});
