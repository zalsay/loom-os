-- Schema-2 read-only metadata probe. Never opens, reads, writes, or executes files.
local M = {}
local SOURCE_LIMIT, RESIDUAL_LIMIT = 131072, 131072

local function valid_source(path)
    if type(path) ~= "string" or #path < 7 or #path > 512 or path:sub(1, 6) ~= "/nand/" or
       path:sub(-1) == "/" or path:find("//", 1, true) then return false end
    for i = 1, #path do local b = path:byte(i); if b < 0x20 or b > 0x7e or b == 0x5c or b == 0x3a then return false end end
    for part in path:gmatch("[^/]+") do if #part > 255 or part == "." or part == ".." or part:sub(-1) == "." or part:sub(-1) == " " then return false end end
    return true
end

local function valid_inbox(path)
    local prefix = "/nand/inbox/"
    if type(path) ~= "string" or #path <= #prefix or #path > #prefix + 128 or path:sub(1, #prefix) ~= prefix then return false end
    local leaf = path:sub(#prefix + 1)
    if leaf == "." or leaf == ".." or leaf:find("/", 1, true) then return false end
    for i = 1, #leaf do local b = leaf:byte(i); if not ((b >= 48 and b <= 57) or (b >= 65 and b <= 90) or (b >= 97 and b <= 122) or b == 45 or b == 46 or b == 95) then return false end end
    return true
end

local function valid_options(o)
    if type(o) ~= "table" then return false end
    for k in next, o do if k ~= "source" and k ~= "output" and k ~= "report" and k ~= "missing_probe" then return false end end
    local s, out, rep, miss = rawget(o, "source"), rawget(o, "output"), rawget(o, "report"), rawget(o, "missing_probe")
    if not valid_source(s) or not valid_inbox(out) or not valid_inbox(rep) or not valid_inbox(miss) then return false end
    return s ~= out and s ~= rep and s ~= miss and out ~= rep and out ~= miss and rep ~= miss
end

local function member(t, k)
    if type(t) ~= "table" then return nil, false end
    local ok, v = pcall(function() return t[k] end)
    if not ok then return nil, false end
    return v, true
end
local function safe_require(name)
    if type(require) ~= "function" then return false, nil end
    local ok, v = pcall(require, name); if not ok or type(v) ~= "table" then return false, nil end
    return true, v
end
local function size_of(info, limit)
    local v, ok = member(info, "size")
    if not ok or type(v) ~= "number" or v < 0 or v % 1 ~= 0 then return 0, false, false end
    if v > limit then return limit, true, true end
    return v, true, false
end
local function file_type(info)
    local v, ok = member(info, "type"); if not ok or v == nil then return "unknown" end
    if v == "file" then return "file" end
    if v == "directory" or v == "dir" then return "directory" end
    return "other"
end
local function detail_code(detail)
    if type(detail) ~= "table" then return "other" end
    local code, ok = member(detail, "code")
    if not ok then return "other" end
    if code == "ENOENT" or code == "EACCES" or code == "EIO" or code == "ENOTDIR" then return code end
    return "other"
end
local function return_type(v, n, position)
    if n < position then return "not_returned" end
    return type(v)
end
local function shape_name(detail, returned)
    if not returned then return "not_returned" end
    if detail == nil then return "nil" end
    if type(detail) ~= "table" then return "non_table" end
    local code, ok = member(detail, "code")
    if not ok then return "unreadable_code" end
    if code == nil then return "code_nil" end
    if type(code) ~= "string" then return "code_non_string" end
    if code == "ENOENT" or code == "EACCES" or code == "EIO" or code == "ENOTDIR" then return "code_known" end
    return "code_other_string"
end
local function arity_name(n)
    if n >= 4 then return "4_plus" end
    return tostring(n)
end
-- Fixed-return capture preserves the number of returns without allocating an
-- unbounded result table; nil slots remain distinguishable through arity.
local function capture(stat, path)
    local function counted(...)
        local n = select("#", ...)
        local first, second, third = select(1, ...), select(2, ...), select(3, ...)
        return n, first, second, third
    end
    local ok, n, first, second, third = pcall(function() return counted(stat(path)) end)
    return ok, n, first, second, third
end

local function new_result()
    return { schema = 2, state = "invalid_options",
        capabilities = { storage_require = false, storage_exists = false, storage_stat = false,
            system_require = false, system_millis = false, io_global = false, io_open = false },
        source = { state = "not_checked", type = "unknown", size = 0, size_known = false, size_capped = false },
        residual_output = { state = "not_checked", exists = false, exists_known = false, size = 0, size_known = false, size_capped = false },
        residual_report = { state = "not_checked", exists = false, exists_known = false, size = 0, size_known = false, size_capped = false },
        missing_probe = { state = "not_checked", exists = false, exists_known = false, return_arity = "unknown",
            return_arity_known = false, return_arity_capped = false,
            first_return_type = "unknown", second_return_type = "unknown", third_return_type = "unknown",
            third_detail_shape = "unknown", detail_code = "other" } }
end

local function inspect_source(storage, path, record)
    local stat = member(storage, "stat")
    if type(stat) ~= "function" then record.state = "api_unavailable"; return false end
    local ok, _, info = capture(stat, path)
    if not ok then record.state = "exception"; return false end
    local t = file_type(info); record.type = t
    if info == nil then record.state = "stat_unavailable"; return false end
    local size, known, capped = size_of(info, SOURCE_LIMIT)
    record.size, record.size_known, record.size_capped = size, known, capped
    if t == "file" then record.state = known and "regular_file" or "size_unavailable"; return true end
    record.state = t == "directory" and "directory" or "not_regular_file"; return false
end

local function inspect_residual(storage, path, record)
    local exists = member(storage, "exists")
    local reported_exists, reported_absent
    if type(exists) == "function" then
        local ok, v = pcall(exists, path); if not ok then record.state = "exception"; return false end
        if v == true then reported_exists = true; record.exists = true; record.exists_known = true elseif v == false then reported_absent = true end
    end
    local stat = member(storage, "stat")
    if type(stat) ~= "function" then record.state = type(exists) == "function" and "stat_unavailable" or "api_unavailable"; return false end
    local ok, _, info, _, detail = capture(stat, path)
    if not ok then record.state = "exception"; return false end
    if type(info) == "table" then
        local n, known, capped = size_of(info, RESIDUAL_LIMIT)
        record.size, record.size_known, record.size_capped, record.exists, record.exists_known = n, known, capped, true, true
        if reported_absent then record.state = "inconsistent"; return false end
        record.state = known and "present" or "present_size_unavailable"; return known
    end
    if info ~= nil then record.state = "unknown"; return false end
    local code = detail_code(detail)
    if code == "ENOENT" then
        if reported_exists then record.state = "inconsistent"; return false end
        record.exists, record.exists_known, record.state = false, true, "absent"; return true
    end
    if code == "EACCES" then record.state = "denied"
    elseif code == "EIO" or code == "ENOTDIR" then record.state = "stat_error"
    elseif reported_exists then record.state = "present_size_unavailable"
    else record.state = type(exists) == "function" and "unknown" or "api_unavailable" end
    return false
end

local function inspect_missing(storage, path, record)
    local exists = member(storage, "exists")
    local reported_absent
    if type(exists) == "function" then
        local ok, v = pcall(exists, path); if not ok then record.state = "exception"; return false end
        if v == true then record.exists = true; record.exists_known = true elseif v == false then reported_absent = true end
    end
    local stat = member(storage, "stat")
    if type(stat) ~= "function" then record.state = "api_unavailable"; return false end
    local ok, n, first, second, third = capture(stat, path)
    if not ok then record.state = "exception"; return false end
    record.return_arity = arity_name(n)
    record.return_arity_known, record.return_arity_capped = true, n >= 4
    record.first_return_type, record.second_return_type, record.third_return_type = return_type(first, n, 1), return_type(second, n, 2), return_type(third, n, 3)
    record.third_detail_shape = shape_name(third, n >= 3)
    record.detail_code = n >= 3 and detail_code(third) or "other"
    if type(first) == "table" then
        record.exists, record.exists_known = true, true
        record.state = reported_absent and "inconsistent" or "present"
        return not reported_absent
    end
    if first ~= nil then record.state = "unknown"; return false end
    if record.detail_code == "ENOENT" then
        if record.exists_known and record.exists then record.state = "inconsistent"; return false end
        record.exists, record.exists_known, record.state = false, true, "missing"; return true
    end
    if record.detail_code == "EACCES" then record.state = "denied"
    elseif record.detail_code == "EIO" or record.detail_code == "ENOTDIR" then record.state = "stat_error"
    else record.state = "unknown" end
    return false
end

function M.inspect(options)
    local result = new_result()
    local valid_ok, valid = pcall(valid_options, options)
    if not valid_ok or not valid then return result end
    local storage_ok, storage = safe_require("storage")
    result.capabilities.storage_require = storage_ok
    if storage_ok then
        result.capabilities.storage_exists = type(member(storage, "exists")) == "function"
        result.capabilities.storage_stat = type(member(storage, "stat")) == "function"
    end
    local system_ok, system = safe_require("system")
    result.capabilities.system_require = system_ok
    if system_ok then result.capabilities.system_millis = type(member(system, "millis")) == "function" end
    local global_io = io
    result.capabilities.io_global = type(global_io) == "table"
    result.capabilities.io_open = type(member(global_io, "open")) == "function"
    local source_ok = inspect_source(storage_ok and storage or nil, rawget(options, "source"), result.source)
    local output_ok = inspect_residual(storage_ok and storage or nil, rawget(options, "output"), result.residual_output)
    local report_ok = inspect_residual(storage_ok and storage or nil, rawget(options, "report"), result.residual_report)
    local probe_ok = inspect_missing(storage_ok and storage or nil, rawget(options, "missing_probe"), result.missing_probe)
    result.state = source_ok and output_ok and report_ok and probe_ok and "inspected" or "partial"
    return result
end

return M
