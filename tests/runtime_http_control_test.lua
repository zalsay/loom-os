package.path = "./?.lua;./?/init.lua;" .. package.path

local files, json_values, json_seq = {}, {}, 0
local queues, queue_options, started_args = {}, {}, nil
local clock = 1000
local rewind_clock_after_worker_enqueue = false
local secure_random_queue = {}
local function queue_secure_random(bytes) secure_random_queue[#secure_random_queue + 1] = bytes end
local function secure_random(n)
    local bytes = table.remove(secure_random_queue, 1)
    assert(bytes and #bytes == n, "unexpected secure random request")
    return bytes
end

package.preload.loom_security = function() return { random_bytes = secure_random } end
package.loaded.loom_security = { random_bytes = secure_random }

package.preload.storage = function()
    return {
        get_root_dir = function() return "/nand" end,
        join_path = function(a, b) return a .. "/" .. b end,
        exists = function(path) return files[path] ~= nil end,
        read_file = function(path) return files[path] end,
        mkdir = function(path) files[path] = files[path] or "<directory>"; return true end,
        write_file = function(path, body) files[path] = body; return true end,
        rename = function(old_path, new_path)
            assert(files[old_path] ~= nil)
            files[new_path], files[old_path] = files[old_path], nil
            return true
        end,
        remove = function(path) files[path] = nil; return true end,
    }
end
package.preload.json = function()
    return {
        encode = function(value)
            json_seq = json_seq + 1
            local encoded = "@json:" .. json_seq
            json_values[encoded] = value
            return encoded
        end,
        decode = function(encoded)
            if encoded == "ready" then return { kind = "ready" } end
            if type(encoded) ~= "string" or not json_values[encoded] then error("invalid JSON fixture") end
            return json_values[encoded]
        end,
    }
end
package.preload["core.errors"] = function()
    return { new = function(code, message) return { code = code, message = message } end }
end
package.preload.system = function() return { millis = function() clock = clock + 1; return clock end } end
local json = require("json")
local http_control
local worker_pair_request, worker_pair_response
local last_pair_queue_request, last_pair_queue_ack
package.preload.thread = function()
    local sync = {}
    function sync.queue_create(name, options)
        assert(not queues[name])
        assert(options.depth == 8 and options.item_size == 4096)
        queues[name], queue_options[name] = {}, options
        return true
    end
    function sync.queue_send(name, value)
        if not queues[name] then return nil, "missing queue" end
        if name == worker_pair_request then
            local request = json_values[value]
            if type(request) == "table" and request.kind == "pair" then
                last_pair_queue_request = request
                queues[name][#queues[name] + 1] = value
                assert(http_control.poll() == 1)
                local encoded_ack = queues[worker_pair_response][#queues[worker_pair_response]]
                last_pair_queue_ack = json_values[encoded_ack]
                return true
            end
        end
        queues[name][#queues[name] + 1] = value
        if name == worker_pair_request and rewind_clock_after_worker_enqueue then
            rewind_clock_after_worker_enqueue = false
            clock = 1
        end
        return true
    end
    function sync.queue_recv(name)
        local q = queues[name]
        if not q or #q == 0 then return nil, "timeout" end
        return table.remove(q, 1)
    end
    function sync.queue_delete(name)
        queues[name], queue_options[name] = nil, nil
        return true
    end
    return {
        sync = sync,
        start = function(path, args, options)
            assert(path == "/release/system/http/control_worker.lua")
            assert(options.timeout_ms == 0 and options.replace == false)
            assert(args.data_root == "/nand")
            assert(args.request_queue ~= args.response_queue)
            assert(not args.token)
            started_args = args
            sync.queue_send(args.response_queue, "ready")
            return true, "Started Lua job"
        end,
        stop = function() return true end,
    }
end

local config_path = "/nand/loom-os-runtime/control.json"
local paths = { data_root = "/nand" }
http_control = require("core.http_control")
local dispatch_calls = 0
local function dispatch(module, action, params)
    if module ~= "runtime" or action ~= "status" then
        return nil, { code = "E_UNSUPPORTED", message = "unsupported operation" }
    end
    assert(next(params) == nil)
    dispatch_calls = dispatch_calls + 1
    return {
        running = true,
        version = "0.1.1",
        token = "must-not-leak",
        provider = { password = "must-not-leak" },
        debug_path = "/private/path",
        display = { width = 480, height = 480, path = "/private/path" },
        sensors = { temperature = 22.5, humidity = 47 },
        metadata = { title = "Runtime", level = 2, found = true, value = 22.5, unit = "C" },
    }
end

assert(http_control.configure({ paths = paths, release_root = "/release", dispatch = dispatch }))
local ok, err = http_control.start()
assert(ok == true and err == nil)
assert(http_control.status().configured and not http_control.status().enabled)
assert(http_control.poll() == 0)
assert(started_args == nil)

files[config_path] = "invalid"
ok, err = http_control.start()
assert(ok == nil and err.code == "E_IO")

json_values.enabled = { schema = 2, enabled = true, token = "aaaa" }
files[config_path] = "enabled"
ok, err = http_control.start()
assert(ok == nil and err.code == "E_IO") -- Decoded config with unsupported schema is rejected.
files[config_path] = nil

files[config_path] = json.encode({ schema = 1, enabled = false })
ok, err = http_control.start()
assert(ok == true and err == nil)
assert(started_args == nil)
files[config_path] = json.encode({ schema = 1, enabled = true, token = string.rep("a", 64) })
ok, err = http_control.start()
assert(ok == true and err == nil)
assert(not http_control.status().enabled and started_args == nil) -- Legacy token fails closed.
assert(require("core.control_pairing").credential() == nil)
files[config_path] = json.encode({ schema = 1, enabled = true, token = "aB09" })
ok, err = http_control.start()
assert(ok == true and err == nil)
assert(http_control.status().enabled and started_args ~= nil)

local request = { kind = "request", id = "1", epoch = 0,
    module = "runtime", action = "status", params = {} }
request.id = "01"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 0)
local response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_INVALID_ARG")

request.id = "2147483648"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 0)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_INVALID_ARG")

-- Revocation between enqueue and poll invalidates the captured authorization epoch.
request.id = "1"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
assert(require("core.control_pairing").revoke())
assert(http_control.poll() == 1)
assert(dispatch_calls == 0)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_PERMISSION")
-- A token replacement after enqueue must invalidate the old epoch as well.
queue_secure_random("\0\34")
local rotation = assert(http_control.begin_pairing())
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
queue_secure_random(string.rep("R", 4))
assert(require("core.control_pairing").finish(rotation.code))
assert(require("core.control_pairing").epoch() == 2)
assert(http_control.poll() == 1)
assert(dispatch_calls == 0)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_PERMISSION")
-- Restore the epoch-0 fixture so the remaining request-ID tests run normally.
files[config_path] = json.encode({ schema = 1, enabled = true, token = "aB09" })

request.id = "1"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
assert(http_control.poll() == 1)
assert(dispatch_calls == 1)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.id == "1" and response.response.ok == true)
local result = response.response.result
assert(result.version == "0.1.1" and result.running == true)
assert(result.token == nil and result.provider == nil and result.debug_path == nil)
assert(result.display.width == 480 and result.display.height == 480 and result.display.path == nil)
assert(result.sensors.temperature == 22.5 and result.sensors.humidity == 47)
assert(result.metadata.title == "Runtime" and result.metadata.level == 2)
assert(result.metadata.found == true and result.metadata.value == 22.5 and result.metadata.unit == "C")

assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
assert(http_control.poll() == 1)
assert(dispatch_calls == 1) -- Replays fail closed; the command is never re-executed.
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_PERMISSION")

request = { kind = "request", id = "2", epoch = 0,
    module = "not_registered", action = "call", params = {} }
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 1) -- The parent registry remains the sole action allowlist.
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_UNSUPPORTED")

request = { kind = "request", id = "4", epoch = 0,
    module = "runtime", action = "status", params = {} }
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 2)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == true)

request.id = "3"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 2) -- IDs below the latest accepted ID are rejected.
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_PERMISSION")

assert(http_control.stop())
assert(not http_control.status().enabled and queues[started_args.request_queue] == nil)
local previous_request_queue = started_args.request_queue
assert(http_control.start()) -- Restarting the listener does not reset the Runtime ID sequence.
assert(started_args.request_queue ~= previous_request_queue)
request.id = "4"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 2)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == false and response.response.error.code == "E_PERMISSION")
request.id = "5"
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(request)))
http_control.poll()
assert(dispatch_calls == 3)
response = json.decode(require("thread").sync.queue_recv(started_args.response_queue))
assert(response.response.ok == true)
assert(http_control.stop())

-- The native app handle is userdata (not a Lua table). Exercise the worker's
-- actual method-call contract and its POST JSON-body authentication boundary.
local worker_route, userdata_calls = nil, 0
local worker_pair_route
local runtime_pairing = require("core.control_pairing")
local app_handle = io.tmpfile()
assert(type(app_handle) == "userdata")
local original_close = app_handle.close
local original_metatable = debug.getmetatable(app_handle)
debug.setmetatable(app_handle, { __index = {
    post = function(_, path, callback)
        assert(path == "/control" or path == "/pair")
        if path == "/control" then worker_route = callback else worker_pair_route = callback end
    end,
    serve_forever = function() userdata_calls = userdata_calls + 1 end,
    close = function(self) return original_close(self) end,
} })
package.preload.http_server = function()
    return { app = function(id)
        assert(id == "loom_control")
        return app_handle
    end }
end
assert(http_control.start())
assert(started_args and queues[started_args.request_queue] and queues[started_args.response_queue])
local worker_req, worker_rsp = started_args.request_queue, started_args.response_queue
worker_pair_request, worker_pair_response = worker_req, worker_rsp
local old_token = "Bb42"
files[config_path] = json.encode({ schema = 1, enabled = true, token = old_token })
queue_secure_random("\0\31")
local active_pairing = assert(http_control.begin_pairing())
assert(active_pairing.code == "0031")
assert(runtime_pairing.credential() == old_token)
_G.args = { release_root = "/release", data_root = "/nand",
    request_queue = worker_req, response_queue = worker_rsp }
-- The worker is a separate Lua state on device. Isolate its pairing module so
-- configuring it cannot erase the owning Runtime's in-memory pending code.
package.loaded["core.control_pairing"] = nil
dofile("system/http/control_worker.lua")
local isolated_worker_pairing = package.loaded["core.control_pairing"]
assert(isolated_worker_pairing and isolated_worker_pairing ~= runtime_pairing,
    "worker pairing module must be isolated from the owning Runtime module")
assert(isolated_worker_pairing.credential() == old_token,
    "worker pairing module must read the Runtime's shared control config")
assert(type(worker_route) == "function" and type(worker_pair_route) == "function" and userdata_calls == 1)
local worker_ready_raw = require("thread").sync.queue_recv(worker_rsp)
local worker_ready = worker_ready_raw and json.decode(worker_ready_raw)
assert(type(worker_ready) == "table" and worker_ready.kind == "ready",
    "worker did not publish its ready envelope")
local function call_worker(body, query, content_type)
    return worker_route({ content_type = content_type or "application/json",
        query = query or {}, body = body })
end
local function call_pair(body, query, content_type)
    return worker_pair_route({ content_type = content_type or "application/json",
        query = query or {}, body = body })
end
local function response_diagnostic(label, result)
    local code = type(result) == "table" and type(result.json) == "table" and
        type(result.json.error) == "table" and result.json.error.code or "none"
    return label .. " failed: status=" .. tostring(result and result.status) ..
        ", error=" .. tostring(code)
end
local extra_pair_field = call_pair(json.encode({ code = active_pairing.code, token = "extra" }))
assert(extra_pair_field.status == 400 and last_pair_queue_request == nil)
local bad_pair_query = call_pair(json.encode({ code = active_pairing.code }), { unexpected = true })
assert(bad_pair_query.status == 400 and last_pair_queue_request == nil)
queue_secure_random(string.rep("\13", 4))
local paired = call_pair(json.encode({ code = active_pairing.code }))
local first_paired_token = "NNNN"
assert(paired.status == 200 and paired.json.ok == true and paired.json.token == first_paired_token,
    response_diagnostic("pair exchange", paired))
assert(last_pair_queue_request.kind == "pair" and last_pair_queue_request.code == active_pairing.code)
assert(last_pair_queue_ack.id == last_pair_queue_request.id)
assert(last_pair_queue_ack.response.result.accepted and last_pair_queue_ack.response.token == nil)
assert(#queues[worker_req] == 0, "pair request was not consumed exactly once")
assert(runtime_pairing.credential() == first_paired_token)
local reused_pairing = call_pair(json.encode({ code = active_pairing.code }))
assert(reused_pairing.status == 403, response_diagnostic("reused pair code", reused_pairing))
assert(#queues[worker_req] == 0, "reused pair code reached the Runtime queue")

-- Re-pairing invalidates the prior credential only after a successful commit.
queue_secure_random("\0\32")
local replacement_pairing = assert(http_control.begin_pairing())
assert(runtime_pairing.authenticate(first_paired_token))
queue_secure_random(string.rep("\14", 4))
local replacement_response = call_pair(json.encode({ code = replacement_pairing.code }))
local replacement_token = "OOOO"
assert(replacement_response.status == 200 and replacement_response.json.token == replacement_token,
    response_diagnostic("replacement pair exchange", replacement_response))
assert(not runtime_pairing.authenticate(first_paired_token))
assert(runtime_pairing.authenticate(replacement_token))

-- The worker authenticates against disk per request, so revocation is immediate.
assert(http_control.revoke_pairing())
local revoked_control = call_worker(json.encode({ token = replacement_token, id = "9",
    module = "runtime", action = "status", params = {} }))
assert(revoked_control.status == 401 and #queues[worker_req] == 0)
queue_secure_random("\0\33")
local post_revoke_pair = assert(http_control.begin_pairing())
clock = clock + 120001
local expired_pair = call_pair(json.encode({ code = post_revoke_pair.code }))
assert(expired_pair.status == 403 and expired_pair.json.error.code == "E_TIMEOUT")
files[config_path] = json.encode({ schema = 1, enabled = true, token = first_paired_token })

local denied = call_worker(json.encode({ token = "ccCC", id = "1",
    module = "runtime", action = "status", params = {} }))
assert(denied.status == 401 and #queues[worker_req] == 0) -- Case mismatch is a real token guess.
local query_denied = call_worker("{}", { token = string.rep("b", 64) })
assert(query_denied.status == 400 and #queues[worker_req] == 0)
local unknown_denied = call_worker(json.encode({ token = first_paired_token, id = "2",
    module = "runtime", action = "status", params = {}, extra = true }))
assert(unknown_denied.status == 400 and #queues[worker_req] == 0)
local noncanonical_id = call_worker(json.encode({ token = first_paired_token, id = "01",
    module = "runtime", action = "status", params = {} }))
assert(noncanonical_id.status == 400 and #queues[worker_req] == 0)
local out_of_range_id = call_worker(json.encode({ token = first_paired_token, id = "2147483648",
    module = "runtime", action = "status", params = {} }))
assert(out_of_range_id.status == 400 and #queues[worker_req] == 0)
for _, malformed_token in ipairs({ "abc", "ABCDE", "AB!D", string.rep("a", 64) }) do
    local malformed = call_worker(json.encode({ token = malformed_token, id = "1",
        module = "runtime", action = "status", params = {} }))
    assert(malformed.status == 400 and #queues[worker_req] == 0)
end
queues[worker_rsp][#queues[worker_rsp] + 1] = json.encode({ id = "1",
    response = { ok = true, result = { version = "0.1.1" } } })
local accepted = call_worker(json.encode({ token = first_paired_token, id = "1",
    module = "runtime", action = "status", params = {} }))
assert(accepted.status == 200 and accepted.json.ok == true)
assert(#queues[worker_req] == 1 and json.decode(queues[worker_req][1]).id == "1")
local accepted_envelope = json.decode(table.remove(queues[worker_req], 1))
assert(accepted_envelope.epoch == 0)
table.remove(queues[worker_rsp], 1) -- Consume the response supplied for accepted.

for attempt = 1, 5 do
    local rejected = call_worker(json.encode({ token = "zzZZ", id = tostring(attempt + 1),
        module = "runtime", action = "status", params = {} }))
    assert(rejected.status == 401 and #queues[worker_req] == 0)
end
local cooling = call_worker("not-json")
assert(cooling.status == 429 and #queues[worker_req] == 0)
local valid_token_cooling = call_worker(json.encode({ token = first_paired_token, id = "7",
    module = "runtime", action = "status", params = {} }))
assert(valid_token_cooling.status == 429 and #queues[worker_req] == 0)

clock = clock + 60001
queues[worker_rsp][#queues[worker_rsp] + 1] = json.encode({ id = "2",
    response = { ok = true, result = { version = "0.1.1" } } })
local after_cooldown = call_worker(json.encode({ token = first_paired_token, id = "2",
    module = "runtime", action = "status", params = {} }))
assert(after_cooldown.status == 200 and after_cooldown.json.ok == true)
local cooldown_expiry_envelope = json.decode(table.remove(queues[worker_req], 1))
assert(cooldown_expiry_envelope.id == "2" and cooldown_expiry_envelope.epoch == 0)
table.remove(queues[worker_rsp], 1)

for attempt = 1, 5 do
    local rejected = call_worker(json.encode({ token = "zzZZ", id = tostring(attempt + 2),
        module = "runtime", action = "status", params = {} }))
    assert(rejected.status == 401 and #queues[worker_req] == 0)
end
assert(call_worker("{}").status == 429 and #queues[worker_req] == 0)

-- Successful pairing clears cooldown; the newly issued token retains epoch protection.
queue_secure_random("\0\50")
local cooldown_pairing = assert(http_control.begin_pairing())
queue_secure_random(string.rep("\15", 4))
local cooldown_pair = call_pair(json.encode({ code = cooldown_pairing.code }))
assert(cooldown_pair.status == 200 and cooldown_pair.json.token == "PPPP")
assert(#queues[worker_req] == 0)
queues[worker_rsp][#queues[worker_rsp] + 1] = json.encode({ id = "3",
    response = { ok = true, result = { version = "0.1.1" } } })
local after_pair_cooldown = call_worker(json.encode({ token = "PPPP", id = "3",
    module = "runtime", action = "status", params = {} }))
assert(after_pair_cooldown.status == 200 and after_pair_cooldown.json.ok == true)
local after_pair_envelope = json.decode(table.remove(queues[worker_req], 1))
assert(after_pair_envelope.id == "3" and after_pair_envelope.epoch == 1)
table.remove(queues[worker_rsp], 1)

-- A backwards clock immediately after enqueue leaves execution outcome unknown.
rewind_clock_after_worker_enqueue = true
local clock_failure = call_worker(json.encode({ token = "PPPP", id = "4",
    module = "runtime", action = "status", params = {} }))
assert(clock_failure.status == 503 and clock_failure.json.error.code == "E_TIMEOUT")
assert(clock_failure.json.error.message == "unknown_execution; do not retry automatically")
assert(#queues[worker_req] == 1, "the request must remain recorded as enqueued")
local unknown_envelope = json.decode(queues[worker_req][1])
assert(unknown_envelope.id == "4" and unknown_envelope.epoch == 1)
local fail_closed_after_clock_error = call_worker(json.encode({ token = "PPPP", id = "5",
    module = "runtime", action = "status", params = {} }))
assert(fail_closed_after_clock_error.status == 503 and #queues[worker_req] == 1)
assert(http_control.stop())
debug.setmetatable(app_handle, original_metatable)
assert(debug.getmetatable(app_handle) == original_metatable,
    "worker fixture must restore the native userdata metatable")
original_close(app_handle)
package.loaded["core.control_pairing"] = runtime_pairing
assert(package.loaded["core.control_pairing"] == runtime_pairing)
_G.args = nil
-- Use the actual input dispatcher through the owning Runtime's authorization
-- epoch and request-ID checks; no real network or native device is involved.
local tap_count = 0
package.loaded.loom_touch = {
    is_available = function() return true end,
    is_registered = function() return true end,
    tap = function(x, y, hold)
        assert(x == 12 and y == 34 and hold == 32)
        tap_count = tap_count + 1; return true
    end,
}
package.loaded["core.ui_runtime"] = { state = function() return { width = 480, height = 480 } end }
assert(http_control.configure({ paths = paths, release_root = "/release",
    dispatch = require("core.control_modules").dispatch }))
assert(http_control.start())
local tap_request = { kind = "request", id = "100", epoch = runtime_pairing.epoch(),
    module = "input", action = "tap", params = { x = 12, y = 34 } }
local function poll_tap()
    assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(tap_request)))
    assert(http_control.poll() == 1)
    return json.decode(require("thread").sync.queue_recv(started_args.response_queue)).response
end
local tap_response = poll_tap()
assert(tap_response.ok and tap_response.result.accepted and tap_count == 1)
assert(tap_response.result.completion == "injected_not_verified")
assert(not poll_tap().ok and tap_count == 1, "replay must not produce a second tap")
tap_request.id = "101"
tap_request.epoch = tap_request.epoch - 1
assert(not poll_tap().ok and tap_count == 1, "stale authorization must not tap")
tap_request.id = "102"
tap_request.epoch = runtime_pairing.epoch()
assert(require("thread").sync.queue_send(started_args.request_queue, json.encode(tap_request)))
assert(http_control.revoke_pairing())
assert(http_control.poll() == 1 and tap_count == 1, "revocation before execution must not tap")
assert(http_control.stop())
print("runtime_http_control_test: PASS")
