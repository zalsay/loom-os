    -- Physical page 2 always stays one swipe from Home. Additional app
    -- pages follow Tools, so installing a tenth app never moves the settings.
    local current = 1
    local palette = {"#C64E29","#4356BA","#117966","#8A50B8","#A43E62",
                     "#216FA3","#837020","#36734C","#A34534"}
    local function app_name(record)
        local name = record.manifest.name
        if not utf8.len(name) then return "App", "A" end
        name = name:gsub("%c", " "):match("^%s*(.-)%s*$")
        if name == "" then return "App", "A" end
        local first = name:sub(1,(utf8.offset(name,2) or #name+1)-1)
        return name, first:upper()
    end

    home = function(target)
        local records = apps.list()
        local count = math.max(1, math.ceil(#records / 9)) + 1
        current = math.max(1, math.min(target or current, count))
        local tools = current == 2
        local function turn(delta)
            local i = current + delta
            if i >= 1 and i <= count then home(i) end
        end
        local function settings()
            if exit_to_idea then idea_settings() else nav.settings() end
        end
        local function setup(page)
            if owner and owner.disarm_install then owner.disarm_install() end
            if not (owner and owner.open_local_setup and owner.open_local_setup(page)) then
                view.dialog {title="Setup unavailable", detail="Try again in a moment."}
            end
        end
        local actions = {
            {"Settings", utf8.char(0xf013), "#FF8654", settings},
            {"Install", utf8.char(0xf019), "#8FDDA8", catalog},
            {"Wi-Fi", utf8.char(0xf1eb), "#74B8FF", function() setup(0) end},
            {"AI Model", utf8.char(0xf0e7), "#CC9BFF", function() setup(1) end},
        }
        local function draw(layer, bind)
            local lv = ui.lvgl
            local function rect(parent,x,y,w,h,color,radius,mode)
                local obj = assert(lv.container(parent, {x=x,y=y,w=w,h=h,bg_color=color or "#000000",
                    bg_opa=color and 255 or 0, radius=radius or 0, pad=0,border_width=0,loom_tile=mode or 0}))
                assert(obj:set_scroll({dir="none"}))
                if not mode then assert(obj:clear_flag("CLICKABLE")) end
                return obj
            end
            local function caption(parent,text,x,y,w,size,color)
                -- Device LVGL only applies a size when BOTH fields are positive.
                return assert(lv.label(parent,{text=text,x=x,y=y,w=w,h=size+8,loom_font_px=size,
                    text_color=color or "#F8F8FA",loom_tile=3}))
            end
            local function touch(parent,x,y,w,h,fill,radius,press,hold)
                local tile = rect(parent,x,y,w,h,fill,radius,hold and 2 or press and 1 or 4)
                bind(tile,"ready",function() turn(1) end)
                bind(tile,"cancel",function() turn(-1) end)
                if press then bind(tile,"clicked",press) end
                if hold then bind(tile,"value_changed",hold) end
                return tile
            end
            local root = touch(layer,0,0,ui.app_width,ui.app_height-8,"#000000")
            for i=0,8 do
                local wide = i%2==0
                rect(root,33+i%3*11+(wide and 0 or 3),18+math.floor(i/3)*11+(wide and 3 or 0),
                    wide and 10 or 4,wide and 4 or 10,"#FF652D",2)
            end
            local title=tools and "Tools" or "Apps"
            assert(lv.label(root,{text=title,x=78,y=12,loom_font_px=36,text_color="#F8F8FA"}))
            local voice = touch(root,308,6,140,56,"#352019",28,start_voice)
            for i,h in ipairs({9,19,31,17,10}) do
                rect(voice,15+i*6,28-math.floor(h/2),4,h,"#FF7D49",2)
            end
            caption(voice,"Voice",52,13,78,24,"#FF986D")
            if tools then
                for i,item in ipairs(actions) do
                    local tile=touch(root,32+((i-1)%2)*214,79+math.floor((i-1)/2)*155,
                        202,143,"#19191D",29,item[4])
                    caption(tile,item[2],8,24,186,36,item[3])
                    caption(tile,item[1],8,83,186,24)
                end
            elseif #records==0 then
                caption(root,"No apps yet",36,167,408,36)
                caption(root,"Swipe left to install apps",30,226,420,24,"#B8B8BF")
            else
                local offset = current==1 and 0 or (current-2)*9
                for i=1,math.min(9,#records-offset) do
                    local record=records[offset+i]
                    local name,initial=app_name(record)
                    local tile=touch(root,24+((i-1)%3)*144,71+math.floor((i-1)/3)*106,144,104,nil,20,
                        function() nav.open(record.id) end,function() details(record) end)
                    local icon=rect(tile,38,1,68,68,palette[i],21)
                    caption(icon,initial,0,12,68,36,"#FFFFFF")
                    caption(tile,name,5,73,134,24)
                end
            end
            local visible=math.min(count,7)
            local start=math.max(1,math.min(current-3,count-visible+1))
            local function indicators()
                local x=math.floor((ui.app_width-((visible-1)*21+27))/2)
                for i=start,start+visible-1 do
                    local active=i==current
                    local w=active and 27 or 9
                    rect(root,x,409,w,9,active and "#FF652D" or "#56565E",5)
                    x=x+w+12
                end
            end
            indicators()
            touch(root,136,384,104,56,nil,0,function() turn(-1) end)
            touch(root,240,384,104,56,nil,0,function() turn(1) end)
        end
        view.show {title=tools and "Tools" or "Apps", desktop=draw}
        at_home = true
    end
