// What Live Preview draws in place of source text. Text goes in as text. Only TableWidget and ImageWidget set HTML, and only what
// came through the final net of page-safe.js, as in the read view. No widget ever changes the document, except a task box on a click.
import {WidgetType} from "../vendor/isaya-vendor.js";
import {taskToggle} from "./live-model.js";

const make = (tag, className, text = "") => {
  const el = document.createElement(tag);
  el.className = className;
  el.textContent = text;
  return el;
};

// A list marker, a code box's language, a callout's name.
export class TextWidget extends WidgetType {
  constructor(className, text) {
    super();
    this.className = className;
    this.text = text;
  }

  eq(other) {
    return other.className === this.className && other.text === this.text;
  }

  toDOM() {
    return make("span", this.className, this.text);
  }
}

// Room in a table row, so its | line up. Not text: the file does not change.
export class PadWidget extends WidgetType {
  constructor(width) {
    super();
    this.width = width;
  }

  eq(other) {
    return other.width === this.width;
  }

  toDOM() {
    const el = make("span", "lp-pad");
    el.style.width = `${this.width}ch`;
    return el;
  }
}

export class CheckWidget extends WidgetType {
  constructor(on) {
    super();
    this.on = on;
  }

  eq(other) {
    return other.on === this.on;
  }

  toDOM(view) {
    const el = make("span", this.on ? "chk on" : "chk");
    el.setAttribute("role", "checkbox");
    el.setAttribute("aria-checked", String(this.on));
    el.setAttribute("aria-label", "Task");
    el.addEventListener("mousedown", e => {
      e.preventDefault();
      const change = taskToggle(view.state, view.posAtDOM(el));
      if (change) view.dispatch(change);
    });
    return el;
  }

  ignoreEvent() {
    return true;
  }
}

function fill(el, html, view) {
  el.innerHTML = html; // came through safe.final
  for (const img of el.querySelectorAll("img")) {
    img.addEventListener("load", () => view.requestMeasure());
    img.addEventListener("error", () => {
      img.replaceWith(make("span", "imgoff", img.alt || "Image"));
      view.requestMeasure();
    });
  }
  return el;
}

// source decides whether the drawn table is still right. render gives the clean HTML, and runs only when the table is drawn.
export class TableWidget extends WidgetType {
  constructor(source, render, live, rows) {
    super();
    this.source = source;
    this.render = render;
    this.live = live;
    this.rows = rows;
  }

  eq(other) {
    return other.source === this.source && other.live === this.live;
  }

  toDOM(view) {
    return fill(make("div", "lp-table"), this.render(), view);
  }

  get estimatedHeight() {
    return this.rows * 32 + 12;
  }

  ignoreEvent() {
    return false;
  }
}

export class ImageWidget extends WidgetType {
  constructor(html, live) {
    super();
    this.html = html;
    this.live = live;
  }

  eq(other) {
    return other.html === this.html && other.live === this.live;
  }

  toDOM(view) {
    return fill(make("span", "lp-img"), this.live.final(this.html), view);
  }

  ignoreEvent() {
    return false;
  }
}
