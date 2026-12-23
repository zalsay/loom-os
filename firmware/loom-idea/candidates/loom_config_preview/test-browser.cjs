"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { setTimeout: wait } = require("node:timers/promises");
const { pathToFileURL } = require("node:url");

const chrome = process.env.CHROME_BIN || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const screenshots = process.env.SCREENSHOT_DIR;
const url = pathToFileURL(path.join(__dirname, "loom", "config", "index.html")).href;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "loom-config-offline-test-"));
const browser = spawn(chrome, [
  "--headless", "--disable-gpu", "--no-first-run", "--disable-background-networking", "--disable-component-update",
  "--no-default-browser-check", "--remote-debugging-pipe", "--user-data-dir=" + profile,
], { stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"] });

let id = 0;
let tail = "";
let running = true;
const pending = new Map();
const requests = [];
const seen = new Set();
const errors = [];
const failures = [];
const closed = new Promise((resolve) => {
  function cleanup(error) {
    running = false;
    for (const item of pending.values()) {
      clearTimeout(item.timer);
      item.reject(error);
    }
    pending.clear();
    resolve();
  }
  browser.on("error", cleanup);
  browser.on("exit", () => cleanup(new Error("Chrome exited")));
});
browser.stdio[3].on("error", () => undefined);
browser.stdio[4].setEncoding("utf-8");
browser.stdio[4].on("data", (chunk) => {
  const records = (tail + chunk).split("\0");
  tail = records.pop();
  for (const record of records) {
    const event = JSON.parse(record);
    if (event.id) {
      const item = pending.get(event.id);
      if (!item) continue;
      clearTimeout(item.timer);
      pending.delete(event.id);
      if (event.error) item.reject(new Error(JSON.stringify(event.error)));
      else item.resolve(event.result);
    } else if (event.method === "Network.requestWillBeSent") {
      requests.push(event.params.request.url);
    } else if (event.method === "Runtime.exceptionThrown") {
      errors.push(event.params.exceptionDetails.text);
    } else if (event.method === "Network.loadingFailed") {
      failures.push(event.params.errorText);
    } else if (event.method === "Page.lifecycleEvent" && event.params.name === "load") {
      seen.add(event.params.loaderId);
    }
  }
});

function cdp(method, params = {}, sessionId) {
  if (!running) return Promise.reject(new Error("Chrome unavailable"));
  const requestId = ++id;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { pending.delete(requestId); reject(new Error("CDP timeout: " + method)); }, 5000);
    pending.set(requestId, { timer, resolve, reject });
    browser.stdio[3].write(JSON.stringify({ id: requestId, method, params, sessionId }) + "\0");
  });
}

async function main() {
  const { targetId } = await cdp("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await cdp("Target.attachToTarget", { targetId, flatten: true });
  const send = (method, params) => cdp(method, params, sessionId);
  const page = async (fn, ...args) => {
    const response = await send("Runtime.evaluate", {
      expression: "(" + String(fn) + ")(..." + JSON.stringify(args) + ")",
      awaitPromise: true,
      returnByValue: true,
    });
    if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails));
    return response.result.value;
  };
  async function untilLoad(loaderId) {
    for (let i = 0; i < 70; i++) {
      if (seen.has(loaderId)) return;
      await wait(50);
    }
    throw new Error("Page did not finish loading");
  }
  async function screen(name) {
    if (!screenshots) return;
    fs.mkdirSync(screenshots, { recursive: true });
    const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    fs.writeFileSync(path.join(screenshots, name + ".png"), Buffer.from(shot.data, "base64"));
  }
  const choose = (id, value) => page((id, value) => {
    const field = document.getElementById(id);
    field.value = value;
    field.dispatchEvent(new Event("change", { bubbles: true }));
  }, id, value);
  const click = (id) => page((id) => document.getElementById(id).click(), id);
  const view = () => page(() => {
    const $ = (id) => document.getElementById(id);
    return {
      provider: $("provider").value,
      providers: Array.from($("provider").options, (o) => o.value),
      model: $("model").value,
      effort: $("effort").value,
      choices: Array.from($("effort").options, (o) => o.value),
      effortDisabled: $("effort").disabled,
      count: Number($("count").textContent),
      status: $("save-result").textContent,
      storageHint: $("storage-hint").textContent,
      css: getComputedStyle(document.body).backgroundColor,
      onlySelects: !document.querySelector("#editor input, #editor textarea, #editor [contenteditable]"),
    };
  });
  await send("Page.enable");
  await send("Page.setLifecycleEventsEnabled", { enabled: true });
  await send("Runtime.enable");
  await send("Network.enable");
  await send("Network.emulateNetworkConditions", { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 940, mobile: false, deviceScaleFactor: 1 });
  const initial = await send("Page.navigate", { url });
  assert.equal(initial.errorText, undefined);
  await untilLoad(initial.loaderId);
  let state = await view();
  assert.equal(state.css, "rgb(0, 0, 0)");
  assert.equal(state.onlySelects, true);
  assert.deepEqual(state.providers, ["openai", "anthropic", "deepseek"]);
  assert.equal(state.model, "gpt-5.6-sol");
  assert.equal(state.count, 0);
  await screen("desktop-initial");

  await choose("effort", "max");
  await choose("model", "gpt-5.4-mini");
  assert.equal((await view()).effort, "default");
  await choose("effort", "xhigh");
  assert.equal((await view()).count, 0);
  await click("save");
  state = await view();
  assert.equal(state.count, 1);
  assert.match(state.status, /已保存 OpenAI/u);

  await choose("provider", "deepseek");
  assert.deepEqual((await view()).choices, ["default", "none", "low", "high", "max"]);
  await choose("model", "deepseek-v4-pro");
  await choose("effort", "high");
  await click("save");
  assert.equal((await view()).count, 2);

  await choose("provider", "anthropic");
  await choose("model", "claude-haiku-4-5");
  state = await view();
  assert.deepEqual(state.choices, ["default"]);
  assert.equal(state.effortDisabled, true);
  assert.equal(state.count, 2);

  await page(() => document.querySelector('[aria-label="编辑 OpenAI"]').click());
  assert.equal((await view()).effort, "xhigh");
  assert.equal(await page(() => document.activeElement.id), "provider");
  await choose("effort", "high");
  await click("save");
  state = await view();
  assert.equal(state.count, 2);
  assert.equal(state.effort, "high");
  const supportsFileStorage = !state.storageHint.includes("刷新");
  await screen("desktop-saved");

  const oldLoader = await send("Page.getFrameTree");
  await send("Page.reload");
  let reloadId;
  for (let i = 0; i < 70; i++) {
    const latest = (await send("Page.getFrameTree")).frameTree.frame.loaderId;
    if (latest !== oldLoader.frameTree.frame.loaderId) {
      reloadId = latest;
      break;
    }
    await wait(50);
  }
  assert.ok(reloadId);
  await untilLoad(reloadId);
  state = await view();
  if (supportsFileStorage) {
    assert.equal(state.count, 2);
    assert.equal(state.effort, "high");
  } else {
    assert.equal(state.count, 0);
    assert.match(state.storageHint, /刷新预览时会清空/u);
    await click("save");
  }

  for (const size of [[768, 960], [390, 844], [320, 800]]) {
    await send("Emulation.setDeviceMetricsOverride", { width: size[0], height: size[1], mobile: size[0] < 640, deviceScaleFactor: 1 });
    const layout = await page(() => ({
      fits: document.documentElement.scrollWidth <= window.innerWidth,
      height: document.getElementById("save").getBoundingClientRect().height,
      columns: getComputedStyle(document.querySelector(".settings-row")).gridTemplateColumns.split(" ").length,
      visible: document.getElementById("model").getBoundingClientRect().width > 0,
    }));
    assert.equal(layout.fits, true);
    assert.equal(layout.visible, true);
    assert.ok(layout.height >= 44);
    assert.equal(layout.columns, size[0] < 640 ? 1 : 2);
    await screen("responsive-" + size[0]);
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(failures, []);
  assert.ok(requests.length >= 4);
  assert.ok(requests.every((request) => request.startsWith("file:")), JSON.stringify(requests));
  console.log("Chrome " + (await cdp("Browser.getVersion")).product + ": 3 providers; effort filtering; add/edit/save/refresh; 1440/768/390/320px; no network requests.");
  console.log("Local file sessionStorage: " + (supportsFileStorage ? "retains data on refreshing this tab." : "unavailable; tested in-page fallback."));
}

(async () => {
  try { await main(); }
  catch (error) { console.error(error); process.exitCode = 1; }
  finally {
    if (running) browser.kill();
    await closed;
    fs.rmSync(profile, { force: true, recursive: true });
  }
})();
