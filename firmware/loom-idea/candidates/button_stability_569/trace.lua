local assets, out = table.unpack(arg)
package.path, package.cpath = assets .. "/?.lua", ""
local lv, now = preview_lvgl, 0
local current
local function yes() return true end
package.loaded.lvgl, package.loaded.gpio, package.loaded.board_manager = lv, {}, {}
package.loaded.loom_touch = {is_registered=yes, is_available=yes}
lv.deinit = yes
local kit = require("api.ui")
local original = kit.new_kit
function kit.new_kit(...)
    local v = original(...)
    local show = v.show
    function v.show(spec) current=spec; return show(spec) end
    return v
end
local owner = {EXIT=3,CLOSING=4,OPEN_INSTALL=5}
local stop = false
function owner.take() return stop and owner.EXIT or 0 end
function owner.monotonic_ms() return now end
function owner.publish(view) assert(view==owner.CLOSING) end
function owner.disarm_install() end
function owner.finish_install() end
function owner.pair_install_state() return 1 end
function owner.pair_install_begin() return false end

local function wait(n) for _=1,n or 1 do coroutine.yield() end end
local function page(title) assert(current.title==title,tostring(current.title).." != "..title) end
local function snap(name, draw)
    lv.metrics(out.."/"..name..".tsv")
    if draw then lv.capture(out.."/"..name..".ppm") end
end
local function press(name,x,y,after,frames,drift)
    snap(name.."-before",true)
    local old=current
    lv.pointer(x,y,true)
    snap(name.."-down",true)
    if drift then lv.pointer(x,y+2,true) end
    for _=1,6 do wait() end
    assert(current==old,"press should not dispatch before release")
    snap(name.."-held",true)
    lv.pointer(x,drift and y+2 or y,false)
    assert(current==old,"release callback only queues intent")
    snap(name.."-up",true)
    if after then
        wait()
        page(after)
        if frames then
            for i=0,7 do
                snap(name.."-next-"..i,true)
                if i<7 then wait() end
            end
        end
    else
        wait(7)
        assert(current==old)
        snap(name.."-settled",true)
    end
end
local co=coroutine.create(function()
    wait(4); page("Loom")
    press("gear",421,69,"Settings",true,true)
    press("page-motion-on",96,155,nil)
    press("back-motion",240,390,"Loom",true)
    press("gear-motion",421,69,"Settings",true)
    press("page-motion-off",96,155,nil)
    press("back-steady",240,390,"Loom",true)
    press("footer-install",344,389,"Local apps",true,true)
    press("catalog-row",180,157,"Install app",true,true)
    press("catalog-cancel",98,389,"Local apps",true)
    stop=true
end)
function lv.process_events(ms)
    if ms==0 then return true end
    assert(ms==20 and now<7000)
    now=now+ms; lv.tick(ms)
    if coroutine.status(co)~="dead" then
        local ok,why=coroutine.resume(co)
        if not ok then error(debug.traceback(co,tostring(why))) end
    end
    return true
end
local run=assert(loadfile(assets.."/main.lua"))({runtime_root=assets,idea_owner=owner})
assert(run()=="user_exit" and coroutine.status(co)=="dead")
local focus_y=lv.scroll_fixture(os.getenv("LOOM_TRACE_569") == "1")
assert(focus_y > 100,"keyboard focus must still scroll a true scroll container")
snap("scroll-before")
lv.pointer(100,233,true)
for y=223,163,-10 do
    lv.tick(20)
    lv.pointer(100,y,true)
end
lv.pointer(100,163,false)
snap("scroll-after")
print("PASS real LVGL focus-to-item scroll:",focus_y)
