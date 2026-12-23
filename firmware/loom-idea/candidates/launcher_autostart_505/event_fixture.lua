-- Hardware and navigation adapter doubles; the entry script and Lua VM are real.
local handler, pending
package.preload["core.ui_runtime"] = function()
    return {
        state = function() return {} end,
        init = function(opts)
            assert(opts.require_touch and opts.expected_width == 480 and opts.expected_height == 480)
            return {}
        end,
        set_title = function(title) assert(title == "Loom OS") end,
        process_events = function(ms)
            assert(ms == 20)
            return native_process_events(ms)
        end,
    }
end
package.preload["core.navigation"] = function()
    return {
        set_handler = function(f) handler = f; return true end,
        has_pending = function() return pending end,
        process_next = function() return handler({type = "open", app_id = "loom_idea_exit"}) end,
        clear = function() pending = nil end,
    }
end
package.preload["api.nav"] = function() return {new = function() return {} end} end
package.preload["ui.launcher"] = function()
    return {show = function(_, items)
        assert(items[1].id == "loom_idea_demo" and items[2].id == "loom_idea_exit")
        return true
    end}
end
function fixture_exit_event() pending = true end
