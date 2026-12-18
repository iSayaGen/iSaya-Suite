// SQL text helpers for the query box: the highlighter's tokenizer, quoting a name for insertion, and the history list. Pure: no
// DOM, so Node can run them. The highlighter only ever produces text pieces; the page builds spans with textContent from them.

// SQLite's keywords (the reserved ones and the usual clause words). Function names are not here: a word before "(" is a function.
export const KEYWORDS = new Set(`abort action add after all alter always analyze and as asc attach autoincrement before begin between by
cascade case cast check collate column commit conflict constraint create cross current current_date current_time current_timestamp
database default deferrable deferred delete desc detach distinct do drop each else end escape except exclusive exists explain fail
filter first following for foreign from full generated glob group groups having if ignore immediate in index indexed initially inner
insert instead intersect into is isnull join key last left like limit match materialized natural no not nothing notnull null nulls
of offset on or order others outer over partition plan pragma preceding primary query raise range recursive references regexp
reindex release rename replace restrict returning right rollback row rows savepoint select set table temp temporary then ties to
transaction trigger unbounded union unique update using vacuum values view virtual when where window with without`.split(/\s+/));

const COMMENT = /--[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/y;
const STRING = /'(?:[^']|'')*(?:'|$)/y;
const QUOTED = /"(?:[^"]|"")*(?:"|$)|`(?:[^`]|``)*(?:`|$)|\[[^\]\n]*(?:\]|$)/y;
const WORD = /[A-Za-z_][A-Za-z0-9_$]*/y;
const PLAIN = /[^A-Za-z_'"`\[\-/]+/y;
const CALL = /\s*\(/y;

function at(re, text, i) {
  re.lastIndex = i;
  const m = re.exec(text);
  return m ? m[0] : null;
}

// sql -> [{kind, text}]; kind is "kw", "fn", "str", "cm" or "" (plain). Joining the texts gives sql back.
export function tokenize(sql) {
  const out = [];
  const push = (kind, text) => {
    const last = out[out.length - 1];
    if (last && last.kind === kind && kind === "") last.text += text;
    else out.push({kind, text});
  };
  let i = 0;
  while (i < sql.length) {
    let text = at(COMMENT, sql, i);
    if (text !== null) { push("cm", text); i += text.length; continue; }
    text = at(STRING, sql, i);
    if (text !== null) { push("str", text); i += text.length; continue; }
    text = at(QUOTED, sql, i);
    if (text !== null) { push("", text); i += text.length; continue; }
    text = at(WORD, sql, i);
    if (text !== null) {
      const next = i + text.length;
      push(KEYWORDS.has(text.toLowerCase()) ? "kw" : at(CALL, sql, next) !== null ? "fn" : "", text);
      i = next;
      continue;
    }
    text = at(PLAIN, sql, i) ?? sql[i]; // a lone "-", "/", "[" that starts nothing special
    push("", text);
    i += text.length;
  }
  return out;
}

// A name as SQL text: bare when it is a plain word that is not a keyword, else in double quotes.
export function quoteName(name) {
  return /^[A-Za-z_][A-Za-z0-9_]*$/.test(name) && !KEYWORDS.has(name.toLowerCase()) ? name : `"${name.replaceAll('"', '""')}"`;
}

// A table or column as inserted: parts like ["main", "tracks"] (a leading "main" is left out), each quoted when needed.
export function nameText(...parts) {
  const list = parts.filter((p) => typeof p === "string" && p !== "");
  if (list.length > 1 && list[0] === "main") list.shift();
  return list.map(quoteName).join(".");
}

export const HISTORY_MAX = 20;

// The history after running `sql` at time `at` (ms): newest first, the same text once, at most HISTORY_MAX. Never changes `list`.
export function pushHistory(list, sql, at) {
  const key = sql.trim();
  if (!key) return list.slice();
  return [{sql, at}, ...list.filter((h) => h.sql.trim() !== key)].slice(0, HISTORY_MAX);
}

// Only well-formed entries of whatever was stored.
export function cleanHistory(raw) {
  if (!Array.isArray(raw)) return [];
  return raw.filter((h) => h && typeof h.sql === "string" && h.sql.trim() && typeof h.at === "number" && Number.isFinite(h.at)).slice(0, HISTORY_MAX);
}

// The text of a query on one line, cut after `max` characters.
export function oneLine(sql, max = 140) {
  const line = sql.replace(/\s+/g, " ").trim();
  return line.length > max ? `${line.slice(0, max)}…` : line;
}

// The first non-empty line, for the Saved list.
export function firstLine(sql) {
  return oneLine(sql.split("\n").find((l) => l.trim()) ?? "", 90);
}

// A time as the history shows it: HH:MM today, "yesterday", else the date. now: ms.
export function whenText(at, now = Date.now()) {
  const d = new Date(at);
  const t = new Date(now);
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(t) - day(d)) / 86400000);
  if (diff === 0) return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  if (diff === 1) return "yesterday";
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
