-- Native LVGL host: no connected display, applications, or recording used.
local assets, work=table.unpack(arg)
package.path, package.cpath=assets .. "/?.lua", ""
local lv, now=preview_lvgl,0
local current
local function yes() return true end
package.loaded.lvgl,package.loaded.gpio,package.loaded.board_manager=lv,{},{}
package.loaded.loom_touch={is_registered=yes,is_available=yes}
lv.deinit=yes
local kit=require("api.ui")
local original=kit.new_kit
function kit.new_kit(...)
    local v=original(...)
    local show=v.show
    function v.show(spec) current=spec; return show(spec) end
    return v
end
local version=os.getenv("LOOM_UI_VERSION")
local owner={EXIT=3,CLOSING=4,OPEN_INSTALL=5}
local stop,state,prompt,command=false,1,false,0
local key_mark=string.char(0xAB,0xCD,0x07,0x99,0xED,0xFF,0x62,0x71,0x22,0x48,0x10,0x11)
local results={}
function owner.take()
    if stop then return owner.EXIT end
    local n=command; command=0; return n
end
function owner.monotonic_ms() return now end
function owner.publish(view) assert(view==owner.CLOSING) end
function owner.disarm_install() prompt=false end
function owner.finish_install(ok) results[#results+1]=ok end
function owner.arm_install() return false end
if version=="565" then
    function owner.pair_install_state() return state end
    function owner.pair_install_begin() prompt=true; return true end
    function owner.pair_install_peek() return prompt and key_mark or nil end
    function owner.pair_install_accept(mark)
        assert(mark==key_mark and prompt)
        state,prompt=2,false
        return true
    end
    function owner.pair_install_revoke()
        assert(state==2)
        state=1
        return true
    end
end
local ctrl=require("core.control_modules")
local function wait(n) for _=1,n or 3 do coroutine.yield() end end
local function touch(x,y) lv.click(x,y); wait() end
local function page(title) assert(current.title==title,tostring(current.title).." != "..title) end
local function snap(name) lv.capture(work.."/"..version.."-"..name..".ppm") end
local function go_settings()
    touch(421,68); page("Settings")
end
local function back() touch(240,390); page("Loom") end
local co=coroutine.create(function()
    page("Loom"); wait(); snap("home")
    local runtime=require("core.ui_runtime")
    assert(runtime.state().status_height==32 and runtime.state().title:is_valid())
    if version=="562" then
        go_settings()
        assert(current.rows[3].label=="Allow USB Install (45s)")
        back()
        stop=true
        return
    end
    assert(runtime.state().system_bar_background==false)
    assert(#assert(ctrl.dispatch("apps","list"))==0)
    go_settings()
    assert(current.rows[3].label=="Pair Mac for Install")
    command=owner.OPEN_INSTALL; wait(); page("Settings"); assert(results[1]==false)
    touch(155,297); page("Pair Mac")
    touch(345,390); page("Compare code")
    assert(current.rows[1].label=="ABCD0799" and current.rows[2].label=="EDFF6271"
        and current.rows[3].label=="22481011")
    snap("compare")
    touch(125,390); page("Settings"); assert(state==1 and not prompt)
    touch(155,297); page("Pair Mac")
    touch(345,390); page("Compare code")
    touch(345,390); page("Loom")
    assert(state==2)
    command=owner.OPEN_INSTALL; wait(); page("Local apps"); assert(results[2]==true)
    assert(#assert(ctrl.dispatch("apps","list"))==0)
    touch(240,390); page("Loom")
    go_settings()
    assert(current.rows[3].label=="Forget paired Mac")
    touch(155,297); page("Forget Mac?")
    touch(345,390); page("Settings"); assert(state==1)
    back()
    assert(ctrl.dispatch("apps","install",{app_id="org.loom-os.qa-a5-558-a"}))
    assert(ctrl.dispatch("apps","open",{app_id="org.loom-os.qa-a5-558-a"}))
    wait(); page("Hello A")
    touch(130,390); page("Loom")
    assert(current.actions[3].label=="Install")
    touch(385,390); page("Local apps")
    assert(current.rows[1].label=="Hello B")
    print("PASS 565 native LVGL: gear, physical compare/cancel/pair/forget, home-only catalog, three-button Install retained, no auto install")
    stop=true
end)
function lv.process_events(ms)
    if ms==0 then return true end
    assert(ms==20 and now<4000)
    now=now+ms; lv.tick(ms)
    if coroutine.status(co)~="dead" then
        local ok,why=coroutine.resume(co)
        if not ok then error(debug.traceback(co,tostring(why))) end
    end
    return true
end
local run=assert(loadfile(assets.."/main.lua"))({runtime_root=assets,idea_owner=owner})
assert(run()=="user_exit" and coroutine.status(co)=="dead")
