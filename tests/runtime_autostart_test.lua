local files, values, next_json = {}, {}, 0
local write_failure, rename_failure = nil, nil

package.preload.storage = function()
    return {
        join_path = function(a, b) return a .. "/" .. b end,
        get_root_dir = function() return "/nand" end,
        exists = function(path) return files[path] ~= nil end,
        stat = function(path)
            local value = files[path]
            if value == nil then error("stat failed: missing path") end
            return { type = value == "<directory>" and "dir" or "file" }
        end,
        read_file = function(path) return files[path] end,
        mkdir = function(path) files[path] = files[path] or "<directory>"; return true end,
        write_file = function(path, body)
            if write_failure == "throw" then error("injected write failure") end
            if write_failure == "nil" then return nil end
            if write_failure == "false" then return false end
            files[path] = body
            return true
        end,
        rename = function(old_path, new_path)
            if rename_failure == "throw" then error("injected rename failure") end
            if rename_failure == "nil" then return nil end
            if rename_failure == "false" then return false end
            assert(files[old_path] ~= nil)
            files[new_path], files[old_path] = files[old_path], nil
            return true
        end,
    }
end

package.preload.json = function()
    return {
        encode = function(value)
            next_json = next_json + 1
            local key = "@json:" .. next_json
            values[key] = value
            return key
        end,
        decode = function(text)
            return assert(values[text], "invalid JSON fixture")
        end,
    }
end

local autostart = require("core.autostart")
local root = "/nand"
local runtime = root .. "/loom-os-runtime"
local config_path = runtime .. "/autostart.json"
local bootstrap_path = runtime .. "/bootstrap.lua"
assert(autostart.configure({ data_root = root }))

local status = assert(autostart.status())
assert(status.enabled == false and status.available == false)
assert(status.bootstrap_path == bootstrap_path)

files[bootstrap_path] = "return { action = 'exit' }"
status = assert(autostart.status())
assert(status.enabled == false and status.available == true)
assert(autostart.set_enabled(true))
status = assert(autostart.status())
assert(status.enabled == true and values[files[config_path]].enabled == true)
assert(autostart.set_enabled(false))
assert(autostart.status().enabled == false)
assert(autostart.set_enabled("true") == nil)

files[config_path] = "@json:bad-schema"
values["@json:bad-schema"] = { schema = 2, enabled = true }
local invalid, invalid_err = autostart.status()
assert(invalid == nil and invalid_err.code == "E_IO")

-- Reject malformed shape and bounded input without silently enabling.
files[config_path] = "bad-type"
values["bad-type"] = { schema = 1, enabled = "true" }
invalid, invalid_err = autostart.status()
assert(invalid == nil and invalid_err.code == "E_IO")
files[config_path] = string.rep("x", 257)
invalid, invalid_err = autostart.status()
assert(invalid == nil and invalid_err.code == "E_IO")

-- Persistence errors must not be reported as successful setting changes.
files[config_path] = "@json:known-good"
values["@json:known-good"] = { schema = 1, enabled = false }
local saved, save_err
for _, failure in ipairs({ "nil", "false", "throw" }) do
    write_failure = failure
    saved, save_err = autostart.set_enabled(true)
    assert(saved == nil and save_err.code == "E_IO")
end
write_failure = nil
for _, failure in ipairs({ "nil", "false", "throw" }) do
    rename_failure = failure
    saved, save_err = autostart.set_enabled(true)
    assert(saved == nil and save_err.code == "E_IO")
end
assert(autostart.status().enabled == false)
rename_failure = nil

files[bootstrap_path] = nil
saved, save_err = autostart.set_enabled(true)
assert(saved == nil and save_err.code == "E_NOT_FOUND")
print("runtime_autostart_test: PASS")
