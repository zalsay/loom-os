-- Exercise the generated entry, actual navigation, and unchanged Runtime workload.
local assets, entry, workload, out, scenario = table.unpack(arg)
package.path = assets .. "/?.lua"
package.cpath = ""
package.preload.loom_runtime_workload = assert(loadfile(workload))
package.preload.loom_touch = function()
    return {is_available = function() return true end, is_registered = function() return true end}
end

local lv, now, trace, stage = preview_lvgl, 1000, {}, 0
local ctrl = {LAUNCHER = 1, DEMO = 2, SETTINGS = 3, CLOSING = 4,
    OPEN_DEMO = 1, BACK = 2, EXIT = 3}
local result, busy, next_intent, saw_running
local navigation = require("core.navigation")
local timers = require("core.timers")
local services = require("core.service_runner")

function ctrl.publish(view) trace[#trace + 1] = view end
function ctrl.publish_demo(passed)
    assert(result == nil and busy)
    result = passed
    trace[#trace + 1] = ctrl.DEMO
end
function ctrl.take()
    assert(not busy or result ~= nil, "control took an action during the self-test")
    local pending = next_intent
    next_intent = nil
    return pending or 0
end
function ctrl.monotonic_ms()
    return scenario == "failure" and saw_running and 0 or now
end
package.preload.loom_launcher_control = function() return ctrl end

local function screenshot(name)
    if scenario ~= "native" and scenario ~= "event_failure" then lv.capture(out .. "/" .. name .. ".ppm") end
end

local function tap(x, y)
    lv.click(x, y)
    assert(navigation.has_pending(), "touch did not queue navigation")
end

function lv.process_events(ms)
    assert(ms == 20)
    now = now + ms
    assert(now <= 1500, "preview did not terminate")
    lv.tick(ms)
    if stage == 0 then
        assert(trace[#trace] == ctrl.LAUNCHER)
        if scenario == "success" then screenshot("01-launcher") end
        lv.click(239, 386) -- Gap between the two utility buttons is not a hit target.
        assert(not navigation.has_pending())
        tap(132, 386)
        stage = 1
    elseif stage == 1 then
        assert(trace[#trace] == ctrl.SETTINGS)
        if scenario == "success" then screenshot("02-settings") end
        tap(240, 386)
        stage = 2
    elseif stage == 2 then
        assert(trace[#trace] == ctrl.LAUNCHER)
        busy = true
        if scenario == "native" then
            -- One legitimate OPEN is allowed before the owner enters the workload.
            busy = false
            next_intent = ctrl.OPEN_DEMO
            local before = ctrl.take
            ctrl.take = function()
                local action = before()
                ctrl.take = before
                busy = true
                return action
            end
        else
            tap(240, 277)
        end
        stage = 3
    elseif stage == 3 and result == nil then
        assert(trace[#trace] == ctrl.LAUNCHER, "demo published before completion")
        if scenario == "event_failure" then error("simulated event processing failure") end
        if not saw_running then
            saw_running = true
            if scenario == "success" then screenshot("03-running") end
            lv.click(240, 386) -- No Back action while the task is live.
            assert(not navigation.has_pending())
        end
    elseif stage == 3 then
        assert(trace[#trace] == ctrl.DEMO and result == (scenario ~= "failure"))
        screenshot(result and "04-passed" or "05-failed")
        if scenario == "native" then next_intent = ctrl.BACK else tap(240, 386) end
        stage = 4
    elseif stage == 4 then
        assert(trace[#trace] == ctrl.LAUNCHER)
        if scenario == "native" then next_intent = ctrl.EXIT else tap(346, 386) end
        stage = 5
    else error("unexpected event after exit") end
    return true
end
package.preload.lvgl = function() return lv end

local loop = assert(loadfile(entry))().begin()
if scenario == "event_failure" then
    local passed, err = pcall(loop)
    assert(not passed and tostring(err):find("LVGL event processing failed", 1, true))
    assert(result == nil and table.concat(trace, ",") == "1,3,1")
else
    assert(loop() == "user_exit")
    assert(stage == 5 and table.concat(trace, ",") == "1,3,1,2,1,4")
end
assert(timers.count() == 0 and not services.exists("loom_idea_clock_workload"))
print("PASS 510 native LVGL host: " .. scenario)
