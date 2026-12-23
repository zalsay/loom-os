-- Original pixel sprites face right. Separate fins flutter independently.
local ink={
  k=0x101d44,w=0xfff9da,b=0xbdeff6,p=0xff5487,r=0xb52b60,h=0xffa4ad,
  g=0x14caad,m=0x80ffce,f=0x0e8288,c=0x2ccfff,d=0x2640b2,l=0x4970ff,
  y=0xffc12d,a=0xffed76,o=0xff8020,t=0xd94928,s=0xf2ffff,z=0x79f7fd
}
local art={
  clown={
    ".......ttttt.......",
    "......tooyyot......",
    "....kkwwkkookkk....",
    "...kookwwkoowwwkk..",
    "..koyykwwkoowwkoak.",
    ".kooyykwwkoowwkoook",
    "kwwookbwwkoowwkokwk",
    "kwwookbwwkoowwkokkk",
    ".ktookbwwkttwwkoook",
    "..ktotkbwkoobwkook.",
    "...kttkbwktobwktk..",
    "....kkkbbkttkkk....",
    ".......kttkk.......",
    "........kk........."},
  tang={
    "......dddddd.....",
    "....dllccccldd...",
    "...dllcckkkkkld..",
    "..dllckkddddkkld.",
    ".dlcckklcccccllld",
    "dyyyykkllcclllkwk",
    "dayyykkddddlllkkk",
    ".dyyydkkkkkdlllld",
    "..ddlllddddlllld.",
    "....ddllllllldd..",
    "......ddddddd...."},
  angel={
    "....k..........",
    "....kyk........",
    ".....kyk.......",
    "....kkaykk.....",
    "...kwwkyykkyk..",
    "..kbwwkkaykyyk.",
    ".kbkwwkkaykwyyk",
    "kbkkwwkkwwkkwkk",
    ".kbkwwkkwwkkyyk",
    "..kbwwkkwwkyyk.",
    "...kbwkkwwkyk..",
    "....kkbkkykk...",
    ".....kykk......",
    "....kyk.k......",
    "...kyk..k......",
    "...k....k......"},
  cherry={
    "....rrr........",
    "...rphprrr.....",
    "..rphhwwwhrr...",
    ".rphwwhhhhphr..",
    "rppppppppppkwk.",
    ".rppprrpphpkkk.",
    "..rrrphhwwwhhr.",
    "....rrwwwwrrr..",
    "......rrrr....."},
  mint={
    "....gggg.....",
    "...gmmwwgg...",
    "..gmwwmmmmg..",
    ".gmgmmgmggmg.",
    "gmggggggggkwk",
    ".fgmggggggkkf",
    "..fmmmmmmmff.",
    "...ffwwwff...",
    ".....fff....."},
  tail={"kk....","kxyk..",".kxykk",".kxyyk","..kxyk",".kxyyk",".kxykk","kxyk..","kk...."},
  bubble={".szz.","sw..z","z...z","z...z",".zzz."},
  heart={".pp.pp.","phppppp","ppppppp",".ppppp.","..ppp..","...p..."},
  crumb={".a.","aya",".o."},
  moon={"...ww....","..ww.....",".www.....","wwww.....","wwww....a","wwwww..a.",".wwwwww..","..wwww..."},
  sun={"....a....",".a..a..a.","..aaaaa..","..ayyya..","aayyyyyaa","..ayyya..","..aaaaa..",".a..a..a.","....a...."}
}
return function(lv,parent,kind,z,dir,tail,incremental)
    local map=art[kind]
    local w,h=#map[1]*z,#map*z
    local obj=assert(lv.canvas(parent,{x=0,y=0,w=w,h=h,color_format="argb8888"}))
    local a,b
    if tail then a,b=ink[tail:sub(1,1)],ink[tail:sub(2,2)] end
    local function paint(j)
        local row=map[j]
        assert(#row*z==w,kind)
        for i=1,#row do
            local key=row:sub(i,i)
            local c=key=="x" and a or key=="y" and b or ink[key]
            if c then
                local x=(dir==-1 and #row-i or i-1)*z
                for dy=0,z-1 do for dx=0,z-1 do obj:set_px(x+dx,(j-1)*z+dy,c) end end
            end
        end
    end
    if incremental then
        obj:add_flag("HIDDEN")
        incremental[#incremental+1]={row=1,last=#map,paint=paint}
    else
        for j=1,#map do paint(j) end
    end
    return obj,w,h
end
