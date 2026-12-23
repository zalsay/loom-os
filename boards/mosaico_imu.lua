-- Adapter for ESP-Claw's board-managed BMI270. Only Loom Runtime sees the driver.
local errors = require("core.errors")
local M = {}

local function axis(value)
    if type(value) ~= "number" then return nil end
    local n = math.tointeger(value)
    if n and n >= -32768 and n <= 32767 then return n end
end

local function axes(value)
    if type(value) ~= "table" then return nil end
    local x, y, z = axis(rawget(value, "x")), axis(rawget(value, "y")), axis(rawget(value, "z"))
    if x and y and z then return { x = x, y = y, z = z } end
end

function M.provider(driver)
    if type(driver) ~= "table" or type(rawget(driver, "new")) ~= "function" then return nil end
    local open = driver.new
    return {
        read = function()
            -- Never pass App options through: use the BSP sensor, not an external bus.
            local opened, handle = pcall(open, { device = "imu_sensor" })
            if not opened or not handle then
                return nil, errors.new("E_IO", "board IMU could not be opened")
            end
            local read_ok, sample = pcall(function() return handle:read() end)
            -- Release the ESP-Claw lease even when reading throws. Do not hold
            -- a native handle across callbacks, Apps, or Loom Runtime restarts.
            local closed = pcall(function() handle:close() end)
            if not closed then return nil, errors.new("E_IO", "board IMU close failed") end
            local accel = read_ok and type(sample) == "table" and axes(rawget(sample, "accel"))
            local gyro = read_ok and type(sample) == "table" and axes(rawget(sample, "gyro"))
            if not accel or not gyro then
                return nil, errors.new("E_IO", "board IMU sample unavailable")
            end
            return { accel = accel, gyro = gyro, unit = "raw_counts" }
        end,
    }
end

return M
