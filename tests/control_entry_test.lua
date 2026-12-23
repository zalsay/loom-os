-- Exercise the actual main.lua lifecycle with host-only module adapters.
local function run_case(ui_available, crash, imu_driver)
    local events, exiting = {}, false
    local function event(s) events[#events + 1] = s end
    local stubs = {
        ["core.paths"] = { resolve = function() return { data_root = "/nand" } end, ensure_layout = function() return true end },
        ["core.apps"] = { scan = function() return {} end, list = function() return {} end },
        ["core.board"] = { load = function() return { display = { width = 480, height = 480 },
            reserve_gpio = function() return true end, register_sensors = function(_, providers)
                assert((providers.imu ~= nil) == (imu_driver ~= nil))
                return true
            end,
            system_options = function() return {} end } end },
        ["boards.mosaico_imu"] = require("boards.mosaico_imu"),
        ["core.navigation"] = { set_handler = function() end, process_next = function() end, clear = function() event("nav_clear") end },
        ["core.ui_runtime"] = { init = function(p)
            assert(p.require_touch == true)
            event("ui_init")
            if not ui_available then return nil, { code = "E_UNSUPPORTED", message = "touch gate" } end
            return {}
        end, set_title = function() end, process_events = function(ms)
            if ms == 20 then
                if crash then error("loop fault") end
                exiting = true
            end
        end, shutdown = function() event("ui_shutdown"); return true end },
        ["core.app_runtime"] = { configure = function(opts)
            assert(opts.hardware.i2c_port == 1 and type(opts.hardware.expansion_gpio) == "table")
        end, stop = function() event("app_stop") end },
        ["core.timers"] = { tick = function() return 0 end, clear = function() event("timers_clear") end },
        ["core.sensors"] = {},
        ["core.runtime_control"] = { reset = function() exiting = false end,
            should_exit = function() return exiting end, result = function() return { action = "exit" } end },
        ["core.runtime_update"] = { confirm_boot = function() event("confirm_boot"); return true end },
        ["core.update_async"] = { configure = function() return true end, poll = function() return false end },
        ["api.gpio"] = {}, ["api.nav"] = { new = function() return {} end },
        ["ui.launcher"] = { show = function() event("launcher") end }, ["ui.crash_screen"] = {},
        ["ui.notification_center"] = { process = function() end, clear = function() end },
        ["core.service_runner"] = { configure = function(_, policy)
            assert(policy.foreground_only == true)
        end,
            status = function() return { background = {} } end, stop = function() event("service_stop") end },
        ["system.net.request"] = { poll = function() end, set_adapter = function() end },
        ["system.net.espclaw_requests"] = require("system.net.espclaw_requests"),
        ["system.agent.runtime"] = { poll = function() end },
        ["core.remote_debug"] = { configure = function() return true end, write = function() end, poll = function() end },
        ["core.settings"] = { configure = function() return true end },
        ["ui.settings"] = {}, ["system.settings_status"] = {},
        ["core.autostart"] = { configure = function(p) assert(p.data_root == "/nand"); return true end },
        ["core.control_modules"] = { configure = function() end, dispatch = function() end },
        ["core.http_control"] = { start = function(p)
            assert(p.release_root == "/nand/loom-os-runtime/releases/test")
            assert(type(p.dispatch) == "function")
            event("http_start"); return true
        end, poll = function() event("http_poll") end, stop = function() event("http_stop"); return true end },
    }
    local env = setmetatable({ package = { loaded = { imu = imu_driver } }, require = function(name)
        return assert(stubs[name], "unexpected dependency " .. name)
    end }, { __index = _G })
    local chunk = assert(loadfile("main.lua", "t", env))
    local ok, result = pcall(chunk, { version = "test", pending = true,
        runtime_root = "/nand/loom-os-runtime/releases/test" })
    local positions = {}
    for i, name in ipairs(events) do positions[name] = i end
    if not ui_available then
        assert(not ok and tostring(result):find("touch gate", 1, true))
        assert(not positions.confirm_boot and not positions.http_start)
    else
        assert(ok == not crash)
        assert(positions.launcher < positions.confirm_boot and positions.confirm_boot < positions.http_start)
        assert(positions.http_start < positions.http_stop and positions.http_stop < positions.ui_shutdown)
        assert(positions.service_stop and positions.timers_clear and positions.nav_clear)
        if not crash then assert(positions.http_poll) end
    end
end
run_case(false, false)
run_case(true, false)
run_case(true, true)
local opened = false
run_case(true, false, { new = function() opened = true; error("boot opened IMU") end })
assert(not opened)
print("control_entry_test: PASS")
