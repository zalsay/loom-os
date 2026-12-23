-- Loom OS core/ui_runtime.lua
-- Owns the single LVGL runtime, root screen, App layer and system bar.


local lvgl = require("lvgl")
local errors = require("core.errors")


local M = {}


local function new_state()
    return {
        initialized = false,
        -- Touch is connected by the official LVGL runtime when available.
        touch_registered = false,
        touch_available = nil,
    }
end


local state = new_state()


local function raise(code, message, detail)
    error(errors.new(code, message, detail), 0)
end


local function normalize_error(value, message)
    if errors.is_error(value) then return value end
    return errors.new("E_IO", message, { cause = tostring(value) })
end


local function require_true(value, operation)
    if value ~= true then
        raise("E_IO", operation .. " returned false", { operation = operation })
    end
end


local function require_value(value, operation)
    if value == nil or value == false then
        raise("E_IO", operation .. " returned no value", { operation = operation })
    end
    return value
end


local function positive_integer(value)
    return type(value) == "number" and value > 0 and value % 1 == 0
end


local function check_expected_dimensions(options, width, height)
    if options.expected_width ~= nil and width ~= options.expected_width then
        return nil, errors.new("E_VERSION", "unexpected display width", {
            expected = options.expected_width,
            actual = width,
        })
    end
    if options.expected_height ~= nil and height ~= options.expected_height then
        return nil, errors.new("E_VERSION", "unexpected display height", {
            expected = options.expected_height,
            actual = height,
        })
    end
    return true
end


local function deinit_lvgl()
    local call_ok, result = pcall(lvgl.deinit)
    if not call_ok then
        return nil, errors.new("E_IO", "lvgl.deinit failed", { cause = tostring(result) })
    end
    if result ~= true then
        return nil, errors.new("E_IO", "lvgl.deinit returned false", { result = result })
    end
    return true
end


local function retain_cleanup_pending(cleanup_error, initialized_state)
    if initialized_state then
        state = initialized_state
    else
        state = new_state()
        state.lvgl = lvgl
    end
    state.deinit_pending = true
    state.cleanup_error = cleanup_error
end


local function cleanup_after_failed_ui_setup(primary_error)
    local cleaned, cleanup_error = deinit_lvgl()
    if not cleaned then
        retain_cleanup_pending(cleanup_error)
        local detail = primary_error.detail
        if type(detail) ~= "table" then detail = { cause = detail } end
        detail.cleanup_error = cleanup_error
        primary_error.detail = detail
    end
    return nil, primary_error
end


local function build_ui(options, touch_confirmed)
    if type(lvgl.screen) ~= "function" then
        raise("E_UNSUPPORTED", "LVGL active-screen API is unavailable")
    end
    local screen = require_value(lvgl.screen(), "lvgl.screen")
    if type(screen.get_size) ~= "function" then
        raise("E_UNSUPPORTED", "LVGL screen size API is unavailable")
    end

    local width, height = screen:get_size()
    if not positive_integer(width) or not positive_integer(height) then
        raise("E_IO", "LVGL returned invalid active-screen dimensions", {
            width = width,
            height = height,
        })
    end

    local dimensions_ok, dimensions_err = check_expected_dimensions(options, width, height)
    if not dimensions_ok then error(dimensions_err, 0) end

    local status_height = options.status_height or 32
    if not positive_integer(status_height) or status_height >= height then
        raise("E_INVALID_ARG", "status height must be a positive value below screen height", {
            status_height = status_height,
            screen_height = height,
        })
    end

    require_true(screen:set_style({ bg_color = options.bg_color or "#101418" }), "screen:set_style")

    local app_height = height - status_height
    local app_layer = require_value(lvgl.container(screen, {
        x = 0,
        y = status_height,
        w = width,
        h = app_height,
        bg_opa = 0,
        border_width = 0,
        pad = 0,
    }), "lvgl.container(app layer)")
    require_true(app_layer:set_scroll({ dir = "none" }), "app_layer:set_scroll")

    local system_bar = require_value(lvgl.container(screen, {
        x = 0,
        y = 0,
        w = width,
        h = status_height,
        bg_color = options.system_bar_color or "#182028",
        border_width = 0,
        pad = 4,
    }), "lvgl.container(system bar)")

    local title = require_value(lvgl.label(system_bar, {
        text = "Loom OS",
        align = "left_mid",
        x = 8,
        text_color = "#ffffff",
    }), "lvgl.label(title)")

    require_true(screen:load(), "screen:load")

    return {
        initialized = true,
        touch_registered = touch_confirmed == true,
        touch_available = touch_confirmed == true and true or nil,
        touch_managed_by_lvgl = true,
        lvgl = lvgl,
        screen = screen,
        app_layer = app_layer,
        system_bar = system_bar,
        title = title,
        width = width,
        height = height,
        app_width = width,
        app_height = app_height,
        status_height = status_height,
        display_device = options.display_device or "display_lcd",
        touch_device = options.touch_device or "lcd_touch",
    }
end


local function touch_requirement_error(options)
    if options.require_touch == false then return nil, nil end

    local module_ok, touch = pcall(require, "loom_touch")
    if not module_ok then
        return nil, errors.new("E_UNSUPPORTED",
            "firmware touch status API is unavailable", {
                required = true,
                availability = "unknown",
                cause = tostring(touch),
            })
    end
    if type(touch) ~= "table" or type(touch.is_available) ~= "function" or
            type(touch.is_registered) ~= "function" then
        return nil, errors.new("E_UNSUPPORTED",
            "firmware touch status API is incomplete", {
                required = true,
                availability = "unknown",
            })
    end

    local call_ok, available = pcall(touch.is_available)
    if not call_ok then
        return nil, errors.new("E_IO", "LCD touch availability query failed", {
            required = true,
            availability = "unknown",
            cause = tostring(available),
        })
    end
    if available ~= true then
        return nil, errors.new(available == false and "E_UNSUPPORTED" or "E_IO",
            "LCD touch handle is not confirmed", {
                required = true,
                availability = available,
            })
    end
    return touch, nil
end


local function touch_registration_error(touch)
    local call_ok, registered, detail = pcall(touch.is_registered)
    if not call_ok then
        return errors.new("E_IO", "LVGL touch registration query failed", {
            required = true,
            registered = "unknown",
            cause = tostring(registered),
        })
    end
    if registered ~= true then
        return errors.new(registered == false and "E_UNSUPPORTED" or "E_IO",
            "LVGL touch indev is not confirmed", {
                required = true,
                registered = registered,
                cause = detail,
            })
    end
    return nil
end


function M.init(options)
    options = options or {}

    -- Fail closed before any display/runtime side effect. This check must also
    -- precede the idempotent path: a prior optional init cannot satisfy a
    -- later caller that requires confirmed touch.
    local touch, touch_err = touch_requirement_error(options)
    if touch_err then return nil, touch_err end

    if state.initialized and not state.deinit_pending then
        if touch then
            local registration_err = touch_registration_error(touch)
            if registration_err then return nil, registration_err end
            state.touch_available = true
            state.touch_registered = true
            state.touch_managed_by_lvgl = true
        end
        local dimensions_ok, dimensions_err = check_expected_dimensions(
            options, state.width, state.height)
        if not dimensions_ok then return nil, dimensions_err end
        return state
    end

    if state.deinit_pending then
        local cleaned, cleanup_error = deinit_lvgl()
        if not cleaned then
            state.cleanup_error = cleanup_error
            return nil, cleanup_error
        end
        state = new_state()
    end

    local init_options = {
        buffer_lines = options.buffer_lines or 40,
        tick_ms = options.tick_ms or 5,
        task_period_ms = options.task_period_ms or 10,
    }
    local init_ok, init_result = pcall(lvgl.init, init_options)
    if not init_ok then
        -- A thrown init may be a busy/owner conflict, or an internal failure
        -- which already released its partial resources. Ownership was never
        -- confirmed, so this module must not deinit another runtime.
        return nil, normalize_error(init_result, "lvgl.init failed")
    end
    if init_result ~= true then
        return nil, errors.new("E_IO", "lvgl.init returned false", {
            result = init_result,
        })
    end

    if touch then
        local registration_err = touch_registration_error(touch)
        if registration_err then
            return cleanup_after_failed_ui_setup(registration_err)
        end
    end

    local build_ok, built_state = pcall(build_ui, options, touch ~= nil)
    if not build_ok then
        return cleanup_after_failed_ui_setup(normalize_error(built_state, "LVGL UI setup failed"))
    end

    state = built_state
    return state
end


function M.clear_app_layer()
    if state.app_layer then
        state.app_layer:clean()
    end
end


function M.process_events(ms)
    return lvgl.process_events(ms or 20)
end


function M.set_title(text)
    if state.title and state.title:is_valid() then
        state.title:set_text(text or "Loom OS")
    end
end


function M.set_theme(theme)
    if not state.initialized then return false end
    local light = theme == "light"
    local call_ok, result = pcall(function()
        require_true(state.screen:set_style({ bg_color = light and "#f5f7fa" or "#101418" }),
            "screen:set_style")
        require_true(state.system_bar:set_style({ bg_color = light and "#d8e5f0" or "#182028" }),
            "system_bar:set_style")
        require_true(state.title:set_style({ text_color = light and "#142638" or "#ffffff" }),
            "title:set_style")
        return true
    end)
    if not call_ok then
        return false, normalize_error(result, "failed to set UI theme")
    end
    return result
end


function M.shutdown()
    if not state.initialized and not state.deinit_pending then
        return true
    end

    local previous_state = state
    local cleaned, cleanup_error = deinit_lvgl()
    if not cleaned then
        retain_cleanup_pending(cleanup_error, previous_state)
        return nil, cleanup_error
    end

    state = new_state()
    return true
end


function M.state()
    return state
end


return M
