/* Local application adapter, NOT firmware HTTP or loom_touch. No OS input. */
(function () {
  "use strict";
  const paths = {
    config: "/storage/loom-control-sim-config.json",
    request: "/storage/loom-control-sim-request.json",
    response: "/storage/loom-control-sim-response.json"
  };
  function validReply(value, id, generation) {
    return value && value.id === id && value.generation === generation &&
      typeof value.ok === "boolean" && value.scope === "application_simulation_only";
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { validReply, paths }; return;
  }
  let running = false, generation = 0, stopped = false, active = null;
  const key = document.querySelector('meta[name="loom-sim-bridge"]').content;
  const client = crypto.randomUUID();
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const note = text => {
    const label = document.getElementById("loom-control-status");
    label.textContent = text;
  };
  async function post(route, value) {
    const result = await fetch(route, { method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + key },
      body: JSON.stringify({ client, ...value }) });
    if (!result.ok) throw new Error("bridge HTTP " + result.status);
    return result.json();
  }
  function remove(path) { if (Module.FS.analyzePath(path).exists) Module.FS.unlink(path); }
  function write(path, value) { window.espClawSim.mountText(path, JSON.stringify(value)); }
  async function waitReply(id, current) {
    const deadline = performance.now() + 2500;
    while (performance.now() < deadline) {
      if (Module.FS.analyzePath(paths.response).exists) {
        const value = JSON.parse(Module.FS.readFile(paths.response, { encoding: "utf8" }));
        if (validReply(value, id, current)) return value;
      }
      await sleep(20);
    }
    throw new Error("unknown_execution; do not retry");
  }
  async function start() {
    if (running) throw new Error("application already running");
    generation += 1; const current = generation;
    remove(paths.request); remove(paths.response); write(paths.config, { generation: current });
    running = true;
    active = window.espClawSim.runPath("/uploads/scripts/loom_control_sim.lua", true);
    active.then(code => {
      running = false; note("SIM stopped g" + current + " exit" + code);
    }, () => { running = false; note("SIM failed g" + current); });
    return waitReply(0, current);
  }
  async function execute(command) {
    if (command.module === "simulator" && command.action === "start") return start();
    if (command.module === "simulator" && command.action === "stop") {
      if (!running) throw new Error("application not running");
      window.espClawSim.stop(); const code = await active;
      for (const path of Object.values(paths)) remove(path);
      return { id: command.id, ok: true, generation, exit_code: code,
        scope: "application_simulation_only", completion: "simulation_stopped" };
    }
    if (!running) throw new Error("application not running");
    remove(paths.response);
    write(paths.request, { ...command, generation });
    const value = await waitReply(command.id, generation);
    if (command.module === "runtime" && command.action === "restart" && value.ok) {
      await active;
      value.next = await start(); // real Runtime restart request, new Lua state
    }
    return value;
  }
  async function connect() {
    if (stopped || !window.espClawSim || !Module.FS) return;
    stopped = true; // one browser attachment; no refresh/reconnect/replay
    try {
      const source = await fetch("/runtime/loom_control_sim.lua", { cache: "no-store" });
      if (!source.ok) throw new Error("bundle unavailable");
      window.espClawSim.mountScript("loom_control_sim.lua", await source.text());
      Module.canvas.width = 480; Module.canvas.height = 480;
      Module.canvas.style.setProperty("--sim-css-width", "480px");
      Module.canvas.style.setProperty("--sim-aspect", "480 / 480");
      document.getElementById("widthInput").value = "480";
      document.getElementById("heightInput").value = "480";
      await post("/bridge/hello", {});
      note("SIM HTTP attached; waiting for start");
      while (true) {
        const { command, closed } = await post("/bridge/next", {});
        if (closed) break;
        if (command) {
          let value;
          try { value = await execute(command); }
          catch (error) { value = { id: command.id, ok: false,
            error: { code: "E_IO", message: "unknown_execution; do not retry" },
            generation, scope: "application_simulation_only" }; }
          await post("/bridge/result", { id: command.id, value });
          note("SIM HTTP g" + generation + " last command " + command.id + " " + (value.ok ? "OK" : "rejected"));
        }
        await sleep(80);
      }
    } catch (error) { note("SIM bridge stopped: " + error.message); }
    finally {
      if (running) { window.espClawSim.stop(); await active; }
      for (const path of Object.values(paths)) remove(path);
    }
  }
  const label = document.createElement("div"); label.id = "loom-control-status";
  label.textContent = "APPLICATION SIMULATION ONLY — no device HTTP/touch";
  document.getElementById("side").prepend(label);
  const button = document.createElement("button"); button.textContent = "Connect local SIM HTTP";
  button.addEventListener("click", () => { button.disabled = true; connect(); });
  label.after(button);
}());
