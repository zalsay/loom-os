local work, remote = table.unpack(arg)
local lv = require("lvgl")
assert(not io and not os and not debug and not loadfile and not dofile and not package.loadlib)
assert(#package.searchers == 1 and not pcall(require, "missing.module"))
assert(not pcall(require("loom_launcher_control").monotonic_ms))
assert(not pcall(require("loom_launcher_control").take))
local timers = require("core.timers")
local installer = require("core.app_installer")
local storage = require("storage")
assert(not installer.load_lua(storage.get_root_dir() .. "/loom-os/packages/main.lua", {}))
assert(not installer.load_lua(storage.get_root_dir() .. "/loom-os/apps/org.loom-os.hello/releases/0.1.0/../main.lua", {}))
if remote then
    assert(#require("core.apps").list() == 0)
    function lv.process_events(ms) assert(ms == 20); return true end
    return
end
-- SCENARIO
    install()
    tap(345, 390)
    assert(list()[1].pending and not storage.exists(data .. "/visits.txt"))
    uninstall()
    tap(345, 390)
    removed()
    print("PASS uninstall before first launch")
    tap(130, 390)
    tap(140, 275)
    error("Exit to IDEA Home did not stop the loop")
end)
function lv.process_events(ms)
    assert(ms == 20)
    lv.tick(ms)
    local ok, err = coroutine.resume(scenario)
    if not ok then error(tostring(err)) end
    return true
end
