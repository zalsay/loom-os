-- Real Lua and embedded Loom modules; only hardware-facing APIs are fixtures.
local path = assert(arg[1])
local scenarios = {"demo_return", "settings_return", "missing_touch", "no_registration",
    "wrong_size", "dispatch_failure", "failed_close", "failed_init_cleanup", "idle"}

local function test(which)
    local setmetatable, assert, error, ipairs, table, tostring = setmetatable, assert, error, ipairs, table, tostring
    local modules, buttons, marks = {}, {}, {}
    local in_event, active, ticks, init, deinit, ready = false, true, 0, 0, 0, false
    local function object(opts)
        local obj = {opts = opts}
        function obj:clean()
            assert(not in_event, "navigation destroyed widgets during a callback")
            buttons = {}
        end
        function obj:on(name, cb) assert(name == "clicked"); self.callback = cb; return true end
        function obj:set_style() return true end
        function obj:set_scroll() return true end
        function obj:set_flex() return true end
        function obj:is_valid() return true end
        function obj:set_text() return true end
        function obj:load() return true end
        function obj:get_size() return which == "wrong_size" and 320 or 480, 480 end
        return obj
    end
    modules.lvgl = {
        init = function()
            init = init + 1
            ready = true
            return true
        end,
        deinit = function()
            assert(not in_event)
            deinit = deinit + 1
            if which == "failed_close" or which == "failed_init_cleanup" then return false end
            ready = false; return true
        end,
        screen = object,
        container = function() return object() end,
        label = function(_, opts) return object(opts) end,
        button = function(_, opts)
            local obj = object(opts)
            buttons[opts.text] = obj
            return obj
        end,
        process_events = function(ms)
            assert(ms == 20 and ready)
            ticks = ticks + 1
            local label
            if which == "dispatch_failure" then error("event transport error") end
            if ticks == 1 and which == "demo_return" then label = "Local Demo" end
            if ticks == 1 and which == "settings_return" then label = "设置" end
            if ticks == 2 and (which == "demo_return" or which == "settings_return") then label = "Back to Launcher" end
            if label then
                in_event = true
                assert(buttons[label], label).callback()
                in_event = false
            end
            if ticks == 3 and which ~= "idle" then active = false end
        end,
    }
    modules.loom_touch = {
        is_available = function() return which ~= "missing_touch" end,
        is_registered = function() assert(ready); return which ~= "no_registration" and which ~= "failed_init_cleanup" end,
    }
    modules.loom_session = {
        active = function() return active end,
        mark = function(s) assert(not in_event); marks[#marks + 1] = s end,
    }
    -- Supply isolated package state so every run starts with fresh real modules.
    local preload = {}
    local env = setmetatable({package = {preload = preload, searchers = {function() end}}}, {__index = _G})
    env._G = env
    env.require = function(name)
        if modules[name] == nil then modules[name] = assert(preload[name], name)() end
        return modules[name]
    end
    local ok, err = pcall(assert(loadfile(path, "t", env)))
    local sequence = table.concat(marks, ",")
    if which == "demo_return" then
        assert(ok, err); assert(sequence == "launcher_tree,demo,launcher_return,closed")
    elseif which == "settings_return" then
        assert(ok, err); assert(sequence == "launcher_tree,launcher_return,closed")
    elseif which == "idle" then
        assert(ok and ticks == 4000, err); assert(sequence == "launcher_tree,closed")
    elseif which == "dispatch_failure" then
        assert(not ok and string.find(err, "event transport error", 1, true)); assert(sequence == "launcher_tree,closed")
    elseif which == "failed_close" then
        assert(not ok and ready); assert(sequence == "launcher_tree")
    else
        assert(not ok and ticks == 0 and sequence == "")
    end
    local expected_calls = which == "missing_touch" and 0 or 1
    assert(init == expected_calls and deinit == expected_calls, which)
    print("host Launcher contract: " .. which .. " PASS")
end

for _, which in ipairs(scenarios) do test(which) end
