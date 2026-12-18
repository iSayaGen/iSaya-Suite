// retry.js in a made-up page: when it loads the page again, and when it must not.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import vm from "node:vm";

const CODE = readFileSync(new URL("../../isaya_core/web/retry.js", import.meta.url), "utf-8");

function page({stored = {}, pings = [true], broken = false} = {}) {
  const on = {}, seen = {reloads: 0, pings: 0, stored};
  const storage = {getItem: k => stored[k] ?? null, setItem: (k, v) => { stored[k] = String(v); }, removeItem: k => { delete stored[k]; }};
  vm.runInNewContext(CODE, {
    addEventListener: (name, fn) => { on[name] = fn; },
    removeEventListener: (name, fn) => { if (on[name] === fn) delete on[name]; },
    get sessionStorage() { if (broken) throw new Error("no storage"); return storage; },
    setTimeout: fn => setImmediate(fn),
    fetch: async () => { const ok = pings[Math.min(seen.pings++, pings.length - 1)]; if (!ok) throw new Error("refused"); return {ok}; },
    location: {reload: () => { seen.reloads += 1; }},
  });
  return {seen, fail: target => on.error?.({target}), load: () => on.load(), settle: () => new Promise(r => setTimeout(r, 60))};
}

test("a script that did not arrive loads the page again, once, after the server answers", async () => {
  const p = page({pings: [false, false, true]});
  p.fail({tagName: "SCRIPT"});
  p.fail({tagName: "SCRIPT"});
  p.load();
  await p.settle();
  assert.deepEqual([p.seen.reloads, p.seen.pings, p.seen.stored["isaya-retry"]], [1, 3, "1"]);
});

test("a style sheet counts, an image or an icon does not", async () => {
  const style = page(), icon = page();
  style.fail({tagName: "LINK", rel: "stylesheet"});
  icon.fail({tagName: "LINK", rel: "icon"});
  icon.fail({tagName: "IMG"});
  await style.settle();
  assert.deepEqual([style.seen.reloads, icon.seen.reloads], [1, 0]);
});

test("it gives up after five tries, and a page that loaded starts counting again", async () => {
  const worn = page({stored: {"isaya-retry": "5"}}), fine = page({stored: {"isaya-retry": "3"}});
  worn.fail({tagName: "SCRIPT"});
  await worn.settle();
  fine.load();
  assert.deepEqual([worn.seen.reloads, fine.seen.stored], [0, {}]);
});

test("a page that has started is never loaded again", async () => {
  const p = page();
  p.load();
  p.fail({tagName: "SCRIPT"});
  await p.settle();
  assert.equal(p.seen.reloads, 0);
});

test("without storage nothing can count the tries, so it does not try", async () => {
  const p = page({broken: true});
  p.fail({tagName: "SCRIPT"});
  p.load();
  await p.settle();
  assert.equal(p.seen.reloads, 0);
});
