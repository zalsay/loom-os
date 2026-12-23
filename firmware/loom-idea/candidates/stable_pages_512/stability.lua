-- Drive the same touch sequence against both embedded owners, sampling the entire slide.
local assets, entry, workload, out, version = table.unpack(arg)
package.path, package.cpath = assets .. "/?.lua", ""
package.preload.loom_runtime_workload = assert(loadfile(workload))
package.preload.loom_touch = function()
    return {is_available = function() return true end, is_registered = function() return true end}
end
local lv, current, frame = preview_lvgl, nil, -1
local ctrl = {LAUNCHER = 1, DEMO = 2, SETTINGS = 3, CLOSING = 4,
    OPEN_DEMO = 1, BACK = 2, EXIT = 3}
function ctrl.publish(view) current = view end
function ctrl.publish_demo() error("unexpected demo") end
function ctrl.take() return 0 end
function ctrl.monotonic_ms() return 1000 + frame * 20 end
package.preload.loom_launcher_control = function() return ctrl end
package.preload.lvgl = function() return lv end

function lv.process_events(ms)
    assert(ms == 20 and frame < 14)
    lv.tick(ms)
    if frame == -1 then
        assert(current == ctrl.LAUNCHER)
        lv.click(132, 386)
    else
        local settings = frame < 7
        assert(current == (settings and ctrl.SETTINGS or ctrl.LAUNCHER))
        local page = settings and "settings" or "home"
        lv.capture(("%s/%s-%s-%d.ppm"):format(out, version, page, frame % 7))
        if frame == 6 then lv.click(240, 386) end
        if frame == 13 then lv.click(346, 386) end
    end
    frame = frame + 1
    return true
end

local loop = assert(loadfile(entry))().begin()
assert(loop() == "user_exit" and frame == 14 and current == ctrl.CLOSING)
