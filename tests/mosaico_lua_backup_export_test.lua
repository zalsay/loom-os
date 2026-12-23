local exporter = dofile("tools/mosaico_lua_backup_export.lua")

local real_io, real_require = io, require
local active_storage
local mock_clock_ms = 0
local clock_jump_at
local clock_jump_ms
local clock_jump_done
local clock_unavailable
local storage_unavailable
require = function(name)
    if name == "storage" then
        if storage_unavailable then error("mock storage require error") end
        return active_storage
    end
    if name == "system" then
        if clock_unavailable then return {} end
        return {
            millis = function()
                mock_clock_ms = mock_clock_ms + 1
                if clock_jump_at and not clock_jump_done and mock_clock_ms >= clock_jump_at then
                    mock_clock_ms = mock_clock_ms + (clock_jump_ms or 10000)
                    clock_jump_done = true
                end
                return mock_clock_ms
            end,
        }
    end
    return real_require(name)
end

local function make_env(source, settings)
    settings = settings or {}
    local files = {
        ["/nand/source file.bin"] = source,
    }
    for path, body in pairs(settings.existing or {}) do
        files[path] = body
    end
    local paths = {
        ["/nand/source file.bin"] = { type = settings.source_type or "file", size = settings.stat_size or #source },
    }
    local opens, handles, read_sizes, exists_calls = {}, {}, {}, 0
    active_storage = {
        stat = function(path)
            if settings.stat_error then error("mock stat error") end
            if paths[path] then return paths[path] end
            if files[path] ~= nil then return { type = "file", size = #files[path] } end
            if settings.denied_stat_path == path then
                return nil, "permission denied", { code = "EACCES", errno = 13, path = path }
            end
            return nil, "not found", { code = "ENOENT", errno = 2, path = path }
        end,
        exists = function(path)
            exists_calls = exists_calls + 1
            if settings.appear_output_on_check == exists_calls and path == "/nand/inbox/export.bin" then
                files[path] = "preserve race content"
            end
            local value = files[path]
            return value ~= nil or (settings.existing and settings.existing[path] == true) or false
        end,
    }
    if settings.storage_stat_unavailable then active_storage.stat = nil end
    if settings.storage_exists_unavailable then active_storage.exists = nil end
    mock_clock_ms = 0
    clock_jump_at = settings.clock_jump_at
    clock_jump_ms = settings.clock_jump_ms
    clock_jump_done = false
    clock_unavailable = settings.clock_unavailable
    storage_unavailable = settings.storage_module_unavailable

    local mocked_io = {
        open = function(path, mode)
            opens[#opens + 1] = { path = path, mode = mode }
            if path == "/nand/source file.bin" and mode == "rb" then
                local cursor = 1
                local handle = {}
                function handle:read(count)
                    read_sizes[#read_sizes + 1] = count
                    if settings.read_error then error("mock read error") end
                    if cursor > #source then return settings.growth_byte end
                    local body = source:sub(cursor, cursor + count - 1)
                    cursor = cursor + #body
                    return body
                end
                function handle:close()
                    self.closed = true
                    return true
                end
                handles[#handles + 1] = handle
                return handle
            end
            if mode ~= "wb" then return nil end
            if files[path] ~= nil then return nil end
            local handle = { body = "" }
            files[path] = ""
            function handle:write(body)
                if settings.write_error or (settings.report_write_error and path == "/nand/inbox/export.report") then
                    error("mock write error")
                end
                self.body = self.body .. body
                files[path] = self.body
                return self
            end
            function handle:flush() return true end
            function handle:close()
                self.closed = true
                return true
            end
            handles[#handles + 1] = handle
            return handle
        end,
    }
    io = mocked_io
    return files, paths, opens, handles, read_sizes
end

local function export(source, paths, settings)
    local files, stats, opens, handles, read_sizes = make_env(source, settings)
    local result, err = exporter.export({
        source = paths and paths.source or "/nand/source file.bin",
        output = paths and paths.output or "/nand/inbox/export.bin",
        report = paths and paths.report or "/nand/inbox/export.report",
    })
    return result, err, files, stats, opens, handles, read_sizes
end

local function expect_hash(source, expected)
    local result, err, files = export(source)
    assert(result, err)
    assert(result.source_bytes == #source)
    assert(result.output_bytes == #source)
    assert(result.source_sha256 == expected)
    assert(files["/nand/inbox/export.bin"] == source)
    assert(files["/nand/inbox/export.report"]:find("source_sha256=" .. expected, 1, true))
    assert(files["/nand/inbox/export.report"]:find("source_bytes=" .. #source .. "\n", 1, true))
    assert(files["/nand/inbox/export.report"]:find("output_bytes=" .. #source .. "\n", 1, true))
end

expect_hash("", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")
expect_hash("a", "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb")
expect_hash("abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
expect_hash(string.rep("a", 256), "02d7160d77e18c6447be80c2e355c7ed4388545271702c50253b0914c65ce5fe")
expect_hash(string.rep("a", 257), "e8d95cc2b4bc198c54b40bd214df958afb65f5e73d2c2eafe0593cf5c635c1f0")

local binary = "two words\0with space"
local binary_result, binary_err, binary_files = export(binary)
assert(binary_result, binary_err)
assert(binary_files["/nand/inbox/export.bin"] == binary)

local existing_result, existing_err, existing_files = export("keep", nil, {
    existing = { ["/nand/inbox/export.bin"] = "preserve me" },
})
assert(existing_result == nil and existing_err == "destination_already_exists")
assert(existing_files["/nand/inbox/export.bin"] == "preserve me")

local large = string.rep("x", 128 * 1024 + 1)
local large_result, large_err, _, _, large_opens = export(large)
assert(large_result == nil and large_err == "source_size_invalid_or_over_limit")
assert(#large_opens == 0)

local observed_source = string.rep("x", 90189)
local observed_result, observed_err, observed_files, _, _, _, observed_reads = export(observed_source)
assert(observed_result, observed_err)
assert(observed_result.source_bytes == 90189 and observed_result.output_bytes == 90189)
assert(observed_result.source_sha256 == "05bb1d52799e523fc72053ff3d8c309f8e4b488b4d5ce16d478cd4cfbb08aa9d")
assert(observed_files["/nand/inbox/export.bin"] == observed_source)
for _, count in ipairs(observed_reads) do assert(count <= 256) end

local boundary_result, boundary_err, boundary_files, _, _, _, boundary_reads = export(string.rep("x", 128 * 1024))
assert(boundary_result, boundary_err)
assert(boundary_result.source_bytes == 128 * 1024 and boundary_result.output_bytes == 128 * 1024)
assert(boundary_result.source_sha256 == "15601535eca4a38b7e31ad6494861121cb9f84ccf55d4beb6a707d4f7a87813d")
assert(boundary_files["/nand/inbox/export.bin"] == string.rep("x", 128 * 1024))
for _, count in ipairs(boundary_reads) do assert(count <= 256) end

local read_result, read_err, _, _, _, read_handles = export("read failure", nil, {
    read_error = true,
})
assert(read_result == nil and read_err == "source_read_failed")
for _, handle in ipairs(read_handles) do assert(handle.closed) end

local write_result, write_err, _, _, _, write_handles = export("write failure", nil, {
    write_error = true,
})
assert(write_result == nil and write_err == "output_write_failed")
for _, handle in ipairs(write_handles) do assert(handle.closed) end

local invalid_paths = {
    { output = "/tmp/out.bin", report = "/nand/inbox/report.txt" },
    { output = "/nand/inbox/sub/out.bin", report = "/nand/inbox/report.txt" },
    { output = "/nand/inbox/out name.bin", report = "/nand/inbox/report.txt" },
    { output = "/nand/inbox/out.bin ", report = "/nand/inbox/report.txt" },
    { output = "/nand/inbox/../out.bin", report = "/nand/inbox/report.txt" },
    { output = "/nand/inbox/out.bin", report = "/nand/other/report.txt" },
    { source = "/ramfs/source file.bin", output = "/nand/inbox/out.bin", report = "/nand/inbox/report.txt" },
    { source = "/nand/private/../source.bin", output = "/nand/inbox/out.bin", report = "/nand/inbox/report.txt" },
    { source = "/nand/private source.bin ", output = "/nand/inbox/out.bin", report = "/nand/inbox/report.txt" },
    { source = "/nand/inbox/out.bin", output = "/nand/inbox/out.bin", report = "/nand/inbox/report.txt" },
    { output = "/nand/inbox/same.bin", report = "/nand/inbox/same.bin" },
}
for _, invalid in ipairs(invalid_paths) do
    local invalid_result, invalid_err = export("path probe", invalid)
    assert(invalid_result == nil and invalid_err == "invalid_or_duplicate_path")
end

local report_exists_result, report_exists_err, report_exists_files = export("keep", nil, {
    existing = { ["/nand/inbox/export.report"] = "preserve report" },
})
assert(report_exists_result == nil and report_exists_err == "destination_already_exists")
assert(report_exists_files["/nand/inbox/export.report"] == "preserve report")

local growth_result, growth_err, growth_files = export("short", nil, { growth_byte = "!" })
assert(growth_result == nil and growth_err == "source_size_changed_or_read_failed")
assert(growth_files["/nand/inbox/export.bin"] == "short")
assert(growth_files["/nand/inbox/export.report"] == nil)

local timeout_result, timeout_err, timeout_files, _, _, timeout_handles = export("timeout", nil, {
    clock_jump_at = 4,
    clock_jump_ms = 30000,
})
assert(timeout_result == nil and timeout_err == "time_budget_exceeded")
assert(timeout_files["/nand/inbox/export.bin"] == "")
for _, handle in ipairs(timeout_handles) do assert(handle.closed) end

local stat_result, stat_err = export("stat failure", nil, { stat_error = true })
assert(stat_result == nil and stat_err == "source_is_not_regular_file")
local directory_result, directory_err, _, _, directory_opens = export("not a file", nil, {
    source_type = "dir",
})
assert(directory_result == nil and directory_err == "source_is_not_regular_file")
assert(#directory_opens == 0)
local other_result, other_err, _, _, other_opens = export("not a file", nil, {
    source_type = "other",
})
assert(other_result == nil and other_err == "source_is_not_regular_file")
assert(#other_opens == 0)

local denied_result, denied_err = export("denied", {
    output = "/nand/inbox/denied.bin",
    report = "/nand/inbox/report.txt",
}, { denied_stat_path = "/nand/inbox/denied.bin" })
assert(denied_result == nil and denied_err == "destination_check_failed")

local storage_api_result, storage_api_err = export("api unavailable", nil, {
    storage_stat_unavailable = true,
})
assert(storage_api_result == nil and storage_api_err == "storage_api_unavailable")

local storage_module_result, storage_module_err = export("module unavailable", nil, {
    storage_module_unavailable = true,
})
assert(storage_module_result == nil and storage_module_err == "storage_api_unavailable")

local clock_api_result, clock_api_err = export("clock unavailable", nil, {
    clock_unavailable = true,
})
assert(clock_api_result == nil and clock_api_err == "monotonic_clock_unavailable")

local short_result, short_err, short_files = export("short", nil, { stat_size = 6 })
assert(short_result == nil and short_err == "source_read_failed")
assert(short_files["/nand/inbox/export.report"] == nil)

local race_result, race_err, race_files, _, race_opens, race_handles = export("race", nil, {
    appear_output_on_check = 3,
})
assert(race_result == nil and race_err == "destination_already_exists")
assert(race_files["/nand/inbox/export.bin"] == "preserve race content")
assert(#race_opens == 1 and race_opens[1].path == "/nand/source file.bin")
for _, handle in ipairs(race_handles) do assert(handle.closed) end

local report_write_result, report_write_err, report_write_files, _, _, report_write_handles = export("report failure", nil, {
    report_write_error = true,
})
assert(report_write_result == nil and report_write_err == "report_write_failed")
assert(report_write_files["/nand/inbox/export.bin"] == "report failure")
assert(report_write_files["/nand/inbox/export.report"] == "")
for _, handle in ipairs(report_write_handles) do assert(handle.closed) end

active_storage, io = nil, real_io
clock_unavailable = nil
storage_unavailable = nil
require = real_require
print("mosaico_lua_backup_export_test: PASS")
