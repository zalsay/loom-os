-- Host-only contract test for the generated one-shot Check loader.
-- Requires tools/mosaico_check_loader.py to have prepared its fixed artifact.
-- All storage, exporter, and validator behavior below is in memory; this does
-- not connect to, write to, or execute anything on a device.

local LOADER_PATH = (arg and arg[1]) or "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-10-20-ep04-deploy-checks-65/代码证据/check-loader.lua"
local SESSION = "/nand/inbox/r_2679edd93d70"
local BATCH_PREFIX = "/nand/inbox/b_2679edd93d70-"
local BINDING_PATH = BATCH_PREFIX .. "binding.json"
local RUN_REPORT = BATCH_PREFIX .. "loader-report.json"
local EXPORT_PATH = BATCH_PREFIX .. "source-export.bin"
local EXPORT_REPORT = BATCH_PREFIX .. "source-export.report"
local VALIDATOR_PATH = SESSION .. "/v.lua"
local STARTED_PATH = SESSION .. "/started.json"
local RESULT_PATH = SESSION .. "/result.json"
local SOURCE_PATH = "/nand/private_customer_file.lua"
local MARKER = "LOOM 2679edd93d70 COMPILE_REQUIRE_ONLY"

local loader_file = assert(io.open(LOADER_PATH, "rb"), "generate fixed Check loader before running this test")
local loader_source = loader_file:read("*a")
loader_file:close()

local function run_case(options)
    options = options or {}
    local files = {}
    for path, body in pairs(options.existing or {}) do files[path] = body end
    local output, writes, loadfile_calls = {}, {}, {}
    local exporter_calls, validator_calls = 0, 0
    local binding = options.binding or { schema = 1, source = SOURCE_PATH }
    local expected_hash = string.rep("a", 64)

    local storage = {
        exists = function(path)
            return files[path] ~= nil
        end,
        read_file = function(path)
            if path ~= BINDING_PATH then error("unexpected read path") end
            if options.binding_read_error then error(options.binding_read_error) end
            return "private-binding"
        end,
        write_file = function(path, value)
            if options.report_write_error and path == RUN_REPORT then error(options.report_write_error) end
            files[path] = value
            writes[#writes + 1] = { path = path, value = value }
            return true
        end,
    }
    local json = {
        decode = function(text)
            assert(text == "private-binding")
            if options.binding_decode_error then error(options.binding_decode_error) end
            return binding
        end,
        encode = function(report)
            assert(type(report) == "table")
            return table.concat({
                "state=" .. tostring(report.state),
                "exporter_calls=" .. tostring(report.exporter_calls),
                "validator_calls=" .. tostring(report.validator_calls),
                "source_bytes=" .. tostring(report.source_bytes),
                "source_sha256=" .. tostring(report.source_sha256),
                "runtime_install_requested=" .. tostring(report.runtime_install_requested),
                "runtime_boot_requested=" .. tostring(report.runtime_boot_requested),
                "restart_requested=" .. tostring(report.restart_requested),
            }, "\n")
        end,
    }
    local safe_globals = {
        assert = assert,
        error = error,
        ipairs = ipairs,
        pairs = pairs,
        pcall = pcall,
        select = select,
        setmetatable = setmetatable,
        string = string,
        table = table,
        tostring = tostring,
        type = type,
    }
    safe_globals._G = safe_globals
    local env = setmetatable({
        require = function(name)
            if name == "storage" then return storage end
            if name == "json" then return json end
            error("unexpected module require")
        end,
        print = function(...)
            local parts = {}
            for index = 1, select("#", ...) do parts[index] = tostring(select(index, ...)) end
            output[#output + 1] = table.concat(parts, " ")
        end,
        loadfile = function(path, mode, chunk_env)
            loadfile_calls[#loadfile_calls + 1] = path
            assert(mode == "t" and type(chunk_env) == "table")
            if path == BATCH_PREFIX .. "exporter.lua" then
                if options.exporter_load_error then error(options.exporter_load_error) end
                return function()
                    return {
                        export = function(request)
                            exporter_calls = exporter_calls + 1
                            assert(request.source == SOURCE_PATH)
                            assert(request.output == EXPORT_PATH)
                            assert(request.report == EXPORT_REPORT)
                            if options.export_error then error(options.export_error) end
                            if options.export_bad_result then return { source_bytes = "invalid" } end
                            if not options.export_incomplete then
                                files[EXPORT_PATH] = "opaque exported source"
                                files[EXPORT_REPORT] = "opaque export metadata"
                            end
                            return {
                                source_bytes = options.export_source_bytes or 42,
                                output_bytes = options.export_output_bytes or options.export_source_bytes or 42,
                                source_sha256 = expected_hash,
                            }
                        end,
                    }
                end
            end
            if path == VALIDATOR_PATH then
                if options.validator_load_error then error(options.validator_load_error) end
                return function()
                    validator_calls = validator_calls + 1
                    if options.validator_error then error(options.validator_error) end
                    files[STARTED_PATH] = "validator started"
                    files[RESULT_PATH] = "validator result"
                    chunk_env.print(MARKER)
                end
            end
            error("unexpected executable path")
        end,
    }, { __index = safe_globals })

    local chunk, compile_error = load(loader_source, "@generated-check-loader", "t", env)
    assert(chunk, compile_error)
    chunk()
    return {
        files = files,
        output = output,
        writes = writes,
        loadfile_calls = loadfile_calls,
        exporter_calls = exporter_calls,
        validator_calls = validator_calls,
    }
end

local function has_output(result, expected)
    for _, line in ipairs(result.output) do
        if line == expected then return true end
    end
    return false
end

local function assert_private_path_not_emitted(result)
    for _, line in ipairs(result.output) do
        assert(not line:find(SOURCE_PATH, 1, true), "loader printed private source path")
    end
    for _, write in ipairs(result.writes) do
        assert(not write.value:find(SOURCE_PATH, 1, true), "loader persisted private source path")
    end
end

local reentrant = run_case({ existing = { [RUN_REPORT] = "prior run" } })
assert(has_output(reentrant, "CHECK_STOP_ALREADY_USED"))
assert(#reentrant.writes == 0 and reentrant.exporter_calls == 0 and reentrant.validator_calls == 0)

local export_failed = run_case({ export_error = "private path " .. SOURCE_PATH .. " failed" })
assert(has_output(export_failed, "CHECK_STOP_EXPORT_FAILED"))
assert(export_failed.exporter_calls == 1 and export_failed.validator_calls == 0)
assert_private_path_not_emitted(export_failed)

local incomplete = run_case({ export_incomplete = true })
assert(has_output(incomplete, "CHECK_STOP_EXPORT_INCOMPLETE"))
assert(incomplete.exporter_calls == 1 and incomplete.validator_calls == 0)

local load_failed = run_case({ exporter_load_error = "private path " .. SOURCE_PATH .. " load error" })
assert(has_output(load_failed, "CHECK_STOP_EXPORTER_LOAD"))
assert(load_failed.exporter_calls == 0 and load_failed.validator_calls == 0)
assert_private_path_not_emitted(load_failed)

local binding_rejected = run_case({ binding = { schema = 1, source = "/tmp/" .. SOURCE_PATH } })
assert(has_output(binding_rejected, "CHECK_STOP_BINDING_REJECTED"))
assert(binding_rejected.exporter_calls == 0 and binding_rejected.validator_calls == 0)
assert_private_path_not_emitted(binding_rejected)

local validator_failed = run_case({ validator_error = "private path " .. SOURCE_PATH .. " validator error" })
assert(has_output(validator_failed, "CHECK_STOP_VALIDATOR_FAILED"))
assert(validator_failed.exporter_calls == 1 and validator_failed.validator_calls == 1)
assert(#validator_failed.loadfile_calls == 2)
assert_private_path_not_emitted(validator_failed)

local validator_load_failed = run_case({ validator_load_error = "private path " .. SOURCE_PATH .. " load error" })
assert(has_output(validator_load_failed, "CHECK_STOP_VALIDATOR_LOAD"))
assert(validator_load_failed.exporter_calls == 1 and validator_load_failed.validator_calls == 0)
assert_private_path_not_emitted(validator_load_failed)

local passed = run_case({ export_source_bytes = 90189 })
assert(has_output(passed, "CHECK_EXPORT_PASS_VALIDATOR_RETURNED"))
assert(passed.exporter_calls == 1 and passed.validator_calls == 1, "validator must run at most once")
assert(#passed.loadfile_calls == 2)
assert(passed.loadfile_calls[1] == BATCH_PREFIX .. "exporter.lua")
assert(passed.loadfile_calls[2] == VALIDATOR_PATH)
assert(passed.files[EXPORT_PATH] == "opaque exported source")
assert(passed.files[STARTED_PATH] == "validator started")
assert(passed.files[RESULT_PATH] == "validator result")
assert_private_path_not_emitted(passed)
for _, write in ipairs(passed.writes) do
    assert(write.value:find("runtime_install_requested=false", 1, true))
    assert(write.value:find("runtime_boot_requested=false", 1, true))
    assert(write.value:find("restart_requested=false", 1, true))
end

local bad_binding = run_case({ binding = { schema = 1, source = SOURCE_PATH, unexpected = true } })
assert(has_output(bad_binding, "CHECK_STOP_BINDING_REJECTED"))
assert(bad_binding.exporter_calls == 0 and bad_binding.validator_calls == 0)

local bad_export_result = run_case({ export_bad_result = true })
assert(has_output(bad_export_result, "CHECK_STOP_EXPORT_FAILED"))
assert(bad_export_result.exporter_calls == 1 and bad_export_result.validator_calls == 0)

local over_limit_export = run_case({ export_source_bytes = 128 * 1024 + 1 })
assert(has_output(over_limit_export, "CHECK_STOP_EXPORT_FAILED"))
assert(over_limit_export.exporter_calls == 1 and over_limit_export.validator_calls == 0)

local validator_collision = run_case({ existing = { [RESULT_PATH] = "keep prior result" } })
assert(has_output(validator_collision, "CHECK_STOP_ALREADY_USED"))
assert(validator_collision.exporter_calls == 0 and validator_collision.validator_calls == 0)
assert(validator_collision.files[RESULT_PATH] == "keep prior result")

print("MOSAICO_CHECK_LOADER_TEST_PASS")
