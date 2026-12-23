-- Exercise the live foreground Runtime wiring with no real hardware/network.
local events, records, callbacks = {}, {}, {}
local function event(name) events[#events + 1] = name end
local function count(name)
    local n = 0
    for _, item in ipairs(events) do if item == name then n = n + 1 end end
    return n
end
local function expect(value, err, code) assert(value == nil and err and err.code == code) end

package.loaded.storage = { join_path = function(...) return table.concat({...}, "/") end,
    exists = function() return true end }
package.loaded.json = {}
package.loaded["core.apps"] = {
    get = function(id) return records[id] end,
    paths = function() return { appdata = "/private/appdata" } end,
}
package.loaded["core.sandbox"] = { build = function() return {}, {} end,
    load_entry = function(record) return callbacks[record.id] end, clear_cache = function() end }
package.loaded["core.remote_debug"] = { write = function() end }
package.loaded.gpio = {
    set_direction = function(pin, mode) assert(pin == 10 and mode == "output"); event("gpio_open") end,
    close = function(pin) assert(pin == 10); event("gpio_close") end,
    set_level = function(pin, level) assert(pin == 10 and level == 1) end,
}

local permissions = require("core.permissions")
assert(permissions.check_foreground_manifest({}))
assert(permissions.check_foreground_manifest({ permissions = { network = true, microphone = true } }))
do
    local ok, err = permissions.check_foreground_manifest({ permissions = { agent = true } })
    expect(ok, err, "E_PERMISSION")
    ok, err = permissions.check_foreground_manifest({ services = {} })
    expect(ok, err, "E_PERMISSION")
end
local sensors = require("core.sensors")
assert(sensors.register("imu", {read = function() return "imu-data" end}))
local net = require("system.net.request")
assert(net.set_adapter({
    start = function(opts) assert(opts.url == "https://example.test"); event("net_open"); return {} end,
    poll = function() return false end,
    cancel = function() event("net_close") end,
}))

local runtime = require("core.app_runtime")
local fail_close = false
local bus_active, mic_active = false, false
local lvgl = { container = function(_, _)
    event("lvgl_open")
    return { is_valid = function() return true end, delete = function() event("lvgl_close") end }
end }
assert(runtime.configure({ ui_state = { lvgl = lvgl, app_layer = { clean = function() end },
    app_width = 480, app_height = 480 }, hardware = {
    expansion_gpio = {5, 10, 11}, i2c_port = 1,
    i2c = { new = function(port, sda, scl, clock)
        assert(port == 1 and sda == 5 and scl == 10 and clock == 100000 and not bus_active)
        bus_active = true
        return { device = function(_, address)
            assert(address == 0x40)
            return { read = function(_, n, reg)
                assert(n == 2 and reg == 0); event("i2c_read"); return "\0\1"
            end, close = function() event("i2c_dev_close") end }
        end, close = function() assert(bus_active); bus_active = false; event("i2c_bus_close") end }
    end },
    audio = { open_input = function(fmt)
        assert(fmt.sample_rate == 16000 and fmt.channels == 1 and fmt.bits == 16 and not mic_active)
        mic_active = true
        event("mic_open")
        return { info = function() return fmt end, read = function(_, size) return ("a"):rep(size) end,
            close = function()
                if fail_close then return nil, "driver busy" end
                mic_active = false; event("mic_close"); return true
            end }
    end },
} }))
local service_runner = require("core.service_runner")
assert(service_runner.configure({}, { foreground_only = true }))
do
    local svc, err = service_runner.start_app({manifest = { permissions = {background=true} }}, "worker")
    expect(svc, err, "E_UNSUPPORTED")
end
local function record(id, on_create)
    records[id] = { id = id, dir = "/data/" .. id, enabled = true, manifest = { id = id, name = id } }
    callbacks[id] = { on_create = on_create }
end
local old, handle
record("org.loom.one", function(ctx)
    old = ctx
    assert(ctx.ui.root and ctx.sensor.read("imu") == "imu-data")
    local out, err = ctx.gpio.open(0, "output")
    expect(out, err, "E_PERMISSION")
    out, err = ctx.i2c.transfer({sda=0, scl=10, address=0x40, read=1})
    expect(out, err, "E_PERMISSION")
    handle = assert(ctx.gpio.open(10, "output"))
    assert(handle:write(1))
    local transfer = {sda=5, scl=10, address=0x40, reg=0, read=2}
    out, err = ctx.i2c.transfer(transfer)
    expect(out, err, "E_BUSY")
    assert(handle:close())
    assert(ctx.i2c.transfer(transfer) == "\0\1" and not bus_active)
    assert(ctx.gpio.open(10, "output"))
    local mic = assert(ctx.mic.open())
    assert(mic:read(32) == ("a"):rep(64))
    assert(ctx.network.get("https://example.test", function() error("stale callback") end))
end)
record("org.loom.two", function(ctx)
    assert(not mic_active and count("mic_close") == 1 and count("net_close") == 1)
    assert(count("gpio_close") == 2 and count("lvgl_close") == 1)
    local value, err = old.sensor.read("imu")
    expect(value, err, "E_CANCELLED")
    value, err = old.mic.open()
    expect(value, err, "E_CANCELLED")
    assert(ctx.mic.open())
    fail_close = true
end)
record("org.loom.three", function() error("third app must never start") end)
assert(runtime.launch("org.loom.one"))
assert(runtime.launch("org.loom.two"))
local ok, err = runtime.launch("org.loom.three")
expect(ok, err, "E_IO")
ok, err = runtime.launch("org.loom.three")
expect(ok, err, "E_IO")
assert(count("lvgl_open") == 2 and runtime.current() == nil)
print("foreground_hardware_test: PASS")
