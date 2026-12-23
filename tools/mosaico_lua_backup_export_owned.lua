-- One-shot bounded backup into nonce-derived, preallocated owned slots.
-- This module never interprets storage errors as proof that a path is absent.

local M = {}

local MAX_SOURCE_BYTES = 128 * 1024
local READ_CHUNK_BYTES = 256
local MAX_EXPORT_MS = 30000
local U32 = 0xffffffff
local attempted_nonces = {}

local SHA256_K = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
    0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
    0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
    0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
    0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
    0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
}

local function rotr(value, count)
    return ((value >> count) | (value << (32 - count))) & U32
end

local function sha256_new()
    local state = {
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    }
    local buffer = ""
    local total_bytes = 0

    local function process(block)
        local words = {}
        for index = 0, 15 do
            local offset = index * 4 + 1
            local b1, b2, b3, b4 = block:byte(offset, offset + 3)
            words[index + 1] = (b1 << 24) | (b2 << 16) | (b3 << 8) | b4
        end
        for index = 17, 64 do
            local x, y = words[index - 15], words[index - 2]
            local s0 = rotr(x, 7) ~ rotr(x, 18) ~ (x >> 3)
            local s1 = rotr(y, 17) ~ rotr(y, 19) ~ (y >> 10)
            words[index] = (words[index - 16] + s0 + words[index - 7] + s1) & U32
        end
        local a, b, c, d = state[1], state[2], state[3], state[4]
        local e, f, g, h = state[5], state[6], state[7], state[8]
        for index = 1, 64 do
            local sigma1 = rotr(e, 6) ~ rotr(e, 11) ~ rotr(e, 25)
            local choose = ((e & f) ~ ((~e) & g)) & U32
            local temp1 = (h + sigma1 + choose + SHA256_K[index] + words[index]) & U32
            local sigma0 = rotr(a, 2) ~ rotr(a, 13) ~ rotr(a, 22)
            local majority = ((a & b) ~ (a & c) ~ (b & c)) & U32
            local temp2 = (sigma0 + majority) & U32
            h, g, f, e = g, f, e, (d + temp1) & U32
            d, c, b, a = c, b, a, (temp1 + temp2) & U32
        end
        state[1] = (state[1] + a) & U32
        state[2] = (state[2] + b) & U32
        state[3] = (state[3] + c) & U32
        state[4] = (state[4] + d) & U32
        state[5] = (state[5] + e) & U32
        state[6] = (state[6] + f) & U32
        state[7] = (state[7] + g) & U32
        state[8] = (state[8] + h) & U32
    end

    local digest = {}
    function digest:update(bytes)
        total_bytes = total_bytes + #bytes
        buffer = buffer .. bytes
        local complete = #buffer - (#buffer % 64)
        for offset = 1, complete, 64 do process(buffer:sub(offset, offset + 63)) end
        buffer = buffer:sub(complete + 1)
    end
    function digest:finish()
        local bit_length = total_bytes * 8
        local padding_bytes = (56 - ((total_bytes + 1) % 64)) % 64
        local function be32(value)
            return string.char((value >> 24) & 0xff, (value >> 16) & 0xff,
                               (value >> 8) & 0xff, value & 0xff)
        end
        self:update(string.char(0x80) .. string.rep("\0", padding_bytes) ..
                    be32(0) .. be32(bit_length))
        local output = {}
        for index = 1, 8 do output[index] = string.format("%08x", state[index]) end
        return table.concat(output)
    end
    return digest
end

local function valid_source(path)
    if type(path) ~= "string" or #path < 7 or #path > 512 or
       path:sub(1, 6) ~= "/nand/" or path:sub(-1) == "/" or
       path:find("//", 1, true) then return false end
    for index = 1, #path do
        local byte = path:byte(index)
        if byte < 0x20 or byte > 0x7e or byte == 0x5c or byte == 0x3a then return false end
    end
    for part in path:gmatch("[^/]+") do
        if #part > 255 or part == "." or part == ".." or
           part:sub(-1) == "." or part:sub(-1) == " " then return false end
    end
    return true
end

local function valid_nonce(nonce)
    return type(nonce) == "string" and #nonce == 12 and
        nonce:match("^[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]$") ~= nil
end

local function artifacts(nonce)
    local prefix = "/nand/inbox/owned-backup-" .. nonce
    local output = prefix .. ".bin"
    local report = prefix .. ".report"
    return {
        output = output,
        report = report,
        output_pending = "schema=1\nversion=1\nnonce=" .. nonce .. "\nrole=output\nstate=PENDING\n",
        report_pending = "schema=1\nversion=1\nnonce=" .. nonce .. "\nrole=report\nstate=PENDING\n",
        report_started = "schema=1\nversion=1\nnonce=" .. nonce .. "\nrole=report\nstate=STARTED\n",
    }
end

function M.slot_artifacts(nonce)
    if not valid_nonce(nonce) then return nil, "invalid_options" end
    return artifacts(nonce)
end

local function valid_options(options)
    if type(options) ~= "table" then return false end
    for key in next, options do if key ~= "source" and key ~= "nonce" then return false end end
    local source, nonce = rawget(options, "source"), rawget(options, "nonce")
    if not valid_source(source) or not valid_nonce(nonce) then return false end
    local paths = artifacts(nonce)
    return source ~= paths.output and source ~= paths.report
end

local function close_handle(handle)
    if handle == nil then return true end
    local ok, result = pcall(function() return handle:close() end)
    return ok and result ~= nil and result ~= false
end

local function finite_number(value)
    return type(value) == "number" and value == value and
        value ~= math.huge and value ~= -math.huge
end

local function member(value, key)
    local ok, result = pcall(function() return value[key] end)
    if not ok then return nil end
    return result
end

local function capture_stat(storage, path)
    local stat = member(storage, "stat")
    if type(stat) ~= "function" then return nil end
    local ok, info = pcall(function() return stat(path) end)
    if not ok or type(info) ~= "table" then return nil end
    local kind, size = rawget(info, "type"), rawget(info, "size")
    if kind ~= "file" or not finite_number(size) or size < 0 or size % 1 ~= 0 then return nil end
    return size
end

local function timed_stat(storage, path, check_time)
    local within, time_error = check_time()
    if not within then return nil, time_error end
    local size = capture_stat(storage, path)
    within, time_error = check_time()
    if not within then return nil, time_error end
    return size
end

local function write_exact(path, body, mode, io_api, phase, check_time)
    local within, time_error = check_time()
    if not within then return false, time_error end
    local open_ok, handle = pcall(function() return io_api.open(path, mode) end)
    if not open_ok or not handle then return false, phase .. "_open_failed" end
    within, time_error = check_time()
    if not within then
        close_handle(handle)
        return false, time_error
    end
    local write_ok, result = pcall(function() return handle:write(body) end)
    local failure = (not write_ok or result == nil or result == false) and (phase .. "_write_failed") or nil
    if not failure then
        within, time_error = check_time()
        if not within then failure = time_error end
    end
    if not failure then
        local flush_method = member(handle, "flush")
        if type(flush_method) ~= "function" then
            failure = phase .. "_flush_unavailable"
        else
            within, time_error = check_time()
            if not within then
                failure = time_error
            else
                local flush_ok, flushed = pcall(function() return flush_method(handle) end)
                if not flush_ok or flushed == nil or flushed == false then
                    failure = phase .. "_flush_failed"
                else
                    within, time_error = check_time()
                    if not within then failure = time_error end
                end
            end
        end
    end
    local closed = close_handle(handle)
    if not closed then failure = failure or (phase .. "_close_failed") end
    within, time_error = check_time()
    if not within then failure = failure or time_error end
    return failure == nil, failure
end

local function verify_slot(storage, io_api, path, expected, check_time)
    local within, time_error = check_time()
    if not within then return false, time_error end
    local size = capture_stat(storage, path)
    within, time_error = check_time()
    if not within then return false, time_error end
    if size ~= #expected then return false, "slot_not_owned" end
    local open_ok, handle = pcall(function() return io_api.open(path, "rb") end)
    if not open_ok or not handle then return false, "slot_read_open_failed" end
    within, time_error = check_time()
    if not within then
        close_handle(handle)
        return false, time_error
    end
    local read_ok, bytes, read_error = pcall(function() return handle:read(#expected + 1) end)
    local matches = read_ok and type(bytes) == "string" and read_error == nil and bytes == expected
    local closed = close_handle(handle)
    if not closed then return false, "slot_close_failed" end
    within, time_error = check_time()
    if not within then return false, time_error end
    if not matches then return false, "slot_not_owned" end
    return true
end

function M.export(options)
    if not valid_options(options) then return nil, "invalid_options" end
    local nonce = rawget(options, "nonce")
    if attempted_nonces[nonce] then return nil, "nonce_already_attempted" end
    local paths = artifacts(nonce)
    local source_path = rawget(options, "source")

    local require_ok, storage = pcall(require, "storage")
    if not require_ok or type(storage) ~= "table" or type(member(storage, "stat")) ~= "function" then
        return nil, "storage_api_unavailable"
    end
    if type(io) ~= "table" or type(member(io, "open")) ~= "function" then return nil, "io_unavailable" end
    local io_api = io
    local clock_ok, system = pcall(require, "system")
    if not clock_ok or type(system) ~= "table" or type(member(system, "millis")) ~= "function" then
        return nil, "clock_unavailable"
    end
    local millis = member(system, "millis")
    local start_ok, start_ms = pcall(millis)
    if not start_ok or not finite_number(start_ms) then return nil, "clock_failed" end
    local last_ms = start_ms
    local function check_time()
        local ok, now = pcall(millis)
        if not ok or not finite_number(now) or now < last_ms then return false, "clock_failed" end
        last_ms = now
        if now - start_ms >= MAX_EXPORT_MS then return false, "time_budget_exceeded" end
        return true
    end

    local output_ok, slot_error = verify_slot(storage, io_api, paths.output, paths.output_pending, check_time)
    if not output_ok then return nil, slot_error end
    local report_ok
    report_ok, slot_error = verify_slot(storage, io_api, paths.report, paths.report_pending, check_time)
    if not report_ok then return nil, slot_error end

    -- Reject an unknown target state before inspecting or opening the source.
    local source_size, stat_error = timed_stat(storage, source_path, check_time)
    if stat_error then return nil, stat_error end
    if source_size == nil then return nil, "source_stat_failed" end
    if source_size > MAX_SOURCE_BYTES then return nil, "source_over_limit" end
    local within, time_error = check_time()
    if not within then return nil, time_error end

    -- Recheck both roles immediately before replacing the report marker.
    output_ok, slot_error = verify_slot(storage, io_api, paths.output, paths.output_pending, check_time)
    if not output_ok then return nil, slot_error end
    report_ok, slot_error = verify_slot(storage, io_api, paths.report, paths.report_pending, check_time)
    if not report_ok then return nil, slot_error end
    -- Consume the nonce before the first destructive open. Even if a failed
    -- wb leaves the original bytes visible, this loaded module will not retry.
    attempted_nonces[nonce] = true
    local started_ok, started_error = write_exact(paths.report, paths.report_started, "wb", io_api, "report_start", check_time)
    if not started_ok then return nil, started_error end
    report_ok, slot_error = verify_slot(storage, io_api, paths.report, paths.report_started, check_time)
    if not report_ok then return nil, slot_error end

    local source_open_ok, source = pcall(function() return io_api.open(source_path, "rb") end)
    if not source_open_ok or not source then return nil, "source_open_failed" end
    within, time_error = check_time()
    if not within then
        close_handle(source)
        return nil, time_error
    end
    local current_source_size
    current_source_size, stat_error = timed_stat(storage, source_path, check_time)
    if stat_error then
        close_handle(source)
        return nil, stat_error
    end
    if current_source_size ~= source_size then
        close_handle(source)
        return nil, "source_changed"
    end

    -- This final marker read narrows, but cannot close, the stat/open race.
    output_ok, slot_error = verify_slot(storage, io_api, paths.output, paths.output_pending, check_time)
    if not output_ok then
        close_handle(source)
        return nil, slot_error
    end
    local output_open_ok, output = pcall(function() return io_api.open(paths.output, "wb") end)
    if not output_open_ok or not output then
        close_handle(source)
        return nil, "output_open_failed"
    end

    local digest = sha256_new()
    local copied, failure = 0, nil
    while copied < source_size do
        within, time_error = check_time()
        if not within then failure = time_error; break end
        local request = math.min(READ_CHUNK_BYTES, source_size - copied)
        local read_ok, chunk, read_error = pcall(function() return source:read(request) end)
        if not read_ok or type(chunk) ~= "string" or read_error ~= nil then
            failure = "source_read_failed"
            break
        end
        within, time_error = check_time()
        if not within then failure = time_error; break end
        if #chunk ~= request then
            failure = "source_size_changed"
            break
        end
        local write_ok, written = pcall(function() return output:write(chunk) end)
        if not write_ok or written == nil or written == false then
            failure = "output_write_failed"
            break
        end
        within, time_error = check_time()
        if not within then failure = time_error; break end
        digest:update(chunk)
        copied = copied + #chunk
    end
    if not failure then
        within, time_error = check_time()
        if not within then failure = time_error end
    end
    if not failure then
        local read_ok, extra, read_error = pcall(function() return source:read(1) end)
        if not read_ok or extra ~= nil or read_error ~= nil then failure = "source_size_changed" end
        if not failure then
            within, time_error = check_time()
            if not within then failure = time_error end
        end
    end
    if not failure then
        local flush_member_ok, flush_method = pcall(function() return output.flush end)
        if not flush_member_ok or type(flush_method) ~= "function" then
            failure = "flush_unavailable"
        else
            within, time_error = check_time()
            if not within then failure = time_error end
            local flush_ok, flushed = false, nil
            if not failure then flush_ok, flushed = pcall(function() return flush_method(output) end) end
            if not failure and (not flush_ok or flushed == nil or flushed == false) then failure = "flush_failed" end
            if not failure then
                within, time_error = check_time()
                if not within then failure = time_error end
            end
        end
    end
    local output_closed, source_closed = close_handle(output), close_handle(source)
    if not output_closed or not source_closed then failure = failure or "close_failed" end
    if not failure then
        within, time_error = check_time()
        if not within then failure = time_error end
    end
    if failure then return nil, failure end
    if copied ~= source_size then return nil, "source_size_changed" end

    local output_size
    output_size, stat_error = timed_stat(storage, paths.output, check_time)
    if stat_error then return nil, stat_error end
    if output_size ~= copied then return nil, "output_size_unverified" end

    -- Completion is written only after the report still exactly matches STARTED.
    report_ok, slot_error = verify_slot(storage, io_api, paths.report, paths.report_started, check_time)
    if not report_ok then return nil, slot_error end
    within, time_error = check_time()
    if not within then return nil, time_error end
    local sha256 = digest:finish()
    local completed = "schema=1\nversion=1\nnonce=" .. rawget(options, "nonce") ..
        "\nrole=report\nstate=COMPLETED\nsource_bytes=" .. tostring(source_size) ..
        "\noutput_bytes=" .. tostring(copied) .. "\nsha256=" .. sha256 .. "\n"
    local complete_ok, complete_error = write_exact(paths.report, completed, "wb", io_api, "report_complete", check_time)
    if not complete_ok then return nil, complete_error end
    report_ok, slot_error = verify_slot(storage, io_api, paths.report, completed, check_time)
    if not report_ok then return nil, "report_complete_unverified" end
    return {
        schema = 1,
        nonce = rawget(options, "nonce"),
        source_bytes = source_size,
        output_bytes = copied,
        sha256 = sha256,
    }
end

return M
