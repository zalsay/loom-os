-- Foreground-only interfaces; the App never receives a raw ESP-Claw handle.
local errors = require("core.errors")
local permissions = require("core.permissions")
local gpio = require("api.gpio")
local M = {}

local function fail(code, msg) return nil, errors.new(code, msg) end
local function integer(n, lo, hi)
    return type(n) == "number" and n >= lo and n <= hi and n % 1 == 0
end
local function protected(fn, ...)
    local ok, value = pcall(fn, ...)
    return ok and value ~= false and value ~= nil and value or nil
end
local function close(handle)
    local ok, value, err = pcall(function() return handle:close() end)
    return ok and value ~= false and not (value == nil and err ~= nil)
end

function M.new(record, resources, opts)
    opts = opts or {}
    local i2c, mic, expansion = {}, {}, {}
    local in_use
    for _, pin in ipairs(opts.expansion_gpio or {}) do expansion[pin] = true end

    function i2c.transfer(p)
        local allowed, err = permissions.check(record, "i2c")
        if not allowed then return nil, err end
        if not resources:is_active() then return fail("E_CANCELLED", "App stopped") end
        if type(p) ~= "table" or not integer(p.sda, 0, 63) or not integer(p.scl, 0, 63)
            or p.sda == p.scl or not integer(p.address, 0x08, 0x77)
            or (p.reg ~= nil and not integer(p.reg, 0, 254)) -- Native driver reserves 0xff for no register.
            or ((p.read == nil) == (p.write == nil))
            or (p.read ~= nil and not integer(p.read, 1, 256))
            or (p.write ~= nil and (type(p.write) ~= "string" or #p.write == 0 or #p.write > 256)) then
            return fail("E_INVALID_ARG", "I2C requires two pins, an address, and one bounded read or write")
        end
        local sda, scl = p.sda, p.scl
        if not expansion[sda] or not expansion[scl] then
            return fail("E_PERMISSION", "I2C requires two App expansion pins")
        end
        if opts.i2c_port == nil or type(opts.i2c) ~= "table" or type(opts.i2c.new) ~= "function" then
            return fail("E_UNSUPPORTED", "external I2C backend unavailable")
        end
        local key, bus, dev = {}
        local function release()
            if dev and not close(dev) then return fail("E_IO", "could not close I2C device") end
            dev = nil
            if bus and not close(bus) then return fail("E_IO", "could not close I2C bus") end
            bus = nil
            gpio.release_system(sda, key)
            gpio.release_system(scl, key)
            return true
        end
        local ok
        ok, err = gpio.reserve_system(sda, key)
        if not ok then return nil, err end
        ok, err = gpio.reserve_system(scl, key)
        if not ok then gpio.release_system(sda, key); return nil, err end
        ok, err = resources:add("i2c", key, release)
        if not ok then release(); return nil, err end

        local read, write, address, reg = p.read, p.write, p.address, p.reg
        local called, value = pcall(function()
            bus = opts.i2c.new(opts.i2c_port, sda, scl, 100000)
            dev = bus:device(address)
            if read then return dev:read(read, reg) end
            local result = dev:write(write, reg)
            return result ~= false
        end)
        ok, err = release()
        if not ok then return nil, err end -- keep ownership so App teardown can retry close
        resources:remove("i2c", key, false)
        if not called or (read and (type(value) ~= "string" or #value ~= read))
            or (write and value ~= true) then
            return fail("E_IO", "external I2C transfer failed")
        end
        return value
    end

    function mic.open()
        local allowed, err = permissions.check(record, "microphone")
        if not allowed then return nil, err end
        if not resources:is_active() then return fail("E_CANCELLED", "App stopped") end
        if in_use then return fail("E_BUSY", "microphone is already open in this App") end
        if type(opts.audio) ~= "table" or type(opts.audio.open_input) ~= "function" then
            return fail("E_UNSUPPORTED", "shared microphone backend unavailable")
        end
        local input = protected(opts.audio.open_input, { sample_rate = 16000, channels = 1, bits = 16 })
        if not input then return fail("E_IO", "could not acquire shared microphone") end
        local proxy = {}
        local function release()
            if not input then return true end
            if not close(input) then return fail("E_IO", "could not release microphone") end
            input, in_use = nil, nil
            return true
        end
        in_use = proxy
        local tracked, track_err = resources:add("microphone", proxy, release)
        if not tracked then release(); return nil, track_err end
        local info = protected(function() return input:info() end)
        if type(info) ~= "table" or info.sample_rate ~= 16000 or info.channels ~= 1 or info.bits ~= 16 then
            if release() then resources:remove("microphone", proxy, false) end
            return fail("E_IO", "unexpected microphone format")
        end
        function proxy:read(frames)
            if not input or not resources:is_active() then return fail("E_CANCELLED", "microphone closed") end
            if not integer(frames, 1, 640) then return fail("E_INVALID_ARG", "expected 1–640 PCM frames") end
            local pcm = protected(function() return input:read(frames * 2) end)
            if type(pcm) ~= "string" or #pcm ~= frames * 2 then return fail("E_IO", "microphone read failed") end
            return pcm
        end
        function proxy:close()
            local ok, close_err = release()
            if ok then resources:remove("microphone", proxy, false) end
            return ok, close_err
        end
        return proxy
    end

    return i2c, mic
end

return M
