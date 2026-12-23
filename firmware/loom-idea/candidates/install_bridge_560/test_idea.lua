-- Full main.lua IDEA-owner loop, native host LVGL; USB owner is a test double.
local assets, work = table.unpack(arg)
package.path, package.cpath = assets .. "/?.lua", ""
local lv, now = preview_lvgl, 0
local function yes() return true end
package.loaded.lvgl, package.loaded.gpio, package.loaded.board_manager = lv, {}, {}
package.loaded.loom_touch = {is_registered=yes,is_available=yes}
lv.deinit = yes
local current
local ui = require("api.ui")
local kit = ui.new_kit
ui.new_kit = function(...)
    local view = kit(...)
    local show, dialog = view.show, view.dialog
    view.show=function(spec) current=spec; return show(spec) end
    view.dialog=function(spec) current=spec; return dialog(spec) end
    return view
end
local http_start=0
package.loaded["core.http_control"] = {
    start=function() http_start=http_start+1; error("IDEA owner must not start LAN HTTP") end,
    poll=function() end, stop=yes,
}
local owner = {OPEN_INSTALL=5, EXIT=3, CLOSING=4, arm_count=0, finishes={}}
local pending, armed
function owner.arm_install() owner.arm_count=owner.arm_count+1; armed=true; return true end
function owner.disarm_install() armed=false end
function owner.finish_install(ok) owner.finishes[#owner.finishes+1]=ok end
function owner.publish(view) assert(view==owner.CLOSING) end
function owner.monotonic_ms() return now end
function owner.take()
    local value=pending
    pending=nil
    return value or 0
end
local ctrl = require("core.control_modules")
local function wait() coroutine.yield() end
local function expect(title) assert(current.title==title, tostring(current.title).." != "..title) end
local function activate(action) assert(action and action.onPress); action.onPress() end
local function installed() return assert(ctrl.dispatch("apps","list")) end

local scenario = coroutine.create(function()
    expect("Loom"); assert(#installed()==0)
    activate(current.header_action)
    expect("Settings"); assert(not armed)
    activate(current.rows[3]); expect("Loom"); assert(armed and owner.arm_count==1)
    pending=owner.OPEN_INSTALL; armed=false
    wait(); expect("Local apps"); assert(owner.finishes[1]==true)
    assert(#installed()==0,"remote catalog must never install")
    pending=owner.OPEN_INSTALL
    wait(); expect("Local apps"); assert(owner.finishes[2]==false,"no replacement of an active subview")
    activate(current.actions[1]); expect("Loom")
    activate(current.actions[2]); expect("Local apps") -- surviving physical launcher button.
    activate(current.rows[1]); expect("Install app")
    activate(current.actions[2]); expect("Loom")
    assert(#installed()==1 and installed()[1].id=="org.loom-os.hello")
    activate(current.card.action); wait()
    expect("Hello")
    assert(ctrl.dispatch("apps","status").id=="org.loom-os.hello")
    pending=owner.OPEN_INSTALL; wait(); expect("Hello")
    assert(owner.finishes[3]==false,"no remote UI over a running App")
    activate(current.actions[1]); wait(); expect("Loom")
    assert(ctrl.dispatch("apps","status").running==false)
    activate(current.actions[2]); expect("Manage")
    activate(current.rows[2]); expect("Uninstall?")
    activate(current.actions[2]); expect("Loom")
    assert(#installed()==0 and http_start==0)
    pending=owner.EXIT
    print("PASS IDEA-owner main loop: local opt-in, remote catalog, no remote install, reject subview/active App, existing physical install/open/return/uninstall")
end)
function lv.process_events(ms)
    if ms==0 then return true end
    assert(ms==20 and now<2500)
    now=now+ms; lv.tick(ms)
    if coroutine.status(scenario)~="dead" then
        local ok, err=coroutine.resume(scenario)
        if not ok then error(debug.traceback(scenario,tostring(err))) end
    end
    return true
end
local run=assert(loadfile(assets.."/main.lua"))({runtime_root=assets,idea_owner=owner})
assert(type(run)=="function" and run()=="user_exit")
assert(coroutine.status(scenario)=="dead")
