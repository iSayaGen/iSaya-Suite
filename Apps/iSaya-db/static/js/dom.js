// Safe element helpers. Names, CREATE text and cell values come from untrusted files, so text only ever goes in as text nodes
// (the same as textContent); there is no markup parsing anywhere in the page.

// el("div", {class: "x", onclick: fn, data: {k: "v"}}, "text", childNode, [more, nodes], null)
// Attributes: class, text (textContent), data (dataset), on<event> (functions only), anything else with setAttribute.
// false, null and undefined skip the attribute; true sets it empty. A child that is not a Node becomes a text node.
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name === "text") node.textContent = value;
    else if (name === "data") Object.assign(node.dataset, value);
    else if (name.startsWith("on")) {
      if (typeof value === "function") node.addEventListener(name.slice(2), value);
    } else node.setAttribute(name, value === true ? "" : String(value));
  }
  append(node, children);
  return node;
}

function append(node, children) {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (Array.isArray(child)) append(node, child);
    else node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

// A state card (docs: mockup States). kind: "" (plain), "bad" (rose), "wait" (yellow). children: more nodes (hint, button).
export function stateCard(kind, title, text, ...children) {
  return el("div", {class: `card ${kind}`.trim()}, el("h4", {text: title}), el("p", {text}), ...children);
}

// Calls fn once, `ms` after the last call.
export function debounce(fn, ms) {
  let timer = null;
  const run = (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => { timer = null; fn(...args); }, ms);
  };
  run.cancel = () => { clearTimeout(timer); timer = null; };
  return run;
}
