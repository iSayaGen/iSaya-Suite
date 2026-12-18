// Suggestions for the query editor, as pure functions (no DOM, so Node can run them). From the text before the caret and the schema
// the page already has, it finds what may be typed next: tables and views after FROM / JOIN (and after a comma in a FROM list),
// the columns of a table or alias after "x.", else the columns of the tables named in the query and then SQL keywords.
// There is no full parser: a token walk is enough for the words around the caret.
import {KEYWORDS, nameText, quoteName} from "./sqlhl.js";

// tables: [{schema, name, kind: "table" | "view", columns: [{name, type}]}] (the /diagram answer).
// An item: {kind: "table" | "view" | "column" | "function" | "keyword", name (shown), match (what the typed prefix is compared with),
//           insert (the text that replaces the prefix), type? (columns), hint? (functions), table? ({schema, name} of a table or view)}.

// The functions offered: a subset of the server's allow-list (isaya_db/adapters/sqlite_query.py FUNCTIONS; a test keeps it so).
// "name(args)": the name is what is inserted (with "("), the whole text is the hint shown on the right.
const FUNCTION_HINTS = `abs(x) avg(x) ceil(x) coalesce(a, b) concat(a, b) concat_ws(sep, a, b) count(x) date(t) datetime(t) dense_rank()
degrees(x) exp(x) first_value(x) floor(x) format(fmt, x) group_concat(x) hex(x) ifnull(a, b) iif(c, a, b) instr(s, sub) json_array_length(j)
json_extract(j, path) json_group_array(x) json_object(k, v) json_type(j) json_valid(j) julianday(t) lag(x) last_value(x) lead(x) length(s)
ln(x) log(x) lower(s) ltrim(s) max(x) min(x) mod(a, b) nullif(a, b) ntile(n) pi() pow(a, b) power(a, b) printf(fmt, x) quote(x) radians(x)
random() rank() replace(s, a, b) round(x, n) row_number() rtrim(s) sign(x) sqrt(x) string_agg(x, sep) strftime(fmt, t) substr(s, i, n)
sum(x) time(t) total(x) trim(s) trunc(x) typeof(x) unicode(s) unixepoch(t) upper(s)`.split(/\s+(?=[a-z_0-9]+\()/);
export const FUNCTIONS = FUNCTION_HINTS.map((h) => h.slice(0, h.indexOf("(")));

// Keywords that are nearly always followed by a second word are offered as one item: typed word -> the pair.
const PAIRS = {group: "by", order: "by", left: "join", right: "join", inner: "join", cross: "join", full: "join", natural: "join"};
// What may follow a table name in FROM / JOIN (a new word there may also be an alias, so only these are offered).
const CLAUSE_WORDS = ["where", "join", "left", "right", "inner", "cross", "full", "natural", "on", "using", "as", "group", "order", "having",
  "limit", "union", "intersect", "except"];

const TOKEN = new RegExp([
  "(\\s+)", // 1 whitespace
  "(--[^\\n]*|/\\*[\\s\\S]*?(?:\\*/|$))", // 2 comment
  "('(?:[^']|'')*(?:'|$))", // 3 string
  "(\"(?:[^\"]|\"\")*(?:\"|$)|`(?:[^`]|``)*(?:`|$)|\\[[^\\]\\n]*(?:\\]|$))", // 4 quoted name
  "([A-Za-z_][A-Za-z0-9_$]*)", // 5 word
  "([0-9]+)", // 6 number
  "([\\s\\S])", // 7 any other character
].join("|"), "g");
const KINDS = ["ws", "cm", "str", "quoted", "word", "num", "punct"];

// The query box runs reading statements only: these are never suggested.
const STATEMENT_START = ["select", "values", "with"];
const WRITE_ONLY = new Set(("abort action add after alter always analyze attach autoincrement before begin cascade check commit conflict constraint " +
  "create database deferrable deferred delete detach drop each exclusive fail foreign generated ignore immediate index initially " +
  "insert instead key plan pragma primary query references reindex release rename replace restrict returning rollback row savepoint " +
  "set stored table temp temporary transaction trigger update vacuum view virtual without").split(" "));

// Clause words: the nearest one before a comma says what the list is.
const CLAUSE = new Set(["select", "from", "where", "group", "order", "having", "on", "using", "join", "limit", "set", "union",
  "intersect", "except", "returning", "values", "with"]);
const KIND_ORDER = {table: 0, view: 1, column: 2, function: 3, keyword: 4};

export function tokens(text) {
  const out = [];
  TOKEN.lastIndex = 0;
  let m;
  while ((m = TOKEN.exec(text)) !== null) {
    if (m[0] === "") { TOKEN.lastIndex++; continue; }
    const i = m.findIndex((x, k) => k > 0 && x !== undefined) - 1;
    out.push({t: KINDS[i], text: m[0], start: m.index, end: m.index + m[0].length});
  }
  return out;
}

// The name a word or quoted token stands for ("a""b" -> a"b), or null.
function ident(tok) {
  if (!tok) return null;
  if (tok.t === "word") return tok.text;
  if (tok.t !== "quoted") return null;
  const open = tok.text[0];
  const close = open === "[" ? "]" : open;
  const body = tok.text.slice(1, tok.text.length > 1 && tok.text.endsWith(close) ? -1 : undefined);
  return open === "[" ? body : body.replaceAll(open + open, open);
}

// A name that can be a table or alias in a FROM list: a quoted name, or a bare word that is not a keyword.
const nameTok = (tok) => !!tok && (tok.t === "quoted" || (tok.t === "word" && !KEYWORDS.has(tok.text.toLowerCase())));
const word = (tok) => (tok && tok.t === "word" ? tok.text.toLowerCase() : null);
const isP = (tok, c) => !!tok && tok.t === "punct" && tok.text === c;
const same = (a, b) => a.toLowerCase() === b.toLowerCase();

function findTable(tables, schema, name) {
  const hits = tables.filter((t) => same(t.name, name) && (schema === null || same(t.schema, schema)));
  return hits.find((t) => t.schema === "main") ?? hits[0] ?? null;
}

// Reads a table reference at sig[j]: [schema.]name [[AS] alias]. -> {table, alias, next} or null.
function readRef(sig, j, tables) {
  if (!nameTok(sig[j])) return null;
  let schema = null;
  let name = ident(sig[j]);
  let k = j + 1;
  if (isP(sig[k], ".") && nameTok(sig[k + 1])) { schema = name; name = ident(sig[k + 1]); k += 2; }
  let alias = null;
  if (word(sig[k]) === "as") {
    k++;
    if (nameTok(sig[k])) alias = ident(sig[k++]);
  } else if (nameTok(sig[k])) alias = ident(sig[k++]);
  return {table: findTable(tables, schema, name), alias, next: k};
}

// Every table reference after a FROM or JOIN (and after commas in a FROM list) in the whole text: [{table | null, alias | null}].
export function references(text, tables) {
  const sig = tokens(text).filter((t) => t.t !== "ws" && t.t !== "cm");
  const refs = [];
  for (let i = 0; i < sig.length; i++) {
    const w = word(sig[i]);
    if (w !== "from" && w !== "join") continue;
    let j = i + 1;
    for (;;) {
      const ref = readRef(sig, j, tables);
      if (!ref) break;
      refs.push(ref);
      j = ref.next;
      if (w === "from" && isP(sig[j], ",")) { j++; continue; }
      break;
    }
  }
  return refs;
}

// alias (lower case) -> table, for the references that have an alias.
export function aliasMap(text, tables) {
  const map = new Map();
  for (const r of references(text, tables)) if (r.alias && r.table) map.set(r.alias.toLowerCase(), r.table);
  return map;
}

// Is the comma at sig[at] part of a FROM list (the nearest clause word before it, outside parentheses, is FROM)?
function inFromList(sig, at) {
  let depth = 0;
  for (let k = at - 1; k >= 0; k--) {
    if (isP(sig[k], ")")) depth++;
    else if (isP(sig[k], "(")) { if (depth === 0) return false; depth--; }
    else if (depth === 0 && sig[k].t === "word" && CLAUSE.has(sig[k].text.toLowerCase())) return sig[k].text.toLowerCase() === "from";
  }
  return false;
}

const label = (t) => (t.schema && t.schema !== "main" ? `${t.schema}.${t.name}` : t.name);
const tableItem = (t) => ({kind: t.kind === "view" ? "view" : "table", name: label(t), match: t.name, insert: nameText(t.schema, t.name),
  table: {schema: t.schema, name: t.name}});
const columnItems = (t) => t.columns.map((c) => ({kind: "column", name: c.name, match: c.name, insert: quoteName(c.name), type: c.type || ""}));

// The text of a keyword as inserted: in the case the typed prefix suggests (lower when it has only lower case letters).
const keywordCase = (w, prefix) => (/[a-z]/.test(prefix) && !/[A-Z]/.test(prefix) ? w.toLowerCase() : w.toUpperCase());

const keywordItem = (k, prefix) => {
  const pair = PAIRS[k];
  return {kind: "keyword", name: pair ? `${k} ${pair}`.toUpperCase() : k.toUpperCase(), match: k, second: pair,
    insert: keywordCase(pair ? `${k} ${pair}` : k, prefix)};
};
const functionItems = (prefix) => FUNCTION_HINTS.map((h, i) => ({kind: "function", name: `${FUNCTIONS[i]}(`, match: FUNCTIONS[i],
  insert: keywordCase(FUNCTIONS[i], prefix) + "(", hint: h}));

// Is the caret right after a complete table reference of a FROM / JOIN clause (a word typed here may be an alias or the next clause)?
function afterTableRef(sig, n, tables) {
  let depth = 0;
  for (let k = n - 1; k >= 0; k--) {
    if (isP(sig[k], ")")) depth++;
    else if (isP(sig[k], "(")) { if (depth === 0) return false; depth--; }
    else if (depth === 0 && sig[k].t === "word" && CLAUSE.has(sig[k].text.toLowerCase())) {
      const w = sig[k].text.toLowerCase();
      if (w !== "from" && w !== "join") return false;
      let j = k + 1;
      for (;;) {
        const ref = readRef(sig, j, tables);
        if (!ref) return false;
        j = ref.next;
        if (w === "from" && isP(sig[j], ",")) { j++; continue; }
        return j === n;
      }
    }
  }
  return false;
}

// Does the text before the caret end inside a comment or a string? Then nothing is offered.
function insideLiteral(last) {
  if (!last) return false;
  if (last.t === "cm") return last.text.startsWith("--") || !(last.text.length >= 4 && last.text.endsWith("*/"));
  if (last.t === "str") return !/^'(?:[^']|'')*'$/.test(last.text);
  return false;
}

// What to offer at `caret` in `text`. Returns null, or {from, to, prefix, context, items}: the typed prefix is text[from, caret) and
// is replaced (with the rest of its word, up to `to`) by an item's `insert`. force: Ctrl+Space (an empty prefix and any place are fine).
export function suggest(text, caret, tables, {force = false} = {}) {
  const before = text.slice(0, caret);
  const toks = tokens(before);
  const last = toks[toks.length - 1];
  if (insideLiteral(last)) return null;

  let from = caret;
  let prefix = "";
  let cut = toks.length;
  if (last && last.t === "word") { from = last.start; prefix = last.text; cut = toks.length - 1; }
  else if (last && last.t === "quoted" && /^"(?:[^"]|"")*$/.test(last.text)) { // a "quoted name being typed
    from = last.start;
    prefix = last.text.slice(1).replaceAll('""', '"');
    cut = toks.length - 1;
  } else if (last && (last.t === "num" || (last.t === "quoted" && !force))) return null;
  const sig = toks.slice(0, cut).filter((t) => t.t !== "ws" && t.t !== "cm");
  const n = sig.length;

  let context = "general";
  let items = [];
  const refs = references(text, tables);
  const tablesAll = tables.filter((t) => t.kind === "table" || t.kind === "view");

  if (isP(sig[n - 1], ".") && nameTok(sig[n - 2])) {
    const q = ident(sig[n - 2]);
    const schema = isP(sig[n - 3], ".") && nameTok(sig[n - 4]) ? ident(sig[n - 4]) : null;
    const byAlias = schema === null ? refs.find((r) => r.alias && r.table && same(r.alias, q)) : null;
    const t = byAlias?.table ?? findTable(tables, schema, q);
    if (t) { context = "columns"; items = columnItems(t); }
    else if (schema === null && tablesAll.some((x) => same(x.schema, q))) {
      context = "tables";
      items = tablesAll.filter((x) => same(x.schema, q)).map(tableItem);
    } else return null;
  } else {
    const prev = sig[n - 1];
    const w = word(prev);
    const fromList = isP(prev, ",") && inFromList(sig, n - 1);
    if (w === "from" || w === "join" || fromList) { context = "tables"; items = tablesAll.map(tableItem); }
    else if (w === "as") context = "alias"; // a new name: nothing to suggest unless asked for
    else if (afterTableRef(sig, n, tables) && !force) {
      context = "clause"; // after FROM plays: an alias or the next clause; only clause words
      items = CLAUSE_WORDS.map((k) => keywordItem(k, prefix));
    } else {
      context = afterTableRef(sig, n, tables) ? "clause" : "general";
      const statementStart = n === 0 || isP(prev, ";");
      const seen = new Set();
      for (const r of refs) {
        if (!r.table || seen.has(r.table)) continue;
        seen.add(r.table);
        items.push(...columnItems(r.table));
      }
      const names = new Set();
      items = items.filter((c) => !names.has(c.name.toLowerCase()) && names.add(c.name.toLowerCase()));
      if (statementStart) items = [];
      else if (context === "general") items.push(...functionItems(prefix));
      const fn = new Set(FUNCTIONS);
      // Only words a reading query can use: a statement starts with SELECT / WITH / VALUES (decision 0003), and words that
      // only change data or schema are never offered.
      const words = statementStart ? STATEMENT_START : [...KEYWORDS].filter((k) => !WRITE_ONLY.has(k)).sort();
      for (const k of words) if (!(context === "general" && !statementStart && fn.has(k))) items.push(keywordItem(k, prefix));
    }
  }

  if (!force) {
    // By itself the list opens after a typed letter, or after the dot that follows a name.
    if (context === "alias" || (prefix === "" && !isP(sig[n - 1], "."))) return null;
  }
  const low = prefix.toLowerCase();
  const ranked = items
    .map((item, i) => ({item, i}))
    .filter(({item}) => item.match.toLowerCase().startsWith(low))
    .map((x) => ({...x, score: x.item.match === prefix ? 0 : x.item.match.startsWith(prefix) ? 1 : x.item.match.toLowerCase() === low ? 0 : 2}))
    // then the kind, then (once something is typed) the shorter name, which is the closer match, then the schema's own order
    .sort((a, b) => a.score - b.score || KIND_ORDER[a.item.kind] - KIND_ORDER[b.item.kind]
      || (low ? a.item.match.length - b.item.match.length : 0) || a.i - b.i)
    .map((x) => x.item);
  if (!ranked.length) return null;
  if (!force && ranked.every((x) => x.insert === prefix)) return null; // what is typed is already the only choice
  const to = from === caret || prefix === "" ? caret : caret + (/^[A-Za-z0-9_$]*/.exec(text.slice(caret))[0].length);
  const rest = text.slice(to);
  for (const item of ranked) {
    // GROUP| BY already there: only the first word is written; count|( already has its bracket: the caret goes past it (see query.js)
    if (item.second && new RegExp(`^\\s+${item.second}\\b`, "i").test(rest)) item.insert = item.insert.split(" ")[0];
  }
  return {from, to, prefix, context, items: ranked};
}
