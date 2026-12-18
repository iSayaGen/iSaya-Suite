// Run by tests/test_editor_e2e.py against a real server on a temp folder: reads a file through /api/file, edits it with a real
// EditorState, sends what the page would send through /api/save, and prints the answer. Argument: JSON {port, token, path, edit}.
import {EditorState, history} from "../../static/vendor/isaya-vendor.js";
import {byteExtensions, givesBack, isDirty, openText, refusal, textToSave} from "../../static/js/editor-bytes.js";

const {port, token, path, edit} = JSON.parse(process.argv[2]);
const headers = {"X-Isaya-Md-Token": token};
const origin = `http://127.0.0.1:${port}`;

const file = await (await fetch(`${origin}/api/file?path=${encodeURIComponent(path)}`, {headers})).json();
const reason = refusal(file);
if (reason) throw new Error(reason);
const base = openText(file.text);
let state = EditorState.create({doc: base.doc, extensions: [byteExtensions(base), history()]});
if (!givesBack(state)) throw new Error("The guard refused this file.");

if (edit.insert !== undefined) state = state.update({changes: {from: edit.at, insert: edit.insert}}).state;
if (edit.paste !== undefined) {
  const placed = state.update({selection: {anchor: edit.at}}).state;
  state = placed.update({...placed.replaceSelection(placed.toText(edit.paste)), userEvent: "input.paste"}).state;
}

const text = textToSave(state);
if (text === null) throw new Error("textToSave refused.");
const response = await fetch(`${origin}/api/save`, {method: "POST", headers: {...headers, "Content-Type": "application/json"}, body: JSON.stringify({path, text, base_hash: file.hash})});
console.log(JSON.stringify({status: response.status, dirty: isDirty(state)}));
