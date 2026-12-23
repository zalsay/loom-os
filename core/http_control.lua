-- Opt-in, token-authenticated HTTP control bridge for the system Lua state.
-- The blocking HTTP server lives in a separate Lua job; all mutations are
-- executed by poll() on the Runtime's owning/main Lua state.

local storage = require("storage")
local json = require("json")
local errors = require("core.errors")
local pairing = require("core.control_pairing")

local M = {}

local CONFIG_RELATIVE = "loom-os-runtime/control.json"
local WORKER_RELATIVE = "system/http/control_worker.lua"
local MAX_CONFIG_BYTES = 512
local MAX_QUEUE_ITEM = 4096
local STOP_TIMEOUT_MS = 2000

local config_path, data_root, release_root, request_queue, response_queue, worker_name
local configured, running, dispatch_fn = false, false, nil
local last_request_id = 0
local generation = 0

local GENERIC_MESSAGES = {
    E_INVALID_ARG = "invalid request",
    E_PERMISSION = "permission denied",
    E_NOT_FOUND = "not found",
    E_BUSY = "busy",
    E_UNSUPPORTED = "unsupported operation",
    E_TIMEOUT = "operation timed out",
    E_IO = "operation failed",
    E_CRASH = "operation failed",
}

local function fail(code, message)
    return nil, errors.new(code, message)
end

local function valid_token(value)
    return type(value) == "string" and #value == 4 and value:match("^[A-Za-z0-9]+$") ~= nil
end

local function is_legacy_token(value)
    return type(value) == "string" and #value == 64 and value:match("^[0-9a-f]+$") ~= nil
end

local function decode_config(raw)
    if type(raw) ~= "string" or #raw == 0 or #raw > MAX_CONFIG_BYTES then
        return nil, "invalid HTTP control config size"
    end
    local ok, value = pcall(json.decode, raw)
    if not ok or type(value) ~= "table" or value.schema ~= 1 or
        type(value.enabled) ~= "boolean" then
        return nil, "invalid HTTP control config"
    end
    for key in pairs(value) do
        if key ~= "schema" and key ~= "enabled" and key ~= "token" and key ~= "epoch" then
            return nil, "unknown HTTP control config field"
        end
    end
    local enabled, token = value.enabled, value.token
    if token ~= nil and not valid_token(token) then
        if is_legacy_token(token) then
            enabled, token = false, nil
        else
            return nil, "invalid HTTP control token"
        end
    end
    if value.epoch ~= nil and (type(value.epoch) ~= "number" or value.epoch % 1 ~= 0 or
        value.epoch < 0 or value.epoch > 2147483647) then return nil, "invalid authorization epoch" end
    return { schema = 1, enabled = enabled, token = token, epoch = value.epoch or 0 }
end

local function read_config(path)
    local exists_ok, exists = pcall(storage.exists, path)
    if not exists_ok then return nil, "cannot inspect HTTP control config" end
    if not exists then return { schema = 1, enabled = false } end
    local read_ok, raw = pcall(storage.read_file, path)
    if not read_ok then return nil, "cannot read HTTP control config" end
    return decode_config(raw)
end

local function request_id_number(value)
    if type(value) ~= "string" or #value > 10 or not value:match("^[1-9][0-9]*$") then
        return nil
    end
    local number = tonumber(value)
    if not number or number > 2147483647 then return nil end
    return number
end

local function has_only_fields(value, allowed)
    if type(value) ~= "table" then return false end
    for key in pairs(value) do
        if type(key) ~= "string" or not allowed[key] then return false end
    end
    return true
end

local RESPONSE_FIELDS = {
    ok = true, id = true, state = true, action = true, reason = true,
    accepted = true, completion = true, scope = true, running = true,
    exiting = true, ui_ready = true, ready = true, generation = true,
    status = true, enabled = true, available = true, active = true,
    version = true, current_version = true, target_version = true,
    active_version = true, pending_version = true, previous_version = true,
    downloading = true, runtime_version = true,
    loom_os_version = true, app_api = true, board = true, chip = true,
    width = true, height = true, display = true, theme = true,
    brightness = true, volume = true, connected = true, ip = true,
    ssid = true, count = true, total = true, items = true, apps = true,
    services = true, name = true, error = true, code = true,
    message = true, result = true, pending = true, removed = true, touch_available = true,
    job_state = true, app_id = true, service_id = true, current = true,
    target = true, mode = true, last_result = true, wifi_available = true,
    brightness_available = true, volume_available = true, manifest_schema = true,
    module = true, actions = true, apis = true, permissions = true,
    sensors = true, metadata = true, title = true, level = true, found = true,
    temperature = true, humidity = true, value = true, unit = true,
}

local function has_sensitive_key(key)
    local lower = key:lower()
    for _, marker in ipairs({ "token", "secret", "password", "credential", "authorization",
        "provider", "spec", "raw", "path", "cause", "detail", "log" }) do
        if lower:find(marker, 1, true) then return true end
    end
    return false
end

local function sanitize(value, depth, seen_tables, budget)
    local kind = type(value)
    if kind == "nil" or kind == "boolean" then return value end
    if kind == "number" then
        if value ~= value or value == math.huge or value == -math.huge then return nil end
        return value
    end
    if kind == "string" then return value:sub(1, 256) end
    if kind ~= "table" or depth >= 5 or seen_tables[value] or budget.nodes >= 256 then return nil end

    seen_tables[value] = true
    budget.nodes = budget.nodes + 1
    local out, count = {}, 0
    for key, item in pairs(value) do
        if count >= 64 or budget.nodes >= 256 then break end
        local safe_key = type(key) == "string" and #key <= 64 and key:match("^[%w_.-]+$")
            and RESPONSE_FIELDS[key] == true and not has_sensitive_key(key)
        if safe_key then
            local safe_value = sanitize(item, depth + 1, seen_tables, budget)
            if safe_value ~= nil then out[key] = safe_value; count = count + 1 end
        elseif type(key) == "number" and key % 1 == 0 and key >= 1 and key <= 64 then
            local safe_value = sanitize(item, depth + 1, seen_tables, budget)
            if safe_value ~= nil then out[key] = safe_value; count = count + 1 end
        end
    end
    seen_tables[value] = nil
    return out
end

local function response_for(result, err)
    if err then
        local code = type(err) == "table" and err.code or "E_IO"
        if not GENERIC_MESSAGES[code] then code = "E_IO" end
        return { ok = false, error = { code = code, message = GENERIC_MESSAGES[code] } }
    end
    local safe = sanitize(result, 0, {}, { nodes = 0 })
    return { ok = true, result = safe }
end

local function encode_response(value)
    local ok, body = pcall(json.encode, value)
    if not ok or type(body) ~= "string" or #body > MAX_QUEUE_ITEM then
        body = assert(json.encode({ ok = false,
            error = { code = "E_IO", message = "response unavailable" } }))
    end
    return body
end

local function queue_send(name, body)
    local ok_thread, thread = pcall(require, "thread")
    if not ok_thread or type(thread) ~= "table" or type(thread.sync) ~= "table" then return false end
    local ok, result = pcall(thread.sync.queue_send, name, body, 0)
    return ok and result == true
end

local function claim_id(id)
    if id <= last_request_id then return nil, "out_of_order" end
    last_request_id = id
    return true
end

local function cleanup_queues()
    local thread_ok, thread = pcall(require, "thread")
    if not thread_ok or type(thread.sync) ~= "table" then return end
    for _, name in ipairs({ request_queue, response_queue }) do
        if name then
            for _ = 1, 32 do
                local ok, item = pcall(thread.sync.queue_recv, name, 0)
                if not ok or item == nil then break end
            end
            pcall(thread.sync.queue_delete, name)
        end
    end
end

local function stop_worker()
    local stopped = true
    if worker_name then
        local ok, thread = pcall(require, "thread")
        if ok and type(thread.stop) == "function" then
            local stop_ok, result = pcall(thread.stop, worker_name, STOP_TIMEOUT_MS)
            stopped = stop_ok and result ~= nil and result ~= false
        else
            stopped = false
        end
    end
    if not stopped then return nil, errors.new("E_BUSY", "HTTP control worker did not stop") end
    cleanup_queues()
    running, worker_name, request_queue, response_queue = false, nil, nil, nil
    return true
end

function M.configure(options)
    if type(options) ~= "table" or type(options.paths) ~= "table" or
        type(options.paths.data_root) ~= "string" or options.paths.data_root == "" or
        type(options.release_root) ~= "string" or options.release_root == "" or
        type(options.dispatch) ~= "function" then
        return fail("E_INVALID_ARG", "paths, release_root, and dispatch are required")
    end
    data_root = options.paths.data_root
    config_path = storage.join_path(data_root, CONFIG_RELATIVE)
    release_root = options.release_root
    dispatch_fn = options.dispatch
    local pair_ok, pair_err = pairing.configure({ data_root = data_root })
    if not pair_ok then return nil, pair_err end
    configured = true
    return true
end

function M.start(options)
    if options then
        local ok, err = M.configure(options)
        if not ok then return nil, err end
    end
    if not configured then return fail("E_BUSY", "HTTP control is not configured") end
    if running then return true end

    local config, config_err = read_config(config_path)
    if not config then return fail("E_IO", config_err) end
    if not config.enabled then return true end
    -- The token is deliberately never passed as a job argument or written to logs.

    local system_ok, system = pcall(require, "system")
    if not system_ok or type(system) ~= "table" or type(system.millis) ~= "function" then
        return fail("E_UNSUPPORTED", "monotonic system clock is unavailable")
    end
    local clock_ok, now = pcall(system.millis)
    if not clock_ok or type(now) ~= "number" then return fail("E_IO", "system clock failed") end
    generation = generation + 1
    local suffix = string.format("%08x%04x", math.floor(now) % 0xffffffff,
        generation % 0xffff)
    request_queue, response_queue = "loom_http_req_" .. suffix, "loom_http_rsp_" .. suffix
    worker_name = "loom-http-" .. suffix

    local thread_ok, thread = pcall(require, "thread")
    if not thread_ok or type(thread) ~= "table" or type(thread.sync) ~= "table" then
        request_queue, response_queue, worker_name = nil, nil, nil
        return fail("E_UNSUPPORTED", "thread synchronization is unavailable")
    end
    if type(thread.sync.queue_create) ~= "function" or type(thread.sync.queue_send) ~= "function" or
        type(thread.sync.queue_recv) ~= "function" or type(thread.sync.queue_delete) ~= "function" or
        type(thread.start) ~= "function" or type(thread.stop) ~= "function" then
        request_queue, response_queue, worker_name = nil, nil, nil
        return fail("E_UNSUPPORTED", "required thread operations are unavailable")
    end
    local sync = thread.sync
    local created, create_result = pcall(sync.queue_create, request_queue,
        { depth = 8, item_size = MAX_QUEUE_ITEM })
    if not created or create_result ~= true then
        request_queue, response_queue, worker_name = nil, nil, nil
        return fail("E_IO", "cannot create HTTP control request queue")
    end
    created, create_result = pcall(sync.queue_create, response_queue,
        { depth = 8, item_size = MAX_QUEUE_ITEM })
    if not created or create_result ~= true then
        cleanup_queues()
        request_queue, response_queue, worker_name = nil, nil, nil
        return fail("E_IO", "cannot create HTTP control response queue")
    end

    local path_ok, worker_path = pcall(storage.join_path, release_root, WORKER_RELATIVE)
    if not path_ok or type(worker_path) ~= "string" then
        cleanup_queues()
        request_queue, response_queue, worker_name = nil, nil, nil
        return fail("E_IO", "cannot construct HTTP control worker path")
    end
    local started, start_result = pcall(thread.start, worker_path, {
        release_root = release_root,
        data_root = data_root,
        request_queue = request_queue,
        response_queue = response_queue,
    }, { timeout_ms = 0, name = worker_name, exclusive = worker_name, replace = false })
    if not started or start_result ~= true then
        cleanup_queues()
        running, worker_name, request_queue, response_queue = false, nil, nil, nil
        return fail("E_IO", "cannot start HTTP control worker")
    end

    local clock_ok2, boot_wait_start = pcall(system.millis)
    if not clock_ok2 or type(boot_wait_start) ~= "number" then
        local stopped, stop_err = stop_worker()
        if not stopped then return nil, stop_err end
        return fail("E_IO", "system clock failed")
    end
    local ready
    repeat
        local now_ok, now = pcall(system.millis)
        if not now_ok or type(now) ~= "number" or now - boot_wait_start >= 1500 then break end
        local wait_ok, value = pcall(sync.queue_recv, response_queue,
            math.max(1, math.min(100, 1500 - (now - boot_wait_start))))
        if not wait_ok then break end
        ready = value
    until ready ~= nil
    if type(ready) ~= "string" then
        local stopped, stop_err = stop_worker()
        if not stopped then return nil, stop_err end
        return fail("E_TIMEOUT", "HTTP control worker did not become ready")
    end
    local decoded_ok, message = pcall(json.decode, ready)
    if not decoded_ok or type(message) ~= "table" or message.kind ~= "ready" then
        local stopped, stop_err = stop_worker()
        if not stopped then return nil, stop_err end
        return fail("E_IO", "HTTP control worker failed to initialize")
    end
    -- Keep the sequence across listener stop/start cycles. It resets only when
    -- this owning Runtime Lua state is recreated.
    running = true
    return true
end

function M.poll(limit)
    if not running then return 0 end
    limit = math.max(1, math.min(tonumber(limit) or 4, 4))
    local thread_ok, thread = pcall(require, "thread")
    if not thread_ok or type(thread) ~= "table" or type(thread.sync) ~= "table" then return 0 end
    local handled = 0
    for _ = 1, limit do
        local ok, raw = pcall(thread.sync.queue_recv, request_queue, 0)
        if not ok or type(raw) ~= "string" then break end
        handled = handled + 1
        local decoded, request = pcall(json.decode, raw)
        local response
        local request_number
        if decoded and type(request) == "table" then
            request_number = request_id_number(request.id)
        end
        if decoded and type(request) == "table" and request.kind == "pair" then
            if not has_only_fields(request, { kind = true, id = true, code = true }) or
                type(request.id) ~= "string" or #request.id > 20 or
                not request.id:match("^p[1-9][0-9]*$") or
                type(request.code) ~= "string" or not request.code:match("^%d%d%d%d$") then
                response = response_for(nil, errors.new("E_INVALID_ARG", "invalid pairing request"))
            else
                local pair_ok, pair_err = pairing.finish(request.code)
                response = response_for(pair_ok and { accepted = true } or nil, pair_err)
            end
        elseif not decoded or not has_only_fields(request, {
            kind = true, id = true, module = true, action = true, params = true, epoch = true,
        }) or request.kind ~= "request" or
            request_number == nil or type(request.module) ~= "string" or
            type(request.action) ~= "string" or type(request.params) ~= "table" then
            response = response_for(nil, errors.new("E_INVALID_ARG", "invalid request"))
        elseif type(request.epoch) ~= "number" or request.epoch ~= pairing.epoch() then
            response = response_for(nil, errors.new("E_PERMISSION", "authorization changed"))
        elseif not claim_id(request_number) then
            response = response_for(nil, errors.new("E_PERMISSION",
                "request id replayed or out of order"))
        elseif type(request.module) ~= "string" or #request.module > 32 or
            not request.module:match("^[a-z][a-z0-9_]*$") or
            type(request.action) ~= "string" or #request.action > 32 or
            not request.action:match("^[a-z][a-z0-9_]*$") then
            response = response_for(nil, errors.new("E_INVALID_ARG", "invalid request"))
        else
            local params_valid = true
            for key in pairs(request.params) do
                if type(key) ~= "string" then params_valid = false; break end
            end
            if not params_valid then
                response = response_for(nil, errors.new("E_INVALID_ARG", "invalid request"))
            else
                local call_ok, result, dispatch_err = pcall(dispatch_fn,
                    request.module, request.action, request.params)
                if not call_ok then
                    response = response_for(nil, errors.new("E_IO", "dispatch failed"))
                elseif result == nil then
                    response = response_for(nil, dispatch_err or errors.new("E_IO", "dispatch failed"))
                else
                    response = response_for(result)
                end
            end
        end
        local response_id = type(request) == "table" and type(request.id) == "string" and request.id or nil
        queue_send(response_queue, encode_response({ id = response_id, response = response }))
    end
    return handled
end

function M.stop()
    pairing.cancel()
    if not running and not worker_name then return true end
    local stopped, err = stop_worker()
    if not stopped then return nil, err end
    return true
end

function M.status()
    return { configured = configured, enabled = running }
end

-- Local UI only. These functions are deliberately absent from control_modules.
function M.begin_pairing()
    local state, err = pairing.begin()
    if not state then return nil, err end
    local started, start_err = M.start()
    if not started then pairing.cancel(); return nil, start_err end
    return state
end

function M.pairing_status() return pairing.status() end
function M.cancel_pairing() return pairing.cancel() end
function M.revoke_pairing() return pairing.revoke() end

return M
