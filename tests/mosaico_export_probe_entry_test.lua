-- Host-only mock contract test for a generated diagnose.lua entry.
-- Usage: lua tests/mosaico_export_probe_entry_test.lua <generated-entry.lua>

local entry_path = assert(arg and arg[1], "generated entry path required")
local entry_file = assert(io.open(entry_path, "rb"))
local entry_source = entry_file:read("*a")
entry_file:close()

local nonce = "4323d2f2cd46"
local binding_path = "/nand/inbox/d_" .. nonce .. "-binding.json"
local result_path = "/nand/inbox/d_" .. nonce .. "-result.json"
local source_path = "/nand/private/PRIVATE_CANARY.lua"
local source_export = "/nand/inbox/b_2679edd93d70-source-export.bin"
local source_report = "/nand/inbox/b_2679edd93d70-source-export.report"
local missing_probe = "/nand/inbox/d_" .. nonce .. "-missing"

local function json_encode(value)
    local function quote(text)
        text = text:gsub("\\", "\\\\"):gsub('"', '\\"')
        text = text:gsub("\n", "\\n"):gsub("\r", "\\r"):gsub("\t", "\\t")
        return '"' .. text .. '"'
    end
    local function encode(item)
        local kind = type(item)
        if kind == "string" then return quote(item) end
        if kind == "number" or kind == "boolean" then return tostring(item) end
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

local function fresh_context(settings)
    settings = settings or {}
    local context = {
        outputs = {},
        read_paths = {},
        stat_paths = {},
        exists_paths = {},
        writes = {},
        required = {},
        binding = settings.binding or { schema = 1, source = source_path },
        result_stat = settings.result_stat or "absent3",
        result_exists_calls = 0,
    }

    context.storage = {
        stat = function(path)
            context.stat_paths[#context.stat_paths + 1] = path
            if path == result_path then
                if context.result_stat == "present" then
                    return { type = "file", size = 8 }
                elseif context.result_stat == "legacy2" then
                    return nil, "not found"
                elseif context.result_stat == "throw" then
                    error("PRIVATE_CANARY stat exception " .. source_path)
                elseif context.result_stat == "denied3" then
                    return nil, "denied", { code = "EACCES", path = source_path }
                end
                return nil, "not found", { code = "ENOENT", path = source_path }
            end
            if path == source_path then
                if settings.throw_source then error("PRIVATE_CANARY source stat " .. source_path) end
                return { type = "file", size = 37 }
            end
            if path == source_export or path == source_report or path == missing_probe then
                return nil, "not found", { code = "ENOENT", path = source_path }
            end
            error("PRIVATE_CANARY unexpected stat path " .. tostring(path))
        end,
        exists = function(path)
            context.exists_paths[#context.exists_paths + 1] = path
            if path == result_path then
                context.result_exists_calls = context.result_exists_calls + 1
                if settings.result_present then return true end
                if settings.result_appears_on_recheck and context.result_exists_calls >= 2 then
                    return true
                end
                if settings.result_exists_throw then error("PRIVATE_CANARY exists exception") end
                if settings.result_exists_nonboolean then return "false" end
                return false
            end
            if path == source_export or path == source_report or path == missing_probe then return false end
            error("PRIVATE_CANARY unexpected exists path " .. tostring(path))
        end,
        read_file = function(path)
            context.read_paths[#context.read_paths + 1] = path
            if path ~= binding_path then error("PRIVATE_CANARY unexpected read path " .. tostring(path)) end
            if settings.throw_read then error("PRIVATE_CANARY read exception " .. source_path) end
            return "binding-json"
        end,
        write_file = function(path, contents)
            context.writes[#context.writes + 1] = { path = path, contents = contents }
            if path ~= result_path then error("PRIVATE_CANARY unexpected write path " .. tostring(path)) end
            if settings.write_ok == false then return false end
            return true
        end,
    }
    context.system = { millis = function() error("PRIVATE_CANARY clock call") end }
    context.json = {
        decode = function(text)
            if text ~= "binding-json" then error("PRIVATE_CANARY invalid binding payload") end
            if settings.throw_decode then error("PRIVATE_CANARY decode exception " .. source_path) end
            return context.binding
        end,
        encode = function(value)
            if settings.throw_encode then error("PRIVATE_CANARY encode exception " .. source_path) end
            return json_encode(value)
        end,
    }
    return context
end

local function run(settings)
    local context = fresh_context(settings)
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
            if name == "storage" then return context.storage end
            if name == "json" then return context.json end
            if name == "system" then return context.system end
            error("PRIVATE_CANARY unexpected module " .. tostring(name))
        end,
        select = select,
        setmetatable = setmetatable,
        string = string,
        table = table,
        tostring = tostring,
        type = type,
    }
    env._G = env
    local chunk, load_error = load(entry_source, "@generated-diagnose.lua", "t", env)
    assert(chunk, load_error)
    chunk()

    assert(#context.read_paths <= 1)
    for _, path in ipairs(context.read_paths) do assert(path == binding_path) end
    for _, path in ipairs(context.stat_paths) do
        assert(path == result_path or path == source_path or path == source_export or
            path == source_report or path == missing_probe, "unexpected stat target: " .. path)
    end
    for _, path in ipairs(context.exists_paths) do
        assert(path == result_path or path == source_export or path == source_report or path == missing_probe)
    end
    for _, call in ipairs(context.writes) do assert(call.path == result_path) end
    for _, name in ipairs(context.required) do
        assert(name == "storage" or name == "json" or name == "system")
    end
    for _, output in ipairs(context.outputs) do
        assert(not output:find("PRIVATE_CANARY", 1, true), "private data leaked to output")
        assert(not output:find(source_path, 1, true), "source path leaked to output")
        assert(not output:find(source_export, 1, true), "legacy output path leaked to output")
    end
    for _, call in ipairs(context.writes) do
        assert(not call.contents:find("PRIVATE_CANARY", 1, true), "private data leaked to result")
        assert(not call.contents:find(source_path, 1, true), "source path leaked to result")
    end
    return context
end

-- Current stat3 ENOENT: inspect once and persist only the sanitized nonce-bound result.
local current = run({ result_stat = "absent3" })
assert(#current.outputs == 1 and current.outputs[1]:find("_RESULT ", 1, true))
assert(current.outputs[1]:find('"persistence":"persisted"', 1, true))
assert(#current.writes == 1 and current.writes[1].path == result_path)
assert(current.writes[1].contents:find('"state":"inspected"', 1, true))
assert(current.writes[1].contents:find('"persistence":"write_attempted_after_stat_enoent"', 1, true))

-- A positive stat record is sufficient even when exists() explicitly said false.
local stat_positive = run({ result_stat = "present" })
assert(#stat_positive.outputs == 1 and stat_positive.outputs[1]:find("_ALREADY_USED", 1, true))
assert(#stat_positive.exists_paths == 1 and stat_positive.exists_paths[1] == result_path)
assert(#stat_positive.stat_paths == 1 and stat_positive.stat_paths[1] == result_path)
assert(#stat_positive.read_paths == 0 and #stat_positive.writes == 0)

-- A positive exists() result is sufficient even if stat would report ENOENT.
local exists_positive = run({ result_stat = "absent3", result_present = true })
assert(#exists_positive.outputs == 1 and exists_positive.outputs[1]:find("_ALREADY_USED", 1, true))
assert(#exists_positive.exists_paths == 1 and exists_positive.exists_paths[1] == result_path)
assert(#exists_positive.stat_paths == 0)
assert(#exists_positive.read_paths == 0 and #exists_positive.writes == 0)

-- Legacy two-return stat is unknown, so probe runs but does not persist.
local legacy = run({ result_stat = "legacy2" })
assert(#legacy.outputs == 1 and legacy.outputs[1]:find('"persistence":"stdout_only"', 1, true))
assert(legacy.outputs[1]:find('"state":"inspected"', 1, true))
assert(#legacy.writes == 0)

-- Unknown exists/stat behavior must never fall back to an overwrite-capable write.
for _, uncertain in ipairs({
    { result_stat = "throw" },
    { result_stat = "denied3" },
    { result_stat = "absent3", result_exists_throw = true },
    { result_stat = "absent3", result_exists_nonboolean = true },
}) do
    local unknown = run(uncertain)
    assert(#unknown.outputs == 1 and unknown.outputs[1]:find('"persistence":"stdout_only"', 1, true))
    assert(#unknown.writes == 0)
end

local failed_write = run({ result_stat = "absent3", write_ok = false })
assert(#failed_write.outputs == 1 and failed_write.outputs[1]:find('"persistence":"stdout_only"', 1, true))
assert(#failed_write.writes == 1 and failed_write.writes[1].path == result_path)

-- A file that appears after the first guard is detected by the write-time recheck.
local race = run({ result_stat = "absent3", result_appears_on_recheck = true })
assert(#race.outputs == 1 and race.outputs[1]:find('"persistence":"stdout_only"', 1, true))
assert(#race.writes == 0)

-- An exception reading the private binding is reduced to a fixed marker.
local read_failure = run({ throw_read = true })
assert(#read_failure.outputs == 1 and read_failure.outputs[1]:find("_ERROR BINDING_UNAVAILABLE", 1, true))
assert(#read_failure.writes == 0)

-- Invalid source options are rejected by the embedded probe before metadata calls.
local invalid = run({ binding = { schema = 1, source = "../PRIVATE_CANARY.lua" } })
assert(#invalid.outputs == 1 and invalid.outputs[1]:find("_ERROR BINDING_REJECTED", 1, true))
assert(#invalid.writes == 0)

-- Partial metadata is still useful and sanitized when a source stat throws.
local partial = run({ result_stat = "legacy2", throw_source = true })
assert(#partial.outputs == 1 and partial.outputs[1]:find('"state":"partial"', 1, true))
assert(partial.outputs[1]:find('"persistence":"stdout_only"', 1, true))
assert(#partial.writes == 0)

print("PASS Mosaico export-probe entry offline contract")
