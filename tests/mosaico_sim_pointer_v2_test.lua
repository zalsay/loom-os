-- Host contract mocks ONLY. Not native LVGL / browser / physical input evidence.
local real_open, real_remove = io.open, os.remove
local function case(mode, entry)
    for _, m in ipairs({"core.ui_runtime", "core.navigation", "core.control_modules", "core.errors", "api.nav"}) do
        package.loaded[m] = nil
    end
    package.loaded.loom_touch = nil
    package.preload.loom_touch = function() error("no firmware touch in host fixture") end
    local memory, objects, replies, buttons, ticks, deinit = {}, {}, {}, {}, 0, 0
    local config, request, response = "/storage/loom-pointer-config.json", "/storage/loom-pointer-request.json", "/storage/loom-pointer-response.json"
    objects.cfg = {generation=1}; memory[config] = "cfg"
    package.loaded.json = {
        decode = function(s) return assert(objects[s]) end,
        encode = function(v)
            local key = "object" .. (#replies+1); objects[key] = v; replies[#replies+1] = v; return key
        end,
    }
    io.open = function(path, access)
        assert(path == config or path == request or path == response)
        if access == "rb" then
            if not memory[path] then return nil end
            local used = false
            return { read = function() if used then return nil end; used=true;return memory[path] end,
                close = function() return true end }
        end
        return {write=function(_,s) memory[path]=s;return true end, close=function() return true end}
    end
    os.remove = function(path) assert(path == request);memory[path]=nil;return true end
    local function widget(parent,opts)
        local w={text=opts and opts.text,callbacks={},children={},valid=true}
        if parent then parent.children[#parent.children+1]=w end
        function w:set_style() return true end
        function w:set_scroll() return true end
        function w:load() return true end
        function w:get_size() return 480,480 end
        function w:is_valid() return self.valid end
        function w:set_text(s) self.text=s;return true end
        function w:on(e,f) self.callbacks[e]=f;return true end
        function w:clean()
            local function invalidate(v) v.valid=false;for _,c in ipairs(v.children) do invalidate(c) end end
            for _,c in ipairs(self.children) do invalidate(c) end
            self.children={};return true
        end
        return w
    end
    local screen=widget()
    local lv={init=function() return true end,deinit=function() deinit=deinit+1;return true end,
        screen=function() return screen end,container=widget,label=widget,
        button=function(p,o) local b=widget(p,o);buttons[#buttons+1]=b;return b end}
    local function send(id,phase,params,generation)
        local key="request"..ticks
        objects[key]={id=id,module="sim_input",action="tap",params=params or {x=240,y=160},phase=phase,generation=generation or 1}
        memory[request]=key
    end
    local function click(text)
        for _,b in ipairs(buttons) do
            if b.valid and b.text==text then
                for _,event in ipairs({"pressed","released","clicked"}) do b.callbacks[event]() end
                return
            end
        end
        error("missing fixture button "..text)
    end
    function lv.process_events(ms)
        if ms==0 then return 0 end
        ticks=ticks+1
        if mode=="normal" then
            if ticks%2==1 and ticks<=7 then send((ticks+1)/2,"arm")
            elseif ticks==2 then click("Counter +1");send(1,"observe")
            elseif ticks==4 then click("Settings");send(2,"observe")
            elseif ticks==6 then click("Home");send(3,"observe")
            elseif ticks==8 then send(4,"observe")
            else error("host fixture done") end
        elseif mode=="replay" then
            if ticks==1 then send(1,"arm")
            elseif ticks==2 then send(1,"observe")
            elseif ticks==3 then send(1,"observe")
            elseif ticks==4 then send(1,"arm")
            elseif ticks==5 then send(2,"arm",nil,2)
            else error("host fixture done") end
        elseif mode=="invalid" then
            if ticks==1 then send(1,"arm",{x=480,y=0})
            elseif ticks==2 then send(2,"arm",{x=0,y=0,hold_ms=251})
            elseif ticks==3 then send(3,"arm",{x=0,y=0,extra=true})
            else error("host fixture done") end
        elseif mode=="timeout" then if ticks==1 then send(1,"arm") end
        elseif mode=="unarmed" then click("Counter +1")
        else error("host fixture done") end
        return 0
    end
    package.loaded.lvgl=lv
    local ok,failure=pcall(dofile,entry)
    io.open,os.remove=real_open,real_remove
    assert(not ok and deinit==1 and not require("core.ui_runtime").state().initialized)
    if mode=="original_regression" then
        assert(tostring(failure):find("bad argument #1 to 'assert'",1,true))
    elseif mode=="timeout" then
        assert(tostring(failure):find("armed observation timeout",1,true))
    elseif mode=="unarmed" then assert(tostring(failure):find("unarmed input",1,true))
    else
        assert(tostring(failure):find("host fixture done",1,true),tostring(failure))
        if mode=="normal" then
            assert(replies[1].id==0 and replies[1].ok)
            for _,i in ipairs({3,5,7}) do
                local v=replies[i];assert(v.ok and v.phase=="observed")
                assert(v.result.delta.pressed==1 and v.result.delta.released==1 and v.result.delta.clicked==1)
            end
            assert(replies[3].result.trace=="counter:pressed,counter:released,counter:clicked")
            assert(replies[5].stage=="settings" and replies[7].stage=="home")
            assert(replies[9].result.delta.clicked==0 and replies[9].result.trace=="")
        elseif mode=="replay" then
            for i=4,6 do assert(not replies[i].ok and replies[i].error.code=="E_PERMISSION") end
        elseif mode=="invalid" then for i=2,4 do assert(not replies[i].ok) end end
    end
    print("POINTER_SIM_HOST_CASE "..mode.." PASS")
end
case("original_regression","tools/mosaico_sim_pointer.lua")
for _,mode in ipairs({"normal","replay","invalid","timeout","unarmed"}) do case(mode,"tools/mosaico_sim_pointer_v2.lua") end
print("POINTER_SIM_HOST_CONTRACT_OK 6 cases; host mocks only")
