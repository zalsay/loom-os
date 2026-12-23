-- Use the firmware's App lifecycle, resource registry, timers, UI, network and navigation.
view.close()
package.loaded.storage={join_path=function(...) return table.concat({...},"/") end,exists=function() return true end}
package.loaded["system.net.request"]={}
package.loaded["core.remote_debug"]={write=function() end}
package.loaded["core.app_update"]={new=function() return {} end}
package.loaded["core.app_backend"]={}
for _,name in ipairs({"storage","gpio","app_hardware","sensor","notify","service","agent"}) do
    package.loaded["api."..name]={new=function() return {} end}
end
local record={dir="demo",enabled=true,id="org.example.notes",manifest={id="org.example.notes",name="Notes",
    version="0.1.0",entry="main.lua",permissions={network={enabled=true,serve=true}}}}
records={record}
apps.get=function(id) assert(id==record.id);return record end
apps.paths=function() return {appdata="data"} end
package.loaded["core.apps"]=apps
local ui_runtime=runtime
local nav_api=require("api.nav")
local navigation=require("core.navigation")
local app_runtime=require("core.app_runtime")
local timers=require("core.timers")
local settings_screen={}
local crash_screen={show=function(_,_,err) error(err.message) end}
local now,pauses,destroys,taps=0,0,0,0
local serving,mode,list
assert(timers.set_clock(function() return now end))
require("api.network").attach_http({http_routes=function(active) serving=active end})
package.loaded["core.app_installer"]={load_lua=function()
    return function()
        return {
            on_create=function(ctx)
                assert(ctx.network.serve("status",function() return "test" end))
                if mode=="custom" then
                    list=ctx.ui.lv.container(ctx.ui.root,{x=0,y=0,w=480,h=420,pad=0,border_width=0})
                    assert(list:set_scroll({dir="vertical"}))
                    ctx.ui.lv.label(list,{x=10,y=800,text="Tail"})
                    return
                end
                local kit=ctx.ui.kit()
                local function draw()
                    kit.show {title="Notes",card={title="Today",detail="Plan the weekend"},
                        actions={{label="Edit",primary=true,onPress=function() taps=taps+1;draw() end},
                          {label="Home",onPress=ctx.nav.home}}}
                end
                draw()
                if mode=="modal" then kit.dialog{title="Notes",detail="Test dialog"} end
            end,
            on_pause=function(_,reason) assert(reason=="home");pauses=pauses+1 end,
            on_destroy=function(_,reason) assert(reason=="home");destroys=destroys+1 end,
        }
    end
end}
app_runtime.configure({ui_state=ui,hardware={}})
-- NAVIGATION
local function ticks(n)
    for i=1,n or 3 do
        now=now+20
        lv.tick(20)
        if launcher_view then launcher_view.step(20) end
        local _,fail=timers.tick(nil,true)
        assert(not fail or #fail==0)
    end
end
local function touch(x,y)
    lv.pointer(x,y,true);ticks(2);lv.pointer(x,y,false);ticks()
end
local function swipe(x,y,dx,dy)
    for i=0,5 do lv.pointer(x+dx*i//5,y+dy*i//5,true);ticks(1) end
    lv.pointer(x+dx,y+dy,false);ticks()
end
local function start(which)
    mode=which
    assert(not app_runtime.current() and not serving and not navigation.has_pending())
    touch(96,145)
    assert(navigation.process_next())
    ticks()
    assert(serving and app_runtime.current() and not launcher_view)
end
local function finish(n)
    assert(app_runtime.current() and navigation.has_pending() and serving)
    assert(navigation.process_next())
    ticks()
    assert(not app_runtime.current() and not serving and not navigation.has_pending())
    assert(launcher_view and pauses==n and destroys==n)
    page("Apps")
end
start("kit")
lv.capture("notes.ppm")
touch(126,365)
assert(taps==1 and not navigation.has_pending())
touch(240,465)
swipe(240,470,0,-50)
swipe(100,465,150,-72)
swipe(230,451,0,-125)
lv.pointer(240,468,true);ticks(48);lv.pointer(240,324,true);lv.pointer(240,324,false);ticks()
lv.pointer(240,468,true);lv.pointer(240,325,true);lv.pointer(240,459,true);lv.pointer(240,459,false);ticks()
assert(app_runtime.current() and not navigation.has_pending() and taps==1)
lv.pointer(245,466,true);ticks()
lv.pointer(240,378,true);ticks()
assert(not navigation.has_pending())
lv.capture("pull.ppm")
lv.pointer(240,378,false);ticks()
finish(1)
lv.capture("returned.ppm")
swipe(220,467,0,-116)
assert(not navigation.has_pending() and not app_runtime.current())
page("Apps")
print("PASS grip, redraw, tap, short drag, side drag, hold, reversal, release above footer, no click-through")
start("custom")
swipe(220,402,0,-154)
assert(lv.offset_y(list)>0 and not navigation.has_pending())
swipe(40,452,15,-64)
finish(2)
start("modal")
swipe(435,474,-30,-122)
finish(3)
start("kit")
touch(344,364)
finish(4)
for n=5,24 do
    start("kit")
    swipe(245,465,-12,-110)
    finish(n)
end
print("PASS custom LVGL scrolling, boundary swipe, modal, normal Home button, 24 exits with pause/destroy and HTTP route teardown")
