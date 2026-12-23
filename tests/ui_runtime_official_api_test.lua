local board_manager_loads = 0
package.loaded["core.ui_runtime"] = nil
package.loaded.lvgl = nil
package.loaded.board_manager = nil
package.loaded.loom_touch = nil
package.preload.lvgl = nil
package.preload.loom_touch = nil
package.preload.board_manager = function()
    board_manager_loads = board_manager_loads + 1
    error("board_manager must not be loaded by the LVGL UI runtime")
end


local function new_runtime(options)
    options = options or {}
    local calls = {
        init = 0,
        deinit = 0,
        screen = 0,
        get_size = 0,
        screen_style = 0,
        screen_load = 0,
        app_scroll = 0,
        process_events = 0,
        touch_availability = 0,
        touch_registration = 0,
    }
    local config = {
        width = options.width or 480,
        height = options.height or 320,
        init_result = options.init_result,
        init_throw = options.init_throw,
        deinit_result = options.deinit_result,
        deinit_throw = options.deinit_throw,
        size_mode = options.size_mode,
        size_api_missing = options.size_api_missing,
        screen_missing = options.screen_missing,
        screen_style_mode = options.screen_style_mode,
        screen_load_mode = options.screen_load_mode,
        app_scroll_mode = options.app_scroll_mode,
        touch_available = options.touch_available,
        touch_available_mode = options.touch_available_mode,
        touch_registered = options.touch_registered,
        touch_registered_mode = options.touch_registered_mode,
    }

    local function method_result(mode, operation)
        if mode == "throw" then error(operation .. " boom") end
        if mode == "false" then return false end
        return true
    end

    local function make_widget(kind, parent, widget_options)
        local widget = {
            kind = kind,
            options = widget_options,
            style = {},
            children = {},
            text = widget_options and widget_options.text,
        }
        if parent and parent.children then
            parent.children[#parent.children + 1] = widget
        end
        function widget:set_style(style)
            for key, value in pairs(style) do self.style[key] = value end
            return true
        end
        function widget:set_scroll()
            calls.app_scroll = calls.app_scroll + 1
            return method_result(config.app_scroll_mode, "app_layer:set_scroll")
        end
        function widget:load()
            calls.screen_load = calls.screen_load + 1
            return method_result(config.screen_load_mode, "screen:load")
        end
        function widget:clean()
            self.children = {}
            return true
        end
        function widget:is_valid() return true end
        function widget:set_text(text) self.text = text; return true end
        return widget
    end

    local active_screen = make_widget("screen", nil, {})
    if not config.size_api_missing then
        function active_screen:get_size()
            calls.get_size = calls.get_size + 1
            if config.size_mode == "throw" then error("screen:get_size boom") end
            if config.size_mode == "false" then return false, false end
            return config.width, config.height
        end
    end
    function active_screen:set_style(style)
        calls.screen_style = calls.screen_style + 1
        local result = method_result(config.screen_style_mode, "screen:set_style")
        if result then
            for key, value in pairs(style) do self.style[key] = value end
        end
        return result
    end

    local lvgl = {}
    function lvgl.init(...)
        calls.init = calls.init + 1
        assert(select("#", ...) == 1, "official lvgl.init must receive one options table")
        local init_options = ...
        assert(type(init_options) == "table", "official lvgl.init argument must be a table")
        calls.init_options = init_options
        if config.init_throw then
            error(config.init_throw == "busy" and "lvgl runtime is already initialized" or "lvgl.init boom")
        end
        if config.init_result ~= nil then return config.init_result end
        return true
    end
    function lvgl.deinit()
        calls.deinit = calls.deinit + 1
        if config.deinit_throw then error("lvgl.deinit boom") end
        if config.deinit_result ~= nil then return config.deinit_result end
        return true
    end
    if not config.screen_missing then
        function lvgl.screen()
            calls.screen = calls.screen + 1
            return active_screen
        end
    end
    function lvgl.container(parent, widget_options)
        return make_widget("container", parent, widget_options)
    end
    function lvgl.label(parent, widget_options)
        return make_widget("label", parent, widget_options)
    end
    function lvgl.process_events(timeout_ms)
        calls.process_events = calls.process_events + 1
        calls.timeout_ms = timeout_ms
        return 7
    end

    if not options.touch_module_missing then
        local touch_api = {}
        function touch_api.is_available()
            calls.touch_availability = calls.touch_availability + 1
            if config.touch_available_mode == "throw" then error("touch availability boom") end
            if config.touch_available_mode == "nil" then return nil end
            if config.touch_available ~= nil then return config.touch_available end
            return true
        end
        function touch_api.is_registered()
            calls.touch_registration = calls.touch_registration + 1
            if config.touch_registered_mode == "throw" then error("touch registration boom") end
            if config.touch_registered_mode == "nil" then return nil end
            if config.touch_registered ~= nil then return config.touch_registered end
            return true
        end
        if options.touch_module_incomplete then
            touch_api.is_registered = nil
        end
        package.loaded.loom_touch = touch_api
        package.preload.loom_touch = function() return touch_api end
    else
        package.loaded.loom_touch = nil
        package.preload.loom_touch = nil
    end

    package.loaded.lvgl = lvgl
    package.preload.lvgl = function() return lvgl end
    package.loaded["core.ui_runtime"] = nil
    return require("core.ui_runtime"), calls, config
end


-- Required touch depends on explicit firmware status APIs. Host fixtures below
-- validate the Lua contract only and are not evidence of real-device touch.
do
    local ui, calls = new_runtime({ touch_module_missing = true })
    local result, err = ui.init({ require_touch = true })
    assert(result == nil and err.code == "E_UNSUPPORTED")
    assert(err.detail.availability == "unknown")
    assert(calls.init == 0 and calls.deinit == 0)
    assert(ui.shutdown() == true and calls.deinit == 0)
    assert(board_manager_loads == 0)
end

do
    local ui, calls = new_runtime({ touch_module_incomplete = true })
    local result, err = ui.init({ require_touch = true })
    assert(result == nil and err.code == "E_UNSUPPORTED")
    assert(calls.init == 0 and calls.deinit == 0)
end


for _, case in ipairs({
    { touch_available = false, code = "E_UNSUPPORTED" },
    { touch_available_mode = "nil", code = "E_IO" },
    { touch_available_mode = "throw", code = "E_IO" },
}) do
    local ui, calls = new_runtime(case)
    local result, err = ui.init({ require_touch = true })
    assert(result == nil and err.code == case.code)
    assert(calls.touch_availability == 1 and calls.touch_registration == 0)
    assert(calls.init == 0 and calls.deinit == 0)
end


for _, case in ipairs({
    { touch_registered = false, code = "E_UNSUPPORTED" },
    { touch_registered_mode = "nil", code = "E_IO" },
    { touch_registered_mode = "throw", code = "E_IO" },
}) do
    local ui, calls = new_runtime(case)
    local result, err = ui.init({ require_touch = true })
    assert(result == nil and err.code == case.code)
    assert(calls.touch_availability == 1 and calls.touch_registration == 1)
    assert(calls.init == 1 and calls.deinit == 1)
    assert(not ui.state().initialized and not ui.state().deinit_pending)
end


do
    local ui, calls = new_runtime({ touch_available = true, touch_registered = true })
    local state, err = ui.init({ require_touch = true })
    assert(state and not err and state.touch_available == true)
    assert(state.touch_registered == true and state.touch_managed_by_lvgl == true)
    assert(calls.init == 1 and calls.deinit == 0)
    assert(calls.touch_availability == 1 and calls.touch_registration == 1)
    assert(ui.init({ require_touch = true }) == state)
    assert(calls.init == 1 and calls.touch_availability == 2)
    assert(calls.touch_registration == 2)
    assert(ui.shutdown() == true and calls.deinit == 1)
end


-- Optional touch uses the official one-table init and actual screen geometry.
do
    local ui, calls = new_runtime({ width = 432, height = 288 })
    local state, err = ui.init({
        require_touch = false,
        expected_width = 432,
        expected_height = 288,
        display_device = "display_lcd",
        touch_device = "lcd_touch",
    })
    assert(state and not err)
    assert(calls.init == 1 and calls.screen == 1 and calls.get_size == 1)
    assert(calls.init_options.buffer_lines == 40)
    assert(calls.init_options.tick_ms == 5 and calls.init_options.task_period_ms == 10)
    assert(state.width == 432 and state.height == 288)
    assert(state.app_width == 432 and state.app_height == 256)
    assert(state.touch_available == nil and state.touch_registered == false)
    assert(state.touch_managed_by_lvgl == true)
    assert(board_manager_loads == 0)

    -- Idempotence remains conditional on this caller's requirements.
    assert(ui.init({ require_touch = false, expected_width = 432, expected_height = 288 }) == state)
    assert(calls.init == 1)
    local required, required_err = ui.init({ require_touch = true })
    assert(required == state and not required_err)
    assert(state.touch_available == true and state.touch_registered == true)
    assert(ui.state() == state and calls.init == 1 and calls.deinit == 0)
    local wrong_width, width_err = ui.init({ require_touch = false, expected_width = 433 })
    assert(wrong_width == nil and width_err.code == "E_VERSION")
    assert(width_err.detail.expected == 433 and width_err.detail.actual == 432)
    local wrong_height, height_err = ui.init({ require_touch = false, expected_height = 289 })
    assert(wrong_height == nil and height_err.code == "E_VERSION")
    assert(height_err.detail.expected == 289 and height_err.detail.actual == 288)
    assert(calls.init == 1 and calls.deinit == 0)

    assert(ui.process_events(37) == 7 and calls.timeout_ms == 37)
    assert(ui.set_theme("light") == true)
    assert(ui.state().screen.style.bg_color == "#f5f7fa")
    assert(ui.state().system_bar.style.bg_color == "#d8e5f0")
    assert(ui.state().title.style.text_color == "#142638")
    ui.set_title("Updated")
    assert(ui.state().title.text == "Updated")
    ui.clear_app_layer()
    assert(#ui.state().app_layer.children == 0)

    assert(ui.shutdown() == true)
    assert(not ui.state().initialized and calls.deinit == 1)
    assert(ui.shutdown() == true and calls.deinit == 1)
end


-- A fresh initialization compares the official screen size, not board metadata;
-- mismatch or invalid/unavailable size cleans up the newly opened runtime.
for _, case in ipairs({
    { width = 432, height = 288, expected_width = 431 },
    { width = 432, height = 288, expected_height = 289 },
    { width = 432, height = 288, size_mode = "false" },
    { width = 432, height = 288, size_mode = "throw" },
    { width = 0, height = 288 },
    { width = -1, height = 288 },
    { width = 432, height = 0 },
    { width = 432, height = -1 },
    { width = 0 / 0, height = 288 },
    { width = 432, height = 0 / 0 },
}) do
    local ui, calls = new_runtime(case)
    local result, err = ui.init({
        require_touch = false,
        expected_width = case.expected_width,
        expected_height = case.expected_height,
    })
    assert(result == nil and err)
    assert(calls.init == 1 and calls.deinit == 1)
    assert(not ui.state().initialized and not ui.state().deinit_pending)
    if case.expected_width or case.expected_height then
        assert(err.code == "E_VERSION")
    else
        assert(err.code == "E_IO")
    end
end


-- Missing screen/size APIs are unsupported after ownership succeeds and are
-- cleaned up; no substitute dimension API is invented by the mock.
for _, case in ipairs({
    { screen_missing = true },
    { size_api_missing = true },
}) do
    local ui, calls = new_runtime(case)
    local result, err = ui.init({ require_touch = false })
    assert(result == nil and err.code == "E_UNSUPPORTED")
    assert(calls.init == 1 and calls.deinit == 1)
    assert(not ui.state().initialized and not ui.state().deinit_pending)
end


-- Init false/throw means ownership was not confirmed: do not deinit, especially
-- for the official busy/other-owner error. The next init remains retryable.
for _, mode in ipairs({ "false", "throw", "busy" }) do
    local ui, calls, config = new_runtime()
    if mode == "false" then config.init_result = false else config.init_throw = true end
    if mode == "busy" then config.init_throw = "busy" end
    local result, err = ui.init({ require_touch = false })
    assert(result == nil and err.code == "E_IO")
    assert(calls.init == 1 and calls.deinit == 0)
    assert(not ui.state().initialized and not ui.state().deinit_pending)
    config.init_result, config.init_throw = nil, nil
    assert(ui.init({ require_touch = false }).initialized)
end


-- A false return or exception during UI construction also deinitializes LVGL.
for _, failure in ipairs({
    { field = "screen_style_mode", mode = "false" },
    { field = "screen_style_mode", mode = "throw" },
    { field = "app_scroll_mode", mode = "false" },
    { field = "app_scroll_mode", mode = "throw" },
    { field = "screen_load_mode", mode = "false" },
    { field = "screen_load_mode", mode = "throw" },
}) do
    local ui, calls, config = new_runtime()
    config[failure.field] = failure.mode
    local result, err = ui.init({ require_touch = false })
    assert(result == nil and err.code == "E_IO")
    assert(calls.init == 1 and calls.deinit == 1)
    assert(not ui.state().initialized)
end


-- If cleanup after a build failure also fails, retain a cleanup-pending state;
-- a later init retries deinit before opening another LVGL session.
do
    local ui, calls, config = new_runtime({ screen_style_mode = "false" })
    config.deinit_result = false
    local result, err = ui.init({ require_touch = false })
    assert(result == nil and err.code == "E_IO")
    assert(err.detail.cleanup_error.code == "E_IO")
    assert(not ui.state().initialized and ui.state().deinit_pending)
    assert(calls.init == 1 and calls.deinit == 1)
    config.deinit_result, config.screen_style_mode = nil, nil
    local state = ui.init({ require_touch = false })
    assert(state and state.initialized and not state.deinit_pending)
    assert(calls.deinit == 2 and calls.init == 2)
end


-- Settings providers interpret a false return as failure. Preserve that
-- contract while returning structured details for both false and thrown APIs.
for _, mode in ipairs({ "false", "throw" }) do
    local ui, _, config = new_runtime()
    assert(ui.init({ require_touch = false }).initialized)
    config.screen_style_mode = mode
    local applied, err = ui.set_theme("light")
    assert(applied == false and err.code == "E_IO")
    config.screen_style_mode = nil
    assert(ui.set_theme("light") == true)
end


-- A failed deinit is reported and retained for retry; state is not falsely reset.
for _, mode in ipairs({ "false", "throw" }) do
    local ui, calls, config = new_runtime()
    local state = ui.init({ require_touch = false })
    if mode == "false" then config.deinit_result = false else config.deinit_throw = true end
    local result, err = ui.shutdown()
    assert(result == nil and err.code == "E_IO")
    assert(ui.state() == state and state.initialized and state.deinit_pending)
    config.deinit_result, config.deinit_throw = nil, nil
    assert(ui.shutdown() == true)
    assert(not ui.state().initialized and calls.deinit == 2)
end


assert(board_manager_loads == 0)
print("ui_runtime_official_api_test: PASS")
