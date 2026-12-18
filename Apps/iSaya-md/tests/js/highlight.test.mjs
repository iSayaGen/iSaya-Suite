import assert from "node:assert/strict";
import {test} from "node:test";

import {hlParts} from "../../static/js/highlight.js";
import {OWN_CLASSES, hl} from "../../static/js/markdown.js";

const marks = (code, lang) => hlParts(code, lang).map(part => [code.slice(part.from, part.to), part.cls]);

test("python: keywords, calls, strings, comments and numbers all get a colour", () => {
  const code = 'def show(animal):\n  if animal:\n    print(f"Name: {animal[\'name\']}")  # note\n    return 1\n';
  assert.deepEqual(marks(code, "python"), [
    ["def", "kw"], ["show", "fn"], ["if", "kw"], ["print", "fn"], ["f\"Name: {animal['name']}\"", "st"], ["# note", "cm"], ["return", "kw"], ["1", "nu"],
  ]);
});

test("python: single quotes, a # in a string, True and None, self, a decorator, a class name", () => {
  assert.deepEqual(marks("x = 'a # b'", "python"), [["'a # b'", "st"]]);
  assert.deepEqual(marks("y = True or None", "python"), [["True", "kw"], ["or", "kw"], ["None", "kw"]]);
  assert.deepEqual(marks("self.go()", "python"), [["self", "vr"], ["go", "fn"]]);
  assert.deepEqual(marks("@dataclass\nclass Animal:", "python"), [["@dataclass", "fn"], ["class", "kw"], ["Animal", "fn"]]);
});

test("a string or a comment over several lines stays one span", () => {
  assert.deepEqual(marks('"""one\ntwo"""\nx = 1', "python"), [['"""one\ntwo"""', "st"], ["1", "nu"]]);
  assert.deepEqual(marks('"""never closed\nstill text', "python"), [['"""never closed\nstill text', "st"]]);
  assert.deepEqual(marks("/* a\nb */ let x", "js"), [["/* a\nb */", "cm"], ["let", "kw"]]);
  assert.deepEqual(marks("<# a\nb #>", "powershell"), [["<# a\nb #>", "cm"]]);
});

test("powershell: commands, flags, variables and keywords, in any case", () => {
  assert.deepEqual(marks("Get-ChildItem -Path $env:TEMP # look", "pwsh"), [["Get-ChildItem", "fn"], ["-Path", "vr"], ["$env:TEMP", "vr"], ["# look", "cm"]]);
  assert.deepEqual(marks("IF ($x) { 'a' }", "ps1"), [["IF", "kw"], ["$x", "vr"], ["'a'", "st"]]);
});

test("bash: commands and variables, and $# is no comment", () => {
  assert.deepEqual(marks('echo "$HOME" # c', "bash"), [["echo", "fn"], ['"$HOME"', "st"], ["# c", "cm"]]);
  assert.deepEqual(marks("echo $#", "sh"), [["echo", "fn"], ["$#", "vr"]]);
});

test("json: keys differ from values", () => {
  assert.deepEqual(marks('{"a": "b", "n": 1.5, "t": true}', "json"), [['"a"', "fn"], ['"b"', "st"], ['"n"', "fn"], ["1.5", "nu"], ['"t"', "fn"], ["true", "kw"]]);
});

test("sql, html, css and yaml", () => {
  assert.deepEqual(marks("select a FROM t -- c", "sql"), [["select", "kw"], ["FROM", "kw"], ["-- c", "cm"]]);
  assert.deepEqual(marks('<a href="x">don\'t</a>', "html"), [["<a", "kw"], ["href", "fn"], ['"x"', "st"], [">", "kw"], ["</a", "kw"], [">", "kw"]]);
  assert.deepEqual(marks("a{color: #fff; margin: 2px}", "css"), [["color", "fn"], ["#fff", "vr"], ["margin", "fn"], ["2px", "nu"]]);
  assert.deepEqual(marks("name: 'x' # c\non: true", "yml"), [["name", "fn"], ["'x'", "st"], ["# c", "cm"], ["on", "fn"], ["true", "kw"]]);
});

test("a language it does not know gets no colours, whatever its name", () => {
  for (const lang of ["text", "go", "", "constructor", "__proto__", "toString"]) assert.deepEqual(hlParts("if x:", lang), []);
  assert.equal(hl("<", "constructor"), "&lt;");
});

const LANGS = ["python", "powershell", "bash", "json", "javascript", "sql", "html", "css", "yaml"];

test("parts are in order, never overlap and are never empty", () => {
  const code = `# a\n"b" 'c' \`d\` /* e */ -- f\nif (x) { y = 1; } <p class="z">\n$v -flag Get-Item: value\n`;
  for (const lang of LANGS) {
    let last = 0;
    for (const part of hlParts(code, lang)) {
      assert.ok(part.from >= last && part.to > part.from, `${lang} at ${part.from}`);
      assert.ok(OWN_CLASSES.includes(part.cls), `${lang}: the read view's net would strip ${part.cls}`);
      last = part.to;
    }
  }
});

test("every colour passes the read view's net, which keeps only classes it knows", () => {
  for (const name of ["cm", "st", "kw", "fn", "vr", "nu"]) assert.ok(OWN_CLASSES.includes(name), name);
});

test("a long run of one character takes no noticeable time", () => {
  const size = 200_000;
  const runs = [" ", "a", "1", '"', "'", "`", "#", "/*", "<!--", "<#", "=", "=\"", ":", "a:", "- ", "-", "\\", "$", "@", "<a ", "\n", " \n", "class "];
  for (const lang of LANGS) {
    for (const run of runs) {
      const start = performance.now();
      hlParts(run.repeat(Math.ceil(size / run.length)), lang);
      const took = performance.now() - start;
      assert.ok(took < 1500, `${lang}, a run of ${JSON.stringify(run)}: ${Math.round(took)} ms`);
    }
  }
});
