-- Validate the system worker routing, request bounds and cancellation with a fake thread.
local queue, queued, sent, stop_count, now = nil, nil, nil, 0, 100
local thread = { sync = {} }
function thread.sync.queue_create(name, opts)
    assert(queue == nil and opts.depth == 1 and opts.item_size == 4096)
    queue = name
    return true
end
function thread.sync.queue_recv(name, wait)
    assert(name == queue and wait == 0)
    local value = queued
    queued = nil
    if value then return value end
    return nil, "timeout"
end
function thread.sync.queue_delete(name)
    assert(name == queue and queued == nil)
    queue = nil
    return true
end
function thread.start(path, args, options)
    assert(path == "/system-release/system/net/request_worker.lua")
    assert(args.queue == queue and options.name == queue and options.replace == false)
    sent = args.request
    return true
end
function thread.stop(_, wait)
    assert(wait == 0)
    stop_count = stop_count + 1
    return true
end
local adapter = assert(require("system.net.espclaw_requests").new("/system-release", thread, {
    decode = function(s) assert(s == "fixture"); return { status = 200, body = "ok" } end,
}, function() return now end))
local net = require("system.net.request")
assert(net.set_adapter(adapter))
local api = require("api.network")
local permissions = require("core.permissions")
local function app(gen)
    local res = assert(require("core.resources").new(gen))
    return api.new(permissions.foreground({ manifest = {} }, res), res), res
end
local a, res_a = app(1)
local b = app(2)
local function done() error("must not call cancelled App") end
local result, err = a.get("http://example.test", done)
assert(not result and err.code == "E_INVALID_ARG")
result, err = a.request({url="https://example.test",headers={Host="other.test"}}, done)
assert(not result and err.code == "E_INVALID_ARG")
local id = assert(a.request({url="https://example.test", method="POST", body="hello",
    headers={ ["Content-Type"]="text/plain" }}, done))
assert(sent.body == "hello" and sent.headers["content-type"] == "text/plain")
assert(b.cancel(id) == false and stop_count == 0)
local duplicate, busy = b.get("https://example.test", done)
assert(not duplicate and busy.code == "E_BUSY")
assert(res_a:release_all() and queue == nil and stop_count == 1)
local observed
assert(b.get("https://example.test", function(response, why) observed = response or why end))
net.poll()
assert(not observed)
queued = "fixture"
net.poll()
assert(observed.status == 200 and observed.body == "ok" and queue == nil)
observed = nil
assert(b.get("https://example.test", function(response, why) observed = response or why end))
now = now + 6500
net.poll()
assert(observed.code == "E_TIMEOUT" and stop_count == 2 and queue == nil)
print("app_https_test: PASS")
