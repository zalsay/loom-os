-- Loom OS api/gpio.lua
-- Permission-aware GPIO wrapper over ESP-Claw lua_driver_gpio.

local errors = require("core.errors")
local permissions = require("core.permissions")

local M = {}
local claims = {}

local function backend()
    local ok, value = pcall(require, "gpio")
    if ok and type(value) == "table" then return value end
    return {}
end

local VALID_MODES = {
    input = true,
    output = true,
    input_output = true,
    output_od = true,
    input_output_od = true,
    disable = true,
}

local function call_gpio(name, ...)
    local gpio = backend()
    local fn = gpio[name]
    if type(fn) ~= "function" then
        return nil, errors.new("E_UNSUPPORTED", "GPIO backend does not provide " .. name)
    end
    local ok, value = pcall(fn, ...)
    if not ok then
        return nil, errors.new("E_IO", "gpio." .. name .. " failed", { cause = tostring(value) })
    end
    return value
end

function M.reserve_system(pin, owner)
    if claims[pin] then
        return nil, errors.new("E_BUSY", "GPIO pin is already claimed", { pin = pin })
    end
    claims[pin] = { owner = owner or "system", system = true }
    return true
end

function M.release_system(pin, owner)
    local claim = claims[pin]
    if not claim or not claim.system then return false end
    if owner ~= nil and claim.owner ~= owner then return false end
    claims[pin] = nil
    return true
end

function M.new(app_record, resources, expansion)
    if type(app_record) ~= "table" or type(app_record.manifest) ~= "table" then
        return nil, errors.new("E_INVALID_ARG", "app_record.manifest is required")
    end
    if type(resources) ~= "table" then
        return nil, errors.new("E_INVALID_ARG", "resources registry is required")
    end

    local api = {}
    local allowed_pins
    if expansion then
        allowed_pins = {}
        for _, pin in ipairs(expansion) do allowed_pins[pin] = true end
    end

    function api.open(pin, mode)
        if type(pin) ~= "number" or pin < 0 or pin % 1 ~= 0 then
            return nil, errors.new("E_INVALID_ARG", "pin must be a non-negative integer")
        end
        if not VALID_MODES[mode] then
            return nil, errors.new("E_INVALID_ARG", "unsupported GPIO mode", { mode = mode })
        end

        local allowed, perm_err = permissions.check(app_record, "gpio", { pin = pin })
        if not allowed then return nil, perm_err end
        if not resources:is_active() then return nil, errors.new("E_CANCELLED", "App stopped") end
        if allowed_pins and not allowed_pins[pin] then
            return nil, errors.new("E_PERMISSION", "GPIO is not an App expansion pin", { pin = pin })
        end

        if claims[pin] then
            return nil, errors.new("E_BUSY", "GPIO pin is already claimed", {
                pin = pin,
                owner = type(claims[pin].owner) == "string" and claims[pin].owner or "system",
            })
        end

        local _, dir_err = call_gpio("set_direction", pin, mode)
        if dir_err then return nil, dir_err end

        local handle = {}
        local closed = false
        claims[pin] = { owner = app_record.manifest.id, handle = handle }

        local function close_handle()
            if closed then return true end
            local driver = backend()
            local ok, result
            if type(driver.close) == "function" then
                ok, result = pcall(driver.close, pin)
            else
                ok, result = pcall(driver.set_direction, pin, "disable")
            end
            if not ok or result == false then
                return nil, errors.new("E_IO", "could not release GPIO", { pin = pin })
            end
            closed = true
            if claims[pin] and claims[pin].handle == handle then
                claims[pin] = nil
            end
            return true
        end

        local entry, reg_err = resources:add("gpio", handle, close_handle)
        if not entry then
            close_handle()
            return nil, reg_err
        end

        function handle:read()
            if closed or not resources:is_active() then
                return nil, errors.new("E_BUSY", "GPIO handle is closed", { pin = pin })
            end
            return call_gpio("get_level", pin)
        end

        function handle:write(level)
            if closed or not resources:is_active() then
                return nil, errors.new("E_BUSY", "GPIO handle is closed", { pin = pin })
            end
            if level ~= 0 and level ~= 1 then
                return nil, errors.new("E_INVALID_ARG", "GPIO level must be 0 or 1")
            end
            local _, write_err = call_gpio("set_level", pin, level)
            if write_err then return nil, write_err end
            return true
        end

        function handle:close()
            local ok, err = close_handle()
            if ok then resources:remove("gpio", handle, false) end
            return ok, err
        end

        return handle
    end

    return api
end

return M
