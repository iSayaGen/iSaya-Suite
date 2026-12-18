// Ticking a task box in the read view (decision 0027): one character of the file changes, and the save is the same conditional one as
// everywhere. No DOM. No new route: /api/save.
//
// tickText(text, at)                          {text, on, words}: the box at offset `at` flipped, its new state and the words beside it; null
//                                             when there is no box at that place. Pure. The length of the text never changes.
// writeTick(path, text, hash, host)           saves `text` over the version with this hash. The new hash, or null when nothing was written.
//   host: {api, say(reason, changed)}. changed: true when the file on disk is another version than the one the box was drawn from.
import {call, reasonOf} from "./file-status.js";

const BOX = /^\[[ xX]\]$/;
const MAX_WORDS = 48;

export function tickText(text, at) {
  if (!Number.isInteger(at) || at < 0 || !BOX.test(text.slice(at, at + 3))) return null;
  const on = text[at + 1] === " ";
  const line = /^[^\r\n]*/.exec(text.slice(at + 3))[0].trim();
  const words = [...line].length > MAX_WORDS ? `${[...line].slice(0, MAX_WORDS).join("")}…` : line;
  return {text: text.slice(0, at + 1) + (on ? "x" : " ") + text.slice(at + 2), on, words};
}

export async function writeTick(path, text, hash, {api, say}) {
  try {
    return (await call(api, () => api.post("/api/save", {path, text, base_hash: hash}))).hash;
  } catch (e) {
    say(reasonOf(e), e.status === 409);
    return null;
  }
}
