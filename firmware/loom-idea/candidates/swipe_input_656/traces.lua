local exits=0
nav.set_handler(function(action)
    assert(action.type=="home")
    assert(app.stop("home"))
    exits=exits+1
    return true
end)
local function drag(samples, should_exit)
    local before=exits
    for i,y in ipairs(samples) do
        lv.pointer(240,y,true)
        step(1)
        assert(not nav.has_pending(),"premature exit at sample "..i)
    end
    lv.pointer(240,samples[#samples],false)
    step(2)
    assert(nav.has_pending()==should_exit,table.concat(samples,","))
    if should_exit then
        assert(nav.process_next())
        step(3)
        assert(not nav.has_pending() and not app.current() and exits==before+1 and lv.memory()==0)
    else
        assert(app.current() and exits==before)
    end
end
open()
step(4)
drag({466,416,376},not stock)
if stock then
    lv.capture("missed654.ppm")
    print("PASS 654 reproduced missing Home at 466 -> 416 -> 376, release")
    return
end
open()
step(3)
drag({466,402,365,459},false)
drag({466,410},false)
drag({466,356},true)
open()
step(3)
drag({469,458,447,433,397,370,349,313},true)
open()
step(3)
drag({466,402},true)
print("PASS 656 Reef HTTP sparse, fast, multi-sample and exact 64px swipes; reversal and short stay; four exits free buffers")
