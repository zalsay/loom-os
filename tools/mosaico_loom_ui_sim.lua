-- Separate, bounded application-only entry. NEVER replace main.lua with this.
-- No board/HTTP/storage/autostart or fake loom_touch implementation is loaded.
local ui_runtime = require("core.ui_runtime")
local navigation = require("core.navigation")
local nav_api = require("api.nav")
local launcher = require("ui.launcher")

-- Refuse a firmware environment BEFORE any UI side effects. The official web
-- simulator has no loom_touch. Do not manufacture a physical-touch receipt.
assert(not pcall(require, "loom_touch"), "simulation entry refuses firmware touch API")
local required, required_err = ui_runtime.init({ require_touch = true })
assert(required == nil and required_err.code == "E_UNSUPPORTED")
assert(ui_runtime.state().initialized == false)
print("LOOM_UI_SIM REQUIRED_TOUCH_BLOCKED E_UNSUPPORTED; production policy unchanged")

-- Optional display-only init is confined to this non-production entry. Browser
-- pointer events below do NOT set touch_available or touch_registered to true.
local ui, init_err = ui_runtime.init({
    require_touch = false, expected_width = 480, expected_height = 480,
})
assert(ui, init_err and init_err.message)
assert(ui.touch_available == nil and ui.touch_registered == false)
local lv = ui.lvgl
local nav = nav_api.new()
local counts = { open = 0, back = 0, settings = 0, home = 0 }
local stage = "launcher"
local finished = false

local function show_launcher()
    ui_runtime.set_title("Loom SIM | no hardware")
    launcher.show(ui, {
        { id = "sim.demo", enabled = true, manifest = { name = "SIM Demo" } },
        { id = "sim.hidden", enabled = false, manifest = { name = "Hidden" } },
    }, nav)
end

local function show_panel(title, text, action, callback)
    ui_runtime.clear_app_layer()
    ui_runtime.set_title(title)
    lv.label(ui.app_layer, { text = text, align = "top_mid", y = 48,
                            text_color = "#ffffff" })
    local button = lv.button(ui.app_layer, {
        text = action, align = "center", w = 240, h = 72,
        bg_color = "#286aa7", text_color = "#ffffff",
    })
    button:on("clicked", callback)
end

local ok, err = pcall(function()
    navigation.clear()
    assert(navigation.set_handler(function(action)
        if stage == "launcher" and action.type == "open" and action.app_id == "sim.demo" then
            counts.open = counts.open + 1
            stage = "demo"
            show_panel("SIM Demo", "Synthetic app | real Loom UI modules", "Back to launcher", nav.back)
        elseif stage == "demo" and action.type == "back" then
            counts.back = counts.back + 1
            stage = "launcher_after_back"
            show_launcher()
        elseif stage == "launcher_after_back" and action.type == "settings" then
            counts.settings = counts.settings + 1
            stage = "settings"
            show_panel("SIM Settings", "Synthetic panel | no configuration writes", "Home", nav.home)
        elseif stage == "settings" and action.type == "home" then
            counts.home = counts.home + 1
            stage = "complete"
            show_launcher()
            ui_runtime.set_title("Loom SIM | PASS 1/1/1/1")
            finished = true
        else
            error("unexpected navigation: " .. action.type .. " at " .. stage)
        end
        print("LOOM_UI_SIM NAV " .. action.type .. " stage=" .. stage)
        return true
    end))
    show_launcher()
    print("LOOM_UI_SIM READY 480x480; touch_available=nil touch_registered=false")
    -- 180 seconds at the official 20ms event yield; finite even without clicks.
    for _ = 1, 9000 do
        ui_runtime.process_events(20)
        if navigation.has_pending() then
            local handled, nav_err = navigation.process_next()
            assert(handled, nav_err and nav_err.message)
        end
        if finished then
            ui_runtime.process_events(20)
            assert(counts.open == 1 and counts.back == 1 and counts.settings == 1 and counts.home == 1)
            print("LOOM_UI_SIM COMPLETE open=1 back=1 settings=1 home=1; application-only")
            return
        end
    end
    error("LOOM_UI_SIM deadline; navigation not verified")
end)
navigation.clear()
local cleaned, cleanup_err = ui_runtime.shutdown()
assert(cleaned, cleanup_err and cleanup_err.message)
print("LOOM_UI_SIM CLEANUP initialized=" .. tostring(ui_runtime.state().initialized))
if not ok then error(err) end
