local levels={[0]=75, [1]=40}
local writes,fail=0,false
function owner.level(id,n)
    if not n then return levels[id] end
    if fail then return false,levels[id] end
    writes=writes+1
    levels[id]=n
    return true,n
end
launch(2)
drag(384,145,-240,12);page('Tools')
tap(133,182);page('Settings')
local function expect(b,v)
    assert(current.rows[1].level==b and current.rows[2].level==v)
    assert(levels[0]==b and levels[1]==v)
end
expect(75,40)
tap(330,165);expect(70,40)
tap(398,270);expect(70,45)
lv.capture('settings.ppm')
for i=1,16 do tap(330,165);tap(330,270) end
expect(5,0);assert(writes==24)
lv.capture('minimum.ppm')
for i=1,21 do tap(398,165);tap(398,270) end
expect(100,100);assert(writes==63)
fail=true;tap(330,165);expect(100,100);lv.capture('failed.ppm')
tap(240,325);fail=false;tap(330,165);expect(95,100)
tap(350,390);page('More');assert(#current.rows==3)
lv.capture('more.ppm');tap(195,151);assert(view.motion())
tap(185,292);page('Forget Mac?');back('More');back('Settings');expect(95,100)
back('Tools');tap(133,182);page('Settings');expect(95,100)
back('Tools');view.close()
print('PASS LVGL: Settings, both +/- pairs, limits, unchanged at bounds, failed save, More, motion, pairing, reentry')
