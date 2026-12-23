-- Paint the reef once, in 30-pixel strips. Only the sprites move.
local sin, floor, abs = math.sin, math.floor, math.abs
local function mix(a,b,t)
    local function ch(s)
        local x,y=(a>>s)&255,(b>>s)&255
        return floor(x+(y-x)*t)
    end
    return (ch(16)<<16)|(ch(8)<<8)|ch(0)
end

return function(lv,root)
    local seed=311
    local function roll(n)
        seed=(seed*25173+13849)%65536
        return seed%n
    end
    local palette={}
    local function ink(c)
        if not palette[c] then
            local v=((c>>8)&0xf800)|((c>>5)&0x7e0)|((c>>3)&31)
            palette[c]=string.char(v&255,v>>8):rep(3)
        end
        return palette[c]
    end
    local rows={}
    local function span(y,x,n,c)
        local row=rows[y]
        if not row then return end
        x=floor(x)
        local v=ink(c)
        for i=math.max(0,x),math.min(159,x+n-1) do row[i+1]=v end
    end
    -- Surface caustics, diagonal light shafts and the distant shelf.
    for y=0,139 do
        rows[y]={}
        local water=y<50 and mix(0x16c7c9,0x0967a0,y/50)
            or mix(0x0967a0,0x091840,math.min(1,(y-50)/74))
        span(y,0,160,water)
        local glow=(1-math.min(y,100)/100)
        for _,r in ipairs({{31,11,.10},{48,3,.14},{72,26,.14},{100,6,.22},{124,13,.1},{152,5,.08}}) do
            span(y,r[1]-y*.44,r[2]+y//14,mix(water,0xb9fff4,r[3]*glow))
        end
        if y<15 then
            for i=1,18-y do
                span(y,roll(162)-6,2+roll(16),mix(water,0xc2fff3,roll(7)*.1*(1-y/15)))
            end
        end
        if roll(3)>0 then span(y,roll(160),1,mix(water,0x95ffff,.4)) end
    end
    for i=1,2 do
        for x=0,159 do
            local top=floor(78+i*13+10*sin(x*.091+i)+5*sin(x*.24)+roll(3)-abs(x-80)*.17)
            for y=top,120 do span(y,x,1,i==1 and 0x115281 or 0x0a3966) end
        end
    end
    for x=0,159 do
        local shore=floor(111+sin(x*.085)*3+sin(x*.22))
        for y=shore,139 do
            local c=y-shore<2 and 0x52b7bb or y<123 and 0x3087a3 or 0x22547c
            span(y,x,1,c)
        end
    end
    for i=1,152 do span(114+roll(26),roll(160),1+roll(6),roll(2)==1 and 0x479fb1 or 0x165885) end

    local function rock(x,y,w,h,top,face,shadow)
        for j=0,h do
            local inset=math.max(0,6-j)+roll(2)
            span(y+j,x+inset,w-inset*2,j<3 and top or face)
            if j>=3 then span(y+j,x+w-inset-4-j//3,4+j//3,shadow) end
            if j>4 and j%3==0 then span(y+j,x+roll(w-6)+3,3,shadow) end
        end
    end
    local function kelp(x,y,h,dx,a,b)
        for j=0,h do
            local p=x+sin(j/5)*2+dx*j/h
            local w=math.min(4,1+(h-j)//3)
            span(y-j,p,w,a)
            span(y-j,p,1,b)
        end
    end
    local function fan(x,y,h,dx,c,highlight)
        for i=0,h do
            local k=x+floor(dx*i/h)
            span(y-i,k-1,3,c)
            if i>h-3 then span(y-i,k-1,3,highlight) end
            if i%7==3 and i<h-3 then
                local d=i%2==0 and -1 or 1
                for j=1,7 do
                    span(y-i-j//2,k+d*j-1,3,c)
                    span(y-i-3-j,k+d*7-1,3,j>5 and highlight or c)
                end
            end
        end
    end
    for _,x in ipairs({3,27,124,149}) do
        for j=-2,2 do kelp(x,115,18+roll(26),j*6,0x096466,0x17a887) end
    end
    rock(-5,96,34,40,0x318597,0x1c426d,0x102453)
    rock(136,94,34,37,0x4d95a0,0x193a69,0x102453)
    fan(16,106,34,2,0xdd426e,0xff977e)
    fan(36,117,23,-4,0xab4cba,0xff95cd)
    fan(148,107,29,-6,0xa950b9,0xf69bea)
    fan(128,118,21,4,0xfa625d,0xffb354)
    for _,x in ipairs({-6,10,28,120,142}) do
        rock(x,117+roll(8),29,24,0x286081,0x142c59,0x0b1d41)
    end
    for _,x in ipairs({8,22,45,113,144,157}) do
        for j=-2,2 do kelp(x,135,8+roll(15),j*5,0x128678,0x32d79b) end
    end
    for i=1,25 do
        local x=roll(165)-5
        rock(x,130+roll(10),9+roll(10),11,0x174568,0x0a234a,0x061737)
    end
    -- Striped sea stars.
    for _,v in ipairs({{52,118},{109,126}}) do
        for j,s in ipairs({"...a...","...a...","aabbbaa","..bbb..","..bab..",".b...b."}) do
            for k=1,#s do
                local z=s:sub(k,k)
                if z=="a" or z=="b" then span(v[2]+j,v[1]+k,1,z=="a" and 0xffb560 or 0xff674b) end
            end
        end
    end
    for y=0,139,10 do
        local data={}
        for i=y,y+9 do
            data[#data+1]=table.concat(rows[i]):rep(3)
            rows[i]=nil
        end
        local layer=assert(lv.canvas(root,{x=0,y=y*3,w=480,h=30,color_format="rgb565"}))
        assert(layer:set_rgb565_data(table.concat(data)))
    end
end
