-- APPLICATION-ONLY HTTP adapter entry. Never install as main.lua/bootstrap.
-- The mailbox is in WASM guest memory. No firmware thread/http mocks or touch.
local ui_runtime = require("core.ui_runtime")
local control = require("core.control_modules")
local lifecycle = require("core.runtime_control")
local navigation = require("core.navigation")
local launcher = require("ui.launcher")
local nav = require("api.nav").new()
local json = require("json")
local REQUEST = "/storage/loom-control-sim-request.json"
local RESPONSE = "/storage/loom-control-sim-response.json"
local CONFIG = "/storage/loom-control-sim-config.json"

local function read(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local s = f:read(4097); local tail = f:read(1); f:close()
    assert(s and #s <= 4096 and tail == nil, "oversized simulation mailbox")
    return json.decode(s)
end
local function write(value)
    local encoded = json.encode(value)
    assert(type(encoded) == "string" and #encoded <= 4096)
    local f = assert(io.open(RESPONSE, "wb"))
    assert(f:write(encoded)); assert(f:close())
end
local config = assert(read(CONFIG))
assert(type(config.generation) == "number" and config.generation >= 1)
assert(not pcall(require, "loom_touch"), "simulation refuses firmware touch API")
local blocked, blocked_err = ui_runtime.init({ require_touch = true })
assert(not blocked and blocked_err.code == "E_UNSUPPORTED")
local ui = assert(ui_runtime.init({ require_touch = false,
    expected_width = 480, expected_height = 480 }))
assert(ui.touch_registered == false and ui.touch_available == nil)
lifecycle.reset()
control.configure({ version = "control-sim-only" })
local stage, last_id = "launcher", 0
local function home()
    stage = "launcher"
    ui_runtime.set_title("Loom Control SIM | g" .. config.generation)
    launcher.show(ui, {}, nav)
end
navigation.clear()
navigation.set_handler(function(action)
    if action.type == "settings" then
        stage = "settings"
        ui_runtime.clear_app_layer()
        ui_runtime.set_title("SIM Settings | no writes")
        local label = ui.lvgl.label(ui.app_layer, { text = "HTTP -> real Loom navigation",
            align = "top_mid", y = 48, text_color = "#ffffff" })
        assert(label)
        local button = ui.lvgl.button(ui.app_layer, { text = "Home", align = "center",
            w = 240, h = 72, bg_color = "#286aa7", text_color = "#ffffff" })
        button:on("clicked", nav.home)
    elseif action.type == "home" or action.type == "back" then home()
    else error("unsupported simulation navigation") end
    print("LOOM_CONTROL_SIM NAV " .. action.type .. " stage=" .. stage)
    return true
end)
local ALLOWED = {
    runtime = { status = true, restart = true }, ui = { status = true, set_title = true },
    navigation = { settings = true, home = true, back = true, status = true },
    input = { status = true, tap = true },
}
local function response(id, result, err)
    return { id = id, ok = result ~= nil, result = result,
        error = err and { code = err.code, message = err.message },
        generation = config.generation, stage = stage, scope = "application_simulation_only" }
end
local ok, err = pcall(function()
    home(); ui_runtime.process_events(0)
    write(response(0, { ready = true }))
    print("LOOM_CONTROL_SIM READY g" .. config.generation .. "; no native HTTP/thread/touch")
    for _ = 1, 30000 do -- finite 600-second application budget
        ui_runtime.process_events(20)
        local request = read(REQUEST)
        if request then
            assert(os.remove(REQUEST)) -- consume before any dispatch side effect
            local result, dispatch_err
            if type(request.id) ~= "number" or request.id % 1 ~= 0 or
                request.id <= last_id or request.id > 2147483647 or
                request.generation ~= config.generation then
                dispatch_err = { code = "E_PERMISSION", message = "stale simulation command" }
            else
                last_id = request.id
                if not (ALLOWED[request.module] and ALLOWED[request.module][request.action]) then
                    dispatch_err = { code = "E_UNSUPPORTED", message = "simulation surface denied" }
                else result, dispatch_err = control.dispatch(request.module, request.action, request.params) end
            end
            if navigation.has_pending() then
                local handled, nav_err = navigation.process_next()
                assert(handled, nav_err and nav_err.message)
            end
            write(response(request.id, result, dispatch_err))
            print("LOOM_CONTROL_SIM COMMAND " .. tostring(request.id) .. " " ..
                tostring(request.module) .. "." .. tostring(request.action) .. " " ..
                (result ~= nil and "OK" or tostring(dispatch_err.code)))
        end
        if lifecycle.should_exit() then return end
    end
    error("simulation application deadline")
end)
navigation.clear()
assert(ui_runtime.shutdown())
print("LOOM_CONTROL_SIM CLEANUP g" .. config.generation .. " initialized=" .. tostring(ui_runtime.state().initialized))
if not ok then error(err) end
return lifecycle.result()
