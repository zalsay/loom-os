local lagoon=require("lagoon")
local sprite=require("sprites")
local sin, floor, abs=math.sin,math.floor,math.abs
-- Lookup phase offsets rather than evaluating several sine waves per fish.
local wave={}
for i=0,255 do wave[i]=sin(i*math.pi/128) end
local function clamp(v,a,b) return math.min(b,math.max(a,v)) end
local function visible(obj,show)
    if show then obj:clear_flag("HIDDEN") else obj:add_flag("HIDDEN") end
end

local flush
local function create(ctx)
    local lv,root=ctx.ui.lv,ctx.ui.root
    root:set_scroll({dir="none"})
    root:set_style({radius=0})
    local function box(x,y,w,h,c,a,r)
        local o=assert(lv.container(root,{x=x,y=y,w=w,h=h,pad=0,border_width=0,
            bg_color=c,bg_opa=a,radius=r or 0}))
        o:set_scroll({dir="none"})
        return o
    end
    local function icon(parent,name,z,x,y)
        local obj=sprite(lv,parent,name,z)
        obj:set_pos(x,y)
        return obj
    end
    local state=ctx.storage.read_json("lagoon.json")
    if type(state)~="table" then state={} end
    local night=state.night==true
    local meals=clamp(floor(tonumber(state.meals) or 0),0,30)
    local dirty=false
    local function save()
        if ctx.storage.write_json("lagoon.json",{night=night,meals=meals}) then dirty=false end
    end
    flush=function() if dirty then save() end end

    lagoon(lv,root)
    local shade=box(0,0,480,420,"#100835",0)
    local bubbles={}
    for i=1,10 do
        bubbles[i]={node=sprite(lv,root,"bubble",i%4==0 and 2 or 1),x=(i*131)%448+12}
    end
    local species={
        {"clown",4,"oy",155,146,1},{"tang",4,"ya",365,230,-1},
        {"angel",4,"by",341,95,-1},{"cherry",3,"ph",135,265,1},
        {"mint",3,"gm",243,295,1},{"tang",2,"ya",85,85,1},
        {"cherry",2,"ph",240,178,-1},{"angel",2,"by",380,298,-1},
        {"clown",2,"oy",180,210,1}
    }
    local fish={}
    local function spawn(queue)
        local i=#fish+1
        local s=species[i]
        local f={x=s[4],y=s[5],dir=s[6],lane=s[5],speed=.9+(i*17%9)*.13}
        local z=s[2]
        for _,d in ipairs({-1,1}) do
            local tail,tw,th=sprite(lv,root,"tail",z,d,s[3],queue)
            local body,w,h=sprite(lv,root,s[1],z,d,nil,queue)
            f[d]={body=body,tail=tail}
            f.w,f.h,f.tw,f.th=w,h,tw,th
            if not queue and d~=f.dir then
                visible(body,false);visible(tail,false)
            end
        end
        if queue then return f end
        fish[i]=f
    end
    for i=1,4+meals//6 do spawn() end
    -- Start preparing the next fish before its sixth bite. Keep all work on
    -- the UI thread and let Home run between rows, even during rapid feeding.
    local queue,nextFish
    local function grow()
        if not nextFish and #fish<9 and meals>=(#fish-3)*6-2 then
            queue={}
            nextFish=spawn(queue)
        end
        if not nextFish then return end
        local job=queue[#queue]
        if job then
            job.paint(job.row)
            if job.row==job.last then queue[#queue]=nil else job.row=job.row+1 end
        elseif #fish<4+meals//6 then
            nextFish.new=true
            fish[#fish+1]=nextFish
            nextFish,queue=nil,nil
        end
    end
    local food,activeFood={},0
    for i=1,6 do
        local o=sprite(lv,root,"crumb",3)
        visible(o,false)
        food[i]={node=o}
    end
    local heart=sprite(lv,root,"heart",3)
    local love,heartX,heartY=0,0,0
    visible(heart,false)
    local time,phase=0,0
    local hint=box(150,359,180,42,"#061b39",207,21)
    lv.label(hint,{text="Tap to feed",x=20,y=6,loom_font_px=24,text_color="#fff6d9"})
    local function dismiss()
        if hint then visible(hint,false);hint=nil end
    end
    local function feed(x)
        dismiss()
        local remaining=3
        for i,p in ipairs(food) do
            if not p.y then
                activeFood=activeFood+1
                p.x=clamp(x+(remaining-2)*24,52,428)
                p.y=9+(remaining-1)*15
                p.node:set_pos(p.x,p.y)
                visible(p.node,true)
                remaining=remaining-1
                if remaining==0 then break end
            end
        end
    end
    for i=0,7 do
        local water=box(i*60,0,60,420,"#000000",0)
        water:add_flag("CLICKABLE")
        water:on("clicked",function() feed(i*60+30) end)
    end
    local badge=box(14,14,108,42,"#071c39",183,21)
    icon(badge,"heart",3,11,12)
    local counter=lv.label(badge,{x=39,y=6,text="",loom_font_px=24,text_color="#fff6da"})
    local function update()
        counter:set_text(meals==30 and "MAX" or (meals%6).."/6")
    end
    update()
    badge:on("clicked",function() feed(84) end)
    local lamp=box(408,12,58,54,"#071c39",190,26)
    local sun=icon(lamp,"sun",3,15,13)
    local moon=icon(lamp,"moon",3,15,15)
    local function light()
        shade:set_style({bg_opa=night and 171 or 0})
        visible(moon,not night)
        visible(sun,night)
    end
    light()
    lamp:on("clicked",function() night=not night;light();dirty=true;save() end)

    local function removeFood(p)
        activeFood=activeFood-1
        p.y=nil
        visible(p.node,false)
    end
    local function swim(first,stride)
        for i=first,#fish,stride do
            local f=fish[i]
            local target,best=nil,1e6
            if activeFood>0 and not f.rest then
                for j=1,#food do
                    local p=food[j]
                    if p.y and p.y>45 and not p.claim then
                        local dist=abs(f.x-p.x)+abs(f.y-p.y)
                        if dist<best then target,best=j,dist end
                    end
                end
            end
            if f.rest then f.rest=f.rest-1;if f.rest<=0 then f.rest=nil end end
            local d=f.dir
            if target then
                local p=food[target]
                p.claim=true
                local dx,dy=p.x-f.x,p.y-f.y
                if abs(dx)>8 then d=dx>0 and 1 or -1 end
                f.x=f.x+clamp(dx,-4.5,4.5)
                f.y=f.y+clamp(dy,-4,4)
                if abs(dx)<f.w*.55+6 and abs(dy)<14 then
                    removeFood(p)
                    f.rest=48
                    heartX,heartY=floor(f.x)-10,floor(f.y)-58
                    love=24;visible(heart,true)
                    if meals<30 then
                        meals=meals+1
                        dirty=true
                        update()
                    end
                end
            else
                if f.x<59 then d=1 elseif f.x>421 then d=-1 end
                f.x=f.x+d*f.speed*(1+.36*wave[(time*3+i*41)%256])
                local lane=f.lane+18*wave[(time*2+i*29)%256]+10*wave[(time+i*41)%256]
                f.y=f.y+clamp((lane-f.y)*.09,-2,2)
            end
            if d~=f.dir and not f.new then
                visible(f[f.dir].body,false);visible(f[f.dir].tail,false)
            end
            local x,y=floor(f.x),floor(f.y+wave[(time*5+i*41)%256]*2)
            f[d].body:set_pos(x-f.w//2,y-f.h//2)
            local swing=floor(3*wave[(time*20+i*41)%256])
            f[d].tail:set_pos(x-d*((f.w+f.tw)//2-6-abs(swing))-f.tw//2,y-f.th//2+swing)
            if f.new or d~=f.dir then
                visible(f[d].body,true);visible(f[d].tail,true)
                f.dir=d
                f.new=nil
            end
        end
    end
    -- The fish still take one step per 80 ms, but a callback updates at
    -- most half of them. Food reservations last across both half-steps.
    local function tick()
        if phase%2==0 then
            time=time+1
            if time==110 then dismiss() end
            if activeFood>0 then
                for _,p in ipairs(food) do p.claim=nil end
            end
        end
        for i=phase+1,#bubbles,4 do
            local bubble=bubbles[i]
            local y=335-((time*(i%3+1)+i*89)%347)
            bubble.node:set_pos(bubble.x+floor(7*wave[(time*4+i*41)%256]),y)
        end
        if phase%2==1 and love>0 then
            love=love-1
            heart:set_pos(heartX,heartY+love)
            if love==0 then visible(heart,false) end
        end
        for i=phase%2+1,activeFood>0 and #food or 0,2 do
            local p=food[i]
            if p.y then
                p.y=p.y+1.45
                p.node:set_pos(p.x,floor(p.y))
                if p.y>344 then
                    removeFood(p)
                end
            end
        end
        swim(phase%2+1,2)
        grow()
        phase=(phase+1)%4
        if dirty and activeFood==0 and phase==0 and time%12==0 then flush() end
    end
    for i,b in ipairs(bubbles) do b.node:set_pos(b.x,335-(i*89)%347) end
    swim(1,1)
    assert(ctx.timer.every(40,tick))
end
return {on_create=create,on_pause=function() if flush then flush() end end}
