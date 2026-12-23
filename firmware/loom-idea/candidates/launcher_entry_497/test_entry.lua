-- Real Lua with the exact packaged 496 Launcher, UI, nav and error modules.
-- Only the native owner, LVGL binding and touch queries are replaced.
local entry_path, system = assert(arg[1]), assert(arg[2])
package.path = system .. "/?.lua"
package.cpath = ""
local cases = {
    {"direct_exit", "user_exit", "lua_ui_closed", 1, 1, 1},
    {"demo_then_exit", "user_exit", "lua_ui_closed", 3, 1, 1},
    {"settings_then_exit", "user_exit", "lua_ui_closed", 3, 1, 1},
    {"stop_wins", "owner_stopped", "lua_ui_closed", 1, 1, 1},
    {"already_stopped", "owner_stopped", "not_acquired", 0, 0, 0},
    {"failed_close", "user_exit", "blocked", 1, 1, 1},
    {"init_close_blocked", "init_failed", "blocked", 0, 1, 1},
    {"no_touch", "init_failed", "not_acquired", 0, 0, 0},
    {"dispatch_error", "failed", "lua_ui_closed", 1, 1, 1},
    {"tick_limit", "tick_limit", "lua_ui_closed", 4000, 1, 1},
}

local function test(s)
    local which, reason, final_ui, want_ticks, want_init, want_close = table.unpack(s)
    local buttons, callbacks = {}, {}
    local in_event, alive, ticks, inits, closes = false, false, 0, 0, 0
    local active = which ~= "already_stopped"
    local cleared_on_exit = false
    local function object()
        local obj = {}
        function obj:clean()
            assert(not in_event, "widget cleanup inside LVGL callback")
            buttons = {}
        end
        function obj:on(event, callback)
            assert(event == "clicked")
            self.click = callback
            return true
        end
        for _, name in ipairs({"set_style", "set_scroll", "set_flex", "is_valid", "set_text", "load"}) do
            obj[name] = function() return true end
        end
        function obj:get_size() return 480, 480 end
        return obj
    end
    local function tap(label)
        local button = assert(buttons[label], "missing button: " .. label)
        assert(in_event)
        callbacks[#callbacks + 1] = label
        local old_buttons = buttons
        button.click()
        assert(buttons == old_buttons and closes == 0, "tap executed instead of queued")
    end
    package.loaded.lvgl = {
        init = function() inits = inits + 1; alive = true; return true end,
        deinit = function()
            assert(not in_event, "closed before callback returned")
            closes = closes + 1
            if which == "failed_close" or which == "init_close_blocked" then return false end
            local nav = require("core.navigation")
            cleared_on_exit = not nav.has_pending()
            assert(cleared_on_exit, "queued work leaked into close")
            alive = false
            return true
        end,
        screen = object, container = object, label = object,
        button = function(_, opts)
            local obj = object()
            buttons[opts.text] = obj
            return obj
        end,
        process_events = function(ms)
            assert(ms == 20 and alive)
            ticks = ticks + 1
            if which == "dispatch_error" then error("fixture dispatch error") end
            in_event = true
            if which == "direct_exit" or which == "failed_close" or which == "stop_wins" then
                tap("Exit to IDEA Home")
                if which == "direct_exit" then tap("Local Demo") end
                if which == "stop_wins" then active = false end
            elseif which == "demo_then_exit" or which == "settings_then_exit" then
                if ticks == 1 then
                    tap(which == "demo_then_exit" and "Local Demo" or "设置")
                elseif ticks == 2 then
                    tap("Back to Launcher")
                else
                    tap("Exit to IDEA Home")
                end
            end
            in_event = false
        end,
    }
    package.loaded.loom_touch = {
        is_available = function() return which ~= "no_touch" end,
        is_registered = function() assert(alive); return which ~= "init_close_blocked" end,
    }
    for _, name in ipairs({"core.errors", "core.ui_runtime", "core.navigation", "api.nav", "ui.launcher"}) do
        package.loaded[name] = nil
    end
    local entry = assert(loadfile(entry_path, "t"))()
    local owner = {active = function() return active end}
    local result = entry.run(owner)
    assert(result.reason == reason and result.ui == final_ui,
        which .. ": " .. tostring(result.reason) .. "/" .. tostring(result.ui))
    assert(ticks == want_ticks and inits == want_init and closes == want_close, which)
    if final_ui == "blocked" then assert(alive and result.cleanup_error ~= nil, which) end
    if final_ui == "lua_ui_closed" then assert(not alive and cleared_on_exit, which) end
    if which == "dispatch_error" then assert(tostring(result.detail):find("fixture dispatch error", 1, true)) end
    if which == "demo_then_exit" or which == "settings_then_exit" then
        assert(#callbacks == 3 and callbacks[2] == "Back to Launcher")
    end
    local second = entry.run(owner)
    assert(second.reason == "already_consumed" and second.ui == "unknown")
    assert(ticks == want_ticks and inits == want_init and closes == want_close, "second attempt touched UI")
    print("PASS " .. which .. " -> " .. reason .. " / " .. final_ui)
end

for _, s in ipairs(cases) do test(s) end
