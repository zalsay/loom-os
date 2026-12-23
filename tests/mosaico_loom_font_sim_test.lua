-- Bounded font-entry contracts only. The LVGL fixture is not GUI evidence.
local bundle = assert(arg[1], "prepared application bundle required")
local function run_case(mode)
    for _, name in ipairs({"core.ui_runtime", "core.navigation", "core.errors", "api.nav", "ui.launcher"}) do
        package.loaded[name], package.preload[name] = nil, nil
    end
    package.loaded.loom_touch = nil
    package.preload.loom_touch = function()
        if mode == "firmware" then return {} end
        error("host fixture: no firmware touch API")
    end
    local calls = { init=0, deinit=0, events=0, font_load=0, font_set=0 }
    local buttons, default_font = {}, nil
    local function widget(parent, opts)
        local w = { children={}, valid=true, text=opts and opts.text, font=default_font }
        if parent then parent.children[#parent.children+1]=w end
        function w:set_style() return true end
        function w:set_scroll() return true end
        function w:set_flex() return true end
        function w:load() return true end
        function w:get_size() return mode == "dimensions" and 320 or 480, 480 end
        function w:set_text(text) self.text=text; return true end
        function w:is_valid() return self.valid end
        function w:on(event, fn) assert(event=="clicked"); self.callback=fn; return true end
        function w:clean()
            assert(not calls.callback_active, "must not delete during event callback")
            local function invalidate(item)
                item.valid=false
                for _, child in ipairs(item.children) do invalidate(child) end
            end
            for _, child in ipairs(self.children) do invalidate(child) end
            self.children={}
            return true
        end
        return w
    end
    local screen, font = widget(), {}
    local lv = {
        init=function() calls.init=calls.init+1; return true end,
        deinit=function() calls.deinit=calls.deinit+1; default_font=nil; return true end,
        screen=function() return screen end, container=widget, label=widget,
        button=function(parent, opts)
            assert(default_font==font, "font must be selected before launcher creation")
            local b=widget(parent,opts); buttons[#buttons+1]=b; return b
        end,
        font_load=function(opts)
            calls.font_load=calls.font_load+1
            assert(opts.size==20 and opts.cache_size==96)
            if mode=="font_error" then error("font unavailable") end
            return font
        end,
        set_default_font=function(value)
            calls.font_set=calls.font_set+1
            assert(value==font)
            if mode=="font_refused" then return false end
            default_font=value; return true
        end,
    }
    if mode=="font_missing" then lv.font_load=nil end
    function lv.process_events(ms)
        assert(ms==20); calls.events=calls.events+1
        if mode=="timeout" then return 0 end
        local texts={"SIM Demo","Back to launcher","设置","Home"}
        local target=mode=="unexpected" and "设置" or texts[calls.events]
        if target then
            local found=false
            for _, b in ipairs(buttons) do
                if b.valid and b.text==target then
                    found=true; calls.callback_active=true; b.callback()
                    assert(require("core.navigation").has_pending())
                    calls.callback_active=false; break
                end
            end
            assert(found,"expected button "..target)
        end
        return 0
    end
    package.loaded.lvgl=lv
    local ok, err=pcall(dofile,bundle)
    if mode=="success" then
        assert(ok,err); assert(calls.events==5 and calls.font_load==1 and calls.font_set==1)
        for _, b in ipairs(buttons) do assert(b.text~="Hidden" and b.font==font) end
    else
        assert(not ok,"failure must not become success")
        if mode=="timeout" then assert(calls.events==9000) end
        if mode=="font_error" then assert(tostring(err):find("font unavailable",1,true)) end
    end
    if mode=="firmware" then
        assert(calls.init==0 and calls.deinit==0)
    else
        assert(calls.init==1 and calls.deinit==1, "cleanup must remain real and unconditional")
        assert(not require("core.ui_runtime").state().initialized)
        assert(not require("core.navigation").has_pending())
    end
    print("LOOM_FONT_HOST_CASE "..mode.." PASS; not browser/device acceptance")
end
for _, mode in ipairs({"success","timeout","unexpected","dimensions","firmware",
                        "font_missing","font_error","font_refused"}) do run_case(mode) end
print("LOOM_FONT_HOST_CONTRACT_OK 8 cases")
