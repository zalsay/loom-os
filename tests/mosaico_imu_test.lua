-- Exercise the real board registry, permission facade and App context on the host.
local sensors = require("core.sensors")
local sensor_api = require("api.sensor")
local context = require("core.context")
local board = require("boards.mosaico")
local imu = require("boards.mosaico_imu")

local function app(permissions)
    local record = { dir = "/app", manifest = { id = "org.loom.test", permissions = permissions } }
    return assert(context.new_app(record, {}, { sensor = assert(sensor_api.new(record)) }))
end

local allowed = app({ sensor = { "imu" } })
local denied = app({})
local other = app({ sensor = { "magnetometer.left" } })
local function expect_error(ctx, id, code)
    local value, err = ctx.sensor.read(id)
    assert(value == nil and err and err.code == code)
    assert(not err.detail or (err.detail.id == id and not err.detail.cause))
end

assert(imu.provider(nil) == nil and imu.provider({}) == nil)
assert(#assert(board.register_sensors(sensors, {})) == 0)
assert(#allowed.sensor.list() == 0)
expect_error(allowed, "imu", "E_NOT_FOUND")
expect_error(denied, "imu", "E_PERMISSION")

local opens, reads, closes = 0, 0, 0
local mode
local raw = {
    accel = { x = -32768, y = 0, z = 32767, private = true },
    gyro = { x = 10, y = -1, z = 100 },
    status = 64,
}
local native = {}
function native:read()
    assert(self == native)
    reads = reads + 1
    if mode == "read" then error("native-stack-detail") end
    if mode == "bad_axes" then return { accel = raw.accel, gyro = { x = 0, y = 1, z = "5" } } end
    if mode == "bad_range" then return { accel = { x = 32768, y = 0, z = 1 }, gyro = raw.gyro } end
    return raw
end
function native:close()
    assert(self == native)
    closes = closes + 1
    if mode == "close" then error("native-lease-detail") end
end
local driver = { new = function(opts)
    assert(opts.device == "imu_sensor" and next(opts, "device") == nil)
    opens = opens + 1
    if mode == "open" then error("native-device-detail") end
    return native
end }
assert(table.concat(assert(board.register_sensors(sensors, { imu = assert(imu.provider(driver)) })), ",") == "imu")
local visible = allowed.sensor.list()
assert(#visible == 1 and visible[1].id == "imu" and visible[1].metadata.model == "BMI270")
assert(#denied.sensor.list() == 0 and #other.sensor.list() == 0)
expect_error(denied, "imu", "E_PERMISSION")
expect_error(other, "imu", "E_PERMISSION")
expect_error(allowed, "magnetometer.left", "E_PERMISSION")
assert(opens == 0 and reads == 0 and closes == 0)

local sample = assert(allowed.sensor.read("imu", { device = "untrusted", address = 0 }))
assert(opens == 1 and reads == 1 and closes == 1)
assert(sample.unit == "raw_counts" and sample.status == nil and sample.close == nil)
assert(sample.accel.x == -32768 and sample.accel.y == 0 and sample.accel.z == 32767)
assert(sample.gyro.x == 10 and sample.gyro.y == -1 and sample.gyro.z == 100)
assert(sample.accel.private == nil)
sample.accel.x = 3
assert(raw.accel.x == -32768)

for _, fault in ipairs({ "read", "bad_axes", "bad_range", "close" }) do
    mode = fault
    expect_error(allowed, "imu", "E_IO")
    assert(opens == reads and reads == closes)
end
mode = "open"
expect_error(allowed, "imu", "E_IO")
assert(opens == 6 and reads == 5 and closes == 5)
mode = nil
assert(allowed.sensor.read("imu"))
assert(opens == 7 and reads == 6 and closes == 6)

-- Even if ESP-Claw loaded a native module, App-local require cannot obtain it.
package.loaded.imu = driver
package.loaded.storage = {
    join_path = function(...) return table.concat({...}, "/") end,
    exists = function() return false end,
}
local env = assert(require("core.sandbox").build({ dir = "/app" }))
assert(env.package == nil and env.imu == nil and not pcall(env.require, "imu"))
assert(opens == 7)
print("mosaico_imu_test: PASS")
