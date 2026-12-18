// Filter chips (E2): one chip per filter and a dashed "+ filter" chip that opens a small popover.
// Filters are the grid's own [column, text] pairs; the text uses the same spelling the filter row takes (^, =, ≠, <, >, null, !null).
import {el} from "./dom.js";

// operator -> how it is written in the filter text; needsValue false for the two without a value
const OPS = [
  {id: "contains", label: "contains", write: (v) => v, needsValue: true},
  {id: "starts", label: "starts with", write: (v) => `^${v}`, needsValue: true},
  {id: "eq", label: "=", write: (v) => `=${v}`, needsValue: true},
  {id: "ne", label: "≠", write: (v) => `≠${v}`, needsValue: true},
  {id: "lt", label: "<", write: (v) => `<${v}`, needsValue: true},
  {id: "gt", label: ">", write: (v) => `>${v}`, needsValue: true},
  {id: "is_null", label: "is empty", write: () => "null", needsValue: false},
  {id: "not_null", label: "is not empty", write: () => "!null", needsValue: false},
];

// A filter text as words: "hymn" -> "contains hymn", ">200000" -> "> 200000", "null" -> "is empty".
export function describe(text) {
  const t = text.trim();
  if (t.toLowerCase() === "null") return "is empty";
  if (t.toLowerCase() === "!null") return "is not empty";
  if (t.startsWith("^")) return `starts with ${t.slice(1).trim()}`;
  for (const [prefix, word] of [["!=", "≠"], ["≠", "≠"], ["=", "="], ["<", "<"], [">", ">"]]) {
    if (t.startsWith(prefix)) return `${word} ${t.slice(prefix.length).trim()}`;
  }
  return `contains ${t}`;
}

export function install({state}) {
  state.filterUI.chips = (host, {columns, filters, onChange}) => {
    let list = filters.map((f) => [...f]);
    let closePop = null;

    function change(next) {
      list = next;
      onChange(list.map((f) => [...f]));
      render();
    }

    function render() {
      closePop?.();
      const chips = list.map(([column, text], i) => el("span", {class: "fchip"},
        `${column} ${describe(text)} `,
        el("button", {class: "x", type: "button", "aria-label": `Remove filter on ${column}`, onclick: () => change(list.filter((_, j) => j !== i))}, "✕")));
      const add = el("button", {class: "fchip add", type: "button", "aria-haspopup": "true", "aria-expanded": "false", onclick: () => toggle()}, "+ filter");
      const anchor = el("span", {class: "chipanchor"}, add);
      host.replaceChildren(...chips, anchor);

      let pop = null;
      function onDoc(e) { if (pop && !anchor.contains(e.target)) close(); }
      function onKey(e) { if (e.key === "Escape" && pop) { close(); add.focus(); } }
      function close() {
        if (!pop) return;
        pop.remove();
        pop = null;
        add.setAttribute("aria-expanded", "false");
        document.removeEventListener("click", onDoc, true);
        document.removeEventListener("keydown", onKey);
      }
      closePop = close;

      function toggle() {
        if (pop) return close();
        const column = el("select", {"aria-label": "Column"}, ...columns.map((c) => el("option", {value: c}, c)));
        const op = el("select", {"aria-label": "Operator"}, ...OPS.map((o) => el("option", {value: o.id}, o.label)));
        const value = el("input", {class: "in", type: "text", "aria-label": "Value", placeholder: "value", autocomplete: "off"});
        const submit = () => {
          const spec = OPS.find((o) => o.id === op.value);
          const typed = value.value.trim();
          if (spec.needsValue && typed === "") return value.focus();
          change([...list, [column.value, spec.write(typed)]]);
        };
        op.addEventListener("change", () => { value.hidden = !OPS.find((o) => o.id === op.value).needsValue; });
        value.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
        pop = el("div", {class: "pop fpop", role: "dialog", "aria-label": "Add filter"},
          el("div", {class: "pophead"}, "Add filter"),
          column, op, value,
          el("button", {class: "btn", type: "button", onclick: submit}, "Add"));
        anchor.append(pop);
        add.setAttribute("aria-expanded", "true");
        document.addEventListener("click", onDoc, true);
        document.addEventListener("keydown", onKey);
        column.focus();
      }
    }

    render();
    return () => { closePop?.(); host.replaceChildren(); };
  };
}
