-- Read-only metadata probe for investigating a prior Mosaico export attempt.
-- This module deliberately never opens, reads, writes, moves, or executes files.

local M = {}

local MAX_SOURCE_BYTES = 128 * 1024
local MAX_RESIDUAL_BYTES = 128 * 1024
local MAX_SOURCE_PATH_BYTES = 512
local MAX_INBOX_LEAF_BYTES = 128

local function valid_source_path(path)
    if type(path) ~= "string" or #path < 7 or #path > MAX_SOURCE_PATH_BYTES or
       path:sub(1, 6) ~= "/nand/" or path:sub(-1) == "/" or
       path:find("//", 1, true) then
        return false
    end
    for index = 1, #path do
        local byte = path:byte(index)
        if byte < 0x20 or byte > 0x7e or byte == 0x5c or byte == 0x3a then
            return false
        end
    end
    for part in path:gmatch("[^/]+") do
        if #part > 255 or part == "." or part == ".." or
           part:sub(-1) == "." or part:sub(-1) == " " then
            return false
        end
    end
    return true
end

local function valid_inbox_path(path)
    local prefix = "/nand/inbox/"
    if type(path) ~= "string" or #path <= #prefix or
       #path > #prefix + MAX_INBOX_LEAF_BYTES or path:sub(1, #prefix) ~= prefix then
        return false
    end
    local leaf = path:sub(#prefix + 1)
    if leaf == "." or leaf == ".." or leaf:find("/", 1, true) then
        return false
    end
    for index = 1, #leaf do
        local byte = leaf:byte(index)
        local safe = (byte >= 0x30 and byte <= 0x39) or
            (byte >= 0x41 and byte <= 0x5a) or
            (byte >= 0x61 and byte <= 0x7a) or
            byte == 0x2d or byte == 0x2e or byte == 0x5f
        if not safe then return false end
    end
    return true
end

local function new_result()
    return {
        schema = 1,
        state = "invalid_options",
        capabilities = {
            storage_require = false,
            storage_exists = false,
            storage_stat = false,
            system_require = false,
            system_millis = false,
            io_global = false,
            io_open = false,
        },
        source = {
            state = "not_checked",
            type = "unknown",
            size = 0,
            size_known = false,
            size_capped = false,
        },
        residual_output = {
            state = "not_checked",
            exists = false,
            exists_known = false,
            size = 0,
            size_known = false,
            size_capped = false,
        },
        residual_report = {
            state = "not_checked",
            exists = false,
            exists_known = false,
            size = 0,
            size_known = false,
            size_capped = false,
        },
        missing_probe = {
            state = "not_checked",
            exists = false,
            exists_known = false,
            second_return_type = "nil",
            detail_code = "other",
        },
    }
end

local function valid_options(options)
    if type(options) ~= "table" then return false end
    for key in next, options do
        if key ~= "source" and key ~= "output" and
           key ~= "report" and key ~= "missing_probe" then
            return false
        end
    end
    local source = rawget(options, "source")
    local output = rawget(options, "output")
    local report = rawget(options, "report")
    local missing = rawget(options, "missing_probe")
    if not valid_source_path(source) or not valid_inbox_path(output) or
       not valid_inbox_path(report) or not valid_inbox_path(missing) then
        return false
    end
    return source ~= output and source ~= report and source ~= missing and
        output ~= report and output ~= missing and report ~= missing
end

local function safe_member(target, key)
    if type(target) ~= "table" then return nil, false end
    local ok, value = pcall(function() return target[key] end)
    if not ok then return nil, false end
    return value, true
end

local function safe_module(name)
    if type(require) ~= "function" then return false, nil end
    local ok, value = pcall(require, name)
    if not ok or type(value) ~= "table" then return false, nil end
    return true, value
end

local function bounded_size(info, limit)
    if type(info) ~= "table" then return 0, false, false end
    local ok, size = pcall(function() return info.size end)
    if not ok or type(size) ~= "number" or size < 0 or size % 1 ~= 0 then
        return 0, false, false
    end
    if size > limit then return limit, true, true end
    return size, true, false
end

local function safe_file_type(info)
    if type(info) ~= "table" then return "unknown" end
    local ok, value = pcall(function() return info.type end)
    if not ok then return "unknown" end
    if value == "file" then return "file" end
    if value == "directory" or value == "dir" then return "directory" end
    if value == nil then return "unknown" end
    return "other"
end

local function inspect_source(storage_api, path, result)
    local stat = safe_member(storage_api, "stat")
    if type(stat) ~= "function" then
        result.source.state = "api_unavailable"
        return false
    end
    local ok, info = pcall(stat, path)
    if not ok then
        result.source.state = "exception"
        return false
    end
    local file_type = safe_file_type(info)
    result.source.type = file_type
    if info == nil then
        result.source.state = "stat_unavailable"
        return false
    end
    local size, known, capped = bounded_size(info, MAX_SOURCE_BYTES)
    result.source.size = size
    result.source.size_known = known
    result.source.size_capped = capped
    if file_type == "file" then
        result.source.state = known and "regular_file" or "size_unavailable"
        return true
    end
    result.source.state = file_type == "directory" and "directory" or "not_regular_file"
    return false
end

local function safe_detail_code(detail)
    if type(detail) ~= "table" then return "other" end
    local ok, code = pcall(function() return detail.code end)
    if not ok then return "other" end
    if code == "ENOENT" or code == "EACCES" or code == "EIO" or code == "ENOTDIR" then
        return code
    end
    return "other"
end

local function inspect_residual(storage_api, path, record)
    local exists_fn = safe_member(storage_api, "exists")
    local reported_exists, reported_absent
    if type(exists_fn) == "function" then
        local exists_ok, exists = pcall(exists_fn, path)
        if not exists_ok then
            record.state = "exception"
            return false
        end
        if exists_ok and exists == true then
            reported_exists = true
            record.exists = true
            record.exists_known = true
        elseif exists_ok and exists == false then
            reported_absent = true
        end
    end
    local stat = safe_member(storage_api, "stat")
    if type(stat) ~= "function" then
        record.state = type(exists_fn) == "function" and "stat_unavailable" or "api_unavailable"
        return false
    end
    local stat_ok, info, _, detail = pcall(stat, path)
    if not stat_ok then
        record.state = "exception"
        return false
    end
    if type(info) == "table" then
        local file_size, known, capped = bounded_size(info, MAX_RESIDUAL_BYTES)
        record.size = file_size
        record.size_known = known
        record.size_capped = capped
        record.exists = true
        record.exists_known = true
        if reported_absent then
            record.state = "inconsistent"
            return false
        end
        record.state = known and "present" or "present_size_unavailable"
        return known
    end
    if info ~= nil then
        record.state = "unknown"
        return false
    end
    local detail_code = safe_detail_code(detail)
    if detail_code == "ENOENT" then
        if reported_exists then
            record.state = "inconsistent"
            return false
        end
        record.exists = false
        record.exists_known = true
        record.state = "absent"
        return true
    end
    if detail_code == "EACCES" then
        record.state = "denied"
    elseif detail_code == "EIO" or detail_code == "ENOTDIR" then
        record.state = "stat_error"
    elseif reported_exists then
        record.state = "present_size_unavailable"
    else
        record.state = type(exists_fn) == "function" and "unknown" or "api_unavailable"
    end
    return false
end

local function inspect_missing_probe(storage_api, path, record)
    local reported_absent
    local exists_fn = safe_member(storage_api, "exists")
    if type(exists_fn) == "function" then
        local exists_ok, exists = pcall(exists_fn, path)
        if not exists_ok then
            record.state = "exception"
            return false
        end
        if exists_ok and exists == true then
            record.exists = true
            record.exists_known = true
        elseif exists_ok and exists == false then
            reported_absent = true
        end
    end
    local stat = safe_member(storage_api, "stat")
    if type(stat) ~= "function" then
        record.state = "api_unavailable"
        return false
    end
    local ok, info, second, detail = pcall(stat, path)
    if not ok then
        record.state = "exception"
        return false
    end
    record.second_return_type = type(second)
    record.detail_code = safe_detail_code(detail)
    if type(info) == "table" then
        record.exists = true
        record.exists_known = true
        record.state = reported_absent and "inconsistent" or "present"
        return not reported_absent
    end
    if info ~= nil then
        record.state = "unknown"
        return false
    end
    if record.detail_code == "ENOENT" then
        if record.exists_known and record.exists then
            record.state = "inconsistent"
            return false
        end
        record.exists = false
        record.exists_known = true
        record.state = "missing"
        return true
    end
    if record.detail_code == "EACCES" then
        record.state = "denied"
    elseif record.detail_code == "EIO" or record.detail_code == "ENOTDIR" then
        record.state = "stat_error"
    else
        -- In particular, a legacy two-value response or unknown detail is not
        -- enough evidence to call the path missing.
        record.state = "unknown"
    end
    return false
end

function M.inspect(options)
    local result = new_result()
    local validation_ok, options_valid = pcall(valid_options, options)
    if not validation_ok or not options_valid then return result end
    local source_path = rawget(options, "source")
    local output_path = rawget(options, "output")
    local report_path = rawget(options, "report")
    local missing_path = rawget(options, "missing_probe")

    local storage_ok, storage_api = safe_module("storage")
    result.capabilities.storage_require = storage_ok
    if storage_ok then
        local exists_fn = safe_member(storage_api, "exists")
        local stat_fn = safe_member(storage_api, "stat")
        result.capabilities.storage_exists = type(exists_fn) == "function"
        result.capabilities.storage_stat = type(stat_fn) == "function"
    end

    local system_ok, system_api = safe_module("system")
    result.capabilities.system_require = system_ok
    if system_ok then
        -- Capability only: never invoke system.millis in this diagnostic.
        local millis_fn = safe_member(system_api, "millis")
        result.capabilities.system_millis = type(millis_fn) == "function"
    end

    -- Do not require "io": that name could resolve to an application module
    -- through package.path. Inspect only the already available global table.
    local global_io = io
    result.capabilities.io_global = type(global_io) == "table"
    local global_open = safe_member(global_io, "open")
    result.capabilities.io_open = type(global_open) == "function"

    local source_ok = inspect_source(storage_ok and storage_api or nil, source_path, result)
    local output_ok = inspect_residual(storage_ok and storage_api or nil,
        output_path, result.residual_output)
    local report_ok = inspect_residual(storage_ok and storage_api or nil,
        report_path, result.residual_report)
    local probe_ok = inspect_missing_probe(storage_ok and storage_api or nil,
        missing_path, result.missing_probe)
    result.state = source_ok and output_ok and report_ok and probe_ok and "inspected" or "partial"
    return result
end

return M
