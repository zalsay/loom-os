-- Independent metadata-only preflight. Never call an exporter or open source bytes.
local M = {}
local attempted = {}

local function valid_nonce(n)
    return type(n) == "string" and #n == 12 and n:match("^[0-9a-f]+$") ~= nil
end

local function pending(n, role)
    return "schema=1\nversion=1\nnonce=" .. n .. "\nrole=" .. role .. "\nstate=PENDING\n"
end

function M.artifacts(n)
    if not valid_nonce(n) then return nil, "nonce_invalid" end
    local prefix = "/nand/inbox/owned-backup-" .. n
    local report = "/nand/inbox/backup-preflight-" .. n .. ".report"
    return {binding=prefix .. ".binding.json", output=prefix .. ".bin", backup_report=prefix .. ".report",
        report=report, pending=pending(n, "preflight"),
        started="schema=1\nversion=1\nnonce=" .. n .. "\nrole=preflight\nstate=STARTED\n"}
end

local function member(t, key)
    local ok, value = pcall(function() return t[key] end)
    if ok then return value end
end

local function finite(v)
    return type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge
end

local function stat_size(storage, path)
    local ok, info = pcall(storage.stat, path)
    if not ok or type(info) ~= "table" or rawget(info, "type") ~= "file" then return nil end
    local size = rawget(info, "size")
    if not finite(size) or size < 0 or size % 1 ~= 0 then return nil end
    return size
end

local function close(h)
    local ok, result = pcall(function() return h:close() end)
    return ok and result ~= nil and result ~= false
end

local function read_exact(storage, io_api, path, expected)
    if stat_size(storage, path) ~= #expected then return false end
    local ok, h = pcall(io_api.open, path, "rb")
    if not ok or not h then return false end
    local good, body, err = pcall(function() return h:read(#expected + 1) end)
    local closed = close(h)
    return closed and good and err == nil and type(body) == "string" and body == expected
end

local function replace_report(storage, io_api, path, expected, body)
    if not read_exact(storage, io_api, path, expected) then return false, "report_not_owned" end
    local ok, h = pcall(io_api.open, path, "wb")
    if not ok or not h then return false, "report_open_failed" end
    local written, value = pcall(function() return h:write(body) end)
    local good = written and value ~= nil and value ~= false
    if good then
        local flushed, result = pcall(function() return h:flush() end)
        good = flushed and result ~= nil and result ~= false
    end
    local closed = close(h)
    if not good or not closed then return false, "report_write_failed" end
    if not read_exact(storage, io_api, path, body) then return false, "report_readback_failed" end
    return true
end

local function valid_source(path, paths, n)
    if type(path) ~= "string" or #path < 7 or #path > 512 or path:sub(1,6) ~= "/nand/" or
       path:sub(-1) == "/" or path:find("//",1,true) then return false end
    for i=1,#path do
        local b=path:byte(i)
        if b < 0x20 or b > 0x7e or b == 0x5c or b == 0x3a then return false end
    end
    for part in path:gmatch("[^/]+") do
        if #part > 255 or part == "." or part == ".." or part:sub(-1) == "." or part:sub(-1) == " " then return false end
    end
    for _, key in ipairs({"binding", "output", "backup_report", "report"}) do
        if path == paths[key] then return false end
    end
    return path:sub(1, #("/nand/apps/loom_backup_preflight_" .. n .. "/")) ~= "/nand/apps/loom_backup_preflight_" .. n .. "/"
end

local function inspect(storage, io_api, paths, n)
    -- Persisted STARTED precedes all these probes, including the clock and binding.
    local ok, system = pcall(require, "system")
    if not ok or type(system) ~= "table" or type(member(system, "millis")) ~= "function" then
        return "clock", "clock_unavailable"
    end
    local millis = system.millis
    local good, start = pcall(millis)
    if not good or not finite(start) then return "clock", "clock_failed" end
    local last = start
    local function clock()
        local called, now = pcall(millis)
        if not called or not finite(now) or now < last then return "clock_failed" end
        last = now
        if now - start >= 10000 then return "time_budget_exceeded" end
    end
    local size = stat_size(storage, paths.binding)
    if size == nil then return "binding", "binding_stat_failed" end
    if size < 1 or size > 2048 then return "binding", "binding_size_invalid" end
    local opened, h = pcall(io_api.open, paths.binding, "rb")
    if not opened or not h then return "binding", "binding_open_failed" end
    local read, body, err = pcall(function() return h:read(2049) end)
    local closed = close(h)
    if not closed then return "binding", "binding_close_failed" end
    if not read or type(body) ~= "string" or err ~= nil or #body ~= size then
        return "binding", "binding_read_failed"
    end
    local json_ok, json = pcall(require, "json")
    if not json_ok or type(json) ~= "table" or type(member(json, "decode")) ~= "function" then
        return "binding", "json_unavailable"
    end
    local decoded, value = pcall(json.decode, body)
    if not decoded or type(value) ~= "table" then return "binding", "binding_decode_failed" end
    if rawget(value,"schema") ~= 1 or rawget(value,"nonce") ~= n or type(rawget(value,"source")) ~= "string" then
        return "binding", "binding_schema_invalid"
    end
    for key in next,value do
        if key ~= "schema" and key ~= "nonce" and key ~= "source" then return "binding", "binding_schema_invalid" end
    end
    local source = rawget(value,"source")
    if not valid_source(source,paths,n) then return "binding", "source_path_invalid" end
    local code = clock()
    if code then return "clock", code end
    for _, role in ipairs({"output", "report"}) do
        local path = role == "output" and paths.output or paths.backup_report
        if not read_exact(storage,io_api,path,pending(n,role)) then return "slots", "backup_slot_not_owned" end
        code = clock()
        if code then return "clock",code end
    end
    -- Source access stops at stat. No open(), read(), load(), or execution.
    size = stat_size(storage,source)
    if size == nil then return "source", "source_stat_failed" end
    if size > 128*1024 then return "source", "source_over_limit" end
    code = clock()
    if code then return "clock",code end
    for _, role in ipairs({"output", "report"}) do
        local path = role == "output" and paths.output or paths.backup_report
        if not read_exact(storage,io_api,path,pending(n,role)) then return "slots", "backup_slot_not_owned" end
        code = clock()
        if code then return "clock",code end
    end
    return "ready", "prerequisites_ready"
end

function M.run(n)
    local paths, code = M.artifacts(n)
    if not paths then return nil,code end
    if attempted[n] then return nil,"nonce_already_attempted" end
    local ok, storage = pcall(require,"storage")
    if not ok or type(storage) ~= "table" or type(member(storage,"stat")) ~= "function" then
        return nil,"storage_unavailable"
    end
    if type(io) ~= "table" or type(member(io,"open")) ~= "function" then return nil,"io_unavailable" end
    local io_api = io
    if not read_exact(storage,io_api,paths.report,paths.pending) then return nil,"report_not_owned" end
    attempted[n] = true
    local started, failure = replace_report(storage,io_api,paths.report,paths.pending,paths.started)
    if not started then return nil,failure end
    local called, stage, outcome_code = pcall(inspect,storage,io_api,paths,n)
    if not called then stage,outcome_code="internal","preflight_exception" end
    local outcome = stage == "ready" and "ready" or "rejected"
    local body="schema=1\nversion=1\nnonce="..n.."\nrole=preflight\nstate=COMPLETED\noutcome="..outcome.."\nstage="..stage.."\ncode="..outcome_code.."\n"
    local completed
    completed, failure = replace_report(storage,io_api,paths.report,paths.started,body)
    if not completed then return nil,failure end
    return {schema=1,version=1,nonce=n,role="preflight",state="COMPLETED",outcome=outcome,stage=stage,code=outcome_code}
end

return M
