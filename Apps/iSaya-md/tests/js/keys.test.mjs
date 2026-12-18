// Key names from fake events: no browser needed.
import assert from "node:assert/strict";
import {test} from "node:test";

const {nameOf} = await import("../../static/js/keys.js");

const ev = (key, mods = {}) => ({
  key, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false, ...mods,
  getModifierState: name => name === "AltGraph" && !!mods.altGr,
});

test("AltGr+8 and AltGr+9 are [ and ] (Windows also sets Ctrl and Alt)", () => {
  assert.equal(nameOf(ev("[", {ctrlKey: true, altKey: true, altGr: true})), "[");
  assert.equal(nameOf(ev("]", {ctrlKey: true, altKey: true, altGr: true})), "]");
});

test("without AltGr, Ctrl+Alt stays Ctrl+Alt", () => {
  assert.equal(nameOf(ev("x", {ctrlKey: true, altKey: true})), "ctrl+alt+x");
});

test("a sign that needs Shift leaves Shift out", () => {
  assert.equal(nameOf(ev("?", {shiftKey: true})), "?");
  assert.equal(nameOf(ev("/", {shiftKey: true})), "/");
  assert.equal(nameOf(ev("?", {ctrlKey: true, shiftKey: true})), "ctrl+?");
});

test("letters ignore case, Ctrl and Meta both count as ctrl", () => {
  assert.equal(nameOf(ev("W")), "w");
  assert.equal(nameOf(ev("K", {ctrlKey: true})), "ctrl+k");
  assert.equal(nameOf(ev("k", {metaKey: true})), "ctrl+k");
});

test("named keys keep Shift", () => {
  assert.equal(nameOf(ev("Enter", {shiftKey: true})), "shift+enter");
  assert.equal(nameOf(ev("F1")), "f1");
  assert.equal(nameOf(ev("Escape")), "escape");
});
