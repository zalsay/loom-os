local exporter = dofile("tools/mosaico_lua_backup_export_owned.lua")
local original_io, original_require = io, require
local active_storage, settings, active_files
local active_nonce = "a1b2c3d4e5f6"

local function setup(source, opts)
    opts = opts or {}
    settings = opts
    active_nonce = opts.nonce or active_nonce
    local slots = assert(exporter.slot_artifacts(active_nonce))
    local source_path = opts.source_path or "/nand/private/source.bin"
    active_files = {
        [slots.output] = opts.output_body == nil and slots.output_pending or opts.output_body,
        [slots.report] = opts.report_body == nil and slots.report_pending or opts.report_body,
    }
    local source_body = opts.source_body or source
    local stat_calls, write_opens, read_opens = {}, {}, {}
    local handles, max_read, exists_calls = {}, 0, 0
    local source_stat_calls, source_rb_calls = 0, 0
    local clock_calls, mock_ms, wrote_output = 0, 1000, false

    active_storage = {
        stat = function(path)
            stat_calls[path] = (stat_calls[path] or 0) + 1
            if path == source_path then
                source_stat_calls = source_stat_calls + 1
                if opts.source_stat_error then return nil, "private stat detail" end
                if opts.source_stat_type then
                    return { type = opts.source_stat_type, size = #source }
                end
                local size = opts.source_stat_size or #source
                if opts.change_source_size_at == source_stat_calls then size = size + 1 end
                return { type = "file", size = size }
            end
            if opts.stat_throw_path == path then error("private stat detail") end
            if opts.unknown_stat_path == path then return nil, "legacy two-return failure: private detail" end
            if opts.denied_stat_path == path then return nil, "permission detail", { code = "EACCES" } end
            if opts.replace_output_at == stat_calls[path] and path == slots.output then
                active_files[path] = "foreign replacement"
            end
            if opts.replace_report_at == stat_calls[path] and path == slots.report then
                active_files[path] = "foreign report replacement"
            end
            local body = active_files[path]
            if body == nil then return nil, "legacy two-return failure: private detail" end
            local kind = (opts.directory_path == path) and "directory" or "file"
            return { type = kind, size = #body }
        end,
        exists = function()
            exists_calls = exists_calls + 1
            error("exists must not be consulted")
        end,
    }

    local function new_handle(path, mode, body)
        local handle = { path = path, mode = mode, closed = false }
        handles[#handles + 1] = handle
        function handle:close()
            self.closed = true
            if opts.close_path == path or opts.close_write_path == path and mode == "wb" then
                return nil, "private close detail"
            end
            return true
        end
        if mode == "rb" then
            local cursor = 1
            function handle:read(count)
                if count > max_read then max_read = count end
                if opts.read_error_path == path then error("private read detail") end
                local content = path == source_path and source_body or active_files[path]
                content = content or ""
                if path == source_path and opts.irregular_short and cursor == 1 then
                    local short = content:sub(cursor, cursor + math.max(0, count - 2))
                    cursor = cursor + #short
                    return short
                end
                if cursor > #content then return nil end
                local chunk = content:sub(cursor, cursor + count - 1)
                cursor = cursor + #chunk
                return chunk
            end
        else
            function handle:write(body_to_write)
                local is_report_start = path == slots.report and body_to_write:find("state=STARTED", 1, true)
                local is_report_complete = path == slots.report and body_to_write:find("state=COMPLETED", 1, true)
                if (opts.fail_report_start_write and is_report_start) or
                   (opts.fail_report_complete_write and is_report_complete) or
                   (opts.fail_output_write and path == slots.output) then
                    active_files[path] = (active_files[path] or "") .. body_to_write:sub(1, math.max(0, #body_to_write - 1))
                    error("private write detail")
                end
                active_files[path] = (active_files[path] or "") .. body_to_write
                if path == slots.output then wrote_output = true end
                return self
            end
            function handle:flush()
                if opts.flush_path == path then return nil, "private flush detail" end
                return true
            end
        end
        return handle
    end

    io = {
        open = function(path, mode)
            assert(mode == "rb" or mode == "wb", "unexpected file mode")
            assert(path == source_path or path == slots.output or path == slots.report,
                   "unexpected file path")
            if mode == "wb" then
                assert(path == slots.output or path == slots.report, "source must remain read-only")
            end
            if opts.open_error_path == path then error("private open detail") end
            if mode == "wb" and opts.open_write_error_path == path then error("private open detail") end
            if mode == "rb" then
                if path == source_path then
                    source_rb_calls = source_rb_calls + 1
                    if opts.source_open_denied then return nil, "private open detail" end
                elseif active_files[path] == nil then
                    return nil, "private open detail"
                end
                read_opens[#read_opens + 1] = path
                return new_handle(path, mode)
            end
            write_opens[#write_opens + 1] = path
            if path == slots.output or path == slots.report then active_files[path] = "" end
            return new_handle(path, mode)
        end,
    }
    local mock_system = {
        millis = function()
            clock_calls = clock_calls + 1
            if opts.clock_unavailable then error("private clock detail") end
            if opts.clock_throw_after_output_write and wrote_output then error("private clock detail") end
            if opts.clock_timeout_after_output_write and wrote_output then return 31001 end
            if opts.clock_rollback_at == clock_calls then return mock_ms - 10 end
            if opts.clock_throw_at == clock_calls then error("private clock detail") end
            mock_ms = mock_ms + 1
            return mock_ms
        end,
    }
    require = function(name)
        if name == "storage" then return active_storage end
        if name == "system" then
            if opts.no_clock then return {} end
            return mock_system
        end
        return original_require(name)
    end

    return {
        slots = slots,
        source_path = source_path,
        result = function()
            return exporter.export({ source = source_path, nonce = active_nonce })
        end,
        fresh_result = function()
            local fresh_exporter = dofile("tools/mosaico_lua_backup_export_owned.lua")
            return fresh_exporter.export({ source = source_path, nonce = active_nonce })
        end,
        files = active_files,
        handles = handles,
        write_opens = write_opens,
        read_opens = read_opens,
        max_read = function() return max_read end,
        exists_calls = function() return exists_calls end,
        source_stat_calls = function() return source_stat_calls end,
        source_rb_calls = function() return source_rb_calls end,
        clock_calls = function() return clock_calls end,
    }
end

local function assert_closed(env)
    for _, handle in ipairs(env.handles) do assert(handle.closed, "opened handle was not closed") end
end

local function assert_no_write(env)
    assert(#env.write_opens == 0, "unexpected wb open")
end

local function success(source, expected_hash, opts)
    local env = setup(source, opts)
    local result, err = env.result()
    assert(result, err)
    assert(result.schema == 1 and result.nonce == active_nonce)
    assert(result.source_bytes == #source and result.output_bytes == #source)
    if expected_hash then
        assert(result.sha256 == expected_hash)
    else
        assert(type(result.sha256) == "string" and result.sha256:match("^[0-9a-f]+$") and #result.sha256 == 64)
    end
    assert(env.files[env.slots.output] == source)
    local report = env.files[env.slots.report]
    assert(report:find("schema=1\n", 1, true))
    assert(report:find("version=1\n", 1, true))
    assert(report:find("nonce=" .. active_nonce .. "\n", 1, true))
    assert(report:find("role=report\nstate=COMPLETED\n", 1, true))
    assert(report:find("source_bytes=" .. #source .. "\n", 1, true))
    assert(report:find("output_bytes=" .. #source .. "\n", 1, true))
    assert(report:find("sha256=" .. result.sha256 .. "\n", 1, true))
    assert(not report:find(env.source_path, 1, true))
    assert(not report:find(source, 1, true) or #source == 0)
    assert(env.exists_calls() == 0)
    assert(env.max_read() <= 256)
    assert_closed(env)
    local writes_before_retry = #env.write_opens
    local retry_result, retry_error = env.result()
    assert(retry_result == nil and retry_error == "nonce_already_attempted")
    assert(#env.write_opens == writes_before_retry)
    local fresh_result, fresh_error = env.fresh_result()
    assert(fresh_result == nil and fresh_error == "slot_not_owned")
    assert(#env.write_opens == writes_before_retry)
    return env
end

local a = assert(exporter.slot_artifacts("0123456789ab"))
assert(a.output == "/nand/inbox/owned-backup-0123456789ab.bin")
assert(a.report == "/nand/inbox/owned-backup-0123456789ab.report")
assert(a.output_pending == "schema=1\nversion=1\nnonce=0123456789ab\nrole=output\nstate=PENDING\n")
assert(a.report_pending == "schema=1\nversion=1\nnonce=0123456789ab\nrole=report\nstate=PENDING\n")
assert(exporter.slot_artifacts("0123456789aZ") == nil)
assert(exporter.export({ source = "/nand/source.bin", nonce = "0123456789ab", output = "/tmp/out" }) == nil)
assert(exporter.export({ source = "/nand/inbox/owned-backup-0123456789ab.bin", nonce = "0123456789ab" }) == nil)
assert(exporter.export({ source = "/nand/../secret", nonce = "0123456789ab" }) == nil)
for _, path in ipairs({
    "/tmp/source", "/nand/", "/nand//source", "/nand/./source",
    "/nand/source/../secret", "/nand/source/", "/nand/source.",
    "/nand/source ", "/nand/source\\name", "/nand/source:name",
    "/nand/source\0name", "/nand/source\nname",
    "/nand/inbox/owned-backup-0123456789ab.report",
}) do
    local value, code = exporter.export({ source = path, nonce = "0123456789ab" })
    assert(value == nil and code == "invalid_options")
end

success("", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", { nonce = "100000000001" })
success("abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", { nonce = "100000000002" })
success("\0", "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d", { nonce = "100000000003" })
success(string.rep("x", 90189), "05bb1d52799e523fc72053ff3d8c309f8e4b488b4d5ce16d478cd4cfbb08aa9d", { nonce = "100000000004" })
success(string.rep("x", 128 * 1024), "15601535eca4a38b7e31ad6494861121cb9f84ccf55d4beb6a707d4f7a87813d", { nonce = "100000000005" })

local unknown = setup("private source", { nonce = "200000000001", unknown_stat_path = "/nand/inbox/owned-backup-200000000001.bin" })
local unknown_result, unknown_error = unknown.result()
assert(unknown_result == nil and unknown_error == "slot_not_owned")
assert(unknown.source_stat_calls() == 0 and unknown.source_rb_calls() == 0)
assert_no_write(unknown)

local missing_report = setup("private source", { nonce = "200000000002" })
missing_report.files[missing_report.slots.report] = nil
local missing_result, missing_error = missing_report.result()
assert(missing_result == nil and missing_error == "slot_not_owned")
assert(missing_report.source_stat_calls() == 0 and missing_report.source_rb_calls() == 0)
assert_no_write(missing_report)

for _, bad in ipairs({
    { output_body = "schema=1\nversion=1\nnonce=300000000099\nrole=output\nstate=PENDING\n", nonce = "300000000001" },
    { output_body = "schema=1\nversion=1\nnonce=300000000002\nrole=report\nstate=PENDING\n", nonce = "300000000002" },
    { report_body = "schema=1\nversion=1\nnonce=300000000003\nrole=report\nstate=STARTED\n", nonce = "300000000003" },
    { report_body = "schema=1\nversion=1\nnonce=300000000004\nrole=report\nstate=COMPLETED\n", nonce = "300000000004" },
    { output_body = "partial marker", nonce = "300000000005" },
    { output_body = "real preexisting bytes", nonce = "300000000006" },
    { directory_path = "/nand/inbox/owned-backup-300000000007.bin", nonce = "300000000007" },
    { denied_stat_path = "/nand/inbox/owned-backup-300000000008.bin", nonce = "300000000008" },
    { stat_throw_path = "/nand/inbox/owned-backup-300000000009.bin", nonce = "300000000009" },
}) do
    local env = setup("secret", bad)
    local result, err = env.result()
    assert(result == nil and err == "slot_not_owned")
    assert_no_write(env)
    assert(env.source_stat_calls() == 0 and env.source_rb_calls() == 0)
end

local raced_output = setup("race source", { nonce = "400000000001", replace_output_at = 3 })
local raced_output_result, raced_output_error = raced_output.result()
assert(raced_output_result == nil and raced_output_error == "slot_not_owned")
assert(raced_output.files[raced_output.slots.output] == "foreign replacement")
for _, path in ipairs(raced_output.write_opens) do assert(path ~= raced_output.slots.output) end
assert(raced_output.source_rb_calls() == 1)
assert_closed(raced_output)

local oversized = setup(string.rep("z", 128 * 1024 + 1), { nonce = "400000000002" })
local oversized_result, oversized_error = oversized.result()
assert(oversized_result == nil and oversized_error == "source_over_limit")
assert(oversized.source_rb_calls() == 0)
assert_no_write(oversized)

local bad_source = setup("x", { nonce = "400000000003", source_stat_type = "directory" })
local bad_source_result = bad_source.result()
assert(bad_source_result == nil and bad_source.source_rb_calls() == 0)
assert_no_write(bad_source)

local unknown_source = setup("x", { nonce = "400000000004", source_stat_error = true })
local unknown_source_result, unknown_source_error = unknown_source.result()
assert(unknown_source_result == nil and unknown_source_error == "source_stat_failed")
assert(unknown_source.source_rb_calls() == 0)
assert_no_write(unknown_source)

local report_race = setup("race report", { nonce = "400000000005", replace_report_at = 4 })
local report_race_result, report_race_error = report_race.result()
assert(report_race_result == nil and report_race_error == "slot_not_owned")
assert(report_race.files[report_race.slots.report] == "foreign report replacement")
assert(#report_race.write_opens == 2)
assert(report_race.write_opens[1] == report_race.slots.report)
assert(report_race.write_opens[2] == report_race.slots.output)
assert_closed(report_race)

local failed_copy_index = 0
local function failed_copy(opts, expected)
    failed_copy_index = failed_copy_index + 1
    opts.nonce = opts.nonce or string.format("5%011d", failed_copy_index)
    local env = setup("copy payload", opts)
    local result, err = env.result()
    assert(result == nil and err == expected, tostring(err))
    assert(not err:find("private", 1, true) and not err:find(env.source_path, 1, true))
    assert_closed(env)
    local retry_result, retry_error = env.result()
    assert(retry_result == nil and retry_error == "nonce_already_attempted")
    return env
end

failed_copy({ source_open_denied = true }, "source_open_failed")
failed_copy({ open_error_path = "/nand/private/source.bin" }, "source_open_failed")
failed_copy({ read_error_path = "/nand/private/source.bin" }, "source_read_failed")
failed_copy({ irregular_short = true }, "source_size_changed")
failed_copy({ source_stat_size = 13 }, "source_size_changed")
failed_copy({ source_body = "copy payload+" }, "source_size_changed")
failed_copy({ fail_output_write = true }, "output_write_failed")
failed_copy({ flush_path = "/nand/inbox/owned-backup-500000000008.bin" }, "flush_failed")
failed_copy({ close_write_path = "/nand/inbox/owned-backup-500000000009.bin" }, "close_failed")
failed_copy({ change_source_size_at = 2 }, "source_changed")
failed_copy({ clock_throw_after_output_write = true }, "clock_failed")
failed_copy({ clock_timeout_after_output_write = true }, "time_budget_exceeded")
failed_copy({ nonce = "500000000013", open_write_error_path = "/nand/inbox/owned-backup-500000000013.bin" }, "output_open_failed")

local rollback = setup("private", { nonce = "600000000001", clock_rollback_at = 2 })
local rollback_result, rollback_error = rollback.result()
assert(rollback_result == nil and rollback_error == "clock_failed")
assert_no_write(rollback)

local clock_throw = setup("private", { nonce = "600000000002", clock_throw_at = 2 })
local clock_throw_result, clock_throw_error = clock_throw.result()
assert(clock_throw_result == nil and clock_throw_error == "clock_failed")
assert_no_write(clock_throw)

local clock_missing = setup("private", { nonce = "600000000003", no_clock = true })
local clock_missing_result, clock_missing_error = clock_missing.result()
assert(clock_missing_result == nil and clock_missing_error == "clock_unavailable")
assert_no_write(clock_missing)

local started_write_failure = setup("private", { nonce = "600000000004", fail_report_start_write = true })
local started_write_result, started_write_error = started_write_failure.result()
assert(started_write_result == nil and started_write_error == "report_start_write_failed")
assert(started_write_failure.files[started_write_failure.slots.report] ~= started_write_failure.slots.report_pending)
assert(#started_write_failure.write_opens == 1 and started_write_failure.write_opens[1] == started_write_failure.slots.report)
assert_closed(started_write_failure)
local started_retry_result, started_retry_error = started_write_failure.result()
assert(started_retry_result == nil and started_retry_error == "nonce_already_attempted")
assert(#started_write_failure.write_opens == 1)
local started_fresh_result, started_fresh_error = started_write_failure.fresh_result()
assert(started_fresh_result == nil and started_fresh_error == "slot_not_owned")
assert(#started_write_failure.write_opens == 1)

local started_open_failure = setup("private", {
    nonce = "600000000009",
    open_write_error_path = "/nand/inbox/owned-backup-600000000009.report",
})
local started_open_result, started_open_error = started_open_failure.result()
assert(started_open_result == nil and started_open_error == "report_start_open_failed")
assert(started_open_failure.files[started_open_failure.slots.report] == started_open_failure.slots.report_pending)
local started_open_retry, started_open_retry_error = started_open_failure.result()
assert(started_open_retry == nil and started_open_retry_error == "nonce_already_attempted")
local started_open_fresh, started_open_fresh_error = started_open_failure.fresh_result()
assert(started_open_fresh == nil and started_open_fresh_error == "report_start_open_failed")
assert(#started_open_failure.write_opens == 0)

local completed_write_failure = setup("copy payload", { nonce = "600000000005", fail_report_complete_write = true })
local completed_write_result, completed_write_error = completed_write_failure.result()
assert(completed_write_result == nil and completed_write_error == "report_complete_write_failed")
assert(completed_write_failure.files[completed_write_failure.slots.report] ~= completed_write_failure.slots.report_pending)
assert_closed(completed_write_failure)
local completed_retry_result, completed_retry_error = completed_write_failure.result()
assert(completed_retry_result == nil and completed_retry_error == "nonce_already_attempted")

local report_flush_failure = setup("private", { nonce = "600000000006", flush_path = "/nand/inbox/owned-backup-600000000006.report" })
local report_flush_result, report_flush_error = report_flush_failure.result()
assert(report_flush_result == nil and report_flush_error == "report_start_flush_failed")
assert(#report_flush_failure.write_opens == 1 and report_flush_failure.write_opens[1] == report_flush_failure.slots.report)
assert_closed(report_flush_failure)

local report_close_failure = setup("private", { nonce = "600000000007", close_write_path = "/nand/inbox/owned-backup-600000000007.report" })
local report_close_result, report_close_error = report_close_failure.result()
assert(report_close_result == nil and report_close_error == "report_start_close_failed")
assert(#report_close_failure.write_opens == 1 and report_close_failure.write_opens[1] == report_close_failure.slots.report)
assert_closed(report_close_failure)

local io_missing = setup("private", { nonce = "600000000008" })
io = nil
local io_missing_result, io_missing_error = io_missing.result()
assert(io_missing_result == nil and io_missing_error == "io_unavailable")
io, require = original_io, original_require

for _, env in ipairs({ unknown, raced_output, unknown_source, completed_write_failure }) do
    local report = env.files[env.slots.report] or ""
    assert(not report:find("private detail", 1, true))
    assert(not report:find(env.source_path, 1, true))
end

io, require = original_io, original_require
print("mosaico_lua_backup_export_owned_test: PASS")
