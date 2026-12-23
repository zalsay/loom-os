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
    print(stock and "656" or "658",name,want and "Home" or "App")
end
open()
step(4)
tap(240,440)
step(760)
assert(saved and saved.meals==3 and not nav.has_pending(),"bottom tap should feed")
drag("late",240,{444,410,350},0,1,not stock)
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
drag("jitter",240,{466,438},0,1,false)
drag("pull back",240,{466,382,461},0,1,false)
drag("timeout",240,{466,360},0,62,false)
local before=exits
lv.raw(240,465,true);lv.tick(10)
lv.raw(240,390,true);lv.tick(10)
assert(not nav.has_pending())
lv.raw(240,390,false);lv.tick(10)
finish(before)
assert(app.stop("home"))
print("PASS 658 Reef HTTP bottom tap, click suppression, releases, cancellation, 10ms timer and cleanup",exits)
