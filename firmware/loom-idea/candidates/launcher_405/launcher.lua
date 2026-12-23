-- Fixed, local-only Launcher trial. The five Loom modules are embedded unchanged.
local ui = require("core.ui_runtime")
local navigation = require("core.navigation")
local nav = require("api.nav").new()
local launcher = require("ui.launcher")
local session = require("loom_session")

-- A retained failed close is never retried from Lua. The native exit callback
-- also keeps any state still owned by LVGL alive rather than freeing it.
local ready, init_err = ui.init({
    require_touch = true, expected_width = 480, expected_height = 480,
})
if not ready then error(tostring(init_err), 0) end

local apps = {{ id = "local_demo", enabled = true, manifest = { name = "Local Demo" } }}
local function home()
    assert(launcher.show(ready, apps, nav), "Launcher root unavailable")
    ui.set_title("Loom OS")
    return true
end

local function show_local(title)
    ui.clear_app_layer()
    ui.set_title(title)
    assert(ready.lvgl.label(ready.app_layer, { text = title, x = 20, y = 20 }))
    local back = assert(ready.lvgl.button(ready.app_layer, {
        text = "Back to Launcher", x = 20, y = 70, w = 180, h = 64,
    }))
    assert(back:on("clicked", nav.back))
    return true
end

local function run()
    assert(navigation.set_handler(function(action)
        if action.type == "home" or action.type == "back" then
            home()
            session.mark("launcher_return")
            return true
        elseif action.type == "open" and action.app_id == "local_demo" then
            show_local("Local Demo")
            session.mark("demo")
            return true
        elseif action.type == "settings" then
            return show_local("Launcher trial (no settings writes)")
        end
        return nil, "unsupported local action"
    end))
    home()
    session.mark("launcher_tree") -- not a panel transfer or visible-frame receipt
    for _ = 1, 4000 do
        if not session.active() then break end
        ui.process_events(20)
        -- Navigation mutates the UI only after Lua click dispatch returns.
        if session.active() and navigation.has_pending() then
            local changed, err = navigation.process_next()
            if not changed then error(tostring(err), 0) end
        end
    end
end

local ok, failure = xpcall(run, tostring)
navigation.clear()
local closed, err = ui.shutdown()
if not closed then error(tostring(err), 0) end
session.mark("closed")
if not ok then error(failure, 0) end
