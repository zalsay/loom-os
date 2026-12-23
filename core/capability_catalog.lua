-- Advertise only APIs and logical sensors actually registered in this Runtime.
local version = require("core.version")
local sensors = require("core.sensors")
local M = {}
function M.current(board)
    local sensor_ids = {}
    for _, item in ipairs(sensors.list()) do sensor_ids[#sensor_ids + 1] = item.id end
    local apis = { "ctx.ui", "ctx.nav", "ctx.storage", "ctx.timer", "ctx.system", "ctx.sensor" }
    local permissions = { "sensor", "gpio" }
    if type(package.loaded.i2c) == "table" and type(package.loaded.i2c.new) == "function" then
        apis[#apis + 1] = "ctx.i2c"
        permissions[#permissions + 1] = "i2c"
    end
    if type(package.loaded.audio) == "table" and type(package.loaded.audio.open_input) == "function" then
        apis[#apis + 1] = "ctx.mic"
        permissions[#permissions + 1] = "microphone"
    end
    if require("system.net.request").available() then
        apis[#apis + 1] = "ctx.network"
        permissions[#permissions + 1] = "network"
    end
    return {
        runtime_version = version.loom_os,
        board = board or "mosaico",
        apis = apis,
        sensors = sensor_ids,
        permissions = permissions,
    }
end
return M
