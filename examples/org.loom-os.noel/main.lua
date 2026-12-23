local stage=require("stage")
local fireworks=require("fireworks")
local floor,abs,sin,cos=math.floor,math.abs,math.sin,math.cos

local function create(ctx)
    local root,lv=ctx.ui.root,ctx.ui.lv
    root:set_scroll({dir="none"})
    root:set_style({radius=0,bg_color="#000000",bg_opa=255})
    local launch,bursts=fireworks(lv,root)
    local dot,paint,ink,rnd=stage(lv,root)
    local colors={
        {0x75371d,0xee761c,0xffc23c,0xfff08d,0xffffff},
        {0x7a0835,0xc70f4c,0xff2454,0xff8a89,0xfff1ce},
        {0x133070,0x2554d2,0x42cffe,0x8ffbfb,0xffffff},
        {0x591961,0xc22c83,0xff78b1,0xffcad8,0xffffff}
    }
    local gold={}
    for i,c in ipairs(colors[1]) do gold[i]=ink(c) end
    local mint,white=ink(0x51ebac),ink(0xfffadc)
    local function flare(x,y,c,n)
        for i=1,n do
            local a=c[i==1 and 4 or 2]
            dot(x+i,y,a);dot(x-i,y,a);dot(x,y+i,a);dot(x,y-i,a)
        end
        dot(x,y,c[5])
    end
    -- Project fine foliage, lights and the spiral once, below the moving baubles.
    local needles={ink(0x014039),ink(0x037454),ink(0x11a16b),ink(0x73e9ac)}
    local function tree()
        for tier=1,6 do
            local n=9+3*tier
            local r=5+10*tier
            for i=1,n do
                local a=6.283185*i/n+tier*1.1+.041
                local z=r*sin(a)
                if z>0 then
                    local x=floor(120+r*cos(a))
                    local y=floor(30+22*tier+z*.13+(i+tier)%3)
                    for j=0,4 do
                        local color=needles[1+j//2]
                        dot(x-j,y-j//2,color);dot(x+j,y-j//2,color)
                        dot(x-j,y-j//2-1,needles[2+j//2])
                    end
                end
            end
        end
        local function project(a,r,y)
            local z=sin(a)*r
            if z<0 then return end
            local scale=355/(355-z)
            return 120+floor(cos(a)*r*scale+.5),floor(98+(y-98)*scale+z*.078+.5)
        end
        for i=1,540 do
            local t=(rnd(1000)/1000)^.59
            local r=(5+59*t)*(.76+rnd(29)/100)
            local color=rnd(6)
            local x,y=project(i*2.39996+.041,r,32+125*t)
            if x then
                if (1+i*7)%53<2 then flare(x,y,gold,2)
                else dot(x,y,color<3 and mint or color==3 and white or gold[3]) end
            end
        end
        for i=0,420 do
            local t=i/420
            local x,y=project(34*t+.041,5+61*t,32+t*124)
            if x then
                dot(x,y+1,gold[2]);dot(x,y,gold[4])
                if i%6==5 then flare(x,y,gold,i%19<4 and 2 or 1) end
            end
        end
    end
    local star={
        "        *        ",
        "        *        ",
        "       ***       ",
        "       ***       ",
        "      *****      ",
        "*****************",
        " *************** ",
        "   ***********   ",
        "    *********    ",
        "    *********    ",
        "    *********    ",
        "   ***** *****   ",
        "   ***     ***   ",
        "  **         **  ",
        "  *           *  "
    }
    local function crown()
        local l=12
        for i=1,l do
            dot(120-i,22,gold[3]);dot(120+i,22,gold[3])
            dot(120,22-i,gold[3]);dot(120,22+i,gold[3])
        end
        for y,row in ipairs(star) do
            for x=1,#row do
                if row:sub(x,x)=="*" then
                    local light=abs(x-9)+abs(y-7)<4 and 5 or x<=9 and 4 or 3
                    dot(111+x,15+y,gold[light])
                end
            end
        end
    end
    tree()
    crown()
    paint()

    -- Three interleaved groups share a projected front arc per tier.
    -- Build positions and the transparent sprites once, outside the timer.
    local groups={{},{},{}}
    local steps=78
    for tier=1,6 do
        local path={}
        local r=12+9*(tier-1)
        local y=49+20*(tier-1)
        for i=0,steps-1 do
            local a=math.pi*(i+.5)/steps
            local z=r*sin(a)
            local scale=355/(355-z)
            path[i]={floor(240+2*r*cos(a)*scale)-6,
                     floor(196+2*(y-98)*scale+z*.156+6*cos(a+tier))-8}
        end
        for group=1,3 do
            local c=colors[(tier*3+group)%4+1]
            local obj=assert(lv.canvas(root,{w=20,h=22,x=0,y=0,color_format="argb8888"}))
            for j=-3,3 do
                local w=abs(j)==3 and 1 or abs(j)==2 and 2 or 3
                for i=-w,w do
                    local v=c[1+(i*i+j*j<9 and 1 or 0)+(i+j<2 and 1 or 0)]
                    if i==-1 and j==-1 then v=c[5]
                    elseif (i==-2 and j==0) or (i==0 and j==-2) then v=c[4] end
                    local x,y=6+i*2,8+j*2
                    obj:set_px(x,y,v);obj:set_px(x+1,y,v)
                    obj:set_px(x,y+1,v);obj:set_px(x+1,y+1,v)
                end
            end
            obj:set_px(6,1,0xffc23c);obj:set_px(7,1,0xffc23c)
            -- A highlight moves with the bauble at no extra per-frame cost.
            obj:set_px(17,18,0xfffadc)
            obj:set_px(16,18,0xffc23c);obj:set_px(18,18,0xffc23c)
            obj:set_px(17,17,0xffc23c);obj:set_px(17,19,0xffc23c)
            groups[group][tier]={node=obj,path=path,phase=(tier*17+group*26)%steps}
        end
    end
    local function rotate(group)
        for _,ball in ipairs(groups[group]) do
            local xy=ball.path[ball.phase]
            ball.node:set_pos(xy[1],xy[2])
            ball.phase=(ball.phase+1)%steps
        end
    end
    for group=1,3 do rotate(group) end
    local group=1
    local function tick()
        rotate(group)
        bursts(group)
        group=group%3+1
    end
    -- The Loom click event has no coordinates. Map a transparent 8 x 4
    -- hit grid to launch sites; move central bursts out from under the crown.
    for col=0,7 do
        for row=0,3 do
            local cell=assert(lv.container(root,{x=col*60,y=row*105,w=60,h=105,
                pad=0,radius=0,border_width=0,bg_opa=0}))
            cell:set_scroll({dir="none"})
            cell:add_flag("CLICKABLE")
            cell:on("clicked",function()
                local x=math.max(26,math.min(213,15+30*col))
                local y=34+row*23
                if col==3 or col==4 then x=120+(col==3 and -1 or 1)*(24+row*8) end
                launch(2*x,2*y)
            end)
        end
    end
    assert(ctx.timer.every(30,tick))
end
return {on_create=create}
