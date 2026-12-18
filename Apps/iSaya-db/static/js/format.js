// How values look: cells (design C1), counts, sizes, and the sentences for errors.
import {el} from "./dom.js";

export const CUT = 60; // characters of a long text shown in a cell
const NBSP = " ";

// 5210 -> "5 210" (a no-break space); a short form for estimates: ~100k.
export function formatCount(n, exact = true) {
  if (exact) return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
  return `~${short(n)}`;
}

// 6140 -> "6.1k"; 812 -> "812"; 100000 -> "100k"; 2500000 -> "2.5M".
export function short(n) {
  if (n < 1000) return String(n);
  const [value, unit] = n < 1e6 ? [n / 1e3, "k"] : [n / 1e6, "M"];
  const text = value < 10 ? value.toFixed(1) : String(Math.round(value));
  return `${text.replace(/\.0$/, "")}${unit}`;
}

// 12700 bytes -> "12.4 KB"
export function humanSize(bytes) {
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
  return `${i === 0 ? value : value.toFixed(1).replace(/\.0$/, "")} ${units[i]}`;
}

const DATE_NAME = /(_at|_on|_date|_time)$|^(date|time)$/i;
const SECONDS_MAX = 4102444800; // 2100-01-01

// An ISO date for a plausible unix time (seconds or milliseconds, 1970 to 2100) in a column named like a date, else null.
export function unixDate(name, n) {
  if (!DATE_NAME.test(name) || typeof n !== "number" || !Number.isFinite(n) || n < 0) return null;
  const ms = n <= SECONDS_MAX ? n * 1000 : n <= SECONDS_MAX * 1000 ? n : null;
  return ms === null ? null : new Date(ms).toISOString().slice(0, 10);
}

// Plain text of a value, for pills and titles.
export function valueText(v) {
  if (v === null) return "NULL";
  if (typeof v === "object") {
    if ("$int" in v) return v.$int;
    if ("$float" in v) return v.$float;
    if ("$blob" in v) return `BLOB ${humanSize(v.$blob)}`;
    if ("$text" in v) return v.$text;
  }
  return String(v);
}

function cut(text) {
  let head = text.slice(0, CUT);
  if (/[\ud800-\udbff]$/.test(head)) head = head.slice(0, -1); // not in the middle of a surrogate pair
  return head;
}

const tag = (cls, text, title) => el("span", {class: `tag ${cls}`, title}, text);

// One cell: {cls, nodes}. cls "num" aligns right in mono.
export function renderCell(v, name) {
  if (v === null) return {cls: "", nodes: [el("span", {class: "null1"}, "NULL")]};
  if (typeof v === "number") {
    const date = unixDate(name, v);
    return {cls: "num", nodes: [String(v), date && el("span", {class: "meta"}, date)]};
  }
  if (typeof v === "string") {
    if (v === "") return {cls: "", nodes: [tag("t-empty", "EMPTY")]};
    if (v.length <= CUT) return {cls: "", nodes: [v]};
    const head = cut(v);
    return {cls: "long", nodes: [el("span", {class: "head"}, head), tag("t-more", `+${short(v.length - head.length)}`)]};
  }
  if ("$int" in v) return {cls: "num", nodes: [v.$int]};
  if ("$float" in v) return {cls: "num", nodes: [v.$float]};
  if ("$blob" in v) return {cls: "", nodes: [tag("t-blob", `BLOB ${humanSize(v.$blob)}`)]};
  if ("$text" in v) {
    const head = cut(v.$text);
    return {cls: "long", nodes: [el("span", {class: "head"}, head), tag("t-more", `+${short(v.len - head.length)}`)]};
  }
  return {cls: "", nodes: [String(v)]};
}

// An error from api.js as {kind: "bad"|"wait", title, text}. The server's own sentence (reason) is used when there is one.
export function describeError(e) {
  const code = e.body?.error || "";
  const text = e.body?.reason || e.message;
  if (e.status === 0) return {kind: "bad", title: "Server not reachable", text};
  if (e.status === 423 || code === "locked") return {kind: "wait", title: "Busy", text};
  if (e.status === 504 || code === "timeout") return {kind: "wait", title: "Took too long", text};
  if (code === "not_sqlite") return {kind: "bad", title: "Not a SQLite file", text};
  if (code === "gone" || code === "unknown_source") return {kind: "bad", title: "File gone", text};
  if (e.status === 409) return {kind: "bad", title: "Needs recovery", text};
  if (code === "cantopen") return {kind: "bad", title: "Cannot open", text};
  if (code === "corrupt") return {kind: "bad", title: "Damaged file", text};
  if (e.status === 422) return {kind: "bad", title: "Path refused", text};
  return {kind: "bad", title: "Something went wrong", text};
}
