-- Nonblocking App HTTPS jobs. Only the Runtime can choose the worker path.
local errors = require("core.errors")
local M = {}
local METHOD = { GET = true, HEAD = true, POST = true, PUT = true, PATCH = true, DELETE = true }

local function fail(code, message) return nil, errors.new(code, message) end

local function request_options(p)
    local method = p.method or "GET"
    if type(method) ~= "string" or not METHOD[method] or type(p.url) ~= "string"
        or #p.url > 512 or not p.url:match("^https://[^/%?#]+")
        or p.url:find("[%c%s]") then return fail("E_INVALID_ARG", "bounded HTTPS request required") end
    if p.body ~= nil and (type(p.body) ~= "string" or #p.body > 2048 or p.body:find("%z")) then
        return fail("E_INVALID_ARG", "expected text request body up to 2048 bytes")
    end
    local headers, count = {}, 0
    if p.headers ~= nil then
        if type(p.headers) ~= "table" then return fail("E_INVALID_ARG", "headers must be an object") end
        for k, v in pairs(p.headers) do
            count = count + 1
            if count > 8 or type(k) ~= "string" or #k > 48 or not k:match("^[%w%-]+$")
                or type(v) ~= "string" or #v > 192 or v:find("[%c]") then
                return fail("E_INVALID_ARG", "invalid request header")
            end
            local key = k:lower()
            if key == "host" or key == "content-length" or key == "transfer-encoding" or headers[key] then
                return fail("E_INVALID_ARG", "request header is managed by the transport")
            end
            headers[key] = v
        end
    end
    return { url = p.url, method = method, body = p.body, headers = count > 0 and headers or nil,
        timeout_ms = 3000, max_body_bytes = 1024 }
end

function M.new(root, thread, json, clock)
    if type(root) ~= "string" or root:sub(1, 1) ~= "/" or type(clock) ~= "function"
        or type(thread) ~= "table" or type(thread.sync) ~= "table"
        or type(json) ~= "table" or type(json.decode) ~= "function" then return nil end
    local sync = thread.sync
    if type(thread.start) ~= "function" or type(thread.stop) ~= "function"
        or type(sync.queue_create) ~= "function" or type(sync.queue_delete) ~= "function"
        or type(sync.queue_recv) ~= "function" then return nil end
    local active, retired, sequence = nil, nil, 0
    local out = {}

    local function collect(queue)
        pcall(sync.queue_recv, queue, 0)
        local ok, deleted = pcall(sync.queue_delete, queue)
        return ok and deleted == true
    end

    local function finish(job, stop)
        active = nil
        if stop then pcall(thread.stop, job.name, 0) end
        if not collect(job.name) then retired = job.name end
    end

    function out.start(p)
        if retired and collect(retired) then retired = nil end
        if active or retired then return fail("E_BUSY", "an App HTTPS job is already active") end
        local options, err = request_options(p)
        if not options then return nil, err end
        local clock_ok, now = pcall(clock)
        if not clock_ok or type(now) ~= "number" or now ~= now or now < 0 or now >= math.huge then
            return fail("E_IO", "App network clock unavailable")
        end
        sequence = sequence + 1
        local name = ("loom_net_%x_%x"):format(math.floor(now), sequence)
        local ok, created = pcall(sync.queue_create, name, { depth = 1, item_size = 4096 })
        if not ok or created ~= true then return fail("E_IO", "cannot create App network queue") end
        local job = { name = name, deadline = now + 6500 }
        local started, result = pcall(thread.start, root .. "/system/net/request_worker.lua",
            { release_root = root, queue = name, request = options },
            { name = name, exclusive = "loom_app_https", timeout_ms = 6000, replace = false })
        if not started or result ~= true then
            finish(job, false)
            return fail("E_IO", "cannot start App network worker")
        end
        active = job
        return job
    end

    function out.poll(job)
        if active ~= job then return true, fail("E_CANCELLED", "App request cancelled") end
        local received, data, err = pcall(sync.queue_recv, job.name, 0)
        if received and type(data) == "string" then
            finish(job, false)
            local decoded, response = pcall(json.decode, data)
            if decoded and type(response) == "table" and type(response.status) == "number"
                and type(response.body) == "string" then return true, response end
            return true, fail("E_IO", "App HTTPS request failed")
        end
        local clock_ok, now = pcall(clock)
        if not received or not clock_ok or (err ~= nil and err ~= "timeout")
            or type(now) ~= "number" or now ~= now or now >= job.deadline then
            finish(job, true)
            return true, fail("E_TIMEOUT", "App HTTPS response unavailable")
        end
        return false
    end

    function out.cancel(job)
        if active == job then finish(job, true) end
        return true
    end
    return out
end

return M
