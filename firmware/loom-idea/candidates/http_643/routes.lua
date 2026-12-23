-- Only the resident launcher has the native bridge. Apps receive two closures.
local bridge, routes, count = nil, {}, 0
local formats = {text=1, json=2, html=3}

function M.attach_http(owner)
    if owner and owner.http_routes then bridge = owner end
end

local function extend(api, record, resources)
    local manifest = record.manifest or {}
    local grant = (manifest.permissions or {}).network
    local owned = {}
    local function remove(key)
        local route = owned[key]
        if not route or routes[key] ~= route then return false end
        owned[key], routes[key] = nil, nil
        count = count - 1
        bridge.http_routes(count > 0)
        return true
    end
    function api.serve(name, handler, method)
        method = method or "GET"
        if not resources:is_active() then return nil, errors.new("E_CANCELLED", "App stopped") end
        if not bridge then return nil, errors.new("E_UNSUPPORTED", "HTTP server unavailable") end
        if type(grant) ~= "table" or grant.enabled ~= true or grant.serve ~= true or
           not permissions.check(record, "network") then
            return nil, errors.new("E_PERMISSION", "network.serve required")
        end
        if type(name) ~= "string" or #name > 48 or not name:match("^[%w][%w_-]*$") or
           (method ~= "GET" and method ~= "POST") or type(handler) ~= "function" or
           type(manifest.id) ~= "string" or #manifest.id > 80 or not manifest.id:match("^[a-z][a-z0-9.-]+$") then
            return nil, errors.new("E_INVALID_ARG", "Invalid HTTP route")
        end
        local path = "/loom/apps/" .. manifest.id .. "/" .. name
        local key = method .. path
        if routes[key] then return nil, errors.new("E_EXISTS", "Route already registered") end
        if count >= 8 then return nil, errors.new("E_BUSY", "HTTP route limit") end
        local entry, err = resources:add("listeners", key, remove)
        if not entry then return nil, err end
        local route = resources:guard(handler)
        owned[key], routes[key] = route, route
        count = count + 1
        bridge.http_routes(true)
        return path
    end
    function api.unserve(path, method)
        if type(path) ~= "string" or (method and method ~= "GET" and method ~= "POST") then return false end
        local key = (method or "GET") .. path
        if not owned[key] then return false end
        return resources:remove("listeners", key, true)
    end
end

function M.poll_http()
    if not bridge or count == 0 then return end
    local ticket, method, path, query, body = bridge.http_take()
    if not ticket then return end
    local handler = routes[method .. path]
    if not handler then return bridge.http_reply(ticket, 404, 1, "Not found") end
    local output, kind, status = handler({method=method, path=path, query=query, body=body})
    status = status or 200
    local format = formats[kind or "text"]
    if type(output) ~= "string" or #output > 4096 or not format or
       (status ~= 200 and status ~= 400 and status ~= 404 and status ~= 409) then
        return bridge.http_reply(ticket, 500, 1, "App request failed")
    end
    bridge.http_reply(ticket, status, format, output)
end
