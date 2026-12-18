// The editing helpers on real EditorState objects: the exact text after each insert, the cursor, undo, and the bytes of CRLF and mixed files.
// ‸ marks the cursor in a text; ⟦ ⟧ mark a selection.
import assert from "node:assert/strict";
import {test} from "node:test";

import {EditorSelection, EditorState, ensureSyntaxTree, undo} from "../../static/vendor/isaya-vendor.js";
import {editorExtensions, editorKeymap} from "../../static/js/editor.js";
import {isDirty, openText, textToSave} from "../../static/js/editor-bytes.js";
import {CALLOUTS, CODE_LANGS, addColumn, addRow, blockInsert, boldSpec, calloutItems, codeItems, linkSpec, menuKey, menuOpen, slashAllowed, slashItems, snippet, typedSpec} from "../../static/js/insert.js";
import {blockStarts, cellPos, nextBlock, prevBlock, snapToCell, tableAt} from "../../static/js/structure.js";

const LIVE = {ctx: {}, final: html => html};

function open(marked) {
  let text = marked;
  let selection = {anchor: 0};
  if (text.includes("⟦")) {
    const from = text.indexOf("⟦");
    text = text.replace("⟦", "");
    const to = text.indexOf("⟧");
    text = text.replace("⟧", "");
    selection = {anchor: from, head: to};
  } else if (text.includes("‸")) {
    selection = {anchor: text.indexOf("‸")};
    text = text.replace("‸", "");
  }
  const base = openText(text);
  const state = EditorState.create({doc: base.doc, selection, extensions: editorExtensions(base, {live: LIVE})});
  ensureSyntaxTree(state, state.doc.length, 1000);
  return state;
}

const after = (state, spec) => state.update(spec).state;
const text = state => textToSave(state);
const picked = state => state.sliceDoc(state.selection.main.from, state.selection.main.to);
const block = (state, kind, arg) => after(state, blockInsert(state, snippet(kind, arg)));
const lf = string => string.replaceAll("\n", "\r\n");

test("the texts of the block inserts, on an empty document", () => {
  const cases = {
    h2: ["## Heading", "Heading"],
    h3: ["### Heading", "Heading"],
    list: ["- First item\n- Second item", "First item"],
    check: ["- [ ] First task\n- [ ] Second task", "First task"],
    table: ["| Column | Column | Column |\n|---|---|---|\n|  |  |  |\n|  |  |  |", "Column"],
  };
  for (const [kind, [expected, word]] of Object.entries(cases)) {
    const next = block(open("‸"), kind);
    assert.equal(text(next), expected, kind);
    assert.equal(picked(next), word, kind);
  }
  assert.equal(text(block(open("‸"), "code", "powershell")), "```powershell\n# your command\n```");
  assert.equal(picked(block(open("‸"), "code", "powershell")), "# your command");
  assert.equal(text(block(open("‸"), "code", "python")), "```python\n# your code\n```");
  assert.equal(text(block(open("‸"), "code", "json")), "```json\n{ }\n```");
  assert.equal(text(block(open("‸"), "code", "bash")), "```bash\n...\n```");
  assert.equal(text(block(open("‸"), "code", "text")), "```text\n...\n```");
  const callout = block(open("‸"), "callout", "WARNING");
  assert.equal(text(callout), "> [!WARNING]\n> Write the warning here.");
  assert.equal(picked(callout), "Write the warning here.");
  assert.equal(text(block(open("‸"), "hr")), "---\n");
  assert.deepEqual(CODE_LANGS, ["powershell", "python", "bash", "json", "text"]);
  assert.deepEqual(CALLOUTS.map(c => c[0]), ["NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION"]);
});

test("a Divider leaves the cursor on an empty line below it", () => {
  const next = block(open("‸"), "hr");
  assert.equal(next.selection.main.head, 4);
  assert.equal(next.doc.lineAt(4).text, "");
  const between = block(open("para\n\n‸\n\nnext"), "hr");
  assert.equal(text(between), "para\n\n---\n\nnext");
  assert.equal(between.doc.lineAt(between.selection.main.head).text, "");
  assert.equal(between.selection.main.head, 10);
});

test("an insert goes where the cursor is, with one blank line around it", () => {
  const cases = [
    ["‸\n", "## Heading\n"],
    ["para\n‸", "para\n\n## Heading\n"],
    ["para\n\n‸\n\nnext", "para\n\n## Heading\n\nnext"],
    ["para\n\n\n‸\nnext", "para\n\n\n## Heading\n\nnext"],
    ["one two\nthre‸e four\nfive", "one two\nthree four\nfive\n\n## Heading"],
    ["para‸\n", "para\n\n## Heading\n"],
    ["para‸", "para\n\n## Heading"],
    ["para‸\n\nnext", "para\n\n## Heading\n\nnext"],
    ["# T‸\nnext", "# T\n\n## Heading\n\nnext"],
    ["- a\n- b‸\n\nnext", "- a\n- b\n\n## Heading\n\nnext"],
    ["- a\n\n- b\n‸\n- c\n\nend", "- a\n\n- b\n\n- c\n\n## Heading\n\nend"],
    ["> q‸\n> r\n", "> q\n> r\n\n## Heading\n"],
    ["| a |\n|---|\n| 1‸ |\n\ntail", "| a |\n|---|\n| 1 |\n\n## Heading\n\ntail"],
    ["```\ncode\n‸\nmore\n```\nafter", "```\ncode\n\nmore\n```\n\n## Heading\n\nafter"],
    ["```\ncode‸", "```\ncode\n\n## Heading"],
    ["---\na: 1\n‸\nb: 2\n---\n# T", "---\na: 1\n\nb: 2\n---\n\n## Heading\n\n# T"],
    ["---\na: 1‸\n---\n", "---\na: 1\n---\n\n## Heading\n"],
    ["   \n‸x", "   \nx\n\n## Heading"],
  ];
  for (const [before, expected] of cases) {
    const marked = before.includes("‸") ? before : `${before}‸`;
    // the case "- a\n\n- b\n‸\n- c" has its cursor on a blank line inside a list; a marker with no text after it is fine
    const next = block(open(marked), "h2");
    assert.equal(text(next), expected, JSON.stringify(before));
    assert.equal(picked(next), "Heading", JSON.stringify(before));
  }
});

test("under a paragraph a Divider stays a divider, and never turns the paragraph into a heading", () => {
  const next = block(open("Some words‸\nand more"), "hr");
  assert.equal(text(next), "Some words\nand more\n\n---\n");
  const kinds = [];
  for (let node = ensureSyntaxTree(next, next.doc.length, 1000).topNode.firstChild; node; node = node.nextSibling) kinds.push(node.name);
  assert.deepEqual(kinds, ["Paragraph", "HorizontalRule"]);
  const below = block(open("Words‸\n\nnext"), "hr");
  assert.equal(text(below), "Words\n\n---\n\nnext");
});

test("nothing is put into code or front matter, whatever the kind", () => {
  for (const [kind, arg] of [["h2"], ["h3"], ["list"], ["check"], ["table"], ["code", "bash"], ["callout", "TIP"], ["hr"]]) {
    const code = block(open("```\ncode\n‸\nmore\n```\n"), kind, arg);
    assert.ok(text(code).startsWith("```\ncode\n\nmore\n```\n\n"), kind);
    const front = block(open("---\ntitle: x\n‸\nk: v\n---\nbody"), kind, arg);
    assert.ok(text(front).startsWith("---\ntitle: x\n\nk: v\n---\n\n"), kind);
  }
});

test("one Ctrl Z takes an insert back, and the document is byte-identical", () => {
  const originals = ["para\n\nnext\n", "para", "para\n", lf("one\ntwo\n\nthree\n"), "a\r\nb\nc\r\n# x\nd", "---\nk: v\n---\n"];
  for (const original of originals) {
    for (const [kind, arg] of [["h2"], ["table"], ["code", "json"], ["callout", "NOTE"], ["hr"], ["list"]]) {
      let state = open(original);
      state = state.update({selection: {anchor: 1}}).state;
      const done = block(state, kind, arg);
      assert.notEqual(text(done), original);
      let back = done;
      undo({state: done, dispatch: tr => { back = tr.state; }});
      assert.equal(text(back), original, `${kind} in ${JSON.stringify(original)}`);
      assert.equal(isDirty(back), false);
    }
  }
});

test("an insert is cut off from the typing before it, so one Ctrl Z takes back only the insert", () => {
  let state = open("para‸");
  state = state.update({changes: {from: 4, insert: "s"}, selection: {anchor: 5}, userEvent: "input.type"}).state;
  const done = block(state, "h2");
  let back = done;
  undo({state: done, dispatch: tr => { back = tr.state; }});
  assert.equal(text(back), "paras");
});

test("every insert is one transaction with an input userEvent", () => {
  const state = open("para‸");
  for (const spec of [blockInsert(state, snippet("h2")), linkSpec(state).spec, addColumn(open("| a |\n|---|\n‸| 1 |"))]) {
    const tr = state.update(spec);
    assert.ok(tr.isUserEvent("input"));
  }
});

test("CRLF stays CRLF: no bare LF is written by an insert", () => {
  const before = lf("one\n\ntwo\n");
  const state = open(before);
  const next = block(state.update({selection: {anchor: 1}}).state, "table");
  const out = text(next);
  assert.equal(out, lf("one\n\n| Column | Column | Column |\n|---|---|---|\n|  |  |  |\n|  |  |  |\n\ntwo\n"));
  assert.ok(!/(^|[^\r])\n/.test(out));
  const link = after(state, linkSpec(state).spec);
  assert.equal(text(link), "[[file-name]]" + before);
});

test("a mixed file: an insert takes the most common ending, and the old breaks stay as they were", () => {
  const before = "# a\r\n# b\nc\r\n";
  const state = open(before).update({selection: {anchor: 7}}).state;
  const out = text(block(state, "h2"));
  assert.equal(out, "# a\r\n# b\r\n\r\n## Heading\r\n\nc\r\n");
  assert.ok(out.startsWith("# a\r\n# b"));
  assert.ok(out.endsWith("\nc\r\n"));
});

test("a file that ends without a line break keeps ending without one; with one, keeps it", () => {
  assert.equal(text(block(open("a‸"), "list")), "a\n\n- First item\n- Second item");
  assert.equal(text(block(open("a‸\n"), "list")), "a\n\n- First item\n- Second item\n");
  assert.equal(text(block(open("a\n‸"), "list")), "a\n\n- First item\n- Second item\n");
  assert.equal(text(block(open("a\n\n‸"), "list")), "a\n\n- First item\n- Second item\n");
});

test("only the main selection counts for a block insert", () => {
  const base = openText("one\n\ntwo\n");
  const state = EditorState.create({doc: base.doc, selection: EditorSelection.create([EditorSelection.cursor(1), EditorSelection.cursor(8)], 0), extensions: editorExtensions(base, {live: LIVE})});
  ensureSyntaxTree(state, state.doc.length, 1000);
  const next = block(state, "h2");
  assert.equal(text(next), "one\n\n## Heading\n\ntwo\n");
  assert.equal(next.selection.ranges.length, 1);
});

// ---- inline

test("Bold wraps every selected range, and says what to do when nothing is selected", () => {
  const start = open("one ⟦two⟧ three");
  const next = after(start, boldSpec(start).spec);
  assert.equal(text(next), "one **two** three");
  assert.equal(picked(next), "two");
  assert.match(boldSpec(open("one ‸two")).note, /^Select some words first: Bold wraps them in \*\*…\*\*$/);
  assert.equal(boldSpec(open("one\n⟦two\nthree⟧")).note, "Select words inside one line");
  const base = openText("aa bb cc");
  const state = EditorState.create({doc: base.doc, selection: EditorSelection.create([EditorSelection.range(0, 2), EditorSelection.range(6, 8)], 1), extensions: editorExtensions(base, {live: LIVE})});
  const multi = after(state, boldSpec(state).spec);
  assert.equal(text(multi), "**aa** bb **cc**");
  assert.deepEqual(multi.selection.ranges.map(r => multi.sliceDoc(r.from, r.to)), ["aa", "cc"]);
});

test("[[Link]] goes in at the cursor with the name selected, or wraps the selection", () => {
  const bare = open("see ‸ here");
  const next = after(bare, linkSpec(bare).spec);
  assert.equal(text(next), "see [[file-name]] here");
  assert.equal(picked(next), "file-name");
  const selected = open("see ⟦notes⟧ here");
  const wrapped = after(selected, linkSpec(selected).spec);
  assert.equal(text(wrapped), "see [[notes]] here");
  assert.equal(picked(wrapped), "notes");
});

// ---- tables

const TABLE = "| a | b |\n|---|---|\n| 1 | 2 |\n";
const row = (marked, spec = addRow) => { const state = open(marked); return after(state, spec(state)); };

test("+ Row adds one line below the cursor's row, with as many cells as the header", () => {
  assert.equal(text(row(TABLE.replace("| 1", "| ‸1"))), "| a | b |\n|---|---|\n| 1 | 2 |\n|  |  |\n");
  assert.equal(text(row(`| a |‸ b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n`)), "| a | b |\n|---|---|\n|  |  |\n| 1 | 2 |\n| 3 | 4 |\n");
  assert.equal(text(row(`| a | b |\n|-‸--|---|\n| 1 | 2 |\n`)), "| a | b |\n|---|---|\n|  |  |\n| 1 | 2 |\n");
  assert.equal(text(row(`| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n| ‸4 | 5 | 6 |\nend`)), "| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n| 4 | 5 | 6 |\n|  |  |  |\nend");
});

test("+ Row puts the cursor in the first cell of the new row", () => {
  const next = row(TABLE.replace("| 1", "| ‸1"));
  assert.equal(next.selection.main.head, next.doc.line(4).from + 2);
});

test("+ Row works on a row with no trailing |, and on a short row", () => {
  assert.equal(text(row("| a | b\n|---|---\n| 1‸ | 2")), "| a | b\n|---|---\n| 1 | 2\n|  |  |");
  assert.equal(text(row("| a | b | c |\n|---|---|---|\n| 1‸ |\n")), "| a | b | c |\n|---|---|---|\n| 1 |\n|  |  |  |\n");
});

test("+ Column goes right of the cursor's column, in every row, and only adds", () => {
  const first = row(TABLE.replace("| 1", "| ‸1"), addColumn);
  assert.equal(text(first), "| a | Column | b |\n|---| --- |---|\n| 1 |  | 2 |\n");
  assert.equal(picked(first), "Column");
  assert.equal(first.selection.main.from, 6);
  const end = row(TABLE.replace("| 2", "| ‸2"), addColumn);
  assert.equal(text(end), "| a | b | Column |\n|---|---| --- |\n| 1 | 2 |  |\n");
  assert.equal(end.selection.main.from, 10);
  const middle = "| a | b | c |\n|---|---|---|\n| 1 | ‸2 | 3 |\n";
  assert.equal(text(row(middle, addColumn)), "| a | b | Column | c |\n|---|---| --- |---|\n| 1 | 2 |  | 3 |\n");
});

test("+ Column finds the column from any row, and right at a border", () => {
  const between = "| a | b |\n|---|---|\n| 1 | 2 |\n";
  const after0 = "| a | Column | b |\n|---| --- |---|\n| 1 |  | 2 |\n";
  assert.equal(text(row(between.replace("| a", "| ‸a"), addColumn)), after0); // on the header
  assert.equal(text(row(between.replace("|---|---|", "|-‸--|---|"), addColumn)), after0); // on the dash line
  assert.equal(text(row(between.replace("| 1 |", "| 1 ‸|"), addColumn)), after0); // just left of a border: still that column
  assert.equal(text(row(between.replace("| 1 |", "‸| 1 |"), addColumn)), after0); // in front of the row
  assert.equal(text(row(between.replace("| 1 | 2", "| 1 |‸ 2"), addColumn)), "| a | b | Column |\n|---|---| --- |\n| 1 | 2 |  |\n"); // just right of it: the next column
});

test("+ Column on a row with no trailing |, a short row, and a row with a trailing space", () => {
  assert.equal(text(row("| a | b\n|---|---\n| 1‸ | 2")), "| a | b\n|---|---\n| 1 | 2\n|  |  |");
  assert.equal(text(row("| a | b\n|---|---\n| 1 | ‸2", addColumn)), "| a | b | Column\n|---|--- | ---\n| 1 | 2 |  |");
  assert.equal(text(row("| a | b\n|---|---\n| 1‸ | 2", addColumn)), "| a | Column | b\n|---| --- |---\n| 1 |  | 2");
  assert.equal(text(row("| a | b | c‸ |\n|---|---|---|\n| 1 |\n", addColumn)), "| a | b | c | Column |\n|---|---|---| --- |\n| 1 |  |  |  |\n");
  assert.equal(text(row("| a | b | c |\n|---|---|---|\n| 1‸ |\n", addColumn)), "| a | Column | b | c |\n|---| --- |---|---|\n| 1 |  |\n");
  assert.equal(text(row("| a | b‸ | c |\n|---|---|---|\n| 1\n", addColumn)), "| a | b | Column | c |\n|---|---| --- |---|\n| 1 |  |  |\n");
  assert.equal(text(row("| a |\n|---|\n| ‸1 |  \n", addColumn)), "| a | Column |\n|---| --- |\n| 1 |  |  \n");
});

test("a \\| in a cell is text, and a | in a code span is a border, as in the parser and on GitHub", () => {
  const escaped = "| a \\| b | c |\n|---|---|\n| x \\| y |\n";
  assert.equal(text(row(escaped.replace("| x", "| ‸x"), addColumn)), "| a \\| b | Column | c |\n|---| --- |---|\n| x \\| y |  |\n");
  assert.equal(text(row(escaped.replace("| x", "| ‸x"))), "| a \\| b | c |\n|---|---|\n| x \\| y |\n|  |  |\n");
  const code = "| `a|b` | c |\n|---|---|---|\n| `x|y` |\n";
  assert.equal(text(row(code.replace("x|y", "x|‸y"), addColumn)), "| `a|b` | Column | c |\n|---|---| --- |---|\n| `x|y` |  |\n");
  const full = "| `a|b` | c |\n|---|---|---|\n| `x|y` | z |\n"; // three cells on both rows: one is added, none is padded
  assert.equal(text(row(full.replace("x|y", "x|‸y"), addColumn)), "| `a|b` | Column | c |\n|---|---| --- |---|\n| `x|y` |  | z |\n");
});

test("a table in a quote or a list keeps its prefix", () => {
  const quote = "> | a | b |\n> |---|---|\n> | ‸1 | 2 |\n\nafter";
  assert.equal(text(row(quote)), "> | a | b |\n> |---|---|\n> | 1 | 2 |\n>  |  |  |\n\nafter".replace(">  |  |  |", "> |  |  |"));
  assert.equal(text(row(quote, addColumn)), "> | a | Column | b |\n> |---| --- |---|\n> | 1 |  | 2 |\n\nafter");
  const list = "- item\n\n  | a | b |\n  |---|---|\n  | 1‸ | 2 |\n";
  assert.equal(text(row(list)), "- item\n\n  | a | b |\n  |---|---|\n  | 1 | 2 |\n  |  |  |\n");
  assert.equal(text(row(list, addColumn)), "- item\n\n  | a | Column | b |\n  |---| --- |---|\n  | 1 |  | 2 |\n");
});

test("a table in a CRLF file keeps CRLF, and undo gives the bytes back", () => {
  const original = lf("| a | b |\n|---|---|\n| 1 | 2 |\n");
  const state = open(original).update({selection: {anchor: 2}}).state;
  assert.equal(text(after(state, addRow(state))), lf("| a | b |\n|---|---|\n|  |  |\n| 1 | 2 |\n"));
  const done = after(state, addColumn(state));
  assert.equal(text(done), lf("| a | Column | b |\n|---| --- |---|\n| 1 |  | 2 |\n"));
  let back = done;
  undo({state: done, dispatch: tr => { back = tr.state; }});
  assert.equal(text(back), original);
});

test("outside a table + Row and + Column do nothing", () => {
  assert.equal(addRow(open("para‸")), null);
  assert.equal(addColumn(open("para‸")), null);
});

// ---- the "/" menu

test("/ opens only at the start of a line, with an empty selection, outside code, front matter and tables", () => {
  const yes = ["‸", "  ‸", "para\n\n‸", "para\n\n  ‸text", "- item\n\n‸", "```\ncode\n```\n‸", "---\nk: v\n---\n‸"];
  for (const marked of yes) assert.equal(slashAllowed(open(marked)), true, JSON.stringify(marked));
  const no = ["words ‸", "wor‸ds", "- ‸", "> ‸", "```\n‸\n```", "```\ncode\n‸", "---\nk: v\n‸\n---\n", "| a |\n|---|\n‸| 1 |", "    ‸code", "⟦a⟧b", "# ‸"];
  for (const marked of no) assert.equal(slashAllowed(open(marked)), false, JSON.stringify(marked));
  const base = openText("\n\n");
  const two = EditorState.create({doc: base.doc, selection: EditorSelection.create([EditorSelection.cursor(0), EditorSelection.cursor(1)]), extensions: editorExtensions(base, {live: LIVE})});
  assert.equal(slashAllowed(two), false);
});

test("the menu: letters filter, arrows move, Backspace removes a letter, and on an empty filter closes", () => {
  let menu = menuOpen(slashItems(), true);
  const key = (k, extra) => { const answer = menuKey(menu, {key: k, ...extra}); menu = answer.menu; return answer; };
  assert.equal(menu.items.length, slashItems().length);
  key("t");
  key("a");
  key("b");
  assert.equal(menu.filter, "tab");
  assert.deepEqual(menu.items.map(i => i.id), ["table"]);
  key("Backspace");
  key("Backspace");
  assert.equal(menu.filter, "t");
  assert.ok(menu.items.length > 1);
  key("ArrowDown");
  assert.equal(menu.sel, 1);
  key("ArrowUp");
  key("ArrowUp");
  assert.equal(menu.sel, menu.items.length - 1);
  key("Backspace");
  assert.equal(menu.filter, "");
  assert.deepEqual(key("Backspace").close, "");
  key("c");
  key("a");
  key("l");
  assert.deepEqual(menu.items.map(i => i.kind), ["callout", "callout", "callout", "callout", "callout"]);
  const run = key("Enter");
  assert.equal(run.run.id, "callout:NOTE");
  assert.equal(menuKey(menu, {key: "Shift"}).close, undefined);
});

test("Esc, a click outside and Enter with no match put what was typed into the document", () => {
  let menu = menuOpen(slashItems(), true);
  for (const k of "usr") menu = menuKey(menu, {key: k}).menu;
  assert.equal(menu.items.length, 0);
  assert.equal(menuKey(menu, {key: "Enter"}).close, "/usr");
  assert.equal(menuKey(menu, {key: "Escape"}).close, "/usr");
  assert.equal(menuKey(menuOpen(slashItems(), true), {key: "Escape"}).close, "/");
  const state = open("‸");
  assert.equal(text(after(state, typedSpec(state, 0, "/usr"))), "/usr");
  assert.equal(typedSpec(state, 0, ""), null);
  const typedInto = open("  ‸x");
  assert.equal(text(after(typedInto, typedSpec(typedInto, 2, "/"))), "  /x");
});

test("a menu opened from a button types nothing on Esc", () => {
  const menu = menuOpen(codeItems(), false);
  assert.equal(menuKey(menu, {key: "Escape"}).close, "");
  assert.equal(menuKey(menuKey(menu, {key: "p"}).menu, {key: "Enter"}).run.id, "code:powershell");
  assert.deepEqual(calloutItems().map(i => i.label), ["Note · useful to know", "Tip · a better way", "Important · needed to succeed", "Warning · needs attention now", "Caution · risk of a bad outcome"]);
});

test("AltGr signs count as letters; Ctrl and Alt combinations do not", () => {
  const menu = menuOpen(slashItems(), true);
  assert.equal(menuKey(menu, {key: "[", ctrl: false, alt: false}).menu.filter, "[");
  const ctrl = menuKey(menu, {key: "s", ctrl: true});
  assert.equal(ctrl.close, "/");
  assert.equal(ctrl.pass, true);
  assert.equal(menuKey(menu, {key: "x", alt: true}).close, "/");
});

test("every row of the menu names its sign", () => {
  for (const item of [...slashItems(), ...codeItems(), ...calloutItems()]) assert.ok(item.sign && item.label && item.id, item.id);
  assert.deepEqual(slashItems().slice(0, 6).map(i => i.sign), ["##", "###", "-", "- [ ]", "[[ ]]", "| |"]);
});

// ---- moving through blocks and cells

const DOC = "---\nk: v\n---\n\n# Title\n\nsome\nwords\n\n- a\n- b\n\n> quote\n\n```\ncode\n\nmore\n```\n";
const place = (state, pos) => state.update({selection: {anchor: pos}}).state;

function go(state, command) {
  let next = state;
  const done = command({state, dispatch: tr => { next = tr.state; }});
  return {done, pos: next.selection.main.head, moved: next !== state};
}

test("block starts: front matter is one block, a list or a quote or fenced code is one block", () => {
  const state = open(DOC);
  assert.deepEqual(blockStarts(state), [0, DOC.indexOf("# Title"), DOC.indexOf("some"), DOC.indexOf("- a"), DOC.indexOf("> quote"), DOC.indexOf("```")]);
});

test("Ctrl ↓ and Ctrl ↑ walk the blocks; going up inside a block goes to its own start first", () => {
  const starts = blockStarts(open(DOC));
  let state = open(DOC);
  const walk = [];
  for (let i = 0; i < 7; i++) {
    const step = go(state, nextBlock);
    assert.equal(step.done, true);
    walk.push(step.pos);
    state = place(state, step.pos);
  }
  assert.deepEqual(walk, [...starts.slice(1), starts.at(-1), starts.at(-1)]);
  const mid = place(open(DOC), DOC.indexOf("words") + 2);
  assert.equal(go(mid, prevBlock).pos, starts[2]);
  assert.equal(go(place(open(DOC), starts[2]), prevBlock).pos, starts[1]);
  const inList = place(open(DOC), DOC.indexOf("- b") + 3);
  assert.equal(go(inList, prevBlock).pos, starts[3]);
  assert.equal(go(inList, nextBlock).pos, starts[4]);
  const inCode = place(open(DOC), DOC.indexOf("more"));
  assert.equal(go(inCode, prevBlock).pos, starts[5]);
  assert.equal(go(inCode, nextBlock).done, true);
  assert.equal(go(inCode, nextBlock).moved, false);
  assert.equal(go(open(DOC), prevBlock).moved, false);
  assert.equal(go(place(open(DOC), 5), prevBlock).pos, 0);
});

test("Ctrl ↑ / ↓ change no byte", () => {
  const state = place(open(DOC), DOC.indexOf("words"));
  let next = state;
  nextBlock({state, dispatch: tr => { next = tr.state; }});
  assert.equal(text(next), DOC);
  assert.equal(isDirty(next), false);
});

test("Ctrl ↑ / ↓ are ours, and Ctrl ← / → stay the word jump, in tables too", () => {
  const keys = editorKeymap().map(binding => binding.key);
  for (const key of ["Ctrl-ArrowUp", "Ctrl-ArrowDown"]) assert.ok(keys.includes(key), key);
  for (const key of ["Ctrl-ArrowLeft", "Ctrl-ArrowRight"]) assert.ok(!keys.includes(key), key);
});

test("a cell's place: after the | and the space, in an empty cell too, and past the last cell the last one", () => {
  const source = "> | a | bb |\n> |---|---|\n> | 1 |  |\n";
  const state = open(source);
  const {rows} = tableAt(state, 2);
  assert.equal(cellPos(state, rows[0], 0), source.indexOf("a"));
  assert.equal(cellPos(state, rows[0], 1), source.indexOf("bb"));
  assert.equal(cellPos(state, rows[2], 0), source.indexOf("1"));
  assert.equal(cellPos(state, rows[2], 1), source.indexOf("|  |") + 2);
  assert.equal(cellPos(state, rows[0], 9), source.indexOf("bb"));
});

test("+ Column follows the cell: the place of a clicked cell gives that column", () => {
  const source = "| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n";
  const state = open(source);
  const body = tableAt(state, 0).rows[2];
  const clicked = state.update({selection: {anchor: cellPos(state, body, 1)}}).state;
  assert.equal(text(after(clicked, addColumn(clicked))), "| a | b | Column | c |\n|---|---| --- |---|\n| 1 | 2 |  | 3 |\n");
});

test("a click anywhere in a cell lands in one place", () => {
  const source = "| Ada | Maths |\n|---|---|\n| x |  |\n\nafter\n";
  const state = open(source);
  const ada = source.indexOf("Ada");
  assert.equal(snapToCell(state, ada - 1), ada); // left of the text
  assert.equal(snapToCell(state, ada + 1), ada + 1); // on the text: exactly there
  assert.equal(snapToCell(state, ada + 4), ada + 3); // right of the text
  assert.equal(snapToCell(state, ada + 5 - 1), ada + 3); // the place of the padding, in front of the border
  const empty = source.indexOf("|  |");
  for (const place of [empty + 1, empty + 2, empty + 3]) assert.equal(snapToCell(state, place), empty + 2); // empty: always the same spot
  const dash = source.indexOf("---");
  assert.equal(snapToCell(state, dash), dash); // the dash line and what is outside the table stay as they are
  assert.equal(snapToCell(state, source.indexOf("after") + 2), source.indexOf("after") + 2);
});
