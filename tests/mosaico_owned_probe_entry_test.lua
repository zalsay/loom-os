-- Offline mock contract test for a generated nonce-owned probe entry.
-- Usage: lua tests/mosaico_owned_probe_entry_test.lua <generated-entry.lua>

local entry_path = assert(arg and arg[1], "generated entry path required")
local entry_file = assert(io.open(entry_path, "rb"))
local entry_source = entry_file:read("*a")
entry_file:close()

local NONCE = "a701c402a092"
local RESULT_PATH = "/nand/inbox/s_" .. NONCE .. "-result.json"
local BINDING_PATH = "/nand/inbox/s_" .. NONCE .. "-binding.json"
local SOURCE_PATH = "/nand/private/PRIVATE_CANARY.lua"
local SOURCE_EXPORT = "/nand/inbox/b_2679edd93d70-source-export.bin"
local SOURCE_REPORT = "/nand/inbox/b_2679edd93d70-source-export.report"
local MISSING_PATH = "/nand/inbox/s_" .. NONCE .. "-missing"
local PENDING = '{"nonce":"' .. NONCE .. '","schema":1,"state":"PENDING"}\n'
local STARTED = '{"nonce":"' .. NONCE .. '","schema":1,"state":"STARTED"}\n'

local function quote(value)
    value = value:gsub("\\", "\\\\"):gsub('"', '\\"')
    value = value:gsub("\b", "\\b"):gsub("\f", "\\f")
    value = value:gsub("\n", "\\n"):gsub("\r", "\\r"):gsub("\t", "\\t")
    return '"' .. value .. '"'
end

local function json_encode(value)
    local function encode(item)
        local kind = type(item)
        if kind == "string" then return quote(item) end
        if kind == "boolean" or kind == "number" then return tostring(item) end
        if kind ~= "table" then error("unsupported JSON value") end
        local keys = {}
        for key in pairs(item) do keys[#keys + 1] = key end
        table.sort(keys)
        local parts = {}
        for _, key in ipairs(keys) do
            parts[#parts + 1] = quote(key) .. ":" .. encode(item[key])
        end
        return "{" .. table.concat(parts, ",") .. "}"
    end
    return encode(value)
end

local function new_context(settings)
    settings = settings or {}
    local context = {
        settings = settings,
        result = settings.initial_result or PENDING,
        outputs = {},
        events = {},
        reads = {},
        result_reads = 0,
        writes = {},
        stats = {},
        exists = {},
        required = {},
        binding = settings.binding or { schema = 1, source = SOURCE_PATH },
        final_write_count = 0,
    }

    context.storage = {
        read_file = function(path)
            context.events[#context.events + 1] = "read:" .. path
            context.reads[#context.reads + 1] = path
            if path == RESULT_PATH then
                context.result_reads = context.result_reads + 1
                local call = context.result_reads
                -- Result reads are the 1st initial, 2nd STARTED readback, 3rd
                -- pre-final ownership check, and 4th final readback.
                if settings.initial_result_read == "throw" and call == 1 then
                    error("PRIVATE_CANARY result read " .. SOURCE_PATH)
                elseif settings.initial_result_read == "missing" and call == 1 then
                    return nil, "not found"
                elseif settings.initial_result_read == "unexpected" and call == 1 then
                    return "FOREIGN_RESULT"
                end
                if settings.started_readback == "throw" and call == 2 then
                    error("PRIVATE_CANARY STARTED readback " .. SOURCE_PATH)
                elseif settings.started_readback == "missing" and call == 2 then
                    return nil, "not found"
                end
                if settings.started_readback == "mismatch" and call == 2 then return "FOREIGN_STARTED" end
                if settings.final_owner_readback == "throw" and call == 3 then
                    error("PRIVATE_CANARY owner readback " .. SOURCE_PATH)
                elseif settings.final_owner_readback == "missing" and call == 3 then
                    return nil, "not found"
                end
                if settings.final_owner_changed and call == 3 then return "FOREIGN_OWNER" end
                if settings.final_readback == "throw" and call >= 4 then
                    error("PRIVATE_CANARY final readback " .. SOURCE_PATH)
                elseif settings.final_readback == "missing" and call >= 4 then
                    return nil, "not found"
                end
                if settings.final_readback == "mismatch" and call >= 4 then return "FOREIGN_FINAL" end
                return context.result
            end
            if path == BINDING_PATH then
                if settings.binding_read == "throw" then
                    error("PRIVATE_CANARY binding read " .. SOURCE_PATH)
                elseif settings.binding_read == "missing" then
                    return nil, "not found"
                end
                return settings.binding_text or "binding-json"
            end
            error("PRIVATE_CANARY unexpected read path " .. tostring(path))
        end,
        write_file = function(path, contents)
            context.events[#context.events + 1] = "write:" .. path
            context.writes[#context.writes + 1] = { path = path, contents = contents }
            if path ~= RESULT_PATH then error("PRIVATE_CANARY unexpected write path " .. tostring(path)) end
            if contents == STARTED then
                if settings.started_write == "throw" then
                    context.result = contents
                    error("PRIVATE_CANARY started write " .. SOURCE_PATH)
                elseif settings.started_write == "false" then
                    context.result = contents
                    return false
                elseif settings.started_write == "nil" then
                    context.result = contents
                    return nil
                end
                context.result = contents
                return true
            end
            context.final_write_count = context.final_write_count + 1
            if settings.final_write == "throw" then
                context.result = contents
                error("PRIVATE_CANARY final write " .. SOURCE_PATH)
            elseif settings.final_write == "false" then
                context.result = contents
                return false
            elseif settings.final_write == "nil" then
                context.result = contents
                return nil
            end
            context.result = contents
            return true
        end,
        stat = function(path)
            context.events[#context.events + 1] = "stat:" .. path
            context.stats[#context.stats + 1] = path
            if path == SOURCE_PATH then
                if settings.source_stat == "throw" then
                    error("PRIVATE_CANARY source stat " .. SOURCE_PATH)
                end
                return { type = "file", size = 37 }
            end
            if path == SOURCE_EXPORT or path == SOURCE_REPORT or path == MISSING_PATH then
                local mode = settings.stat_mode or "enoent"
                if mode == "throw" then error("PRIVATE_CANARY stat exception " .. SOURCE_PATH) end
                if mode == "legacy2" then return nil, "not found" end
                if mode == "malformed" then return nil, "not found", { code = "EPERM", path = SOURCE_PATH } end
                if mode == "permission" then return nil, "denied", { code = "EACCES", path = SOURCE_PATH } end
                if mode == "ioerror" then return nil, "failed", { code = "EIO", path = SOURCE_PATH } end
                return nil, "not found", { code = "ENOENT", path = SOURCE_PATH }
            end
            error("PRIVATE_CANARY unexpected stat path " .. tostring(path))
        end,
        exists = function(path)
            context.events[#context.events + 1] = "exists:" .. path
            context.exists[#context.exists + 1] = path
            if path == SOURCE_EXPORT or path == SOURCE_REPORT or path == MISSING_PATH then return false end
            error("PRIVATE_CANARY unexpected exists path " .. tostring(path))
        end,
    }
    context.json = {
        decode = function(text)
            if text ~= "binding-json" then error("PRIVATE_CANARY invalid JSON " .. SOURCE_PATH) end
            if settings.decode == "throw" then error("PRIVATE_CANARY decoder " .. SOURCE_PATH) end
            return context.binding
        end,
        encode = function(value)
            if settings.encode == "throw" then error("PRIVATE_CANARY encoder " .. SOURCE_PATH) end
            if settings.oversize_completed and type(value) == "table" and value.state == "COMPLETED" then
                return string.rep("X", 8193)
            end
            return json_encode(value)
        end,
    }
    if settings.missing_read_file then context.storage.read_file = nil end
    if settings.missing_write_file then context.storage.write_file = nil end
    context.system = { millis = function() error("PRIVATE_CANARY clock access") end }
    return context
end

local function execute(context)
    local env = {
        _G = false,
        arg = {},
        error = error,
        ipairs = ipairs,
        load = load,
        math = math,
        next = next,
        pairs = pairs,
        pcall = pcall,
        print = function(line) context.outputs[#context.outputs + 1] = line end,
        rawget = rawget,
        require = function(name)
            context.required[#context.required + 1] = name
            if name == "storage" then
                if context.settings.require_storage == "throw" then error("PRIVATE_CANARY storage require") end
                return context.storage
            end
            if name == "json" then
                if context.settings.require_json == "throw" then error("PRIVATE_CANARY json require") end
                return context.json
            end
            if name == "system" then return context.system end
            error("PRIVATE_CANARY unexpected module " .. tostring(name))
        end,
        string = string,
        table = table,
        tostring = tostring,
        type = type,
        io = nil,
    }
    env._G = env
    local chunk, load_error = load(entry_source, "@generated-owned-probe.lua", "t", env)
    assert(chunk, load_error)
    chunk()
end

local function assert_no_sensitive_output(context)
    for _, output in ipairs(context.outputs) do
        assert(#output <= 128, "stdout marker exceeded the fixed bound")
        assert(not output:find("PRIVATE_CANARY", 1, true), "private data leaked to stdout")
        assert(not output:find(SOURCE_PATH, 1, true), "binding path leaked to stdout")
        assert(not output:find("4323d2f2cd46", 1, true), "old nonce leaked to stdout")
        assert(not output:find("loom_diag_", 1, true), "old app path leaked to stdout")
    end
    for _, write in ipairs(context.writes) do
        assert(write.path == RESULT_PATH, "write escaped owned result slot")
        assert(#write.contents <= 8192, "result exceeded 8 KiB")
        assert(not write.contents:find("PRIVATE_CANARY", 1, true), "private data leaked to result")
        assert(not write.contents:find(SOURCE_PATH, 1, true), "binding path leaked to result")
        assert(not write.contents:find("4323d2f2cd46", 1, true), "old nonce leaked to result")
    end
    for _, path in ipairs(context.reads) do
        assert(path == RESULT_PATH or path == BINDING_PATH, "read escaped owned files")
    end
    for _, path in ipairs(context.exists) do
        assert(path == SOURCE_EXPORT or path == SOURCE_REPORT or path == MISSING_PATH)
    end
    for _, path in ipairs(context.stats) do
        assert(path == SOURCE_PATH or path == SOURCE_EXPORT or path == SOURCE_REPORT or path == MISSING_PATH)
    end
    for _, name in ipairs(context.required) do
        assert(name == "storage" or name == "json" or name == "system")
    end
end

local function run(settings)
    local context = new_context(settings)
    execute(context)
    assert_no_sensitive_output(context)
    return context
end

local function has(text, needle)
    return text and text:find(needle, 1, true) ~= nil
end

-- Exact sentinel ownership progresses through the three durable states.
local completed = run()
assert(completed.result:find('"state":"COMPLETED"', 1, true))
assert(completed.result:find('"state":"inspected"', 1, true))
assert(completed.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_FINAL_VERIFIED")
assert(completed.writes[1].contents == STARTED)
assert(completed.writes[2].contents == completed.result)
assert(completed.events[1] == "read:" .. RESULT_PATH)
assert(completed.events[2] == "write:" .. RESULT_PATH)
assert(completed.events[3] == "read:" .. RESULT_PATH)
assert(completed.events[4] == "read:" .. BINDING_PATH)
assert(completed.events[#completed.events - 2] == "read:" .. RESULT_PATH)
assert(completed.events[#completed.events - 1] == "write:" .. RESULT_PATH)
assert(completed.events[#completed.events] == "read:" .. RESULT_PATH)

-- Missing APIs or a failed require stop before any slot read, inspection, or write.
for _, settings in ipairs({
    { missing_read_file = true },
    { missing_write_file = true },
    { require_storage = "throw" },
    { require_json = "throw" },
}) do
    local unavailable = run(settings)
    assert(unavailable.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_API_UNAVAILABLE")
    assert(#unavailable.reads == 0 and #unavailable.writes == 0 and #unavailable.stats == 0)
end

-- A sequential replay sees the completed bytes, never reads the binding again.
execute(completed)
assert(completed.outputs[#completed.outputs] == "LOOM_SLOT_" .. NONCE .. "_PENDING_NOT_OWNED")
assert(#completed.writes == 2)
assert_no_sensitive_output(completed)

for _, initial in ipairs({ "unexpected", "missing", "throw" }) do
    local stopped = run({ initial_result_read = initial })
    assert(#stopped.writes == 0 and #stopped.stats == 0 and #stopped.reads == 1)
    assert(stopped.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_PENDING_NOT_OWNED")
end

-- A write may change storage and still fail its strict return contract.
for _, mode in ipairs({ "false", "nil", "throw" }) do
    local stopped = run({ started_write = mode })
    assert(#stopped.writes == 1 and stopped.writes[1].contents == STARTED)
    assert(stopped.result == STARTED, "mock preserves a STARTED side effect despite a failed strict return")
    assert(#stopped.stats == 0 and #stopped.reads == 2)
    assert(stopped.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_STARTED_GATE_FAILED")
end

local start_mismatch = run({ started_readback = "mismatch" })
assert(#start_mismatch.writes == 1 and #start_mismatch.stats == 0)
assert(#start_mismatch.reads == 2)
assert(start_mismatch.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_STARTED_GATE_FAILED")
for _, mode in ipairs({ "throw", "missing" }) do
    local unreadable = run({ started_readback = mode })
    assert(#unreadable.writes == 1 and #unreadable.stats == 0 and #unreadable.reads == 2)
    assert(unreadable.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_STARTED_GATE_FAILED")
end

-- Binding failures are fixed-code final results, with no source metadata call.
for _, mode in ipairs({ "missing", "throw" }) do
    local invalid = run({ binding_read = mode })
    assert(invalid.result:find('"state":"ERROR"', 1, true))
    assert(invalid.result:find('"code":"binding_unavailable"', 1, true))
    assert(#invalid.stats == 0)
end
for _, binding in ipairs({
    { schema = 2, source = SOURCE_PATH },
    { schema = 1, source = "../PRIVATE_CANARY.lua" },
    { schema = 1, source = SOURCE_PATH, extra = "PRIVATE_CANARY" },
}) do
    local invalid = run({ binding = binding })
    assert(invalid.result:find('"state":"ERROR"', 1, true))
    assert(invalid.result:find('"code":"binding_rejected"', 1, true))
    assert(#invalid.stats == 0)
end

-- Unknown and permission outcomes stay unknown/denied, never become "missing".
local legacy = run({ stat_mode = "legacy2" })
assert(legacy.result:find('"residual_output":{"exists":false,"exists_known":false,"size":0,"size_capped":false,"size_known":false,"state":"unknown"}', 1, true))
assert(legacy.result:find('"state":"unknown"', 1, true))
assert(not legacy.result:find('"state":"absent"', 1, true))
assert(not legacy.result:find('"state":"missing"', 1, true))

local malformed = run({ stat_mode = "malformed" })
assert(malformed.result:find('"detail_code":"other"', 1, true))
assert(malformed.result:find('"state":"unknown"', 1, true))
assert(not malformed.result:find('"state":"missing"', 1, true))

local permission = run({ stat_mode = "permission" })
assert(permission.result:find('"detail_code":"EACCES"', 1, true))
assert(permission.result:find('"state":"denied"', 1, true))
assert(not permission.result:find('"state":"missing"', 1, true))
local stat_exception = run({ stat_mode = "throw" })
assert(stat_exception.result:find('"state":"exception"', 1, true))
assert(not stat_exception.result:find('"state":"missing"', 1, true))
assert(not stat_exception.result:find("PRIVATE_CANARY", 1, true))

-- Owner loss after inspection prevents the final write.
local owner_changed = run({ final_owner_changed = true })
assert(#owner_changed.writes == 1 and #owner_changed.stats > 0)
assert(owner_changed.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_OWNER_CHANGED")
for _, mode in ipairs({ "throw", "missing" }) do
    local owner_unreadable = run({ final_owner_readback = mode })
    assert(#owner_unreadable.writes == 1 and #owner_unreadable.stats > 0)
    assert(owner_unreadable.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_OWNER_CHANGED")
end

-- Final write is accepted only after strict true plus byte-identical readback.
for _, mode in ipairs({ "false", "nil", "throw" }) do
    local uncertain = run({ final_write = mode })
    assert(#uncertain.writes == 2)
    assert(uncertain.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_FINAL_UNKNOWN")
end
local final_mismatch = run({ final_readback = "mismatch" })
assert(#final_mismatch.writes == 2)
assert(final_mismatch.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_FINAL_UNKNOWN")
for _, mode in ipairs({ "throw", "missing" }) do
    local unreadable = run({ final_readback = mode })
    assert(#unreadable.writes == 2)
    assert(unreadable.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_FINAL_UNKNOWN")
end

-- Oversized encoded output is replaced by a bounded fixed error report.
local oversized = run({ oversize_completed = true })
assert(oversized.result:find('"code":"result_too_large"', 1, true))
assert(oversized.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_FINAL_VERIFIED")
for _, write in ipairs(oversized.writes) do assert(#write.contents <= 8192) end

-- If both success and fallback encoding fail, leave only the STARTED side effect.
local encode_failure = run({ encode = "throw" })
assert(#encode_failure.writes == 1 and encode_failure.writes[1].contents == STARTED)
assert(encode_failure.outputs[1] == "LOOM_SLOT_" .. NONCE .. "_FINAL_ENCODE_FAILED")

-- Exceptions and arbitrary storage metadata are never copied into reports.
local private_error = run({ source_stat = "throw" })
assert(private_error.result:find('"state":"partial"', 1, true))
assert(not private_error.result:find("PRIVATE_CANARY", 1, true))
assert(not private_error.result:find(SOURCE_PATH, 1, true))

print("PASS Mosaico owned-probe entry offline contract")
