package.path = "./?.lua;./?/init.lua;" .. package.path
local calls = {}
package.preload["core.apps"] = function() return {
    get = function(id) if id == "demo" then return { id = id, manifest = { name = "Demo", version = "1" } } end end,
    list = function() return {} end,
    install_local = function(id) assert(id == "org.loom.demo"); calls.installed = id; return { version = "1.0.0" } end,
} end
package.preload["core.navigation"] = function() return {
    enqueue = function(a) calls[#calls + 1] = a; return true end,
    has_pending = function() return #calls > 0 end,
} end
package.preload["core.service_runner"] = function() return {
    status = function() return { ["demo:worker"] = { state = "RUNNING", generation = 2,
        spec = { password = "not-for-http", on_start = function() end } } } end,
    start_app = function() return nil, { code = "E_PERMISSION", message = "background required" } end,
} end
package.preload["core.settings"] = function() return {
    set_theme = function(v) calls.theme = v; return true end,
    set_brightness = function() return nil, { code = "E_UNSUPPORTED", message = "no display provider" } end,
} end
local control = require("core.control_modules")
assert(#control.describe() >= 16)
local result, err = control.dispatch("os", "execute", { command = "bad" })
assert(result == nil and err.code == "E_UNSUPPORTED")
result, err = control.dispatch("apps", "open", { app_id = "missing" })
assert(not result and err.code == "E_NOT_FOUND" and #calls == 0)
assert(control.dispatch("apps", "open", { app_id = "demo" }).accepted)
assert(calls[1].type == "open" and calls[1].app_id == "demo")
assert(control.dispatch("apps", "install", { app_id = "org.loom.demo" }).version == "1.0.0")
assert(calls.installed == "org.loom.demo" and #calls == 1)
result, err = control.dispatch("apps", "install", { app_id = "org.loom.demo", path = "/nand" })
assert(not result and err.code == "E_INVALID_ARG")
result, err = control.dispatch("apps", "open", { app_id = "demo", eval = "bad" })
assert(not result and err.code == "E_INVALID_ARG" and #calls == 1)
assert(control.dispatch("settings", "set_theme", { value = "light" }))
assert(calls.theme == "light")
result, err = control.dispatch("settings", "set_brightness", { value = 80 })
assert(not result and err.code == "E_UNSUPPORTED")
local service = control.dispatch("services", "status", {})[1]
assert(service.id == "demo:worker" and service.spec == nil and service.generation == 2)
result, err = control.dispatch("services", "start", { app_id = "demo", service_id = "worker" })
assert(not result and err.code == "E_PERMISSION")
result, err = control.dispatch("gpio", "write", { pin = 0, level = 1 })
assert(not result and err.code == "E_UNSUPPORTED")
assert(control.dispatch("creator", "status", {}).available == false)
result, err = control.dispatch("timers", "cancel", { id = 42 })
assert(not result and err.code == "E_PERMISSION")
result, err = control.dispatch("timers", "after", { delay_ms = 0, message = "bad" })
assert(not result and err.code == "E_INVALID_ARG")
print("control_modules_test: PASS")
