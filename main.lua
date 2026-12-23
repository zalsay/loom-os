-- Loom OS main.lua
-- Mosaico v0.1 runtime entry. Loaded by bootstrap.lua from a versioned release.

local boot_context = ... or {}
local owner = boot_context.idea_owner
local voice = boot_context.idea_voice

local paths_mod = require("core.paths")
local apps = require("core.apps")
local board = require("core.board")
local mosaico_imu = require("boards.mosaico_imu")
local navigation = require("core.navigation")
local ui_runtime = require("core.ui_runtime")
local app_runtime = require("core.app_runtime")
local timers = require("core.timers")
local sensors = require("core.sensors")
local runtime_control = require("core.runtime_control")
local runtime_update = require("core.runtime_update")
local update_async = require("core.update_async")
local gpio_api = require("api.gpio")
local nav_api = require("api.nav")
local launcher = require("ui.launcher")
local crash_screen = require("ui.crash_screen")
local notification_center = require("ui.notification_center")
local service_runner = require("core.service_runner")
local net_requests = require("system.net.request")
local espclaw_requests = require("system.net.espclaw_requests")
local agent_runtime = require("system.agent.runtime")
local remote_debug = require("core.remote_debug")
local settings = require("core.settings")
local settings_screen = require("ui.settings")
local settings_status = require("system.settings_status")
local autostart = require("core.autostart")
local http_control = require("core.http_control")
local control_modules = require("core.control_modules")

runtime_control.reset()

if type(boot_context.runtime_root) == "string" and boot_context.runtime_root ~= "" then
    assert(update_async.configure({
        runtime_root = boot_context.runtime_root,
    }))
end

local paths, err = paths_mod.resolve()
assert(paths, err and err.message or "failed to resolve Loom OS paths")
assert(paths_mod.ensure_layout(paths))
assert(autostart.configure({ data_root = paths.data_root }))
local debug_ok, debug_err = remote_debug.configure(paths)
if not debug_ok then print("Loom OS remote debug disabled:", debug_err) end
remote_debug.write("INFO", "runtime", "boot", boot_context.version or "unknown")

local scan, scan_err = apps.scan()
assert(scan, scan_err and scan_err.message or "App scan failed")

local board_adapter, board_info = board.load("mosaico")
assert(board_adapter, board_info and board_info.message or "Mosaico board adapter failed")

local reserved, reserve_err = board_adapter.reserve_gpio(gpio_api)
assert(reserved, reserve_err and reserve_err.message or reserve_err or "GPIO reservation failed")

-- ESP-Claw preloads its enabled native modules into the host state. Don't
-- search DATA for a driver or open hardware during startup.
local imu = mosaico_imu.provider(package.loaded.imu)
local registered, sensor_err = board_adapter.register_sensors(sensors, { imu = imu })
assert(registered, sensor_err and sensor_err.message or sensor_err or "sensor registration failed")

local ui, ui_err = ui_runtime.init({
    display_device = board_adapter.display.lcd_device,
    touch_device = board_adapter.display.touch_device,
    expected_width = board_adapter.display.width,
    expected_height = board_adapter.display.height,
    require_touch = true,
})
assert(ui, ui_err and ui_err.message or "Loom OS UI init failed")
local settings_ok, settings_err = settings.configure(paths, {
    theme = ui_runtime.set_theme,
    wifi = { status = settings_status.wifi_status },
})
if not settings_ok then print("Loom OS settings unavailable:", settings_err.message) end

local nav = nav_api.new()

local launcher_view
local function close_launcher()
    if launcher_view then launcher_view.close() end
    launcher_view = nil
end
local function exit_to_idea()
    close_launcher()
    owner.publish(owner.CLOSING)
    runtime_control.request_exit("user_exit")
end
local function show_launcher()
    close_launcher()
    ui_runtime.set_title("Loom OS")
    launcher_view = launcher.show(ui, apps.list(), nav, apps, owner and exit_to_idea, voice)
end

local system_options = board_adapter.system_options({now_ms = owner and owner.monotonic_ms})
app_runtime.configure({
    ui_state = ui,
    system_options = system_options,
    hardware = {
        expansion_gpio = board_adapter.expansion_gpio or {},
        i2c_port = 1, -- Board Manager owns port 0; Apps may use only the external controller.
        i2c = package.loaded.i2c,
        audio = package.loaded.audio,
    },
    on_crash = function(instance, app_err)
        remote_debug.write("ERROR", instance.record.id, "crash",
            app_err and app_err.message or "unknown error",
            app_err and app_err.detail and app_err.detail.cause or "")
        ui_runtime.set_title("Crash")
        crash_screen.show(ui, instance.record.manifest.name, app_err, nav)
    end,
})

navigation.set_handler(function(action)
    if type(settings_screen.close) == "function" then settings_screen.close() end
    if action.type == "home" or action.type == "back" then
        app_runtime.stop(action.type)
        show_launcher()
        return true
    end

    if action.type == "open" then
        close_launcher()
        local ok, open_err = app_runtime.launch(action.app_id, action.args)
        if not ok then
            if app_runtime.current() then return nil, open_err end
            ui_runtime.set_title("Crash")
            crash_screen.show(ui, action.app_id, open_err, nav)
            return nil, open_err
        end
        local current = app_runtime.current()
        if current then
            ui_runtime.set_title(current.record.manifest.name)
        end
        return true
    end

    if action.type == "settings" then
        close_launcher()
        app_runtime.stop("settings")
        ui_runtime.set_title("设置")
        settings_screen.show(ui, settings, nav, http_control, not owner and function()
            -- Let the owning Lua job unwind outside the LVGL callback.
            runtime_control.request_exit("user_exit")
        end)
        return true
    end

    if action.type == "reload" then
        close_launcher()
        local current = app_runtime.current()
        local name = current and current.record.manifest.name or "App"
        local ok, reload_err = app_runtime.reload(action.args)
        if not ok then
            ui_runtime.set_title("Crash")
            crash_screen.show(ui, name, reload_err, nav)
            return nil, reload_err
        end
        current = app_runtime.current()
        if current then ui_runtime.set_title(current.record.manifest.name) end
        return true
    end

    return true
end)

show_launcher()
-- IDEA confirms its own first frame in C before invoking the resident loop.
-- It must never confirm a pending DATA Runtime release.
if not owner then
    ui_runtime.process_events(0)
    local confirmed, why = runtime_update.confirm_boot(boot_context)
    assert(confirmed, why and why.message or "failed to confirm Loom OS runtime boot")
end

local function event_loop()
    if owner then assert(timers.set_clock(owner.monotonic_ms)) end
    local sys = package.loaded.system
    local network = package.loaded.capability and espclaw_requests.new(boot_context.runtime_root,
        package.loaded.thread, package.loaded.json, sys and sys.millis)
    net_requests.set_adapter(network or nil)
    service_runner.configure(system_options, { foreground_only = true })

    control_modules.configure({ version = boot_context.version })
    -- The HTTP worker requires a versioned DATA release and thread support.
    if not owner then
        local http_ok, http_err = http_control.start({
            paths = paths,
            release_root = boot_context.runtime_root,
            dispatch = control_modules.dispatch,
        })
        if not http_ok then
            print("Loom OS HTTP control unavailable:", http_err and http_err.code or "E_UNSUPPORTED")
        end
    end

    while not runtime_control.should_exit() do
        assert(ui_runtime.process_events(20) ~= false, "LVGL event processing failed")
        if owner and owner.take() == owner.EXIT then
            exit_to_idea()
            break
        end
        if launcher_view then launcher_view.step(20) end
        net_requests.poll()
        remote_debug.poll()
        agent_runtime.poll()
        http_control.poll()
        if type(settings_screen.tick) == "function" then settings_screen.tick() end

        local _, timer_failures = timers.tick()
        if timer_failures and #timer_failures > 0 then
            for _, timer_err in ipairs(timer_failures) do
                print("Loom OS timer error:", timer_err.message)
                remote_debug.write("ERROR", "timer", timer_err.message)
            end
        end

        notification_center.process(ui)
        navigation.process_next()

        if not owner then
            -- Network/file download runs in an ESP-Claw async Lua job.
            -- The UI state only observes pending_version and requests soft restart.
            local update_ready, update_err = update_async.poll(boot_context.version)
            if update_ready == nil and update_err then
                print("Loom OS update poll error:", update_err.message or update_err)
                remote_debug.write("ERROR", "update", update_err.message or update_err)
            end
        end
    end
end

local function run()
    local ok, loop_err = xpcall(event_loop, function(e)
        return debug and debug.traceback(tostring(e), 2) or tostring(e)
    end)
    close_launcher()
    app_runtime.stop("runtime_exit")
    if type(settings_screen.close) == "function" then settings_screen.close() end
    local http_stopped, http_stop_err = http_control.stop()
    for id in pairs(service_runner.status()) do
        service_runner.stop(id)
    end
    timers.clear()
    navigation.clear()
    notification_center.clear()
    if not owner then
        local released, release_err = ui_runtime.shutdown()
        if not released then
            -- Returning success (or soft restarting) would hide a possibly
            -- still-owned display session.
            error("Loom OS display handoff failed: " ..
                tostring(release_err and release_err.message or "unknown error"), 0)
        end
    end

    -- Do not start a second Runtime generation while an old listener may survive.
    if not http_stopped then
        runtime_control.request_exit("http_control_worker_stop_failed")
        print("Loom OS HTTP cleanup failed:", http_stop_err and http_stop_err.code or "E_BUSY")
        return runtime_control.result()
    end

    if not ok then
        error(loop_err)
    end

    return runtime_control.result()
end

if owner then
    return function()
        local result = run()
        assert(result.action == "exit" and result.reason == "user_exit", "unexpected Runtime exit")
        return result.reason
    end
end
return run()
