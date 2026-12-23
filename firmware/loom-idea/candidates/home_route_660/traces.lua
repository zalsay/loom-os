local exits=0
nav.set_handler(function(action)
    assert(action.type=="home")
    assert(app.stop("home"))
    exits=exits+1
    return true
end)
local function finish(before)
    assert(nav.has_pending() and nav.process_next())
    step(3)
    assert(not nav.has_pending() and not app.current() and exits==before+1 and lv.memory()==0)
    open()
    step(4)
end
local function drag(name,x,ys,dx,hold,want)
    local before=exits
    for i,y in ipairs(ys) do
        lv.pointer(x+dx*(i-1)//(#ys-1),y,true)
        step(i==1 and hold or 1)
        assert(not nav.has_pending(),name.." early exit")
    end
    if name=="late" and not stock then lv.capture("reef-pull.ppm") end
    lv.pointer(x+dx,ys[#ys],false)
    step(2)
    assert(nav.has_pending()==want,name)
    if want then
        if name=="late" then
            step(760)
            assert(saved.meals==3,"swipe also triggered feeding")
        end
        finish(before)
    else
        assert(app.current() and exits==before)
    end
    print(stock and "658" or "660",name,want and "Home" or "App")
end
open()
step(4)
tap(240,440)
step(760)
assert(saved and saved.meals==3 and not nav.has_pending(),"bottom tap should feed")
local begin=exits
lv.pointer(240,466,true)
if not stock then
    assert(lv.grip()&31==1,lv.grip())
end
lv.pointer(240,466,false);step(2)
assert(nav.has_pending()==(not stock))
if not stock then
    local status=lv.grip()
    assert(status&31==11 and (status>>13)&255==1 and (status>>21)&3==3,status)
    finish(begin)
    assert(lv.grip()&31==0)
end
print(stock and "658" or "660","single active report",stock and "App" or "Home")
drag("16px",240,{466,450},2,1,not stock)
drag("28px",240,{466,438},0,1,not stock)
if stock then return end
drag("late",240,{444,410,350},0,1,true)
for _,v in ipairs({-1,2}) do
    lv.pointer(240,466,true);lv.pointer(240,402,true)
    assert(lv.grip()&31==4)
    lv.grip(v)
    lv.pointer(240,460,true);lv.pointer(240,390,true);lv.pointer(240,390,false);step(1)
    assert(not nav.has_pending() and lv.grip()&31==(v==-1 and 9 or 8))
end
lv.pointer(240,466,true);step(1);lv.capture("grip-touch.ppm")
lv.pointer(240,466,false);step(2);finish(exits)
drag("outside handle tap",100,{466,466},0,1,false)
drag("handle long hold",240,{465,465},0,35,false)
drag("content short",240,{440,412},0,1,false)
drag("side tap",330,{466,466},0,1,false)
drag("short",240,{466,420},0,1,not stock)
drag("roll",240,{466,426,436},0,1,not stock)
drag("diagonal",215,{425,374,320},45,1,not stock)
drag("hold 1s",240,{466,360},0,50,not stock)
drag("full",240,{466,350},0,1,true)
if stock then return end
drag("boundary",128,{416,380},0,1,true)
drag("side grip",52,{452,400},12,1,true)
drag("above",240,{415,320},0,1,false)
drag("off center",70,{440,320},0,1,false)
drag("sideways",220,{466,425,390},120,1,false)
drag("jitter",240,{466,464},0,1,true)
drag("pull back",240,{466,382,461},0,1,false)
drag("timeout",240,{466,360},0,62,false)
local before=exits
lv.raw(240,465,true);lv.tick(10)
lv.raw(240,390,true);lv.tick(10)
assert(not nav.has_pending())
lv.raw(240,390,false);lv.tick(10)
finish(before)
assert(app.stop("home"))
assert(lv.grip()>>31==0)
print("PASS 660 Reef HTTP bottom tap, click suppression, releases, cancellation, 10ms timer and cleanup",exits)
