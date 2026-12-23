"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const root = process.argv[2] || path.join(__dirname, "../loom_config_preview/loom/config");
const read = (name) => readFileSync(path.join(root, name), "utf8");
const html = read("index.html");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.listeners = {};
    this.classList = { add() {}, remove() {} };
  }
  replaceChildren() { this.children = []; }
  add(option) { this.children.push(option); }
  append(...nodes) { this.children.push(...nodes); }
  addEventListener(event, handler) { this.listeners[event] = handler; }
  setAttribute() {}
  fire(event) {
    let prevented = false;
    this.listeners[event]({ preventDefault() { prevented = true; } });
    return prevented;
  }
}

function launch(storage) {
  const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map((m) => [m[1], new Element()]));
  const deny = () => { throw new Error("network call"); };
  const context = vm.createContext({
    document: { getElementById: (id) => elements[id], createElement: (tag) => new Element(tag) },
    Option: class { constructor(text, value) { Object.assign(this, { text, value }); } },
    sessionStorage: { getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value) },
    fetch: deny, XMLHttpRequest: deny, WebSocket: deny, EventSource: deny,
    navigator: { sendBeacon: deny },
  });
  for (const file of ["catalog.js", "config.js"]) vm.runInContext(read(file), context, { filename: file });
  return elements;
}

test("the exact packaged HTML links only bundled assets and collects no key, URL or form submission", () => {
  assert.deepEqual([...html.matchAll(/(?:href|src)="([^"]+)"/g)].map((m) => m[1]), ["config.css", "catalog.js", "config.js"]);
  assert.doesNotMatch(html, /<(?:input|textarea)|contenteditable=|<form[^>]+action=/iu);
  assert.doesNotMatch(read("config.js") + read("catalog.js"), /https?:|\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\b/u);
});

test("the packaged UI saves only after a click, accepts only catalog choices, and reloads the mock session", () => {
  const storage = new Map();
  const el = launch(storage);
  assert.equal(el.count.textContent, "0");
  el.provider.value = "deepseek";
  el.provider.fire("change");
  assert.deepEqual(el.effort.children.map((option) => option.value), ["default", "none", "low", "high", "max"]);
  assert.equal(storage.size, 0);
  el.effort.value = "medium";
  assert.equal(el.editor.fire("submit"), true);
  assert.equal(storage.size, 0);
  el.effort.value = "max";
  assert.equal(el.editor.fire("submit"), true);
  assert.equal(el.count.textContent, "1");
  assert.equal(storage.size, 1);
  assert.deepEqual(JSON.parse([...storage.values()][0]), { schema: 1, active: "deepseek",
    profiles: [{ provider: "deepseek", model: "deepseek-flash", effort: "max" }] });
  const reload = launch(storage);
  assert.equal(reload.count.textContent, "1");
  assert.equal(reload.effort.value, "max");
});
