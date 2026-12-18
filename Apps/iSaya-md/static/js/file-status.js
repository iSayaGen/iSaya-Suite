// Moving a file between Parked, the Backlog, In progress and done by changing one word: the `status` property. Decisions 0011 and 0015.
//
// withStatus(text, value)          the new text of a file, or null when it is not safe to change. Pure.
// setStatus(row, value, host)      reads the file, changes the one line, saves it with the conditional save, offers Undo.
//   host: {api, note, undo, recheck?, saved?}. saved(row, hash, status) after each write, also Undo's. The page passes the real ones; tests pass fakes. No new route: /api/file and /api/save.
//
// Only the top-level `status` line may change; every other byte stays as it was. The new line uses the file's own line ending (the
// first line break of the file, LF when it has none). The server hands the text without a BOM and puts the BOM back on save, so a BOM
// never reaches this module; a text that still starts with one is not a file the app reads front matter from, so it is refused.

const BREAK = /\r\n|\n|\r/g;
const KEY = /^([^\s:#"'[\]{}&*!|>%@`-][^:]*?)[ \t]*:(?:[ \t]+(.*))?$/; // as frontmatter.py reads a line
const STATUS_HEAD = /^status[ \t]*:[ \t]*/;
const VALUE = /^[a-z][a-z-]*$/;

const belongs = line => !line.trim() || " \t".includes(line[0]) || line === "-" || line.startsWith("- "); // a line under a key

// The top-level keys of a block, as frontmatter.py reads them: [{key, at, last}] (`at` the line, `last` the last line it owns), or null
// when the block is broken (a line that is not `key: value`, or a key given twice): its properties are not read, so a new line would not count either.
function keysOf(lines) {
  const keys = [];
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim() || line.startsWith("#")) { i++; continue; }
    const m = KEY.exec(line.trimEnd());
    if (!m || keys.some(k => k.key === m[1])) return null;
    let j = i + 1;
    while (j < lines.length && belongs(lines[j])) j++;
    keys.push({key: m[1], at: i, last: j - 1});
    i = j;
  }
  return keys;
}

export function withStatus(text, value) {
  if (typeof text !== "string" || !VALUE.test(value) || text.startsWith("﻿")) return null;
  const starts = [0];
  let eol = null;
  for (const m of text.matchAll(BREAK)) {
    starts.push(m.index + m[0].length);
    eol ??= m[0];
  }
  eol ??= "\n";
  const lineAt = n => text.slice(starts[n], n + 1 < starts.length ? starts[n + 1] : text.length).replace(/(\r\n|\n|\r)$/, "");
  const line = `status: ${value}`;
  if (lineAt(0).trimEnd() !== "---") return `---${eol}${line}${eol}---${eol}${eol}${text}`; // no front matter: a block of its own on top
  let close = -1;
  for (let n = 1; n < starts.length && close < 0; n++) if (lineAt(n).trimEnd() === "---") close = n;
  if (close < 0) return null; // opened and never closed: the app reads no properties from it
  const lines = Array.from({length: close - 1}, (_, i) => lineAt(i + 1));
  const keys = keysOf(lines);
  if (!keys) return null;
  const own = keys.find(k => k.key === "status");
  if (!own) return text.slice(0, starts[close]) + line + eol + text.slice(starts[close]); // last line of the block, before the closing ---
  if (lines.slice(own.at + 1, own.last + 1).some(l => l.trim())) return null; // a value over several lines or a list: not ours to rewrite
  const at = starts[own.at + 1];
  const old = lineAt(own.at + 1);
  const head = STATUS_HEAD.exec(old)?.[0] ?? "status: ";
  return text.slice(0, at) + head + (head.endsWith(":") ? " " : "") + value + text.slice(at + old.length);
}

export const reasonOf = e => e.body?.reason || e.message;

// The same call the Page reads a file with, and one try with a fresh token after a 403 (a restarted server has a new one).
export async function call(api, fn) {
  try {
    return await fn();
  } catch (e) {
    if (e.status !== 403 || !await api.renewToken?.()) throw e;
    return fn();
  }
}

// Returns {text, hash} of what is on disk now, or null when nothing was written.
export async function setStatus(row, value, host) {
  const {api, note, undo, recheck, saved} = host;
  const previous = row.props?.status; // what Undo gives back
  let file;
  try {
    file = await call(api, () => api.get("/api/file", {path: row.path}));
  } catch (e) {
    note(reasonOf(e));
    return null;
  }
  if (file.readonly) {
    note("This file is read-only, so its status cannot change here");
    return null;
  }
  const next = withStatus(file.text, value);
  if (next === null) {
    note("The properties of this file cannot be read, so its status was not changed");
    return null;
  }
  if (next === file.text) {
    await recheck?.();
    return {text: next, hash: file.hash};
  }
  let answer;
  try {
    answer = await call(api, () => api.post("/api/save", {path: row.path, text: next, base_hash: file.hash}));
  } catch (e) {
    note(e.status === 409 ? "This file changed on disk, so nothing was written. Try again" : reasonOf(e));
    return null;
  }
  saved?.(row, answer.hash, value);
  const before = file.text;
  const said = {done: "marked done", parked: "parked", backlog: String(previous ?? "").trim().toLowerCase() === "parked" ? "back in the Backlog" : "added to the Backlog"};
  undo(`${row.name} ${said[value] ?? `set to ${value}`}`, async () => {
    try {
      const back = await call(api, () => api.post("/api/save", {path: row.path, text: before, base_hash: answer.hash}));
      saved?.(row, back.hash, previous);
    } catch (e) {
      note(e.status === 409 ? "This file changed again, so Undo wrote nothing" : reasonOf(e));
    }
    await recheck?.();
  });
  await recheck?.();
  return {text: next, hash: answer.hash};
}
