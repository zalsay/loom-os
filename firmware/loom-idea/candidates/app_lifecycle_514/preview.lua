local assets, work = table.unpack(arg)
package.path, package.cpath = assets .. "/?.lua", ""
local lv, now = preview_lvgl, 0
local function yes() return true end
package.loaded.lvgl, package.loaded.gpio, package.loaded.board_manager = lv, {}, {}
package.loaded.loom_touch = {is_registered = yes, is_available = yes}
lv.deinit = yes
local timers = require("core.timers")
timers.set_clock(function() return now end)
local control = require("core.control_modules")
local storage = require("storage")
local apps = require("core.apps")
local id = "org.loom-os.hello"
local root = storage.get_root_dir() .. "/loom-os/"
local data = root .. "appdata/" .. id
local logs = root .. "logs/" .. id
local app = root .. "apps/" .. id
local function list() return assert(control.dispatch("apps", "list")) end
local function current() return assert(control.dispatch("apps", "status")) end
local function snap(name) lv.capture(work .. "/" .. name .. ".ppm") end
local frame = 0
local function tap(x, y)
    if frame then
        frame = frame + 1
        snap(("tap-%02d-%d-%d"):format(frame, x, y))
    end
    lv.click(x, y)
    coroutine.yield()
end
local function install()
    tap(345, 390) -- Install
    tap(150, 205) -- Hello
end
local function open(visits)
    tap(240, 280)
    assert(current().id == id and not current().pending)
    assert(storage.read_file(data .. "/visits.txt") == tostring(visits))
end
local function back()
    tap(240, 390)
    coroutine.yield() -- App UI Kit ticks on the next 20 ms timer.
    assert(not current().running and not current().id and timers.count() == 0)
end
local function uninstall()
    tap(345, 390) -- Manage
    tap(140, 275) -- Uninstall Hello
end
local function removed()
    assert(#list() == 0 and not apps.get(id))
    assert(not storage.exists(app) and not storage.exists(data) and not storage.exists(logs))
    assert(#storage.listdir(root .. "app-staging") == 0)
    assert(#control.dispatch("services", "status") == 0 and timers.count() == 0)
    assert(not apps.scan().apps[id] and #apps.available() == 1)
    local ok, err = control.dispatch("apps", "open", {app_id = id})
    assert(not ok and err.code == "E_NOT_FOUND")
end
local scenario = coroutine.create(function()
    assert(#list() == 0 and #apps.available() == 1)
    local json = require("json")
    local file = root .. "packages/" .. id .. ".json"
    local original = storage.read_file(file)
    local pkg = json.decode(original)
    pkg.manifest.permissions = {background = true}
    assert(storage.write_file(file, json.encode(pkg)))
    local ok, err = apps.install_local(id)
    assert(not ok and err.code == "E_PERMISSION" and #apps.available() == 0)
    assert(storage.write_file(file, "{"))
    assert(#apps.available() == 0 and not storage.exists(app))
    assert(storage.write_file(file, original))
    print("PASS malformed and permission-bearing packages excluded")
    snap("01-empty")
    install()
    snap("02-install")
    tap(345, 390)
    assert(#list() == 1 and list()[1].id == id and list()[1].pending)
    local duplicate, why = apps.install_local(id)
    assert(not duplicate and why.code == "E_EXISTS")
    snap("03-home")
    assert(storage.read_file(app .. "/releases/0.1.0/main.lua") ==
        require("json").decode(storage.read_file(root .. "packages/" .. id .. ".json")).files[1].content)
    open(1)
    snap("04-hello")
    back()
    assert(apps.scan().apps[id].managed and not list()[1].pending)
    open(2)
    back()
    assert(storage.mkdir(logs) and storage.write_file(logs .. "/test.log", "fixture"))
    uninstall()
    snap("05-confirm")
    tap(130, 390) -- Cancel
    assert(apps.get(id) and storage.exists(logs .. "/test.log"))
    tap(345, 390) -- Uninstall in App details
    tap(345, 390) -- Confirm
    removed()
    snap("06-removed")
    snap(("tap-%02d-0-0"):format(frame + 1))
    frame = nil
    print("PASS install / open twice / return / cancel / uninstall / rescan")
    install()
    tap(345, 390)
    open(1)
    back()
    uninstall()
    tap(345, 390)
    removed()
    print("PASS reinstall resets private launch count; second uninstall clean")
    require("core.runtime_control").request_exit("host_done")
end)
function lv.process_events(ms)
    if ms == 0 then return true end
    assert(ms == 20 and now < 2000)
    now = now + ms
    lv.tick(ms)
    local ok, err = coroutine.resume(scenario)
    if not ok then error(debug.traceback(scenario, tostring(err))) end
    return true
end
local result = assert(loadfile(assets .. "/main.lua"))({runtime_root = assets})
assert(result.reason == "host_done" and coroutine.status(scenario) == "dead")
