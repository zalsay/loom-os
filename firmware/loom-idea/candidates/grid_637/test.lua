package.path=arg[1].."/?.lua"
local lv=preview_lvgl
local screen=lv.screen()
screen:set_style({bg_color="#000000"})
local root=lv.container(screen,{x=0,y=32,w=480,h=448,pad=0,border_width=0,bg_color="#000000",bg_opa=255,radius=0})
root:set_scroll({dir="none"})
lv.label(screen,{text="Loom OS",x=28,y=7,text_color="#FFFFFF"})
local ui={lvgl=lv,app_layer=root,app_width=480,app_height=448}
local kit=require("api.ui")
local make=kit.new_kit
local current,view,records,opened
function kit.new_kit(...)
    local v=make(...)
    local show=v.show
    function v.show(spec) current=spec; return show(spec) end
    return v
end
local launcher=require("ui.launcher")
local owner={disarm_install=function() end,pair_install_state=function()return 2 end,open_local_setup=lv.open_setup}
local nav={open=function(id) assert(not opened); opened=id end}
local apps={list=function() return records end,available=function()return {{name="Demo",version="1.0",id="demo"}} end}
local function wait(n)
    for i=1,n or 4 do lv.tick(20);view.step(20) end
end
local function page(name) assert(current.title==name,"expected "..name..", got "..current.title) end
local function launch(n)
    if view then view.close() end
    records={}
    for i=1,n do
        local name=({"Clock","Notes","Music","Photos","Timer","Weather","Reader","Tasks","Studio","Maps"})[i] or "a very long app name"
        records[i]={id=i,manifest={name=name,version="1.0"},managed=true}
    end
    view=launcher.show(ui,nil,nav,apps,function()error("unexpected exit")end,nil,owner)
    wait();page("Apps")
end
local function tap(x,y,n)
    lv.pointer(x,y,true);wait(n or 2);lv.pointer(x,y,false);wait()
end
local function drag(x,y,dx,dy)
    for i=0,4 do lv.pointer(x+dx*i//4,y+dy*i//4,true);wait(1) end
    lv.pointer(x+dx,y+dy,false);wait();assert(not opened)
end
local function back(name) tap(140,390);page(name) end
launch(9)
lv.capture("apps.ppm")
drag(96,145,120,0);page("Apps")
drag(96,145,32,0);page("Apps")
drag(96,145,0,170);page("Apps")
drag(240,145,-120,156);page("Apps")
tap(96,145);assert(opened==1);opened=nil
tap(240,251,30);page("App details");assert(current.card.title=="Timer" and not opened);back("Apps")
tap(380,65);page("Voice");assert(current.card.detail=="Voice is not configured.");back("Apps")
drag(384,145,-240,12);page("Tools")
lv.capture("tools.ppm")
drag(347,182,-210,0);page("Tools")
tap(133,182);page("Settings");assert(#current.rows==3 and #current.actions==1);back("Tools")
tap(347,182);page("Local apps");back("Tools")
for i=0,1 do
    tap(133+i*214,337);assert(lv.active_setup()==i)
    tap(135,390);assert(lv.active_setup()==-1);page("Tools")
end
drag(133,337,240,-10);page("Apps");assert(lv.active_setup()==-1)
tap(265,445);page("Tools");tap(211,445);page("Apps")
-- Start on Voice, a caption, the page control and a gap. No tap leaks.
drag(380,65,-120,0);page("Tools")
drag(120,180,200,0);page("Apps")
drag(240,192,-60,3);page("Tools")
drag(211,445,85,0);page("Apps")
view.motion(true)
for i=1,12 do
    drag(465,281,-160,0);page("Tools")
    drag(133,337,240,0);page("Apps");assert(lv.active_setup()==-1)
end
wait(15)
for i=1,9 do
    tap(96+((i-1)%3)*144,145+((i-1)//3)*106)
    assert(opened==i);opened=nil
end
for _,n in ipairs({0,1,2,10,11}) do
    launch(n)
    if n==0 then lv.capture("empty.ppm") end
    drag(345,220,-200,0);page("Tools")
    if n>9 then
        drag(347,337,-220,-10);page("Apps")
        if n==11 then lv.capture("overflow.ppm") end
        tap(96,145);assert(opened==10);opened=nil
        drag(96,145,200,0);page("Tools")
    end
    drag(130,182,210,0);page("Apps")
end
print("PASS: grid, gestures, bounds, launch/details, Voice, Settings, Install, Wi-Fi, AI Model, Back, pagination")
