-- A shell owns eight transparent clusters. LVGL moves the painted trails;
-- no canvas is re-encoded and no trigonometry runs inside the timer.
local sin,cos,floor=math.sin,math.cos,math.floor
return function(lv,root)
    local colors={
        {0xfffaf3,0xffc467,0xff702e,0xae3756},
        {0xffffff,0xffa3d5,0xff3877,0xb52c83},
        {0xffffff,0x8bfeff,0x34cfff,0x4975fa},
        {0xfffae2,0xeeccff,0xc977ff,0x9750db},
        {0xffffd2,0xafffb1,0x37fbb8,0x1ca5a9}
    }
    local bank,slots,serial={},{},0
    local fade={}
    for i=0,20 do fade[i]={opa=i<12 and 255 or (21-i)*27} end
    for k,c in ipairs(colors) do
        local petals={}
        for i=1,8 do
            local a=i*math.pi/4+k*.37
            local dx,dy=cos(a),sin(a)
            local node=assert(lv.canvas(root,{w=40,h=40,x=0,y=0,color_format="argb8888"}))
            node:add_flag("HIDDEN")
            for ray=-2,2 do
                local reach=ray%2==0 and 8 or -1
                for j=0,9 do
                    local u,v=reach-j*1.6,ray*(6-j*.19)
                    local x=floor(19+dx*u-dy*v+.5)
                    local y=floor(19+dy*u+dx*v+.5)
                    local col=c[1+(j+2)//3]
                    node:set_px(x,y,col)
                    if j==0 or j==3 then node:set_px(x+1,y,col);node:set_px(x,y+1,col) end
                end
            end
            local path={}
            for t=0,20 do
                local r=(i%2==0 and 80 or 72)*(t+1)/(t+5)
                path[t]={floor(dx*r)-19,floor(dy*r+t*t*.09)-19}
            end
            petals[i]={node=node,path=path}
        end
        bank[k]=petals
    end
    local function hide(p)
        for _,petal in ipairs(p.parts) do petal.node:add_flag("HIDDEN") end
    end
    local function launch(x,y)
        local slot=serial%3+1
        if slots[slot] then hide(slots[slot]) end
        local parts=bank[serial%#bank+1]
        serial=serial+1
        slots[slot]={x=x,y=y,t=-5,parts=parts}
        local head=parts[1].node
        head:set_pos(x-19,291)
        head:set_style(fade[0])
        head:clear_flag("HIDDEN")
    end
    local function draw(slot)
        local p=slots[slot]
        if not p then return end
        local t=p.t
        if t<0 then
            p.parts[1].node:set_pos(p.x-19,p.y-19+((310-p.y)*t*t)//36)
        elseif t<=20 then
            for _,part in ipairs(p.parts) do
                local node,offset=part.node,part.path[t]
                node:set_pos(p.x+offset[1],p.y+offset[2])
                if t==0 or t>=12 then node:set_style(fade[t]) end
                if t==0 then node:clear_flag("HIDDEN") end
            end
        else
            hide(p)
            slots[slot]=nil
        end
        p.t=t+1
    end
    return launch,draw
end
