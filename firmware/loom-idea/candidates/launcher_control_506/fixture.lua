local titles, buttons = {}, {}
local layer = {clean = function() buttons = {} end}
local function button(_, opts)
    return {on = function(_, event, fn)
        assert(event == "clicked")
        buttons[opts.text] = fn
        return true
    end}
end
package.preload["core.ui_runtime"] = function()
    return {
        state = function() return {} end,
        init = function(opts)
            assert(opts.require_touch and opts.expected_width == 480 and opts.expected_height == 480)
            return {app_layer = layer, app_width = 480, app_height = 480, lvgl = {
                button = button,
                label = function(_, opts) assert(opts.text == "Local Demo"); return {} end,
                container = function()
                    return {set_flex = function() end, set_scroll = function() end}
                end,
            }}
        end,
        set_title = function(title) titles[#titles + 1] = title end,
        clear_app_layer = layer.clean,
        process_events = function(ms)
            assert(ms == 20)
            if titles[#titles] == "Local Demo" then
                assert(buttons["Back to Launcher"])
            else
                assert(buttons["Local Demo"] and buttons["Exit to IDEA Home"])
            end
            return native_pump()
        end,
    }
end
function assert_view_sequence()
    assert(table.concat(titles, " / ") == "Loom OS / Local Demo / Loom OS")
    assert(not require("core.navigation").has_pending())
end
