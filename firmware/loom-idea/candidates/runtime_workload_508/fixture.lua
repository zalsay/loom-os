-- Widget/event fixture. The generated Launcher, control and Runtime are real.
local buttons, frame, ticks, views = {}, "", 0, 0
local function widget()
    local obj = {}
    function obj:clean() buttons = {} end
    function obj:on(event, fn) assert(event == "clicked"); self.click = fn; return true end
    function obj:get_size() return 480, 480 end
    for _, name in ipairs({"set_style", "set_scroll", "set_flex", "is_valid", "set_text", "load"}) do
        obj[name] = function() return true end
    end
    return obj
end

return {
    init = function() return true end,
    screen = widget,
    container = widget,
    label = function(_, options)
        if options.text:match("^Runtime ") then frame = options.text; views = views + 1 end
        return widget()
    end,
    button = function(_, options)
        local obj = widget()
        buttons[options.text] = obj
        return obj
    end,
    process_events = function(ms)
        assert(ms == 20)
        ticks = ticks + 1
        assert(ticks <= 5)
        if ticks == 1 or ticks == 3 then
            assert(test_intent("open", views, frame)) -- Queue only; owner loop does the work.
            if test_local then assert(buttons["Local Demo"]).click() end
        elseif ticks == 2 or ticks == 4 then
            assert(test_intent("back", views, frame))
            if test_local then assert(buttons["Back to Launcher"]).click() end
        else
            assert(test_intent("exit", views, frame))
            assert(buttons["Exit to IDEA Home"]).click()
        end
        return 1
    end,
}
