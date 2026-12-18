// The colours of code boxes, for the read view and the editor alike. No DOM. One regular expression per language and one pass over the raw
// text, so a span never lands inside another match, and a string or comment over several lines stays one span.
//
// hlParts(code, lang)   what to colour: {from, to, cls}, in order. An unknown language gives []. cls:
//                       cm comment, st string, kw keyword, fn function or command, vr variable, nu number.
//
// Files are untrusted, so no pattern may slow down on a long run of one character: a lookbehind that can scan far sits behind a cheap check
// of the next character, and a word is only tried at its start. tests/js/highlight.test.mjs holds every language to that.

const words = list => String.raw`\b(?:${list.replaceAll(" ", "|")})\b`;
const NUMBER = String.raw`\b(?:0[xX][\da-fA-F_]+|0[bBoO][\d_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b`;
const CALL = String.raw`\b[A-Za-z_]\w*(?=[ \t]*\()`;
const DOUBLE = String.raw`"(?:[^"\\\n]|\\.)*"?`;
const SINGLE = String.raw`'(?:[^'\\\n]|\\.)*'?`;
const BLOCK_COMMENT = String.raw`/\*[\s\S]*?(?:\*/|$)`;
const DASH_FLAG = String.raw`(?<=\s)--?[a-zA-Z][\w-]*`;

// The order of the keys is the order of the alternatives: what comes first wins at the same place.
const LANGUAGES = {
  python: {
    cm: "#[^\\n]*",
    st: String.raw`(?<!\w)[rRbBuUfF]{0,2}(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|${DOUBLE}|${SINGLE})`,
    kw: words("False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield"),
    vr: words("self cls"),
    fn: String.raw`@[A-Za-z_][\w.]*|(?=\w)(?<=\bclass[ \t]+)\w+|${CALL}`,
  },
  powershell: {
    flags: "i",
    cm: String.raw`<#[\s\S]*?(?:#>|$)|#[^\n]*`,
    st: String.raw`@"[\s\S]*?(?:"@|$)|@'[\s\S]*?(?:'@|$)|"(?:[^"${"`"}\n]|${"`"}.)*"?|'[^'\n]*'?`,
    vr: String.raw`\$(?:env:)?\w+|\$\{[^}\n]*\}|${DASH_FLAG}`,
    kw: words("begin break catch class continue do else elseif end exit filter finally for foreach function if in param process return switch throw try until while"),
    fn: String.raw`\b(?:Add|Clear|ConvertFrom|ConvertTo|Copy|Export|ForEach|Format|Get|Group|Import|Invoke|Join|Measure|Move|New|Out|Read|Remove|Rename|Select|Set|Sort|Split|Start|Stop|Test|Update|Where|Write)-\w+`,
  },
  bash: {
    cm: String.raw`(?<![\w$\\])#[^\n]*`,
    st: String.raw`${DOUBLE}|'[^'\n]*'?`,
    vr: String.raw`\$\{[^}\n]*\}|\$\w+|\$[@#?*!$-]|${DASH_FLAG}`,
    kw: words("case do done elif else esac export fi for function if in local readonly return then until while"),
    fn: words("apt awk bash brew cat cd chmod chown cp curl docker echo git grep head kill ls mkdir mv node npm pip pip3 printf ps pwd python python3 rm sed source sudo tail tar touch uv wget which"),
  },
  json: {
    fn: String.raw`"(?:[^"\\\n]|\\.)*"(?=[ \t]*:)`,
    st: DOUBLE,
    cm: "//[^\\n]*",
    kw: words("true false null"),
  },
  javascript: {
    cm: String.raw`//[^\n]*|${BLOCK_COMMENT}`,
    st: String.raw`${DOUBLE}|${SINGLE}|${"`"}(?:[^${"`"}\\]|\\[\s\S])*${"`"}?`,
    kw: words("as async await break case catch class const continue default delete do else export extends false finally for from function if import in instanceof let new null of return static super switch this throw true try typeof undefined var void while yield"),
    fn: CALL,
  },
  sql: {
    flags: "i",
    cm: String.raw`--[^\n]*|${BLOCK_COMMENT}`,
    st: "'(?:[^']|'')*'?",
    kw: words("add all alter and as asc begin between by case check commit constraint create default delete desc distinct drop else end exists foreign from group having if in index inner insert into is join key left like limit not null offset on or order outer primary references right rollback select set table then transaction union unique update values view when where with"),
    fn: CALL,
  },
  html: {
    cm: String.raw`<!--[\s\S]*?(?:-->|$)`,
    st: String.raw`(?=["'])(?<==\s*)(?:"[^"]*"?|'[^']*'?)`,
    kw: String.raw`</?[A-Za-z][\w:-]*|/?>`,
    fn: String.raw`(?<=\s)[A-Za-z_:@][\w:.-]*(?=[ \t]*=)`,
    nu: null,
  },
  css: {
    cm: BLOCK_COMMENT,
    st: `${DOUBLE}|${SINGLE}`,
    kw: "@[\\w-]+|!important",
    vr: String.raw`--[\w-]+|#[\da-fA-F]{3,8}\b`,
    fn: String.raw`(?<![\w-])[a-zA-Z-]+(?=[ \t]*:[ \t])`,
    nu: String.raw`(?<![\w#-])\d*\.?\d+(?:px|r?em|%|vh|vw|ms|s|deg|fr)?`,
  },
  yaml: {
    cm: String.raw`(?<!\S)#[^\n]*`,
    fn: String.raw`(?<![^\n])[ \t]*(?:- +)?[\w.-]+(?=[ \t]*:(?:\s|$))`,
    st: String.raw`(?<!\w)(?:${DOUBLE}|${SINGLE})`,
    kw: words("true false yes no null on off"),
  },
};

const ALIASES = new Map(Object.entries({
  ps1: "powershell", pwsh: "powershell", py: "python", python3: "python", sh: "bash", shell: "bash", zsh: "bash",
  js: "javascript", jsx: "javascript", mjs: "javascript", ts: "javascript", tsx: "javascript", typescript: "javascript",
  jsonc: "json", htm: "html", xml: "html", svg: "html", scss: "css", yml: "yaml",
}));

function compile({flags = "", ...parts}) {
  const groups = Object.entries({nu: NUMBER, ...parts}).filter(([, source]) => source);
  const last = groups.findIndex(([name]) => name === "nu"); // numbers come last, whatever the order of the keys
  groups.push(...groups.splice(last, 1));
  return new RegExp(groups.map(([name, source]) => `(?<${name}>${source})`).join("|"), `g${flags}`);
}

const GRAMMARS = new Map(Object.entries(LANGUAGES).map(([name, parts]) => [name, compile(parts)]));

export function hlParts(code, lang) {
  const name = String(lang).toLowerCase();
  const rx = GRAMMARS.get(ALIASES.get(name) ?? name);
  if (!rx) return [];
  return [...code.matchAll(rx)].map(m => ({from: m.index, to: m.index + m[0].length, cls: Object.keys(m.groups).find(key => m.groups[key] !== undefined)}));
}
