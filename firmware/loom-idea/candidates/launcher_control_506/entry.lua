-- Fixed SYSTEM UI. Iris submits only named intents; this owner runs navigation.
local ui = require("core.ui_runtime")
local navigation = require("core.navigation")
local nav = require("api.nav").new()
local launcher = require("ui.launcher")
local control = require("loom_launcher_control")

local M = {}
local consumed = false
local EXIT, DEMO = "loom_idea_exit", "loom_idea_demo"

function M.begin()
    assert(not consumed, "Launcher already consumed")
    consumed = true
    local previous = ui.state()
    assert(not previous.initialized and not previous.deinit_pending, "Launcher already owns a UI")
    local mounted, err = ui.init({
        require_touch = true, expected_width = 480, expected_height = 480,
    })
    assert(mounted, err)
    local exit = false
    local items = {
        { id = DEMO, enabled = true, manifest = { name = "Local Demo" } },
        { id = EXIT, enabled = true, manifest = { name = "Exit to IDEA Home" } },
    }
    local function home()
        assert(launcher.show(mounted, items, nav), "Launcher root unavailable")
        ui.set_title("Loom OS")
        control.publish(control.LAUNCHER)
        return true
    end
    local function local_view(title, view)
        ui.clear_app_layer()
        ui.set_title(title)
        assert(mounted.lvgl.label(mounted.app_layer, {text = title, x = 20, y = 20}))
        local back = assert(mounted.lvgl.button(mounted.app_layer, {
            text = "Back to Launcher", x = 20, y = 70, w = 180, h = 64,
        }))
        assert(back:on("clicked", nav.back))
        control.publish(view)
        return true
    end
    assert(navigation.set_handler(function(action)
        if action.type == "open" and action.app_id == EXIT then
            exit = true
            control.publish(control.CLOSING)
            return true
        elseif action.type == "open" and action.app_id == DEMO then
            return local_view("Local Demo", control.DEMO)
        elseif action.type == "home" or action.type == "back" then
            return home()
        elseif action.type == "settings" then
            return local_view("Settings (read only)", control.SETTINGS)
        end
        return nil, "unsupported IDEA Launcher action"
    end))
    home()
    return function()
        repeat
            assert(ui.process_events(20) ~= false, "LVGL event processing failed")
            if not navigation.has_pending() then
                local action = control.take()
                if action == control.OPEN_DEMO then
                    assert(nav.open(DEMO))
                elseif action == control.BACK then
                    assert(nav.back())
                elseif action == control.EXIT then
                    assert(nav.open(EXIT))
                else
                    assert(action == 0, "unsupported native Launcher action")
                end
            end
            if navigation.has_pending() then
                local changed, detail = navigation.process_next()
                assert(changed, detail or "navigation failed")
            end
        until exit
        navigation.clear()
        return "user_exit"
    end
end

return M
