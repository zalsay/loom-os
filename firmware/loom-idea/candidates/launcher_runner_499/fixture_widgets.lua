-- Host fixture only: emulate widgets/taps; use real Runner, Lua, and SYSTEM code.
local buttons = {}
local function widget()
    local obj = {}
    function obj:clean() buttons = {} end
    function obj:on(event, cb) assert(event == "clicked"); self.click = cb; return true end
    function obj:get_size() return 480, 480 end
    for _, name in ipairs({"set_style", "set_scroll", "set_flex", "is_valid", "set_text", "load"}) do
        obj[name] = function() return true end
    end
    return obj
end
return {
    fixture_widget = widget,
    container = widget,
    label = widget,
    button = function(_, options)
        local obj = widget()
        buttons[options.text] = obj
        return obj
    end,
    process_events = function(ms)
        assert(ms == 20)
        local before = buttons
        assert(buttons["Exit to IDEA Home"]).click()
        assert(buttons == before, "tap must only enqueue")
        fixture_tick()
        return 1
    end,
}
