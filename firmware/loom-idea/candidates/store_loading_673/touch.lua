offline=true
tap(190,165);assert(starts==0 and current.card.title=="Wi-Fi offline")
offline=false
tap(340,390);assert(starts==1 and code==2 and current.card.loading)
back("App Store");assert(code==0 and current.rows[1].value=="Browse")
tap(190,165);assert(code==2 and current.card.title=="Loading apps")
local loading=current
lv.capture("loading.ppm")
wait(20);lv.capture("moving.ppm")
for i=0,39 do
    lv.capture(string.format("frame%02d.ppm",i))
    wait(2)
end
wait(10);lv.capture("waiting.ppm")
assert(current==loading and starts==2 and kb==0)
code=504;wait(16);assert(current.card.title=="Connection lost" and current.actions[2].label=="Retry")
tap(340,390);assert(current.card.loading and starts==3)
local saved=list;list={};code=200;wait(16)
assert(current.card.title=="No apps yet")
list=saved;tap(340,390);assert(current.card.loading and starts==4)
code=200;wait(16);assert(current.rows[1].label=="Reef Lite")
tap(340,390);assert(current.rows[1].label=="Notes")
tap(340,390);assert(current.card.loading and starts==5)
back("App Store");wait(25);assert(code==0 and current.rows[1].value=="Browse")
proposed="https://apps.example.com/store"
tap(190,165);assert(current.actions[2].label=="Use store" and starts==5)
tap(340,390);assert(base=="https://apps.example.com/store" and current.card.loading)
back("App Store");tap(190,165);assert(current.card.loading and starts==7)
view.close();wait(20);assert(code==0)
launch(0);tap(265,445);tap(347,182);tap(190,165);assert(current.card.loading and starts==8)
print("PASS offline, immediate loading, slow response, same card, cancel, retry, empty, refresh, custom store, close/reenter")
