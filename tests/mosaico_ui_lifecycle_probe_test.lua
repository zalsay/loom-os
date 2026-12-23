local source_file = assert(io.open("tools/mosaico_ui_lifecycle_probe.lua", "rb"))
local source = source_file:read("*a")
source_file:close()

local placeholder = "__MOSAICO_UI_PROBE_ID__"
local probe_id = "0123456789ab"
local first = assert(source:find(placeholder, 1, true), "probe id placeholder missing")
assert(not source:find(placeholder, first + #placeholder, true), "probe id placeholder must be unique")
source = source:sub(1, first - 1) .. probe_id .. source:sub(first + #placeholder)

local function run_probe(options)
    options = options or {}
    local calls = {
        init = 0,
        deinit = 0,
        screen = 0,
        get_size = 0,
        label = 0,
        button = 0,
        registered = 0,
        callback = 0,
        process_events = 0,
        timeouts = {},
        clock = 0,
        label_text = nil,
    }

    local old_lvgl = package.loaded.lvgl
    local old_system = package.loaded.system
    local old_print = print
    local output = {}
    local system = {}
    function system.millis() return calls.clock end

    local screen = {}
    if not options.get_size_missing then
        function screen:get_size()
            calls.get_size = calls.get_size + 1
            if options.size_throw then error("screen:get_size failure") end
            return options.width or 480, options.height or 480
        end
    end

    local status = {}
    if not options.set_text_missing then
        function status:set_text(text)
            calls.label_text = text
            return true
        end
    end

    local button = {}
    if not options.on_missing then
        function button:on(event, callback)
            calls.registered = calls.registered + 1
            calls.event = event
            calls.callback_fn = callback
            return {}
        end
    end

    local lvgl = {}
    function lvgl.init(...)
        calls.init = calls.init + 1
        calls.init_arg_count = select("#", ...)
        local init_options = ...
        calls.init_options = init_options
        assert(calls.init_arg_count == 1 and type(init_options) == "table",
            "official lvgl.init takes one options table")
        if options.init_throw then error("lvgl owner is busy") end
        if options.init_result ~= nil then return options.init_result end
        return true
    end

    function lvgl.deinit()
        calls.deinit = calls.deinit + 1
        if options.deinit_throw then error("lvgl.deinit failure") end
        if options.deinit_result ~= nil then return options.deinit_result end
        return true
    end

    function lvgl.screen()
        calls.screen = calls.screen + 1
        if options.screen_nil then return nil end
        return screen
    end

    function lvgl.label(parent, widget_options)
        calls.label = calls.label + 1
        calls.label_parent = parent
        calls.label_options = widget_options
        if options.label_throw then error("label construction failure") end
        return status
    end

    if not options.button_api_missing then
        function lvgl.button(parent, widget_options)
            calls.button = calls.button + 1
            calls.button_parent = parent
            calls.button_options = widget_options
            if options.button_throw then error("button construction failure") end
            return button
        end
    end

    function lvgl.process_events(timeout_ms)
        calls.process_events = calls.process_events + 1
        calls.timeouts[#calls.timeouts + 1] = timeout_ms
        calls.clock = calls.clock + (options.process_advance_ms or timeout_ms)
        if options.dispatch_on == calls.process_events and calls.callback_fn then
            calls.callback = calls.callback + 1
            calls.callback_fn()
        end
        return 0
    end

    package.loaded.lvgl = lvgl
    package.loaded.system = system
    _G.print = function(...)
        assert(select("#", ...) == 1, "probe emits exactly one string per line")
        output[#output + 1] = tostring((...))
    end

    local chunk, compile_error = load(source, "mosaico_ui_lifecycle_probe")
    assert(chunk, compile_error)
    local ok, err = pcall(chunk)

    _G.print = old_print
    package.loaded.lvgl = old_lvgl
    package.loaded.system = old_system
    return {
        ok = ok,
        err = err,
        output = output,
        calls = calls,
    }
end


-- A click is reported only when the registered callback is actually dispatched.
do
    local result = run_probe({ dispatch_on = 3 })
    local calls = result.calls
    assert(result.ok, tostring(result.err))
    assert(#result.output == 1)
    assert(result.output[1] == "MUI " .. probe_id .. " 480x480 CLICK D1")
    assert(calls.init == 1 and calls.init_arg_count == 1)
    assert(calls.init_options.buffer_lines == 10)
    assert(calls.init_options.tick_ms == 5 and calls.init_options.task_period_ms == 10)
    assert(calls.event == "clicked" and calls.registered == 1 and calls.callback == 1)
    assert(calls.label_text == "Clicked")
    assert(calls.label_options.text == "MUI 89ab 480x480")
    assert(calls.button_options.align == "center")
    assert(calls.button_options.w == 345 and calls.button_options.h == 76)
    assert(calls.process_events == 23 and calls.deinit == 1)
    assert(calls.timeouts[1] == 50 and calls.timeouts[4] == 50)
end


-- No callback means NOCLICK after the real bounded deadline; merely registering
-- the callback does not assert that hardware touch is present.
do
    local result = run_probe()
    local calls = result.calls
    assert(result.ok, tostring(result.err))
    assert(#result.output == 1)
    assert(result.output[1] == "MUI " .. probe_id .. " 480x480 NOCLICK D1")
    assert(calls.registered == 1 and calls.callback == 0)
    assert(calls.process_events == 600 and calls.deinit == 1)
    assert(calls.timeouts[1] == 50 and calls.timeouts[600] == 50)
end


-- Unavailable APIs and invalid geometry are explicit; no dimensions are guessed.
do
    local missing_api = run_probe({ button_api_missing = true })
    assert(missing_api.ok and missing_api.output[1] == "MUI " .. probe_id .. " UNSUPPORTED")
    assert(#missing_api.output == 1)
    assert(missing_api.calls.init == 0 and missing_api.calls.deinit == 0)

    local missing_size = run_probe({ get_size_missing = true })
    assert(missing_size.ok and missing_size.output[1] == "MUI " .. probe_id .. " UNSUPPORTED")
    assert(missing_size.calls.init == 1 and missing_size.calls.deinit == 1)

    local invalid_geometry = run_probe({ width = 480, height = 180 })
    assert(invalid_geometry.ok and invalid_geometry.output[1] == "MUI " .. probe_id .. " UNSUPPORTED")
    assert(invalid_geometry.calls.button == 0 and invalid_geometry.calls.deinit == 1)
end


-- Init failure never deinitializes an unconfirmed owner, including a thrown busy
-- error. A constructor exception is left to firmware owner cleanup and cannot
-- emit a false D1 result.
do
    for _, options in ipairs({{ init_result = false }, { init_throw = true }}) do
        local result = run_probe(options)
        assert(result.calls.init == 1 and result.calls.deinit == 0)
        if options.init_throw then
            assert(not result.ok and #result.output == 0)
        else
            assert(result.ok and result.output[1] == "MUI " .. probe_id .. " UNSUPPORTED")
        end
    end

    local construction_failure = run_probe({ button_throw = true })
    assert(not construction_failure.ok and #construction_failure.output == 0)
    assert(construction_failure.calls.init == 1 and construction_failure.calls.deinit == 0)
end


-- A too-early event-loop return cannot be promoted to NOCLICK. Cleanup failures
-- likewise cannot produce D1.
do
    local interrupted = run_probe({ process_advance_ms = 0 })
    assert(not interrupted.ok and #interrupted.output == 0)
    assert(interrupted.calls.process_events == 620 and interrupted.calls.deinit == 0)

    for _, options in ipairs({{ deinit_result = false }, { deinit_throw = true }}) do
        local cleanup_failure = run_probe(options)
        assert(not cleanup_failure.ok and #cleanup_failure.output == 0)
        assert(cleanup_failure.calls.deinit == 1)
    end
end

print("mosaico_ui_lifecycle_probe_test: PASS")
