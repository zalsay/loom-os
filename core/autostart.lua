-- Opt-in boot execution for the stable DATA-root Loom OS bootstrap.
-- The persisted preference never contains a script path.

local storage = require("storage")
local json = require("json")
local errors = require("core.errors")

local M = {}
local data_root

local RUNTIME_DIR = "loom-os-runtime"
local CONFIG_FILE = "autostart.json"
local BOOTSTRAP_FILE = "bootstrap.lua"
local MAX_CONFIG_BYTES = 256

local function fail(code, message)
    return nil, errors.new(code, message)
end

local function paths(root)
    local runtime = storage.join_path(root, RUNTIME_DIR)
    return runtime,
        storage.join_path(runtime, CONFIG_FILE),
        storage.join_path(runtime, CONFIG_FILE .. ".tmp"),
        storage.join_path(runtime, BOOTSTRAP_FILE)
end

local function decode(raw)
    if type(raw) ~= "string" or #raw == 0 or #raw > MAX_CONFIG_BYTES then
        return nil, "invalid autostart config size"
    end
    local ok, value = pcall(json.decode, raw)
    if not ok or type(value) ~= "table" or value.schema ~= 1 or
        type(value.enabled) ~= "boolean" then
        return nil, "invalid autostart config"
    end
    for key in pairs(value) do
        if key ~= "schema" and key ~= "enabled" then
            return nil, "unknown autostart config field"
        end
    end
    return { schema = 1, enabled = value.enabled }
end

local function read_config()
    if not data_root then return nil, errors.new("E_BUSY", "autostart is not configured") end
    local _, config_path = paths(data_root)
    local exists_ok, exists = pcall(storage.exists, config_path)
    if not exists_ok then return nil, errors.new("E_IO", "cannot inspect autostart config") end
    if not exists then return { schema = 1, enabled = false } end

    local read_ok, raw = pcall(storage.read_file, config_path)
    if not read_ok then return nil, errors.new("E_IO", "cannot read autostart config") end
    local config, reason = decode(raw)
    if not config then return nil, errors.new("E_IO", reason) end
    return config
end

local function bootstrap_available(path)
    local ok, info = pcall(storage.stat, path)
    return ok and type(info) == "table" and info.type == "file"
end

function M.configure(options)
    if type(options) ~= "table" or type(options.data_root) ~= "string" or
        options.data_root == "" then
        return fail("E_INVALID_ARG", "DATA root is required")
    end
    local root_ok, platform_root = pcall(storage.get_root_dir)
    if not root_ok or type(platform_root) ~= "string" or platform_root == "" then
        return fail("E_IO", "cannot resolve fixed DATA root")
    end
    if options.data_root ~= platform_root then
        return fail("E_INVALID_ARG", "autostart DATA root must match storage DATA root")
    end
    data_root = platform_root
    return true
end

function M.status()
    local config, err = read_config()
    if not config then return nil, err end
    local _, _, _, bootstrap_path = paths(data_root)
    return {
        enabled = config.enabled,
        available = bootstrap_available(bootstrap_path),
        bootstrap_path = bootstrap_path,
    }
end

function M.set_enabled(enabled)
    if type(enabled) ~= "boolean" then
        return fail("E_INVALID_ARG", "enabled must be boolean")
    end
    if not data_root then return fail("E_BUSY", "autostart is not configured") end

    local runtime, config_path, temp_path, bootstrap_path = paths(data_root)
    if enabled then
        if not bootstrap_available(bootstrap_path) then
            return fail("E_NOT_FOUND", "stable DATA bootstrap.lua is not installed")
        end
    end

    local encode_ok, body = pcall(json.encode, { schema = 1, enabled = enabled })
    if not encode_ok or type(body) ~= "string" or #body == 0 or #body > MAX_CONFIG_BYTES then
        return fail("E_IO", "cannot encode autostart config")
    end

    local dir_ok, dir_exists = pcall(storage.exists, runtime)
    if not dir_ok then return fail("E_IO", "cannot inspect Runtime directory") end
    if not dir_exists then
        local mkdir_ok, mkdir_result = pcall(storage.mkdir, runtime)
        if not mkdir_ok or mkdir_result ~= true then
            return fail("E_IO", "cannot create Runtime directory")
        end
    end

    local write_ok, write_result = pcall(storage.write_file, temp_path, body)
    if not write_ok or write_result ~= true then
        return fail("E_IO", "cannot write temporary autostart config")
    end
    local rename_ok, rename_result = pcall(storage.rename, temp_path, config_path)
    if not rename_ok or rename_result ~= true then
        -- Keep the existing config authoritative; a stale temp file is inert.
        return fail("E_IO", "cannot atomically activate autostart config")
    end
    local saved, read_err = read_config()
    if not saved or saved.enabled ~= enabled then
        return fail("E_IO", read_err and read_err.message or "autostart config readback mismatch")
    end
    return true
end

return M
