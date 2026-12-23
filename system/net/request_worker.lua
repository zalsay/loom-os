-- Fixed system worker. Never runs App source or accepts a destination file.
local input = ... or _G.args
if type(input) ~= "table" or type(input.release_root) ~= "string"
    or type(input.queue) ~= "string" or type(input.request) ~= "table" then return end
package.path = input.release_root .. "/?.lua;" .. input.release_root .. "/?/init.lua;" .. package.path
local thread, json = require("thread"), require("json")
local http = require("system.net.adapters.espclaw_http")
local ok, response = pcall(http.request, input.request)
local result = {}
if ok and type(response) == "table" and type(response.status) == "number"
    and type(response.body) == "string" and #response.body <= 1024 then
    result.status = response.status
    result.body = response.body
end
local encoded, data = pcall(json.encode, result)
thread.sync.queue_send(input.queue,
    encoded and type(data) == "string" and #data <= 4096 and data or "{}", 0)
