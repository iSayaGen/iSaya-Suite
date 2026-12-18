// Keyboard shortcuts for the whole page.
//
// bindKey(key, fn, {when, typing}) returns a function that removes the binding.
//   key     "w", "1", "[", "?", "escape", "f1", "ctrl+k", "shift+enter". Letters ignore case.
//   when    optional function: the binding counts only while it returns true.
//   typing  true also fires while typing and over a popup. Meant for Esc and Ctrl keys; a plain key never needs it.
// The newest binding that counts wins, and only that one fires. Nothing fires while typing in an input, textarea, select or
// contenteditable, or over an open popup, unless the binding says `typing`.
let bindings = [];
let listening = false;

const clean = key => key.toLowerCase().replace(/^esc$/, "escape");

// The name of a key press, such as "w", "ctrl+k", "shift+enter", "?". Keys go by the printed sign (e.key), never the physical key.
// On Windows, AltGr reports both Ctrl and Alt. With AltGr down the sign is all that counts, so German AltGr+8 is "[", not "ctrl+alt+[".
export function nameOf(e) {
  const key = e.key.toLowerCase();
  const altGr = !!e.getModifierState?.("AltGraph");
  const shift = e.shiftKey && key.length > 1 ? "shift+" : ""; // Shift is part of a printed sign such as "?"
  const ctrl = !altGr && (e.ctrlKey || e.metaKey) ? "ctrl+" : "";
  const alt = !altGr && e.altKey ? "alt+" : "";
  return `${ctrl}${alt}${shift}${key}`;
}

function isTyping(target) {
  return !!(target?.closest?.("input, textarea, select") || target?.isContentEditable);
}

function onKey(e) {
  if (e.isComposing) return;
  const name = nameOf(e);
  const free = !isTyping(e.target) && !document.querySelector(".popwin");
  const hit = bindings.findLast(b => b.key === name && (free || b.typing) && (!b.when || b.when()));
  if (!hit) return;
  e.preventDefault();
  if (!e.repeat) hit.fn(e);
}

export function bindKey(key, fn, {when, typing = false} = {}) {
  if (!listening) {
    listening = true;
    addEventListener("keydown", onKey);
  }
  const binding = {key: clean(key), fn, when, typing};
  bindings.push(binding);
  return () => { bindings = bindings.filter(b => b !== binding); };
}
