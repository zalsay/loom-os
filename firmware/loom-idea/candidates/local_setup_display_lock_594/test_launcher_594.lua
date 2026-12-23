-- Run through the actual embedded main/Launcher/timers/notifications, with local stubs.
local root, version = ...
local test_588 = version == "588"
package.path = root .. "/?.lua;" .. root .. "/?/init.lua"
local function stub(name, value)
    package.preload[name] = function() return value end
end
local function yes() return true end
local function no() return false end
local function nop() end
local function count(name, value) print("COUNT " .. name .. " " .. value) end
local names = {"zeta", "alpha"}
local available = true
local events = {}
local path_checks = 0
local mkdirs = 0
local directory = {}
local prefix = "/fixture/loom-os"
for _, path in ipairs({ "", "/appdata", "/apps", "/app-staging", "/authoring",
                         "/cache", "/logs", "/state", "/versions" }) do
    directory[prefix .. path] = true
end
stub("storage", {
    get_root_dir = function() return "/fixture" end,
    join_path = function(...) return table.concat({...}, "/") end,
    exists = function(path)
        if directory[path] ~= nil then
            path_checks = path_checks + 1
            events[#events+1] = "check:" .. path
            return directory[path]
        end
        return path:match("/manifest%.json$") ~= nil
    end,
    mkdir = function(path)
        assert(directory[path] == false)
        directory[path] = true
        mkdirs = mkdirs + 1
        return true
    end,
    listdir = function(path)
        assert(path == prefix .. "/apps")
        events[#events+1] = "scan"
        if not available then return false end
        return names
    end,
})
stub("core.manifest", { load = function(path)
    local name = path:match("/([^/]+)$")
    return { id = name, name = name:gsub("^%l", string.upper), version = "1.2.3" }
end })
stub("core.app_backend", { read_state = nop })
stub("core.app_update", { new = function() return {} end })
stub("core.autostart", { configure = function(options)
    assert(options.data_root == "/fixture")
    events[#events+1] = "boot_configure"
    return true
end })
stub("core.remote_debug", { configure = yes, poll = nop, write = function(_,_,msg)
    assert(msg == "boot")
    events[#events+1] = "boot_log"
end })
stub("core.board", { load = function()
    return { reserve_gpio = yes, register_sensors = yes, system_options = function() return {} end,
             display = { width = 480, height = 480 } }
end })
stub("boards.mosaico_imu", { provider = nop })
local grid = {}
local notices_deleted = 0
local layer = { clean = nop }
local ui = {app_layer = layer, app_width = 480, app_height = 410, width = 480, status_height = 24}
ui.lvgl = {
    container=function()
        return {set_flex=nop,set_scroll=nop,is_valid=yes,delete=function() notices_deleted=notices_deleted+1 end}
    end,
    button=function(_, opts)
        grid[#grid+1] = opts.text
        return {on=nop}
    end,
    label=nop,
}
stub("core.ui_runtime", { init=function() return ui end, set_title=nop, process_events=yes })
local current
local stops, last_open = 0
stub("core.app_runtime", { configure=nop, launch=function(id)
    last_open=id
    current={record={manifest={name=id}}}
    return true
end, stop=function() stops=stops+1; current=nil end, current=function() return current end })
local view
stub("api.ui", { new_kit=function()
    view = {show=function(spec) view.spec=spec end, step=nop, motion=no, dialog=nop}
    return view
end })
for _, m in ipairs({"core.sensors","api.gpio","ui.crash_screen","core.runtime_update","core.update_async",
                      "system.settings_status","system.net.espclaw_requests"}) do stub(m,{}) end
stub("system.net.request",{set_adapter=nop,poll=nop})
stub("system.agent.runtime",{poll=nop})
stub("core.settings",{configure=yes})
stub("ui.settings",{close=nop})
stub("core.http_control",{poll=nop,stop=yes})
stub("core.control_modules",{configure=nop})
stub("core.service_runner",{configure=nop,status=function() return {} end})
local apps = require("core.apps")
local launcher = require("ui.launcher")
local navigation = require("core.navigation")
local timers = require("core.timers")
local notifications = require("core.notifications")
local notification_ui = require("ui.notification_center")
local list_calls, app_sorts, timer_sorts = 0, 0, 0
local list = apps.list
apps.list = function(...)
    list_calls = list_calls+1
    return list(...)
end
local native_sort = table.sort
table.sort = function(list, comp)
    local where = debug.getinfo(2,"S").source
    if where:match("/core/apps%.lua$") then app_sorts=app_sorts+1 end
    if where:match("/core/timers%.lua$") then timer_sorts=timer_sorts+1 end
    return native_sort(list,comp)
end
local owner = {monotonic_ms=function() return 0 end, EXIT=77, CLOSING=5,
               take=function() return 77 end, publish=nop, open_local_setup=fixture_open_local_setup}
local resident=assert(loadfile(root .. "/main.lua"))({idea_owner=owner})
assert(type(resident) == "function" and view.spec.title == "Loom")
assert(events[10]=="boot_configure" and events[11]=="boot_log" and events[#events]=="scan")
assert(path_checks==(test_588 and 9 or 18))
count("startup_layout_path_checks",path_checks)
assert(list_calls==(test_588 and 1 or 2) and app_sorts==list_calls)
count("initial_home_app_lists",list_calls)
count("initial_home_app_sorts",app_sorts)
view.spec.card.action.onPress()
assert(view.spec.rows[1].label=="Alpha" and view.spec.rows[2].label=="Zeta")
view.spec.rows[2].onPress()
view.spec.card.action.onPress()
assert(navigation.process_next() and last_open=="zeta")
local before=list_calls
assert(navigation.enqueue({type="home"}) and navigation.process_next() and stops==1)
assert(view.spec.title=="Loom" and list_calls-before==(test_588 and 1 or 2))
count("return_home_app_lists",list_calls-before)
assert(view.spec.header_action.label=="Settings")
view.spec.header_action.onPress()
assert(view.spec.title=="Settings" and view.spec.actions[2].label=="Wi-Fi")
assert(view.spec.actions[3].label=="AI Model")
view.spec.actions[2].onPress()
assert(fixture_check_local_setup())
print("Lua: actual launcher called native Wi-Fi setup and host Back closed it")

local old_checks=path_checks
names={"gamma"}
local layout_path=prefix.."/app-staging"
directory[layout_path]=false
assert(apps.scan())
assert(path_checks-old_checks==9 and mkdirs==1 and directory[layout_path])
count("independent_scan_layout_path_checks",path_checks-old_checks)
assert(apps.get("gamma") and not apps.get("alpha"))
assert(navigation.enqueue({type="back"}) and navigation.process_next())
assert(view.spec.card.title=="Gamma")
launcher.show(ui, {{enabled=true, id="standalone", manifest={name="Grid App"}}},
              {settings=nop,open=nop})
assert(grid[2]=="Grid App")
available=false
local bad, scan_err=apps.scan()
assert(bad==nil and scan_err.code=="E_IO" and apps.get("gamma"))
available=true
print("Lua: actual Launcher initial/home/back, alphabetical registry, standalone grid, independent scans and failures")

local now, clocks, empty_lists=0,0,0
timers.clear()
assert(timers.set_clock(function() clocks=clocks+1; return now end))
assert(timers.after(1000, function() error("should not run") end))
local sort_before=timer_sorts
local ms_before=clocks
for _=1,50 do
    local ran, failures=timers.tick(nil,true)
    assert(ran==0)
    if failures then empty_lists=empty_lists+1; assert(#failures==0) end
end
assert(empty_lists==(test_588 and 0 or 50) and clocks-ms_before==50)
assert(timer_sorts-sort_before==(test_588 and 0 or 50))
count("idle_timer_sorts",timer_sorts-sort_before)
count("idle_timer_empty_results",empty_lists)
count("idle_timer_clock_checks",clocks-ms_before)
local _,a=timers.tick()
local _,b=timers.tick()
assert(type(a)=="table" and #a==0 and type(b)=="table" and a~=b)
timers.clear()
local sorted={}
assert(timers.after(2,function() sorted[#sorted+1]="only" end))
sort_before=timer_sorts
now=2
assert(timers.tick() == 1 and sorted[1]=="only")
count("single_runnable_timer_sort",timer_sorts-sort_before)
assert(timer_sorts-sort_before==(test_588 and 0 or 1))
timers.clear()
local cancelled, repeater
assert(timers.after(1,function() sorted[#sorted+1]="first"; assert(timers.cancel(cancelled)) end))
cancelled=assert(timers.after(1,function() error("must not fire") end))
assert(timers.after(1,function() sorted[#sorted+1]="tie" end))
assert(timers.after(2,function() sorted[#sorted+1]="fault"; error("synthetic callback failure") end))
repeater=assert(timers.every(2,function() sorted[#sorted+1]="interval"; assert(timers.cancel(repeater)) end))
now=12
assert(timers.tick(2,true)==2)
local ran,errors=timers.tick(nil,true)
assert(ran==2 and #errors==1 and errors[1].code=="E_CRASH")
assert(table.concat(sorted,",")=="only,first,tie,fault,interval")
assert(timers.count()==0)
assert(timers.set_clock(function() error("synthetic clock failure") end))
local value,err=timers.tick(nil,true)
assert(value==nil and err.code=="E_IO")
timers.reset_clock()

local drain=notifications.drain_actions
local empty_notifications=0
notifications.drain_actions=function(...)
    local pending=drain(...)
    if pending and #pending==0 then empty_notifications=empty_notifications+1 end
    return pending
end
for _=1,50 do notification_ui.process(ui) end
count("idle_notification_empty_results",empty_notifications)
assert(empty_notifications==(test_588 and 0 or 50))
local def=drain()
assert(type(def)=="table" and #def==0 and def~=drain())
local n=assert(notifications.show({message="Fixture"}))
notification_ui.process(ui)
assert(notifications.dismiss(n))
local d=notices_deleted
notification_ui.process(ui)
assert(notices_deleted==d+1)
print("Lua: idle/default timer contracts, callback ordering/limits/cancel/errors, notification show and dismiss")
