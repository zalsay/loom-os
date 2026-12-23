/* SIMULATION ONLY. Uses DOM -> official shell -> native WASM LVGL, not loom_touch. */
(function () {
  "use strict";
  const paths = {config: "/storage/loom-pointer-config.json", request: "/storage/loom-pointer-request.json",
    response: "/storage/loom-pointer-response.json"};
  function validReply(v, id, generation, phase) {
    return v && v.id === id && v.generation === generation && typeof v.ok === "boolean" &&
      v.scope === "application_simulation_only" && (phase === undefined || v.phase === phase);
  }
  function coordinates(canvas, p) {
    if (!p || !Number.isInteger(p.x) || !Number.isInteger(p.y) || p.x < 0 || p.x >= 480 ||
        p.y < 0 || p.y >= 480 || !Number.isInteger(p.hold_ms ?? 64) ||
        (p.hold_ms ?? 64) < 16 || (p.hold_ms ?? 64) > 250) throw Error("invalid tap");
    const r = canvas.getBoundingClientRect();
    if (canvas.width !== 480 || canvas.height !== 480 || r.width <= 0 || r.height <= 0) throw Error("invalid canvas");
    return {clientX: r.left + p.x * r.width / 480, clientY: r.top + p.y * r.height / 480};
  }
  async function inject(canvas, p, sleep, EventType) {
    const position = coordinates(canvas, p);
    const send = (type, pressed) => canvas.dispatchEvent(new EventType(type, {...position,
      pointerId: 7001, pointerType: "touch", isPrimary: true, button: 0,
      buttons: pressed ? 1 : 0, bubbles: true, cancelable: true}));
    try { send("pointerdown", true); await sleep(p.hold_ms ?? 64); }
    finally { send("pointerup", false); }
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = {paths, validReply, coordinates, inject}; return;
  }
  let running = false, generation = 0, connected = false, active;
  const key = document.querySelector('meta[name="loom-sim-bridge"]').content;
  const client = crypto.randomUUID();
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const note = s => { document.getElementById("loom-pointer-status").textContent = s; };
  function remove(p) { if (Module.FS.analyzePath(p).exists) Module.FS.unlink(p); }
  function write(p, v) { window.espClawSim.mountText(p, JSON.stringify(v)); }
  async function waitReply(id, g, phase) {
    const deadline = performance.now() + 2000;
    while (performance.now() < deadline) {
      if (Module.FS.analyzePath(paths.response).exists) {
        const v = JSON.parse(Module.FS.readFile(paths.response, {encoding: "utf8"}));
        if (validReply(v, id, g, phase)) return v;
      }
      await sleep(20);
    }
    throw Error("unknown_execution; do not retry");
  }
  async function guest(c, phase, expected) {
    remove(paths.response); write(paths.request, {...c, generation, phase});
    return waitReply(c.id, generation, expected);
  }
  async function execute(c) {
    if (c.module === "simulator" && c.action === "start") {
      if (running) throw Error("already running");
      generation += 1; remove(paths.request); remove(paths.response); write(paths.config, {generation});
      running = true; active = window.espClawSim.runPath("/uploads/scripts/loom_pointer_sim.lua", true);
      active.then(() => { running = false; }, () => { running = false; });
      return waitReply(0, generation);
    }
    if (!running) throw Error("not running");
    if (c.module === "simulator" && c.action === "stop") {
      window.espClawSim.stop(); const code = await active;
      for (const p of Object.values(paths)) remove(p);
      return {id: c.id, ok: true, generation, exit_code: code, scope: "application_simulation_only"};
    }
    if (c.module === "sim_input" && c.action === "tap") {
      if (!Module.__inputEnabled) throw Error("input session not running");
      const session = Module.__inputSessionId;
      const armed = await guest(c, "arm", "armed");
      if (!armed.ok) return armed;
      await inject(Module.canvas, c.params, sleep, PointerEvent);
      await sleep(120);
      if (!running || !Module.__inputEnabled || session !== Module.__inputSessionId) throw Error("input session changed");
      return guest(c, "observe", "observed");
    }
    return guest(c, "command");
  }
  async function post(route, v) {
    const r = await fetch(route, {method: "POST", cache: "no-store", headers: {
      "Content-Type": "application/json", "Authorization": "Bearer " + key}, body: JSON.stringify({client, ...v})});
    if (!r.ok) throw Error("bridge HTTP " + r.status); return r.json();
  }
  async function connect() {
    if (connected || !window.espClawSim || !Module.FS) return;
    connected = true;
    try {
      const r = await fetch("/runtime/loom_pointer_sim.lua", {cache: "no-store"});
      if (!r.ok) throw Error("bundle unavailable");
      window.espClawSim.mountScript("loom_pointer_sim.lua", await r.text());
      Module.canvas.width = 480; Module.canvas.height = 480;
      Module.canvas.style.setProperty("--sim-css-width", "480px");
      Module.canvas.style.setProperty("--sim-aspect", "480 / 480");
      document.getElementById("widthInput").value = "480";
      document.getElementById("heightInput").value = "480";
      await post("/bridge/hello", {}); note("SIM pointer attached; waiting HTTP start");
      while (true) {
        const {command, closed} = await post("/bridge/next", {}); if (closed) break;
        if (command) {
          let value;
          try { value = await execute(command); }
          catch (_) {
            if (running) { window.espClawSim.stop(); await active; }
            value = {id: command.id, ok: false, generation, scope: "application_simulation_only",
              error: {code: "E_IO", message: "unknown_execution; do not retry"}};
          }
          await post("/bridge/result", {id: command.id, value});
          note("SIM pointer g" + generation + " command " + command.id + (value.ok ? " OK" : " rejected"));
        }
        await sleep(40);
      }
    } catch (e) { note("SIM pointer stopped: " + e.message); }
    finally {
      if (running) { window.espClawSim.stop(); await active; }
      for (const p of Object.values(paths)) remove(p);
    }
  }
  const label = document.createElement("div"); label.id = "loom-pointer-status";
  label.textContent = "SIMULATION ONLY — HTTP coordinates / real LVGL events / NO device touch";
  document.getElementById("side").prepend(label);
  const b = document.createElement("button"); b.textContent = "Connect local SIM pointer";
  b.addEventListener("click", () => { b.disabled = true; connect(); }); label.after(b);
}());
