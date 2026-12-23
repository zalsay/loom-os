-- Explicit system-management surface. Runs only in the live Runtime Lua state.
-- No eval, dynamic require, arbitrary method dispatch, or private filesystem API.
local errors = require("core.errors")
local M = {}
local context = {}
local registry = {}
local owned_timers = {}

local function fail(code, message) return nil, errors.new(code, message) end
local function text(v, max)
    return type(v) == "string" and #v > 0 and #v <= (max or 96) and not v:find("%z")
end
local function integer(v, low, high)
    return type(v) == "number" and v % 1 == 0 and v >= low and v <= high
end
local function add(module, action, fields, fn)
    registry[module] = registry[module] or {}
    registry[module][action] = { fields = fields, fn = fn }
end
local function app_summary(record)
    return { id = record.id, name = record.manifest.name,
        version = record.manifest.version, pending = record.pending_version ~= nil }
end
local function current()
    return require("core.app_runtime").current()
end
local function enqueue(kind, p)
    return require("core.navigation").enqueue({ type = kind, app_id = p.app_id, args = p.args })
end

function M.configure(options)
    for id in pairs(owned_timers) do require("core.timers").cancel(id) end
    owned_timers = {}
    context = options or {}
    return true
end
function M.describe()
    local out = {}
    for name, actions in pairs(registry) do
        local list = {}
        for action in pairs(actions) do list[#list + 1] = action end
        table.sort(list)
        out[#out + 1] = { module = name, actions = list }
    end
    table.sort(out, function(a, b) return a.module < b.module end)
    return out
end
function M.dispatch(module, action, params)
    if type(module) ~= "string" or type(action) ~= "string" then
        return fail("E_INVALID_ARG", "module and action must be strings")
    end
    local spec = registry[module] and registry[module][action]
    if not spec then return fail("E_UNSUPPORTED", "module/action is not exposed") end
    params = params or {}
    if type(params) ~= "table" then return fail("E_INVALID_ARG", "params must be an object") end
    for key in pairs(params) do
        if not spec.fields[key] then return fail("E_INVALID_ARG", "unknown parameter") end
    end
    local ok, result, err = pcall(spec.fn, params)
    if not ok then return fail("E_IO", "module operation failed") end
    if result == nil then
        return nil, type(err) == "table" and errors.new(err.code or "E_IO", err.message or "operation failed")
            or errors.new("E_IO", "operation failed")
    end
    return result
end

add("runtime", "status", {}, function()
    return { version = context.version or "unknown", running = true,
        ui_ready = require("core.ui_runtime").state() ~= nil,
        exiting = require("core.runtime_control").should_exit() }
end)
add("runtime", "modules", {}, M.describe)
add("runtime", "restart", {}, function()
    require("core.runtime_control").request_restart("http_control")
    return { accepted = true, scope = "runtime_only", completion = "not_observed" }
end)
add("autostart", "status", {}, function() return require("core.autostart").status() end)
add("autostart", "set", { enabled = true }, function(p)
    return require("core.autostart").set_enabled(p.enabled)
end)
add("apps", "list", {}, function()
    local out = {}
    for _, record in ipairs(require("core.apps").list()) do out[#out + 1] = app_summary(record) end
    return out
end)
add("apps", "status", {}, function()
    local app = current()
    return app and app_summary(app.record) or { running = false }
end)
add("apps", "open", { app_id = true, args = true }, function(p)
    if not text(p.app_id) or (p.args ~= nil and type(p.args) ~= "table") then
        return fail("E_INVALID_ARG", "app_id and object args required")
    end
    if not require("core.apps").get(p.app_id) then return fail("E_NOT_FOUND", "App not found") end
    local ok, err = enqueue("open", p)
    if not ok then return nil, err end
    return { accepted = true, completion = "queued" }
end)
for _, kind in ipairs({ "home", "back", "reload", "settings" }) do
    add("navigation", kind, {}, function()
        local ok, err = enqueue(kind, {})
        if not ok then return nil, err end
        return { accepted = true, completion = "queued" }
    end)
end
add("navigation", "status", {}, function()
    return { pending = require("core.navigation").has_pending() }
end)
add("apps", "stop", {}, function()
    local ok, err = enqueue("home", {})
    if not ok then return nil, err end
    return { accepted = true, completion = "queued" }
end)
add("apps", "install", { app_id = true }, function(p)
    if not text(p.app_id) then return fail("E_INVALID_ARG", "app_id required") end
    return require("core.apps").install_local(p.app_id)
end)
add("apps", "uninstall", { app_id = true }, function(p)
    if not text(p.app_id) then return fail("E_INVALID_ARG", "app_id required") end
    local active = current()
    local result, err = require("core.apps").uninstall(p.app_id)
    if result and (not active or active.id == p.app_id) then
        enqueue("home", {})
    end
    return result, err
end)
add("services", "status", {}, function()
    local out = {}
    for id, item in pairs(require("core.service_runner").status()) do
        out[#out + 1] = { id = id, state = item.state, generation = item.generation }
    end
    table.sort(out, function(a, b) return a.id < b.id end)
    return out
end)
add("services", "start", { app_id = true, service_id = true }, function(p)
    if not text(p.app_id) or not text(p.service_id) then return fail("E_INVALID_ARG", "App and service id required") end
    local record = require("core.apps").get(p.app_id)
    if not record then return fail("E_NOT_FOUND", "App not found") end
    if record.pending_version then return fail("E_BUSY", "pending App must be confirmed first") end
    local service, err = require("core.service_runner").start_app(record, p.service_id)
    if not service then return nil, err end
    return { id = service.id, state = service.state }
end)
add("services", "stop", { id = true }, function(p)
    if not text(p.id, 200) then return fail("E_INVALID_ARG", "service id required") end
    return require("core.service_runner").stop(p.id)
end)
add("settings", "status", {}, function() return require("core.settings").snapshot() end)
for _, kind in ipairs({ "theme", "brightness", "volume" }) do
    add("settings", "set_" .. kind, { value = true }, function(p)
        return require("core.settings")["set_" .. kind](p.value)
    end)
end
add("ui", "status", {}, function()
    local ui = require("core.ui_runtime").state()
    return ui and { ready = true, width = ui.width, height = ui.height } or { ready = false }
end)
add("ui", "set_title", { title = true }, function(p)
    if not text(p.title, 128) then return fail("E_INVALID_ARG", "short title required") end
    if not require("core.ui_runtime").state() then return fail("E_UNSUPPORTED", "UI unavailable") end
    require("core.ui_runtime").set_title(p.title)
    return true
end)
local function touch_backend()
    local ok, touch = pcall(require, "loom_touch")
    if not ok or type(touch) ~= "table" or type(touch.tap) ~= "function" or
        type(touch.is_available) ~= "function" or type(touch.is_registered) ~= "function" then
        return nil
    end
    local a_ok, available = pcall(touch.is_available)
    local r_ok, registered = pcall(touch.is_registered)
    if not a_ok or available ~= true or not r_ok or registered ~= true then return nil end
    return touch
end
add("input", "status", {}, function()
    local ui = require("core.ui_runtime").state()
    return { available = touch_backend() ~= nil and ui ~= nil,
        width = ui and ui.width, height = ui and ui.height, scope = "runtime_only" }
end)
add("input", "tap", { x = true, y = true, hold_ms = true }, function(p)
    local hold = p.hold_ms == nil and 32 or p.hold_ms
    if not integer(p.x, 0, 65535) or not integer(p.y, 0, 65535) or not integer(hold, 16, 250) then
        return fail("E_INVALID_ARG", "integer coordinates and hold_ms 16..250 required")
    end
    local ui = require("core.ui_runtime").state()
    local touch = touch_backend()
    if not touch or not ui then return fail("E_UNSUPPORTED", "native screen injection unavailable") end
    if not integer(ui.width, 1, 65536) or not integer(ui.height, 1, 65536) or
        p.x >= ui.width or p.y >= ui.height then
        return fail("E_INVALID_ARG", "tap outside display bounds")
    end
    local ok = touch.tap(p.x, p.y, hold)
    if ok ~= true then return fail("E_IO", "touch injection failed; do not retry without observation") end
    return { accepted = true, completion = "injected_not_verified", scope = "runtime_only" }
end)
add("sensors", "list", {}, function() return require("core.sensors").list() end)
add("sensors", "read", { id = true }, function(p)
    if not text(p.id) then return fail("E_INVALID_ARG", "sensor id required") end
    return require("core.sensors").read(p.id)
end)
add("notifications", "show", { title = true, message = true, level = true }, function(p)
    if not text(p.message, 512) or (p.title ~= nil and not text(p.title, 128)) then
        return fail("E_INVALID_ARG", "short message/title required")
    end
    return require("core.notifications").show(p, "http_control")
end)
add("notifications", "dismiss", { id = true }, function(p)
    if not integer(p.id, 1, 2147483647) then return fail("E_INVALID_ARG", "notification id required") end
    return require("core.notifications").dismiss(p.id)
end)
add("notifications", "get", { id = true }, function(p)
    if not integer(p.id, 1, 2147483647) then return fail("E_INVALID_ARG", "notification id required") end
    return require("core.notifications").get(p.id) or { found = false }
end)
add("timers", "status", {}, function() return { count = require("core.timers").count() } end)
add("timers", "after", { delay_ms = true, message = true }, function(p)
    if not integer(p.delay_ms, 1, 3600000) or not text(p.message, 512) then
        return fail("E_INVALID_ARG", "delay_ms 1..3600000 and short message required")
    end
    local count = 0
    for _ in pairs(owned_timers) do count = count + 1 end
    if count >= 8 then return fail("E_BUSY", "remote timer limit reached") end
    local id
    local err
    id, err = require("core.timers").after(p.delay_ms, function()
        owned_timers[id] = nil
        require("core.notifications").show({ message = p.message }, "http_control")
    end)
    if not id then return nil, err end
    owned_timers[id] = true
    return { id = id }
end)
add("timers", "cancel", { id = true }, function(p)
    if not integer(p.id, 1, 2147483647) then return fail("E_INVALID_ARG", "timer id required") end
    if not owned_timers[p.id] then return fail("E_PERMISSION", "only remote-owned timers may be cancelled") end
    owned_timers[p.id] = nil
    return require("core.timers").cancel(p.id)
end)
-- Arbitrary callbacks, global timer cancellation, GPIO claims and filesystem
-- mutation are deliberately not available to a remote management request.
add("network", "status", {}, function() return { available = require("system.net.request").available() } end)
add("agent", "status", {}, function() return { available = require("system.agent.runtime").available() } end)
add("updates", "status", {}, function()
    local state, err = require("core.runtime_update").status()
    if not state then return nil, err end
    return { active_version = state.active_version, pending_version = state.pending_version,
        previous_version = state.previous_version, downloading = require("core.update_async").active() ~= nil }
end)
add("updates", "cancel", {}, function() return require("core.update_async").cancel() end)
add("capabilities", "status", {}, function() return require("core.capability_catalog").current("mosaico") end)
for _, name in ipairs({ "gpio", "storage", "store", "creator" }) do
    add(name, "status", {}, function()
        return { available = false, code = "E_UNSUPPORTED",
            reason = "no remote provider; App permission/approval boundary retained" }
    end)
end
return M
