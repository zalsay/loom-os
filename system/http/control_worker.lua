-- Blocking HTTP listener worker. Authentication/config are read locally and
-- never passed through thread args, URLs, queues, or logs.

local args = ... or _G.args or {}
if type(args.release_root) ~= "string" or args.release_root == "" then return end
package.path = args.release_root .. "/?.lua;" .. args.release_root .. "/?/init.lua;" .. package.path

local storage = require("storage")
local json = require("json")
local http = require("http_server")
local thread = require("thread")
local system = require("system")
local pairing = require("core.control_pairing")

local MAX_CONFIG_BYTES = 512
local MAX_REQUEST_BYTES = 3072
local SAFE_TOKEN = "^[A-Za-z0-9]+$"
local MAX_TOKEN_LENGTH = 4
local MAX_TOKEN_FAILURES = 5
local TOKEN_COOLDOWN_MS = 60000

local function valid_token(token)
    return type(token) == "string" and #token == MAX_TOKEN_LENGTH and token:match(SAFE_TOKEN) ~= nil
end

local token_failures, token_cooldown_until, last_control_clock = 0, nil, nil
local control_clock_failed = false

local function monotonic_now()
    if control_clock_failed then return nil end
    local clock_ok, now = pcall(system.millis)
    if not clock_ok or type(now) ~= "number" or now ~= now or
        now == math.huge or now == -math.huge then
        control_clock_failed = true
        return nil
    end
    if last_control_clock ~= nil and now < last_control_clock then
        control_clock_failed = true
        return nil
    end
    last_control_clock = now
    return now
end

local function control_gate()
    local now = monotonic_now()
    if now == nil then return nil end
    if token_cooldown_until ~= nil then
        if now < token_cooldown_until then return false, now end
        token_cooldown_until, token_failures = nil, 0
    end
    return true, now
end

local function failed_token(now)
    token_failures = token_failures + 1
    if token_failures >= MAX_TOKEN_FAILURES then
        local deadline = now + TOKEN_COOLDOWN_MS
        if deadline ~= deadline or deadline == math.huge then
            control_clock_failed = true
        else
            token_cooldown_until = deadline
        end
    end
end

local function clear_token_failures()
    token_failures, token_cooldown_until = 0, nil
end

local function valid_request_id(value)
    if type(value) ~= "string" or #value > 10 or not value:match("^[1-9][0-9]*$") then
        return false
    end
    local number = tonumber(value)
    return number ~= nil and number <= 2147483647
end

local function object_only(value, allowed)
    if type(value) ~= "table" then return false end
    for key in pairs(value) do
        if type(key) ~= "string" or not allowed[key] then return false end
    end
    return true
end

local function encode(value)
    local ok, body = pcall(json.encode, value)
    if not ok or type(body) ~= "string" or #body > 4096 then
        return "{\"ok\":false,\"error\":{\"code\":\"E_IO\",\"message\":\"response unavailable\"}}"
    end
    return body
end

local function respond(status, value)
    return { status = status, json = value }
end

local config_path = storage.join_path(args.data_root, "loom-os-runtime/control.json")
local exists_ok, exists = pcall(storage.exists, config_path)
if not exists_ok or not exists then return end
local read_ok, raw = pcall(storage.read_file, config_path)
if not read_ok or type(raw) ~= "string" or #raw == 0 or #raw > MAX_CONFIG_BYTES then return end
local decode_ok, config = pcall(json.decode, raw)
if not decode_ok or type(config) ~= "table" or config.schema ~= 1 or
    config.enabled ~= true or (config.token ~= nil and not valid_token(config.token)) or
    (config.epoch ~= nil and (type(config.epoch) ~= "number" or config.epoch % 1 ~= 0 or
        config.epoch < 0 or config.epoch > 2147483647)) then return end
for key in pairs(config) do
    if key ~= "schema" and key ~= "enabled" and key ~= "token" and key ~= "epoch" then return end
end
if not pairing.configure({ data_root = args.data_root }) then return end

local request_queue, response_queue = args.request_queue, args.response_queue
if type(request_queue) ~= "string" or type(response_queue) ~= "string" then return end

local app_ok, app = pcall(http.app, "loom_control")
if not app_ok or app == nil then return end

local pair_sequence = 0
local function exchange(envelope, id)
    local started_at = monotonic_now()
    if started_at == nil then return nil, 503 end
    local send_ok, sent = pcall(thread.sync.queue_send, request_queue, encode(envelope), 250)
    if not send_ok or sent ~= true then return nil, 503 end
    local deadline = started_at + 2000
    while true do
        local now = monotonic_now()
        if now == nil then return nil, 503 end
        if now >= deadline then break end
        local received, body = pcall(thread.sync.queue_recv, response_queue,
            math.max(1, math.min(100, math.floor(deadline - now))))
        if not received then break end
        if type(body) == "string" then
            local parsed, value = pcall(json.decode, body)
            if parsed and type(value) == "table" and value.id == id and type(value.response) == "table" then
                return value.response
            end
        end
    end
    return nil, 504
end

app:post("/pair", function(req)
    local content_type = type(req.content_type) == "string" and req.content_type:lower() or ""
    if (content_type ~= "application/json" and not content_type:match("^application/json%s*;[%w%s=;%-_%.]+$")) or
        type(req.query) ~= "table" or next(req.query) ~= nil or
        type(req.body) ~= "string" or #req.body == 0 or #req.body > 128 then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "invalid pairing envelope" } })
    end
    local parsed, value = pcall(json.decode, req.body)
    if not parsed or not object_only(value, { code = true }) or
        type(value.code) ~= "string" or not value.code:match("^%d%d%d%d$") then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "four-digit code required" } })
    end
    pair_sequence = pair_sequence + 1
    local id = "p" .. tostring(pair_sequence)
    local response, status = exchange({ kind = "pair", id = id, code = value.code }, id)
    if not response then
        return respond(status, { ok = false, error = { code = "E_TIMEOUT", message = "pairing outcome unknown; do not retry automatically" } })
    end
    if not response.ok then return respond(403, response) end
    clear_token_failures()
    -- Credential stays out of IPC. Read the freshly committed local file only.
    local token = pairing.credential()
    if not token then return respond(503, { ok = false, error = { code = "E_IO", message = "credential unavailable" } }) end
    return respond(200, { ok = true, token = token })
end)

app:post("/control", function(req)
    local gate_ok, control_now = control_gate()
    if gate_ok == nil then
        return respond(503, { ok = false, error = { code = "E_UNSUPPORTED", message = "control clock unavailable" } })
    elseif not gate_ok then
        return respond(429, { ok = false, error = { code = "E_PERMISSION", message = "control temporarily unavailable" } })
    end
    local content_type = type(req.content_type) == "string" and req.content_type:lower() or ""
    if content_type ~= "application/json" and
        not content_type:match("^application/json%s*;[%w%s=;%-_%.]+$") then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "application/json required" } })
    end
    if type(req.query) ~= "table" or next(req.query) ~= nil then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "query parameters are not accepted" } })
    end
    if type(req.body) ~= "string" or #req.body == 0 or #req.body > MAX_REQUEST_BYTES then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "invalid request size" } })
    end
    local json_ok, request = pcall(json.decode, req.body)
    if not json_ok or not object_only(request, { token = true, id = true, module = true, action = true, params = true }) or
        not valid_token(request.token) then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "invalid request envelope" } })
    end
    local authenticated, authorization_epoch = pairing.authenticate(request.token)
    if not authenticated then
        failed_token(control_now)
        return respond(401, { ok = false, error = { code = "E_PERMISSION", message = "unauthorized" } })
    end
    clear_token_failures()
    if not valid_request_id(request.id) or type(request.module) ~= "string" or
        type(request.action) ~= "string" or type(request.params) ~= "table" then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "invalid request" } })
    end

    local envelope = encode({ kind = "request", id = request.id, epoch = authorization_epoch,
        module = request.module, action = request.action, params = request.params })
    if #envelope > 4096 then
        return respond(400, { ok = false, error = { code = "E_INVALID_ARG", message = "request too large" } })
    end
    local deadline = control_now + 2000
    local send_ok, sent = pcall(thread.sync.queue_send, request_queue, envelope, 250)
    if not send_ok or sent ~= true then
        return respond(503, { ok = false, error = { code = "E_BUSY", message = "control queue unavailable" } })
    end
    while true do
        local now = monotonic_now()
        if now == nil then
            return respond(503, { ok = false, error = { code = "E_TIMEOUT", message = "unknown_execution; do not retry automatically" } })
        end
        if now >= deadline then break end
        local wait_ms = math.max(1, math.min(100, math.floor(deadline - now)))
        local recv_ok, response_raw = pcall(thread.sync.queue_recv, response_queue, wait_ms)
        if not recv_ok then break end
        if type(response_raw) == "string" then
            local response_ok, response = pcall(json.decode, response_raw)
            if response_ok and type(response) == "table" and response.id == request.id and
                type(response.response) == "table" then
                return respond(200, response.response)
            end
            -- Native serve_forever dispatches callbacks serially. Drop stale
            -- timed-out responses until this request's ID appears; never stash
            -- them where a later command could consume them.
        end
    end
    return respond(504, { ok = false, error = { code = "E_TIMEOUT", message = "unknown_execution; do not retry automatically" } })
end)

local ready = encode({ kind = "ready" })
pcall(thread.sync.queue_send, response_queue, ready, 1000)
app:serve_forever()
