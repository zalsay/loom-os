-- Build a static tree in narrow bands. The black edge of each band masks
-- the bursts below it; the rest of the screen belongs to the fireworks.
local floor, abs, sin = math.floor, math.abs, math.sin
local min, max, concat = math.min, math.max, table.concat
local function ink(c)
    local v=(c>>8&0xf800)|(c>>5&0x7e0)|(c>>3&31)
    return string.char(v&255,v>>8):rep(2)
end
local function stage(lv,root)
    local seed=946189984
    local function rnd(n)
        seed=seed*48271%2147483647
        return seed%n
    end
    local base,extent={},{}
    local black=ink(0)
    local function dot(x,y,c)
        local row=base[y]
        if not row then
            row={}
            base[y]=row
            extent[y]=0
        end
        row[x]=c
        extent[y]=max(extent[y],abs(x-120))
    end
    local function span(x,y,n,c)
        local v=ink(c)
        for i=x,x+n-1 do dot(i,y,v) end
    end
    for y=145,180 do span(113,y,15,0x5c2930);span(115,y,4,0xbe6839) end

    -- Overlapping tiers of evergreen boughs. Save their silhouette for
    -- depth clipping: explosions only paint the sky behind the branches.
    local shade={0x041625,0x032334,0x003537,0x045044,0x087056,0x159472,0x45c294}
    for k=6,1,-1 do
        local bottom=34+k*22
        local w=9+10*k
        local h=32+k*4
        for j=0,h do
            local r=floor(w*(j/h)^1.33)
            for x=-r,r do
                local q=x/(r+1)
                local y=bottom-h+j+floor(r*.13*(1-q*q)+2*sin(x*.48+k))
                local a=3+floor(1.15*sin(x*.41+j*.19)+rnd(3)-q)
                if j>h-4 then a=a+1 end
                if j<h*.45 then a=a-2 end
                local color=shade[max(1,min(7,a))]
                span(120+x,y,1,color)
                if j<h then span(120+x,y+1,1,color) end
            end
        end
    end
    local function paint()
        for top=0,184,8 do
            local radius=0
            for y=top,top+7 do radius=max(radius,extent[y] or 0) end
            if radius>0 then
                local lines={}
                for y=top,top+7 do
                    local row=base[y] or {}
                    for x=120-radius,120+radius do row[x]=row[x] or black end
                    lines[#lines+1]=concat(row,"",120-radius,120+radius):rep(2)
                end
                local layer=assert(lv.canvas(root,{x=240-radius*2,y=top*2,
                    w=radius*4+2,h=16,color_format="rgb565"}))
                assert(layer:set_rgb565_data(concat(lines)))
            end
        end
    end
    return dot,paint,ink,rnd
end
return stage
