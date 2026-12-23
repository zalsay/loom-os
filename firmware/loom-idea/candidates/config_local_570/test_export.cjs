"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

const html = readFileSync(process.argv[2], "utf8");
const script = html.match(/<script>\s*([\s\S]+?)<\/script>/u)?.[1];
assert.ok(script);
assert.doesNotMatch(script, /\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\b/u);

class Element {
  constructor(tag) { this.tag=tag; this.children=[]; this.handlers={}; this.classList={add(){},remove(){}}; }
  replaceChildren() { this.children=[]; }
  add(option) { this.children.push(option); }
  append(...nodes) { this.children.push(...nodes); }
  remove() {}
  setAttribute() {}
  addEventListener(event, fn) { this.handlers[event]=fn; }
  fire(event) { this.handlers[event]({preventDefault(){}}); }
}

function browser(session) {
  const el = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map((m) => [m[1], new Element(m[1])]));
  const downloads = [];
  let released = 0, data;
  const deny = () => { assert.fail("Network calls are not part of the preview"); };
  const context = vm.createContext({
    document: {
      getElementById: (id) => el[id], body: new Element("body"),
      createElement: (tag) => {
        const element = new Element(tag);
        element.click = () => downloads.push({name: element.download, href: element.href, data});
        return element;
      },
    },
    Option: class { constructor(text, value) { Object.assign(this, {text, value}); } },
    sessionStorage: {getItem: (key) => session.get(key), setItem: (key, value) => session.set(key, value)},
    Blob, URL: {
      createObjectURL(blob) { data = blob; return "blob:fixture"; },
      revokeObjectURL(uri) { assert.equal(uri, "blob:fixture"); released++; },
    },
    setTimeout: (fn) => fn(),
    fetch: deny, XMLHttpRequest: deny, WebSocket: deny, EventSource: deny, navigator: {sendBeacon: deny},
  });
  vm.runInContext(script, context, {filename:"emitted-index-inline.js"});
  return {el, downloads, released: () => released};
}

test("clicking Save changes only the current browser session, and separately saves a local export", async () => {
  const session = new Map();
  const {el, downloads, released} = browser(session);
  assert.equal(el.export.disabled, true);
  el.export.fire("click");
  assert.equal(downloads.length, 0);
  assert.equal(session.size, 0);

  el.provider.value = "deepseek";
  el.provider.fire("change");
  assert.deepEqual(el.effort.children.map((option) => option.value), ["default", "none", "low", "high", "max"]);
  el.effort.value = "medium";
  el.editor.fire("submit");
  assert.equal(session.size, 0);
  el.effort.value = "high";
  el.editor.fire("submit");
  assert.equal(session.size, 1);
  assert.equal(downloads.length, 0);
  assert.equal(el.export.disabled, false);

  el.provider.value = "openai";
  el.provider.fire("change");
  el.effort.value = "xhigh"; // Not saved: export must not include this draft.
  el.export.fire("click");
  assert.equal(downloads.length, 1);
  assert.equal(released(), 1);
  const exported = downloads[0];
  assert.equal(exported.name, "loom-model-config-example.json");
  assert.equal(exported.data.type, "application/json");
  assert.deepEqual(JSON.parse(await exported.data.text()), {
    schema: 1, mode: "offline-preview", active: "deepseek",
    profiles: [{provider: "deepseek", model: "deepseek-flash", effort: "high"}],
  });
  assert.equal(browser(session).el.effort.value, "high");
});
