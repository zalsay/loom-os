-- Actual LVGL input and packaged Hello A/B; one isolated DATA per version.
local assets = ...
-- The host C harness supplies a global arg array.
assets = arg[1]
package.path, package.cpath = assets.."/?.lua", ""
local lv, now = preview_lvgl, 0
local function yes() return true end
package.loaded.lvgl, package.loaded.gpio, package.loaded.board_manager = lv, {}, {}
package.loaded.loom_touch = {is_registered=yes,is_available=yes}
lv.deinit = yes
local current
local ui_api=require("api.ui")
local kit=ui_api.new_kit
function ui_api.new_kit(...)
    local v=kit(...)
    local show=v.show
    function v.show(spec) current=spec; return show(spec) end
    return v
end
local ctrl=require("core.control_modules")
local owner={EXIT=3,CLOSING=4,OPEN_INSTALL=5}
local stop=false
function owner.take() return stop and owner.EXIT or 0 end
function owner.monotonic_ms() return now end
function owner.publish(view) assert(view==owner.CLOSING) end
function owner.disarm_install() end
function owner.arm_install() return false end
local ids={A="org.loom-os.qa-a5-558-a",B="org.loom-os.qa-a5-558-b"}
local function wait(n) for _=1,n or 3 do coroutine.yield() end end
local function touch(x,y) lv.click(x,y); wait() end
local function page(title) assert(current.title==title,tostring(current.title).." != "..title) end
local function app(action, params)
    local result, err=ctrl.dispatch("apps",action,params)
    assert(result,err and err.code)
    return result
end
local version=os.getenv("LOOM_UI_VERSION")
local s=coroutine.create(function()
    page("Loom"); assert(current.actions[2].label=="Install")
    app("install",{app_id=ids.A})
    app("open",{app_id=ids.A})
    wait(); page("Hello A"); assert(app("status").id==ids.A)
    touch(130,390); page("Loom"); assert(app("status").running==false)
    assert(current.actions[2].label=="Manage")
    if version=="560" then
        assert(current.actions[3]==nil)
        touch(345,390); page("Manage")
        current.rows[1].onPress(); page("Local apps")
        assert(current.rows[1].label=="Hello B")
        print("PASS reproduced 560: Back to Loom works; one installed App moves Install under Manage")
    else
        assert(current.actions[3].label=="Install")
        touch(385,390); page("Local apps")
        assert(current.rows[1].label=="Hello B")
        current.rows[1].onPress(); page("Install app")
        touch(345,390); page("Loom")
        assert(#app("list")==2 and current.actions[2].label=="Install")
        app("open",{app_id=ids.B}); wait(); page("Hello B")
        touch(130,390); page("Loom"); assert(app("status").running==false)
        assert(current.actions[2].label=="Install")
        app("uninstall",{app_id=ids.B}); wait(); page("Loom")
        touch(235,390); page("Manage")
        assert(current.rows[1].label=="Install apps" and current.rows[2].label=="Uninstall Hello A")
        print("PASS 562: direct Install at 0/1/2 installed, real presses after return, Hello B installed, Manage and uninstall preserved")
    end
    stop=true
end)
function lv.process_events(ms)
    if ms==0 then return true end
    assert(ms==20 and now<4000)
    now=now+ms; lv.tick(ms)
    if coroutine.status(s)~="dead" then
        local ok, err=coroutine.resume(s)
        if not ok then error(debug.traceback(s,tostring(err))) end
    end
    return true
end
local run=assert(loadfile(assets.."/main.lua"))({runtime_root=assets,idea_owner=owner})
assert(run()=="user_exit" and coroutine.status(s)=="dead")
