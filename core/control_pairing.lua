-- Local, one-use pairing for the HTTP control credential.
-- The short code exists only in this module's RAM; only the four-character token is persisted.

local storage = require("storage")
local json = require("json")
local errors = require("core.errors")

local M = {}

local CONFIG_RELATIVE = "loom-os-runtime/control.json"
local TEMP_SUFFIX = ".tmp"
local MAX_CONFIG_BYTES = 512
local CODE_TTL_MS = 120000
local MAX_ATTEMPTS = 5
local CODE_RANDOM_TRIES = 16
local TOKEN_RANDOM_TRIES = 16
local MAX_EPOCH = 2147483647
local TOKEN_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

local data_root, config_path, temp_path
local random_bytes, millis
local pending_code, pending_started_at, attempts_left

local function fail(code, message)
    return nil, errors.new(code, message)
end

local function valid_token(value)
    return type(value) == "string" and #value == 4 and value:match("^[A-Za-z0-9]+$") ~= nil
end

local function is_legacy_token(value)
    return type(value) == "string" and #value == 64 and value:match("^[0-9a-f]+$") ~= nil
end

local function call_clock()
    if type(millis) ~= "function" then
        return nil, errors.new("E_UNSUPPORTED", "monotonic clock is unavailable")
    end
    local ok, value = pcall(millis)
    if not ok or type(value) ~= "number" or value ~= value or
        value == math.huge or value == -math.huge then
        return nil, errors.new("E_IO", "monotonic clock failed")
    end
    return value
end

local function decode_config(raw)
    if type(raw) ~= "string" or #raw == 0 or #raw > MAX_CONFIG_BYTES then
        return nil, "invalid control config size"
    end
    local ok, value = pcall(json.decode, raw)
    if not ok or type(value) ~= "table" or value.schema ~= 1 or
        type(value.enabled) ~= "boolean" then
        return nil, "invalid control config"
    end
    for key in pairs(value) do
        if key ~= "schema" and key ~= "enabled" and key ~= "token" and key ~= "epoch" then
            return nil, "unknown control config field"
        end
    end
    local epoch = value.epoch
    if epoch == nil then epoch = 0 end -- Legacy schema-1 configs predate the epoch field.
    if type(epoch) ~= "number" or epoch ~= epoch or epoch < 0 or epoch > MAX_EPOCH or
        epoch % 1 ~= 0 then
        return nil, "invalid control config epoch"
    end
    local enabled, token = value.enabled, value.token
    if token ~= nil and not valid_token(token) then
        if is_legacy_token(token) then
            -- Fail closed for old long tokens, but leave the config re-pairable.
            enabled, token = false, nil
        else
            return nil, "invalid control config token"
        end
    end
    return { schema = 1, enabled = enabled, token = token, epoch = epoch }
end

local function read_config()
    if not config_path then return nil, errors.new("E_BUSY", "control pairing is not configured") end
    local exists_ok, exists = pcall(storage.exists, config_path)
    if not exists_ok then return nil, errors.new("E_IO", "cannot inspect control config") end
    if not exists then return { schema = 1, enabled = false, epoch = 0 } end
    local read_ok, raw = pcall(storage.read_file, config_path)
    if not read_ok then return nil, errors.new("E_IO", "cannot read control config") end
    local config, reason = decode_config(raw)
    if not config then return nil, errors.new("E_IO", reason) end
    return config
end

local function ensure_directory()
    local dir = storage.join_path(data_root, "loom-os-runtime")
    local exists_ok, exists = pcall(storage.exists, dir)
    if not exists_ok then return nil, errors.new("E_IO", "cannot inspect Runtime directory") end
    if exists then return true end
    local mkdir_ok, result = pcall(storage.mkdir, dir)
    if not mkdir_ok or result ~= true then
        return nil, errors.new("E_IO", "cannot create Runtime directory")
    end
    return true
end

local function remove_temp_best_effort()
    if type(storage.remove) == "function" and temp_path then
        pcall(storage.remove, temp_path)
    end
end

local function write_config(config, previous)
    local dir_ok, dir_err = ensure_directory()
    if not dir_ok then return nil, dir_err end

    local encode_ok, body = pcall(json.encode, config)
    if not encode_ok or type(body) ~= "string" or #body == 0 or #body > MAX_CONFIG_BYTES then
        return nil, errors.new("E_IO", "cannot encode control config")
    end
    local write_ok, write_result = pcall(storage.write_file, temp_path, body)
    if not write_ok or write_result ~= true then
        remove_temp_best_effort()
        return nil, errors.new("E_IO", "cannot write temporary control config")
    end
    local temp_read_ok, temp_raw = pcall(storage.read_file, temp_path)
    local temp_config = temp_read_ok and decode_config(temp_raw) or nil
    if not temp_config or temp_config.enabled ~= config.enabled or temp_config.token ~= config.token or
        temp_config.epoch ~= config.epoch then
        remove_temp_best_effort()
        return nil, errors.new("E_IO", "temporary control config readback mismatch")
    end
    local rename_ok, rename_result = pcall(storage.rename, temp_path, config_path)
    if not rename_ok or rename_result ~= true then
        remove_temp_best_effort()
        return nil, errors.new("E_IO", "cannot atomically activate control config")
    end
    local saved, read_err = read_config()
    if not saved or saved.enabled ~= config.enabled or saved.token ~= config.token or
        saved.epoch ~= config.epoch then
        -- Best-effort rollback protects an existing credential if the commit
        -- cannot be verified after rename. Never report the replacement as usable.
        if previous then
            local rollback_ok, rollback_body = pcall(json.encode, previous)
            if rollback_ok and type(rollback_body) == "string" then
                local wrote, wrote_result = pcall(storage.write_file, temp_path, rollback_body)
                if wrote and wrote_result == true then pcall(storage.rename, temp_path, config_path) end
            end
        end
        remove_temp_best_effort()
        return nil, errors.new("E_IO", read_err and read_err.message or "control config readback mismatch")
    end
    return true
end

local function secure_random(n)
    if type(random_bytes) ~= "function" then
        return nil, errors.new("E_UNSUPPORTED", "secure random source is unavailable")
    end
    local ok, bytes = pcall(random_bytes, n)
    if not ok or type(bytes) ~= "string" or #bytes ~= n then
        return nil, errors.new("E_IO", "secure random source failed")
    end
    return bytes
end

local function generate_code()
    -- Uniformly select from 0..9999: reject the 5536 values in the 16-bit
    -- sample range that would otherwise make some codes more likely.
    for _ = 1, CODE_RANDOM_TRIES do
        local bytes, err = secure_random(2)
        if not bytes then return nil, err end
        local sample = bytes:byte(1) * 256 + bytes:byte(2)
        if sample < 60000 then
            return string.format("%04d", sample % 10000)
        end
    end
    return fail("E_IO", "secure random source could not produce a pairing code")
end

local function generate_token(current_token)
    -- 248 is the largest multiple of 62 below 256. Rejecting the upper eight
    -- byte values makes each selected alphabet character exactly uniform.
    for _ = 1, TOKEN_RANDOM_TRIES do
        local bytes, err = secure_random(4)
        if not bytes then return nil, err end
        local token, acceptable = {}, true
        for index = 1, 4 do
            local sample = bytes:byte(index)
            if sample >= 248 then
                acceptable = false
                break
            end
            token[index] = TOKEN_ALPHABET:sub((sample % 62) + 1, (sample % 62) + 1)
        end
        if acceptable then
            local candidate = table.concat(token)
            if candidate ~= current_token then return candidate end
        end
    end
    return fail("E_IO", "secure random source could not produce a unique control token")
end

local function clear_pending()
    pending_code, pending_started_at, attempts_left = nil, nil, 0
end

local function active_remaining(now)
    if not pending_code then return 0 end
    local elapsed = now - pending_started_at
    if elapsed < 0 then
        clear_pending()
        return nil, errors.new("E_IO", "monotonic clock moved backwards")
    end
    local remaining = CODE_TTL_MS - elapsed
    if remaining <= 0 then
        clear_pending()
        return 0
    end
    return math.floor(remaining)
end

function M.configure(options)
    clear_pending()
    data_root, config_path, temp_path = nil, nil, nil
    random_bytes, millis = nil, nil
    if type(options) ~= "table" or type(options.data_root) ~= "string" or options.data_root == "" then
        return fail("E_INVALID_ARG", "DATA root is required")
    end
    if options.random_bytes ~= nil and type(options.random_bytes) ~= "function" then
        return fail("E_INVALID_ARG", "random_bytes must be a function")
    end
    if options.millis ~= nil and type(options.millis) ~= "function" then
        return fail("E_INVALID_ARG", "millis must be a function")
    end

    local root_ok, platform_root = pcall(storage.get_root_dir)
    if not root_ok or type(platform_root) ~= "string" or platform_root == "" then
        return fail("E_IO", "cannot resolve fixed DATA root")
    end
    if options.data_root ~= platform_root then
        return fail("E_INVALID_ARG", "control pairing DATA root must match storage DATA root")
    end

    if options.random_bytes then
        random_bytes = options.random_bytes
    else
        local security_ok, security = pcall(require, "loom_security")
        if security_ok and type(security) == "table" and type(security.random_bytes) == "function" then
            random_bytes = security.random_bytes
        end
    end
    if options.millis then
        millis = options.millis
    else
        local system_ok, system = pcall(require, "system")
        if system_ok and type(system) == "table" and type(system.millis) == "function" then
            millis = system.millis
        end
    end

    data_root = platform_root
    config_path = storage.join_path(data_root, CONFIG_RELATIVE)
    temp_path = config_path .. TEMP_SUFFIX
    return true
end

function M.begin()
    if not config_path then return fail("E_BUSY", "control pairing is not configured") end
    if not random_bytes then return fail("E_UNSUPPORTED", "secure random source is unavailable") end
    local now, clock_err = call_clock()
    if now == nil then return nil, clock_err end
    local remaining, remaining_err = active_remaining(now)
    if remaining == nil then return nil, remaining_err end
    if remaining > 0 then
        return { code = pending_code, expires_in_ms = remaining, attempts_left = attempts_left }
    end
    local code, code_err = generate_code()
    if not code then return nil, code_err end

    local current, config_err = read_config()
    if not current then return nil, config_err end
    local enabled_config = { schema = 1, enabled = true, token = current.token, epoch = current.epoch }
    local saved, save_err = write_config(enabled_config)
    if not saved then return nil, save_err end

    pending_code, pending_started_at, attempts_left = code, now, MAX_ATTEMPTS
    return { code = code, expires_in_ms = CODE_TTL_MS, attempts_left = MAX_ATTEMPTS }
end

function M.finish(code)
    if not config_path then return fail("E_BUSY", "control pairing is not configured") end
    if not pending_code then return fail("E_NOT_FOUND", "no active pairing code") end
    local now, clock_err = call_clock()
    if now == nil then clear_pending(); return nil, clock_err end
    local remaining, remaining_err = active_remaining(now)
    if remaining == nil then return nil, remaining_err end
    if remaining == 0 then return fail("E_TIMEOUT", "pairing code expired") end

    attempts_left = attempts_left - 1
    local valid_shape = type(code) == "string" and #code == 4 and code:match("^%d%d%d%d$") ~= nil
    if not valid_shape or code ~= pending_code then
        if attempts_left <= 0 then clear_pending() end
        return fail("E_PERMISSION", "pairing code is invalid or exhausted")
    end

    -- The code is single-use even if token creation or durable storage fails.
    clear_pending()
    local current, config_err = read_config()
    if not current then return nil, config_err end
    local token, token_err = generate_token(current.token)
    if not token then return nil, token_err end
    if current.epoch >= MAX_EPOCH then
        return fail("E_IO", "control credential epoch is exhausted")
    end
    local replacement = { schema = 1, enabled = true, token = token, epoch = current.epoch + 1 }
    local saved, save_err = write_config(replacement, current)
    if not saved then return nil, save_err end
    return true
end

function M.status()
    if not config_path then return fail("E_BUSY", "control pairing is not configured") end
    local config, config_err = read_config()
    if not config then return nil, config_err end
    local now, clock_err = call_clock()
    local remaining = 0
    if now ~= nil then
        local value, active_err = active_remaining(now)
        if value == nil then return nil, active_err end
        remaining = value
    elseif pending_code then
        clear_pending()
    end
    return {
        paired = config.enabled and valid_token(config.token) or false,
        active = pending_code ~= nil,
        remaining_ms = remaining,
        attempts_left = attempts_left or 0,
        available = random_bytes ~= nil and millis ~= nil and clock_err == nil,
    }
end

function M.cancel()
    clear_pending()
    return true
end

function M.revoke()
    clear_pending()
    if not config_path then return fail("E_BUSY", "control pairing is not configured") end
    local current, err = read_config()
    if not current then return nil, err end
    -- At exhaustion, disabling the credential still invalidates every queued
    -- request because epoch() returns nil for disabled configurations.
    local next_epoch = current.epoch < MAX_EPOCH and current.epoch + 1 or current.epoch
    return write_config({ schema = 1, enabled = false, epoch = next_epoch }, current)
end

function M.credential()
    local config, err = read_config()
    if not config then return nil, err end
    if config.enabled and valid_token(config.token) then return config.token end
    return fail("E_NOT_FOUND", "control credential is unavailable")
end

local function constant_time_equal(candidate, expected)
    local candidate_string = type(candidate) == "string" and candidate or ""
    local mismatch = #candidate_string == 4 and 0 or 1
    for index = 1, 4 do
        local left = candidate_string:byte(index) or 0
        local right = expected:byte(index) or 0
        if left ~= right then mismatch = mismatch + 1 end
    end
    return mismatch == 0
end

function M.authenticate(token)
    local config = read_config()
    if not config or not config.enabled or not valid_token(config.token) then return false end
    if not constant_time_equal(token, config.token) then return false end
    return true, config.epoch
end

function M.epoch()
    local config = read_config()
    if not config or not config.enabled or not valid_token(config.token) then return nil end
    return config.epoch
end

return M
