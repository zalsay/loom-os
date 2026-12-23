-- Exercise the generated entry, actual navigation, and unchanged Runtime workload.
local assets, entry, workload, out, scenario, repo = table.unpack(arg)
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
    assert(not navigation.has_pending(), "navigation ran inside LVGL event callback")
end

-- This path consumes the same source via the foreground App API, not the embedded owner.
if scenario == "app" then
    package.path = repo .. "/?.lua;" .. package.path
    local resources = require("core.resources").new(11)
    timers.set_clock(function() return now end)
    local function tick()
        now = now + 20
        local _, failures = timers.tick()
        assert(#failures == 0)
    end
    local screen = lv.screen()
    local before = screen:children()
    local appUI = assert(require("api.ui").new(lv, screen, 480, 448, resources))
    local ctx = assert(require("core.context").new_app({manifest = {id = "kit"}}, resources, {ui = appUI}))
    local kit = ctx.ui.kit()
    assert(kit == ctx.ui.kit() and not pcall(function() kit.show = nil end))
    local calls = 0
    local function next_page()
        calls = calls + 1
        kit.show {title = "Details", rows = {{label = "Mode", value = "Demo"}}}
    end
    kit.show {title = "Example", card = {title = "Clock", detail = "Local",
        action = {label = "Open", primary = true, onPress = next_page}}}
    assert(not pcall(kit.show, {title = "Bad", rows = {}}))
    assert(ctx.ui.root:children() == 1 and timers.count() == 0)
    tap(240, 245)
    tap(240, 245)
    assert(calls == 0 and timers.count() == 1)
    tick()
    assert(calls == 1 and ctx.ui.root:children() == 1 and timers.count() == 0)
    for _ = 1, 6 do tick() end
    assert(timers.count() == 0)
    assert(not kit.motion())
    assert(kit.motion(true))
    kit.show {title = "Exit", card = {title = "Done", detail = "Cleanup"}}
    assert(timers.count() == 1)
    assert(resources:release_all())
    assert(timers.count() == 0 and screen:children() == before)
    print("PASS 512 ctx.ui.kit: scoped App, failed render, double tap, transition, teardown")
    return
end

function lv.process_events(ms)
    assert(ms == 20)
    now = now + ms
    assert(now <= 2500, "preview did not terminate")
    lv.tick(ms)
    if stage == 0 then
        assert(trace[#trace] == ctrl.LAUNCHER)
        if scenario == "success" then screenshot("01-launcher") end
        lv.click(239, 386) -- Gap between the two utility buttons is not a hit target.
        assert(not navigation.has_pending())
        tap(132, 386)
        tap(346, 386) -- Only the first tap in the batch may navigate.
        stage = 1
    elseif stage == 1 then
        assert(trace[#trace] == ctrl.SETTINGS)
        if scenario == "success" then
            screenshot("02-settings")
            tap(393, 228)
            stage = "on"
        else
            tap(240, 386)
            stage = 2
        end
    elseif stage == "on" then
        screenshot("06-motion-on")
        tap(393, 228)
        stage = "off"
    elseif stage == "off" then
        tap(120, 293)
        stage = "about"
    elseif stage == "about" then
        screenshot("07-dialog")
        tap(240, 390) -- Underlying Back is blocked even outside the dialog.
        stage = "modal"
    elseif stage == "modal" then
        assert(trace[#trace] == ctrl.SETTINGS)
        tap(240, 322)
        stage = "dismissed"
    elseif stage == "dismissed" then
        screenshot("08-dismissed")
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
print("PASS 512 native LVGL host: " .. scenario)
