"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { choices, selectModel, draft, save, newState, snapshot, clean } = require("./loom/config/catalog.js");

test("provider's models and each model's list are separate", () => {
  assert.deepEqual(Object.keys(choices), ["openai", "anthropic", "deepseek"]);
  assert.equal(selectModel("openai", "claude-haiku-4-5"), null);
  assert.deepEqual(selectModel("openai", "gpt-5.6-sol").efforts, ["default", "none", "low", "medium", "high", "xhigh", "max"]);
  assert.deepEqual(selectModel("openai", "gpt-5.4-mini").efforts, ["default", "none", "low", "medium", "high", "xhigh"]);
  assert.deepEqual(selectModel("anthropic", "claude-haiku-4-5").efforts, ["default"]);
  assert.deepEqual(selectModel("deepseek", "deepseek-v4-pro").efforts, ["default", "none", "low", "high", "max"]);
});

test("draft defaults when changing to an incompatible model", () => {
  assert.deepEqual(draft("openai", "gpt-5.4-mini", "max"), { provider: "openai", model: "gpt-5.4-mini", effort: "default" });
  assert.equal(draft("anthropic", "claude-haiku-4-5", "medium").effort, "default");
  assert.equal(draft("deepseek", undefined, "medium").effort, "default");
  assert.equal(draft("deepseek", "deepseek-v4-pro", "max").effort, "max");
  assert.throws(() => draft("__proto__"), /未知供应商/u);
});

test("explicit save adds one profile per provider and never mutates prior state", () => {
  const empty = newState();
  const first = save(empty, draft("openai", "gpt-5.6-sol", "max"));
  const second = save(first, draft("deepseek", "deepseek-flash", "low"));
  const third = save(second, draft("openai", "gpt-5.4-mini", "high"));
  assert.equal(Object.keys(empty.profiles).length, 0);
  assert.equal(first.active, "openai");
  assert.equal(second.active, "deepseek");
  assert.equal(third.active, "openai");
  assert.equal(second.profiles.openai.model, "gpt-5.6-sol");
  assert.equal(third.profiles.openai.model, "gpt-5.4-mini");
  assert.equal(third.profiles.deepseek.effort, "low");
  assert.deepEqual(clean(JSON.parse(JSON.stringify(snapshot(third)))), third);
});

test("invalid model/effort combinations never save and unknown saved fields never reappear", () => {
  assert.throws(() => save(newState(), { provider: "deepseek", model: "deepseek-v4-pro", effort: "medium" }), /不适用/u);
  assert.throws(() => save(newState(), { provider: "deepseek", model: "gpt-5.6-sol", effort: "high" }), /不适用/u);
  const restored = clean({
    schema: 1, active: "deepseek",
    profiles: [
      { provider: "openai", model: "gpt-5.4-mini", effort: "low", unrelated: "ignored" },
      { provider: "deepseek", model: "deepseek-v4-pro", effort: "medium" },
      { provider: "__proto__", model: "constructor", effort: "low" },
    ],
  });
  assert.deepEqual(snapshot(restored), { schema: 1, active: null, profiles: [
    { provider: "openai", model: "gpt-5.4-mini", effort: "low" },
  ] });
  assert.deepEqual(clean({ schema: 2, profiles: [] }), newState());
});
