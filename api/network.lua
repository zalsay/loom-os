local permissions = require("core.permissions")
local requests = require("system.net.request")
local errors = require("core.errors")
local M = {}
function M.new(record, resources)
    local api = {}
    local owned = {}
    function api.request(options, callback)
        local ok, err = permissions.check(record, "network")
        if not ok then return nil, err end
        if type(callback) ~= "function" then
            return nil, errors.new("E_INVALID_ARG", "callback required")
        end
        if type(options) ~= "table" or options.method == "DOWNLOAD" or options.save_path then
            return nil, errors.new("E_INVALID_ARG", "download requires a private storage adapter")
        end
        if not resources:is_active() then return nil, errors.new("E_CANCELLED", "App stopped") end
        local id
        local wrapped = resources:guard(function(...)
            owned[id] = nil
            resources:remove("network_requests", id, false)
            return callback(...)
        end)
        local request_err
        id, request_err = requests.create(options, wrapped)
        if not id then return nil, request_err end
        owned[id] = true
        local entry, track_err = resources:add("network_requests", id, function(key)
            owned[key] = nil
            requests.cancel(key)
            return true
        end)
        if not entry then requests.cancel(id); return nil, track_err end
        return id
    end
    function api.get(url, callback) return api.request({ method = "GET", url = url }, callback) end
    function api.cancel(id)
        if type(id) ~= "number" or not owned[id] then return false end
        owned[id] = nil
        resources:remove("network_requests", id, false)
        return requests.cancel(id)
    end
    return api
end
return M
