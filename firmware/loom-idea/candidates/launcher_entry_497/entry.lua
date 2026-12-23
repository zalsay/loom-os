-- Fixed, manually launched IDEA UI. Consumed by a retained native owner, not
-- by a runner which closes the VM unconditionally when this entry returns.
local ui = require("core.ui_runtime")
local navigation = require("core.navigation")
local nav = require("api.nav").new()
local launcher = require("ui.launcher")

local M = {}
local consumed = false
local EXIT, DEMO = "loom_idea_exit", "loom_idea_demo"
local TICKS = 4000

local function report(reason, ui_state, detail, cleanup_error)
    return {
        reason = reason, ui = ui_state, detail = detail,
        cleanup_error = cleanup_error,
    }
end

function M.run(owner)
    if consumed then return report("already_consumed", "unknown") end
    consumed = true
    if type(owner) ~= "table" or type(owner.active) ~= "function" then
        return report("invalid_owner", "not_acquired")
    end
    local function active()
        local status = owner.active()
        assert(type(status) == "boolean", "invalid owner status")
        return status
    end
    -- Do not reuse a VM that already owns a UI, or retry a partial cleanup.
    local previous = ui.state()
    if previous.initialized or previous.deinit_pending then
        return report("busy", "blocked", nil, previous.cleanup_error)
    end
    local checked, running = pcall(active)
    if not checked then return report("failed", "not_acquired", running) end
    if not running then return report("owner_stopped", "not_acquired") end

    local init_ok, mounted, init_error = pcall(ui.init, {
        require_touch = true, expected_width = 480, expected_height = 480,
    })
    if not init_ok or not mounted then
        local state = ui.state()
        return report("init_failed", (state.deinit_pending or state.initialized)
            and "blocked" or "not_acquired", init_ok and init_error or mounted,
            state.cleanup_error)
    end

    local function run()
        local exit_requested = false
        -- Use actual ui.launcher/nav; neither action launches installed apps,
        -- touches DATA, or invokes the normal settings or autostart paths.
        local items = {
            { id = DEMO, enabled = true, manifest = { name = "Local Demo" } },
            { id = EXIT, enabled = true, manifest = { name = "Exit to IDEA Home" } },
        }
        local function home()
            assert(launcher.show(mounted, items, nav), "Launcher root unavailable")
            ui.set_title("Loom OS")
            return true
        end
        local function local_view(title)
            ui.clear_app_layer()
            ui.set_title(title)
            assert(mounted.lvgl.label(mounted.app_layer, {text = title, x = 20, y = 20}))
            local back = assert(mounted.lvgl.button(mounted.app_layer, {
                text = "Back to Launcher", x = 20, y = 70, w = 180, h = 64,
            }))
            assert(back:on("clicked", nav.back))
            return true
        end
        assert(navigation.set_handler(function(action)
            if action.type == "open" and action.app_id == EXIT then
                exit_requested = true
                return true
            elseif action.type == "open" and action.app_id == DEMO then
                return local_view("Local Demo")
            elseif action.type == "home" or action.type == "back" then
                return home()
            elseif action.type == "settings" then
                return local_view("Settings (read only)")
            end
            return nil, "unsupported IDEA Launcher action"
        end))
        home()
        for _ = 1, TICKS do
            if not active() then return "owner_stopped" end
            assert(ui.process_events(20) ~= false, "LVGL event processing failed")
            -- LVGL has returned; callbacks only enqueue. Stop wins over a
            -- queued tap. An exit discards any navigation queued after it.
            if not active() then return "owner_stopped" end
            if navigation.has_pending() then
                local changed, err = navigation.process_next()
                if not changed then error(err or "navigation failed", 0) end
                if exit_requested then return "user_exit" end
            end
        end
        return "tick_limit"
    end

    local ok, outcome = pcall(run)
    navigation.clear()
    -- A Lua-level release is not VM-close permission or a panel receipt.
    -- Never retry a failed shutdown. The native consumer must retain the VM
    -- and live owners when ui=="blocked" (or any missing/unknown receipt).
    local called, closed, close_error = pcall(ui.shutdown)
    local reason = ok and outcome or "failed"
    local detail = not ok and outcome or nil
    if not called or closed ~= true then
        return report(reason, "blocked", detail, called and close_error or closed)
    end
    return report(reason, "lua_ui_closed", detail)
end

return M
