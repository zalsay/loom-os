-- Host-only contract test. Device APIs, storage, and file functions are mocks;
-- probe calls are limited to metadata for the explicitly selected paths.

local probe_path = "tools/mosaico_export_probe.lua"
local source_path = "/nand/private/PRIVATE_CANARY.lua"
local output_path = "/nand/inbox/old-export.bin"
local report_path = "/nand/inbox/old-export.report"
local missing_path = "/nand/inbox/probe-0123456789ab"

local active
local module_env = setmetatable({}, { __index = _G })
module_env.require = function(name)
    active.require_calls[#active.require_calls + 1] = name
    if name == "storage" then
        if active.require_error == "storage" then error("PRIVATE_CANARY require failure") end
        return active.storage_module
    end
    if name == "system" then
        if active.require_error == "system" then error("PRIVATE_CANARY require failure") end
        return active.system_module
    end
    error("unexpected module PRIVATE_CANARY")
end

local module_chunk, module_error = loadfile(probe_path, "t", module_env)
assert(module_chunk, module_error)
local probe = module_chunk()

local function default_options()
    return {
        source = source_path,
        output = output_path,
        report = report_path,
        missing_probe = missing_path,
    }
end

local function make_context(settings)
    settings = settings or {}
    local context = {
        calls = {},
        require_calls = {},
        io_calls = 0,
        read_calls = 0,
        write_calls = 0,
        clock_calls = 0,
        execute_calls = 0,
        allowed = {},
        stat_values = settings.stat_values or {},
        exists_values = settings.exists_values or {},
        require_error = settings.require_error,
    }
    for _, path in ipairs({ source_path, output_path, report_path, missing_path }) do
        context.allowed[path] = true
    end

    context.storage_module = settings.storage_module or {}
    if not settings.no_stat then
        context.storage_module.stat = function(path)
            context.calls[#context.calls + 1] = { method = "stat", path = path }
            if not context.allowed[path] then error("PRIVATE_CANARY unexpected path") end
            if settings.throw_stat == path then error("PRIVATE_CANARY stat text " .. source_path) end
            local selected = context.stat_values[path]
            if type(selected) == "function" then return selected() end
            if selected then
                if selected.shape == "two" then return nil, selected.second end
                if selected.shape == "three" then return nil, selected.second, selected.detail end
                if selected.shape == "info" then return selected.info end
            end
            if path == source_path then return { type = "file", size = 1024 } end
            if path == output_path or path == report_path then
                if context.exists_values[path] == true then return { type = "file", size = 100 } end
            end
            return nil, "not found", { code = "ENOENT", private = source_path }
        end
    end
    if not settings.no_exists then
        context.storage_module.exists = function(path)
            context.calls[#context.calls + 1] = { method = "exists", path = path }
            if not context.allowed[path] then error("PRIVATE_CANARY unexpected path") end
            if settings.throw_exists == path then error("PRIVATE_CANARY exists text " .. source_path) end
            return context.exists_values[path] == true
        end
    end
    context.storage_module.read_file = function()
        context.read_calls = context.read_calls + 1
        return nil
    end
    context.storage_module.write_file = function()
        context.write_calls = context.write_calls + 1
        return false
    end

    context.system_module = settings.system_module or {
        millis = function()
            context.clock_calls = context.clock_calls + 1
            error("PRIVATE_CANARY clock must not be invoked")
        end,
    }
    context.io_global = settings.io_global or {
        open = function()
            context.io_calls = context.io_calls + 1
            error("PRIVATE_CANARY io.open forbidden")
        end,
    }
    module_env.io = context.io_global
    module_env.os = {
        execute = function()
            context.execute_calls = context.execute_calls + 1
            error("PRIVATE_CANARY execute forbidden")
        end,
    }
    return context
end

local function run_case(settings, options)
    active = make_context(settings)
    local result = probe.inspect(options or default_options())
    assert(#active.calls <= 8, "probe exceeded metadata call budget")
    for _, call in ipairs(active.calls) do
        assert(call.method == "stat" or call.method == "exists", "non-metadata storage method called")
        assert(active.allowed[call.path], "storage method called for unapproved path")
    end
    assert(active.io_calls == 0 and active.read_calls == 0 and active.write_calls == 0)
    assert(active.clock_calls == 0 and active.execute_calls == 0)
    for _, name in ipairs(active.require_calls) do
        assert(name == "storage" or name == "system", "unexpected module require: " .. name)
    end
    return result, active
end

local function contains_private(value, seen)
    seen = seen or {}
    if type(value) == "string" then
        return value:find("PRIVATE_CANARY", 1, true) ~= nil or
            value:find(source_path, 1, true) ~= nil or
            value:find(output_path, 1, true) ~= nil or
            value:find(report_path, 1, true) ~= nil or
            value:find(missing_path, 1, true) ~= nil
    end
    if type(value) ~= "table" or seen[value] then return false end
    seen[value] = true
    for key, child in pairs(value) do
        if contains_private(key, seen) or contains_private(child, seen) then return true end
    end
    return false
end

local allowed_top = {
    schema = true, state = true, capabilities = true, source = true,
    residual_output = true, residual_report = true, missing_probe = true,
}
local allowed_nested = {
    capabilities = {
        storage_require = true, storage_exists = true, storage_stat = true,
        system_require = true, system_millis = true, io_global = true, io_open = true,
    },
    source = { state = true, type = true, size = true, size_known = true, size_capped = true },
    residual = {
        state = true, exists = true, exists_known = true,
        size = true, size_known = true, size_capped = true,
    },
    missing_probe = {
        state = true, exists = true, exists_known = true,
        second_return_type = true, detail_code = true,
    },
}
local function assert_fixed_shape(result)
    for key in pairs(result) do assert(allowed_top[key], "unexpected output key") end
    for key, value in pairs(result.capabilities) do
        assert(allowed_nested.capabilities[key] and type(value) == "boolean", "unexpected capability key")
    end
    for key, value in pairs(result.source) do
        assert(allowed_nested.source[key] and value ~= nil, "unexpected source key")
    end
    for _, name in ipairs({ "residual_output", "residual_report" }) do
        for key, value in pairs(result[name]) do
            assert(allowed_nested.residual[key] and value ~= nil, "unexpected residual key")
        end
    end
    for key, value in pairs(result.missing_probe) do
        assert(allowed_nested.missing_probe[key] and value ~= nil, "unexpected missing-probe key")
    end
    assert(result.schema == 1)
    assert(type(result.state) == "string")
    assert(type(result.capabilities.storage_require) == "boolean")
    assert(type(result.capabilities.system_require) == "boolean")
    assert(type(result.capabilities.io_global) == "boolean")
    assert(not contains_private(result), "probe output leaked path or exception text")
end

local current_three, current_context = run_case({
    exists_values = { [output_path] = true, [report_path] = false },
    stat_values = {
        [missing_path] = {
            shape = "three", second = "permission-independent missing result",
            detail = { code = "ENOENT", path = source_path },
        },
        [output_path] = { shape = "info", info = { type = "file", size = 200000 } },
    },
})
assert(current_three.state == "inspected")
assert(current_three.source.state == "regular_file" and current_three.source.size == 1024)
assert(current_three.residual_output.state == "present")
assert(current_three.residual_output.exists and current_three.residual_output.size == 131072)
assert(current_three.residual_output.size_known and current_three.residual_output.size_capped)
assert(current_three.residual_report.state == "absent")
assert(not current_three.residual_report.exists and current_three.residual_report.exists_known)
assert(current_three.missing_probe.state == "missing")
assert(not current_three.missing_probe.exists and current_three.missing_probe.exists_known)
assert(current_three.missing_probe.second_return_type == "string")
assert(current_three.missing_probe.detail_code == "ENOENT")
assert(current_three.capabilities.storage_require and current_three.capabilities.storage_exists)
assert(current_three.capabilities.storage_stat and current_three.capabilities.system_require)
assert(current_three.capabilities.system_millis and current_three.capabilities.io_global)
assert(current_three.capabilities.io_open)
assert(#current_context.calls <= 8)
assert(current_context.clock_calls == 0 and current_context.io_calls == 0 and current_context.execute_calls == 0)
assert_fixed_shape(current_three)

local legacy_two = run_case({
    stat_values = {
        [missing_path] = { shape = "two", second = "not found" },
        [output_path] = { shape = "two", second = "not found" },
        [report_path] = { shape = "two", second = "not found" },
    },
})
assert(legacy_two.missing_probe.state == "unknown", "legacy stat response must not imply ENOENT")
assert(legacy_two.missing_probe.second_return_type == "string")
assert(legacy_two.missing_probe.detail_code == "other")
assert(legacy_two.residual_output.state == "unknown" and not legacy_two.residual_output.exists_known)
assert(legacy_two.residual_report.state == "unknown" and not legacy_two.residual_report.exists_known)
assert_fixed_shape(legacy_two)

local denied = run_case({
    stat_values = {
        [missing_path] = {
            shape = "three", second = "permission denied",
            detail = { code = "EACCES", path = source_path },
        },
    },
})
assert(denied.missing_probe.state == "denied")
assert(denied.missing_probe.detail_code == "EACCES")
assert(not denied.missing_probe.exists_known)
assert_fixed_shape(denied)

local residual_denied = run_case({
    exists_values = { [output_path] = false, [report_path] = false },
    stat_values = {
        [output_path] = { shape = "three", second = "denied", detail = { code = "EACCES" } },
        [report_path] = { shape = "three", second = "denied", detail = { code = "EACCES" } },
    },
})
assert(residual_denied.residual_output.state == "denied" and not residual_denied.residual_output.exists_known)
assert(residual_denied.residual_report.state == "denied" and not residual_denied.residual_report.exists_known)
assert_fixed_shape(residual_denied)

local unknown_code = run_case({
    stat_values = {
        [missing_path] = {
            shape = "three", second = "error",
            detail = { code = "PRIVATE_ERRNO", text = "PRIVATE_CANARY" },
        },
    },
})
assert(unknown_code.missing_probe.state == "unknown")
assert(unknown_code.missing_probe.detail_code == "other")
assert_fixed_shape(unknown_code)

local source_directory = run_case({
    stat_values = { [source_path] = { shape = "info", info = { type = "dir", size = 999 } } },
})
assert(source_directory.source.state == "directory" and source_directory.source.type == "directory")
assert(source_directory.source.size == 999 and source_directory.source.size_known)
assert_fixed_shape(source_directory)

local missing_inconsistent = run_case({
    exists_values = { [missing_path] = false },
    stat_values = { [missing_path] = { shape = "info", info = { type = "file", size = 1 } } },
})
assert(missing_inconsistent.missing_probe.state == "inconsistent")
assert(missing_inconsistent.state == "partial")
assert(missing_inconsistent.missing_probe.exists and missing_inconsistent.missing_probe.exists_known)
assert_fixed_shape(missing_inconsistent)

local source_over_limit = run_case({
    stat_values = { [source_path] = { shape = "info", info = { type = "file", size = 200000 } } },
})
assert(source_over_limit.source.state == "regular_file")
assert(source_over_limit.source.size == 131072 and source_over_limit.source.size_capped)
assert_fixed_shape(source_over_limit)

local source_exception, source_exception_context = run_case({ throw_stat = source_path })
assert(source_exception.source.state == "exception")
assert(source_exception_context.clock_calls == 0 and source_exception_context.io_calls == 0)
assert_fixed_shape(source_exception)

local exists_exception = run_case({ throw_exists = output_path })
assert(exists_exception.residual_output.state == "exception")
assert_fixed_shape(exists_exception)

local residual_stat_exception = run_case({ throw_stat = output_path })
assert(residual_stat_exception.residual_output.state == "exception")
assert_fixed_shape(residual_stat_exception)

local missing_exception = run_case({ throw_stat = missing_path })
assert(missing_exception.missing_probe.state == "exception")
assert(missing_exception.missing_probe.detail_code == "other")
assert_fixed_shape(missing_exception)

local missing_exists_exception = run_case({ throw_exists = missing_path })
assert(missing_exists_exception.missing_probe.state == "exception")
assert(missing_exists_exception.missing_probe.detail_code == "other")
assert_fixed_shape(missing_exists_exception)

local no_modules, no_modules_context = run_case({
    require_error = "storage",
    system_module = {},
    io_global = {},
})
assert(no_modules.capabilities.storage_require == false)
assert(no_modules.capabilities.storage_exists == false and no_modules.capabilities.storage_stat == false)
assert(no_modules.capabilities.system_require and no_modules.capabilities.system_millis == false)
assert(no_modules.capabilities.io_global and no_modules.capabilities.io_open == false)
assert(no_modules.source.state == "api_unavailable")
assert(no_modules.residual_output.state == "api_unavailable")
assert(no_modules.missing_probe.state == "api_unavailable")
assert(#no_modules_context.calls == 0 and no_modules_context.io_calls == 0)
assert_fixed_shape(no_modules)

local no_storage_apis = run_case({ storage_module = {}, no_stat = true, no_exists = true })
assert(no_storage_apis.capabilities.storage_require)
assert(not no_storage_apis.capabilities.storage_exists and not no_storage_apis.capabilities.storage_stat)
assert(no_storage_apis.source.state == "api_unavailable")
assert_fixed_shape(no_storage_apis)

local invalid_options = {
    { source = "/tmp/private.lua", output = output_path, report = report_path, missing_probe = missing_path },
    { source = "/nand/a/../private.lua", output = output_path, report = report_path, missing_probe = missing_path },
    { source = source_path, output = "/nand/inbox/sub/file", report = report_path, missing_probe = missing_path },
    { source = source_path, output = output_path, report = report_path, missing_probe = "/nand/inbox/non-ascii-雪" },
    { source = source_path, output = output_path, report = report_path, missing_probe = output_path },
    { source = source_path, output = output_path, report = output_path, missing_probe = missing_path },
    { source = source_path, output = output_path, report = report_path, missing_probe = missing_path, extra = "no" },
}
for _, options in ipairs(invalid_options) do
    local rejected, rejected_context = run_case({}, options)
    assert(rejected.state == "invalid_options")
    assert(#rejected_context.calls == 0, "invalid paths must be rejected before storage access")
    assert_fixed_shape(rejected)
end

local standard_missing_codes = { "EIO", "ENOTDIR" }
for _, code in ipairs(standard_missing_codes) do
    local result = run_case({
        stat_values = { [missing_path] = { shape = "three", second = "error", detail = { code = code } } },
    })
    assert(result.missing_probe.state == "stat_error")
    assert(result.missing_probe.detail_code == code)
    assert_fixed_shape(result)
end

print("mosaico export probe host contract passed; device not exercised")
