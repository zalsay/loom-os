-- Host-only contract fixtures. These mocks are NOT browser/device evidence.
local function run_case(mode)
    for _, name in ipairs({"core.ui_runtime", "core.navigation", "core.errors", "api.nav", "ui.launcher"}) do
        package.loaded[name] = nil
    end
    package.loaded.loom_touch = nil
    package.preload.loom_touch = function()
        if mode == "firmware" then return {} end
        error("host fixture: no firmware touch API")
    end
    local calls = { init = 0, deinit = 0, events = 0, callback_active = false }
    local buttons = {}
    local function widget(parent, opts)
        local w = { children = {}, valid = true, text = opts and opts.text }
        if parent then parent.children[#parent.children + 1] = w end
        function w:set_style() return true end
        function w:set_scroll() return true end
        function w:set_flex() return true end
        function w:load() return true end
        function w:get_size() return mode == "dimensions" and 320 or 480, 480 end
        function w:set_text(text) self.text = text; return true end
        function w:is_valid() return self.valid end
        function w:on(event, fn) assert(event == "clicked"); self.callback = fn; return true end
        function w:clean()
            assert(not calls.callback_active, "must not destroy UI inside LVGL callback")
            local function invalidate(item)
                item.valid = false
                for _, child in ipairs(item.children) do invalidate(child) end
            end
            for _, child in ipairs(self.children) do invalidate(child) end
            self.children = {}
            return true
        end
        return w
    end
    local screen = widget()
    local lv = {
        init = function(opts) calls.init = calls.init + 1; assert(type(opts) == "table"); return true end,
        deinit = function() calls.deinit = calls.deinit + 1; return true end,
        screen = function() return screen end,
        container = widget,
        label = widget,
        button = function(parent, opts)
            local button = widget(parent, opts)
            buttons[#buttons + 1] = button
            return button
        end,
    }
    function lv.process_events(ms)
        assert(ms == 20)
        calls.events = calls.events + 1
        if mode == "timeout" then return 0 end
        local texts = { "SIM Demo", "Back to launcher", "设置", "Home" }
        local target = mode == "unexpected" and "设置" or texts[calls.events]
        if target then
            local found = false
            for _, b in ipairs(buttons) do
                if b.valid and b.text == target then
                    found = true
                    calls.callback_active = true
                    b.callback()
                    assert(require("core.navigation").has_pending(), "callback must enqueue navigation")
                    calls.callback_active = false
                    break
                end
            end
            assert(found, "expected visible button " .. target)
        end
        return 0
    end
    package.loaded.lvgl = lv
    local ok, err = pcall(dofile, "tools/mosaico_loom_ui_sim.lua")
    if mode == "success" then
        assert(ok, err)
        assert(calls.events == 5)
        assert(calls.init == 1 and calls.deinit == 1)
        assert(not require("core.ui_runtime").state().initialized)
        for _, button in ipairs(buttons) do assert(button.text ~= "Hidden") end
    elseif mode == "firmware" then
        assert(not ok and tostring(err):find("refuses firmware touch API", 1, true))
        assert(calls.init == 0 and calls.deinit == 0)
    elseif mode == "dimensions" then
        assert(not ok and tostring(err):find("unexpected display width", 1, true))
        assert(calls.init == 1 and calls.deinit == 1)
    else
        assert(not ok, "failure must not become success")
        assert(calls.init == 1 and calls.deinit == 1)
        assert(not require("core.ui_runtime").state().initialized)
        assert(not require("core.navigation").has_pending())
        if mode == "timeout" then
            assert(calls.events == 9000 and tostring(err):find("deadline", 1, true))
        else
            assert(tostring(err):find("navigation transition failed", 1, true))
        end
    end
    print("LOOM_UI_SIM_HOST_CASE " .. mode .. " PASS (host contract only)")
end
for _, mode in ipairs({ "success", "timeout", "unexpected", "dimensions", "firmware" }) do run_case(mode) end
print("LOOM_UI_SIM_HOST_CONTRACT_OK 5 cases; not browser/device acceptance")
