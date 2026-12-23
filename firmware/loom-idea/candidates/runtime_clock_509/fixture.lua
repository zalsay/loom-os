-- Run the generated entry and fixed workload with frozen 508 Lua modules.
local root, entry_path, workload_path, scenario = table.unpack(arg)
package.path = root .. "/?.lua"
package.cpath = ""
package.preload.loom_runtime_workload = assert(loadfile(workload_path))
local workload = require("loom_runtime_workload")
local timers = require("core.timers")
local services = require("core.service_runner")
local id = "loom_idea_clock_workload"
local function clean()
    assert(timers.count() == 0 and not services.exists(id))
end

local now = 1000
local function clock() return now end
if scenario == "workload" then
    for _ = 1, 2 do
        local start = now
        local task = assert(workload.begin(clock))
        assert(timers.count() == 2 and services.exists(id))
        assert(workload.begin(clock) == nil)
        now = start + 119
        assert(task.step() == nil and timers.count() == 2)
        now = start + 120
        assert(task.step() == nil)
        clean() -- The service stopped and its pending timer was removed.
        assert(workload.begin(clock) == nil) -- Still observing the cancelled deadline.
        now = start + 359
        assert(task.step() == nil)
        now = start + 360
        assert(task.step() == true and task.step() == true)
        clean()
    end
elseif scenario == "failure" then
    for _, which in ipairs({"backward", "missed", "deadline", "stalled", "clock_error", "cancel"}) do
        local start, broken = now, false
        local task = assert(workload.begin(function()
            if broken then error("clock failed") end
            return now
        end))
        if which == "stalled" then
            for _ = 1, 128 do assert(task.step() == nil) end
        elseif which == "clock_error" then
            broken = true
        else
            now = start + ({backward = -1, missed = 360, deadline = 750, cancel = 0})[which]
        end
        local done
        if which == "cancel" then done = task.cancel() else done = task.step() end
        assert(done == false and task.step() == false, which)
        clean()
    end
else
    assert(scenario == "entry" or scenario == "event_failure" or scenario == "entry_fail")
    local buttons, screen, ticks, publish_count = {}, "", 0, 0
    local control = {LAUNCHER = 1, DEMO = 2, SETTINGS = 3, CLOSING = 4,
                     OPEN_DEMO = 1, BACK = 2, EXIT = 3}
    local function widget()
        local obj = {}
        function obj:clean() buttons = {} end
        function obj:on(event, fn) assert(event == "clicked"); self.click = fn; return true end
        function obj:get_size() return 480, 480 end
        for _, key in ipairs({"set_style", "set_scroll", "set_flex", "is_valid", "set_text", "load"}) do
            obj[key] = function() return true end
        end
        return obj
    end
    package.preload.lvgl = function()
        return {
            init = function() return true end,
            screen = widget,
            container = widget,
            label = function(_, spec)
                if spec.text:match("^Running") or spec.text:match("^Runtime") then screen = spec.text end
                return widget()
            end,
            button = function(_, spec)
                local obj = widget()
                buttons[spec.text] = obj
                return obj
            end,
            process_events = function(ms)
                assert(ms == 20)
                ticks = ticks + 1
                assert(ticks <= 22)
                now = now + ms
                if ticks > 1 and ticks < 20 and (scenario ~= "entry_fail" or ticks == 2) then
                    assert(screen == "Running timer test..." and publish_count == 0)
                    assert(not buttons["Back to Launcher"])
                    if scenario == "event_failure" then error("simulated LVGL failure") end
                elseif ticks == 20 then
                    assert(publish_count == 1 and screen:match("^Runtime PASS"))
                end
                return 1
            end,
        }
    end
    package.preload.loom_touch = function()
        return {is_available = function() return true end, is_registered = function() return true end}
    end
    function control.publish(view)
        assert(view ~= control.DEMO)
    end
    function control.publish_demo(passed)
        if scenario == "entry_fail" then
            assert(ticks == 2 and passed == false and screen:match("^Runtime FAIL"))
        else
            assert(ticks == 19 and passed == true)
        end
        publish_count = publish_count + 1
    end
    function control.take()
        if ticks == 1 then return control.OPEN_DEMO end
        if scenario == "entry_fail" then
            assert(publish_count == 1)
            return ticks == 3 and control.BACK or control.EXIT
        end
        assert(ticks >= 20, "owner consumed a second intent during the workload")
        return ticks == 20 and control.BACK or control.EXIT
    end
    function control.monotonic_ms()
        return scenario == "entry_fail" and ticks == 2 and 0 or clock()
    end
    package.preload.loom_launcher_control = function() return control end
    local loop = assert(loadfile(entry_path))().begin()
    if scenario == "event_failure" then
        local ok, err = pcall(loop)
        assert(not ok and tostring(err):find("LVGL event processing failed", 1, true))
        assert(publish_count == 0)
    else
        assert(loop() == "user_exit" and publish_count == 1)
    end
    clean()
end
print("PASS 509 " .. scenario)
