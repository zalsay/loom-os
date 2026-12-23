-- Read-only bounded source copy for a user-selected regular file.
-- The caller must supply fresh ASCII output/report paths and an outer timeout.

local M = {}

local MAX_SOURCE_BYTES = 128 * 1024
local READ_CHUNK_BYTES = 256
local MAX_EXPORT_MS = 30000
local U32 = 0xffffffff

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
            local x = words[index - 15]
            local y = words[index - 2]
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
        for offset = 1, complete, 64 do
            process(buffer:sub(offset, offset + 63))
        end
        buffer = buffer:sub(complete + 1)
    end

    function digest:finish()
        local bit_length = total_bytes * 8
        -- Export size is capped at 128 KiB, so its bit length always fits
        -- in the low 32 bits. Avoid a 2^32 literal: target Lua builds may
        -- use 32-bit integers, where that literal can wrap to zero.
        local high = 0
        local low = bit_length
        local padding_bytes = (56 - ((total_bytes + 1) % 64)) % 64
        local function be32(value)
            return string.char(
                (value >> 24) & 0xff,
                (value >> 16) & 0xff,
                (value >> 8) & 0xff,
                value & 0xff)
        end
        self:update(string.char(0x80) .. string.rep("\0", padding_bytes) ..
                    be32(high) .. be32(low))
        local output = {}
        for index = 1, 8 do
            output[index] = string.format("%08x", state[index])
        end
        return table.concat(output)
    end

    return digest
end

local function valid_source_path(path)
    if type(path) ~= "string" or #path < 7 or #path > 512 or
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
       #path > #prefix + 128 or path:sub(1, #prefix) ~= prefix then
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

local function path_exists(storage_api, path)
    local exists_ok, exists = pcall(storage_api.exists, path)
    if not exists_ok or type(exists) ~= "boolean" then return nil end
    if exists then return true end

    -- exists is boolean-only; stat exposes the ENOENT detail needed to
    -- distinguish an absent path from permission or I/O failures.
    local stat_ok, info, _, detail = pcall(storage_api.stat, path)
    if not stat_ok then return nil end
    if type(info) == "table" then return true end
    if info == nil and type(detail) == "table" and detail.code == "ENOENT" then
        return false
    end
    return nil
end

local function close_handle(handle)
    if not handle then return true end
    local ok, result = pcall(handle.close, handle)
    return ok and result ~= nil
end

function M.export(options)
    if type(options) ~= "table" or
       not valid_source_path(options.source) or
       not valid_inbox_path(options.output) or
       not valid_inbox_path(options.report) or
       options.source == options.output or
       options.source == options.report or
       options.output == options.report then
        return nil, "invalid_or_duplicate_path"
    end
    local require_ok, storage_api = pcall(require, "storage")
    if not require_ok or type(storage_api) ~= "table" or
       type(storage_api.stat) ~= "function" or
       type(storage_api.exists) ~= "function" then
        return nil, "storage_api_unavailable"
    end
    if type(io) ~= "table" or type(io.open) ~= "function" then
        return nil, "required_file_api_unavailable"
    end

    local system_ok, system_api = pcall(require, "system")
    if not system_ok or type(system_api) ~= "table" or
       type(system_api.millis) ~= "function" then
        return nil, "monotonic_clock_unavailable"
    end
    local start_ok, started_ms = pcall(system_api.millis)
    if not start_ok or type(started_ms) ~= "number" then
        return nil, "monotonic_clock_unavailable"
    end
    local function time_remaining()
        local now_ok, now_ms = pcall(system_api.millis)
        if not now_ok or type(now_ms) ~= "number" then
            return false, "monotonic_clock_failed"
        end
        if now_ms - started_ms >= MAX_EXPORT_MS then
            return false, "time_budget_exceeded"
        end
        return true
    end

    local stat_ok, info = pcall(storage_api.stat, options.source)
    if not stat_ok or type(info) ~= "table" or info.type ~= "file" then
        return nil, "source_is_not_regular_file"
    end
    local source_size = info.size
    if type(source_size) ~= "number" or source_size < 0 or
       source_size > MAX_SOURCE_BYTES or source_size % 1 ~= 0 then
        return nil, "source_size_invalid_or_over_limit"
    end
    local output_exists = path_exists(storage_api, options.output)
    local report_exists = path_exists(storage_api, options.report)
    if output_exists == nil or report_exists == nil then
        return nil, "destination_check_failed"
    end
    if output_exists or report_exists then
        return nil, "destination_already_exists"
    end
    local within_budget, time_err = time_remaining()
    if not within_budget then return nil, time_err end

    local source_ok, source = pcall(io.open, options.source, "rb")
    if not source_ok or not source then return nil, "source_open_failed" end
    within_budget, time_err = time_remaining()
    if not within_budget then
        close_handle(source)
        return nil, time_err
    end
    output_exists = path_exists(storage_api, options.output)
    report_exists = path_exists(storage_api, options.report)
    if output_exists == nil or report_exists == nil then
        close_handle(source)
        return nil, "destination_check_failed"
    end
    if output_exists or report_exists then
        close_handle(source)
        return nil, "destination_already_exists"
    end
    local output_ok, output = pcall(io.open, options.output, "wb")
    if not output_ok or not output then
        close_handle(source)
        return nil, "output_open_failed"
    end

    local digest = sha256_new()
    local bytes_copied = 0
    local failure
    while bytes_copied < source_size do
        within_budget, time_err = time_remaining()
        if not within_budget then
            failure = time_err
            break
        end
        local request_bytes = math.min(READ_CHUNK_BYTES, source_size - bytes_copied)
        local read_ok, chunk = pcall(source.read, source, request_bytes)
        if not read_ok or type(chunk) ~= "string" then
            failure = "source_read_failed"
            break
        end
        if #chunk == 0 or #chunk > request_bytes then
            failure = "source_size_changed_or_read_failed"
            break
        end
        local write_ok, write_result = pcall(output.write, output, chunk)
        if not write_ok or write_result == nil then
            failure = "output_write_failed"
            break
        end
        digest:update(chunk)
        bytes_copied = bytes_copied + #chunk
    end

    if not failure then
        within_budget, time_err = time_remaining()
        if not within_budget then failure = time_err end
    end
    if not failure then
        local read_ok, extra, read_err = pcall(source.read, source, 1)
        if not read_ok or read_err ~= nil or (extra ~= nil and extra ~= "") then
            failure = "source_size_changed_or_read_failed"
        end
    end
    if not failure then
        local flush = output.flush
        if type(flush) == "function" then
            local flush_ok, flush_result = pcall(flush, output)
            if not flush_ok or flush_result == nil then failure = "output_flush_failed" end
        end
    end

    local output_closed = close_handle(output)
    local source_closed = close_handle(source)
    if not output_closed or not source_closed then
        failure = failure or "file_close_failed"
    end
    if failure then return nil, failure end

    local report_exists_now = path_exists(storage_api, options.report)
    if report_exists_now == nil then return nil, "destination_check_failed" end
    if report_exists_now then return nil, "report_already_exists" end
    within_budget, time_err = time_remaining()
    if not within_budget then return nil, time_err end
    local source_sha256 = digest:finish()
    local report_body = "schema=1\nsource_bytes=" .. tostring(source_size) ..
        "\noutput_bytes=" .. tostring(bytes_copied) ..
        "\nsource_sha256=" .. source_sha256 .. "\n"
    local report_ok, report = pcall(io.open, options.report, "wb")
    if not report_ok or not report then return nil, "report_open_failed" end
    local write_ok, write_result = pcall(report.write, report, report_body)
    local report_closed = close_handle(report)
    if not write_ok or write_result == nil then return nil, "report_write_failed" end
    if not report_closed then return nil, "report_close_failed" end

    return {
        source_bytes = source_size,
        output_bytes = bytes_copied,
        source_sha256 = source_sha256,
    }
end

return M
