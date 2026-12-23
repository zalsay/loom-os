-- SIMULATION ONLY. Never install as main/bootstrap; no firmware touch mock.
local ui_runtime = require("core.ui_runtime")
local control = require("core.control_modules")
local navigation = require("core.navigation")
local nav = require("api.nav").new()
local json = require("json")
local REQUEST = "/storage/loom-pointer-request.json"
local RESPONSE = "/storage/loom-pointer-response.json"
local CONFIG = "/storage/loom-pointer-config.json"
local function read(path)
    local f = io.open(path, "rb"); if not f then return nil end
    local s, tail = f:read(4097), f:read(1); f:close()
    assert(s and #s <= 4096 and tail == nil, "oversized simulation mailbox")
    return json.decode(s)
end
local function write(value)
    local s = json.encode(value); assert(#s <= 4096)
    local f = assert(io.open(RESPONSE, "wb")); assert(f:write(s)); assert(f:close())
end
local config = assert(read(CONFIG))
assert(type(config.generation) == "number" and config.generation >= 1)
assert(not pcall(require, "loom_touch"), "refuse native touch mock")
local blocked, err = ui_runtime.init({ require_touch = true })
assert(not blocked and err.code == "E_UNSUPPORTED")
local ui = assert(ui_runtime.init({ require_touch = false, expected_width = 480, expected_height = 480 }))
assert(ui.touch_registered == false and ui.touch_available == nil)
control.configure({ version = "pointer-sim-only" })
local stage, last_id, tick, pending, counter = "home", 0, 0, nil, 0
local totals = { pressed = 0, released = 0, clicked = 0 }
local label
local function snapshot()
    return { pressed = totals.pressed, released = totals.released, clicked = totals.clicked,
        counter = counter, stage = stage }
end
local function refresh()
    assert(label:set_text("Counter " .. counter .. " | P/R/C " .. totals.pressed .. "/" ..
        totals.released .. "/" .. totals.clicked))
end
local function button(text, y, target, callback)
    local b = assert(ui.lvgl.button(ui.app_layer, { text = text, x = 80, y = y,
        w = 320, h = 72, bg_color = "#286aa7", text_color = "#ffffff" }))
    for _, event in ipairs({ "pressed", "released", "clicked" }) do
        b:on(event, function()
            assert(pending, "unarmed input; simulation stopped")
            totals[event] = totals[event] + 1
            pending.trace[#pending.trace + 1] = target .. ":" .. event
            if event == "clicked" then callback() end
            refresh()
            print("POINTER_SIM EVENT id=" .. pending.id .. " " .. target .. ":" .. event)
        end)
    end
end
local function show(which)
    stage = which; ui_runtime.clear_app_layer()
    assert(ui_runtime.set_title("SIM HTTP pointer | " .. which .. " g" .. config.generation))
    label = assert(ui.lvgl.label(ui.app_layer, { text = "", x = 20, y = 24, text_color = "#ffffff" }))
    refresh()
    if which == "home" then
        button("Counter +1", 100, "counter", function() counter = counter + 1 end)
        button("Settings", 210, "settings", nav.settings)
    else
        button("Home", 210, "home", nav.home)
    end
end
navigation.clear()
navigation.set_handler(function(action)
    if action.type == "settings" then show("settings")
    elseif action.type == "home" or action.type == "back" then show("home")
    else error("unexpected navigation") end
    return true
end)
local function reply(r, result, failure, phase)
    write({ id = r.id, generation = config.generation, ok = failure == nil,
        result = result, error = failure and { code = "E_PERMISSION", message = failure },
        phase = phase, stage = stage, scope = "application_simulation_only" })
end
local function handle(r)
    if r.generation ~= config.generation or type(r.id) ~= "number" or r.id % 1 ~= 0 then
        return reply(r, nil, "stale generation or id")
    end
    if r.phase == "observe" then
        if not pending or r.id ~= pending.id then return reply(r, nil, "unarmed observation") end
        local delta = {}; for k, v in pairs(totals) do delta[k] = v - pending.before[k] end
        local result = { delta = delta, trace = table.concat(pending.trace, ","), state = snapshot(),
            completion = #pending.trace == 0 and "no_target_event_observed" or "lvgl_events_observed",
            input_kind = "synthetic_DOM_PointerEvent_not_loom_touch" }
        pending = nil
        return reply(r, result, nil, "observed")
    end
    if pending or r.id <= last_id or r.id > 2147483647 then return reply(r, nil, "busy or replayed") end
    last_id = r.id
    if r.module == "sim_input" and r.action == "tap" and r.phase == "arm" then
        local p = r.params
        if type(p) ~= "table" then return reply(r, nil, "invalid coordinates") end
        for k in pairs(p) do if k ~= "x" and k ~= "y" and k ~= "hold_ms" then return reply(r, nil, "invalid field") end end
        for _, k in ipairs({ "x", "y" }) do
            if type(p[k]) ~= "number" or p[k] % 1 ~= 0 or p[k] < 0 or p[k] >= 480 then
                return reply(r, nil, "invalid coordinates")
            end
        end
        local hold = p.hold_ms or 64
        if type(hold) ~= "number" or hold % 1 ~= 0 or hold < 16 or hold > 250 then return reply(r, nil, "invalid hold") end
        pending = { id = r.id, before = snapshot(), trace = {}, expires = tick + 100 }
        return reply(r, { armed = true, state = snapshot() }, nil, "armed")
    elseif r.module == "sim_input" and r.action == "status" then
        return reply(r, { state = snapshot(), native_touch_available = false,
            input_kind = "synthetic_DOM_PointerEvent_not_loom_touch" })
    elseif r.module == "input" and (r.action == "status" or r.action == "tap") then
        local result, failure = control.dispatch(r.module, r.action, r.params)
        return write({ id = r.id, generation = config.generation, ok = result ~= nil,
            result = result, error = failure, stage = stage, scope = "application_simulation_only" })
    end
    return reply(r, nil, "surface denied")
end
local ok, failure = pcall(function()
    show("home"); ui_runtime.process_events(0)
    write({ id = 0, generation = config.generation, ok = true, scope = "application_simulation_only",
        result = { ready = true, state = snapshot() } })
    print("POINTER_SIM READY; no device HTTP/native touch/full Runtime")
    for i = 1, 30000 do
        tick = i; ui_runtime.process_events(20)
        if navigation.has_pending() then assert(navigation.process_next()) end
        if pending and tick > pending.expires then error("armed observation timeout; do not retry") end
        local r = read(REQUEST)
        if r then assert(os.remove(REQUEST)); handle(r) end
    end
    error("simulation deadline")
end)
navigation.clear(); pending = nil
assert(ui_runtime.shutdown())
print("POINTER_SIM CLEANUP initialized=" .. tostring(ui_runtime.state().initialized))
if not ok then error(failure) end
return 0
