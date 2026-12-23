-- Test the Agent/launcher package policy without touching the device or disk.
local base = "/nand/loom-os"
local files, state, decoded, staged = {}, {}, {}, 0
local function add(id, permissions, services)
    local pkg = { manifest = { id = id, name = id, schema = 1, api = "0.1",
        version = "1.0.0", min_loom_os = "0.1.0", entry = "main.lua",
        permissions = permissions, services = services },
        files = {{ path = "main.lua", content = "return {}" }} }
    decoded[id] = pkg
    files[base .. "/packages/" .. id .. ".json"] = id
end
add("org.test.allowed", { network = true, sensor = true, microphone = true, gpio = true, i2c = true })
add("org.test.none")
add("org.test.privileged", { agent = true })
add("org.test.service", nil, {})
package.loaded.storage = {
    join_path = function(...) return table.concat({...}, "/") end,
    exists = function(path) return files[path] ~= nil or path == base .. "/packages" end,
    stat = function(path) if files[path] then return { type = "file", size = #files[path] } end end,
    read_file = function(path) return files[path] end,
    listdir = function(path)
        if path == base .. "/packages" then
            return { "org.test.allowed.json", "org.test.none.json", "org.test.privileged.json", "org.test.service.json" }
        end
        return {}
    end,
}
package.loaded.json = { decode = function(text) return assert(decoded[text]) end }
package.loaded["core.paths"] = {
    resolve = function() return { root = base, apps = base .. "/apps" } end,
    ensure_layout = function() return true end,
}
package.loaded["core.app_backend"] = { read_state = function(id) return state[id] end }
package.loaded["core.app_update"] = { new = function() return { install = function(pkg)
    staged = staged + 1
    local id, version = pkg.manifest.id, pkg.manifest.version
    local dir = base .. "/apps/" .. id .. "/releases/" .. version
    state[id] = {pending_version=version}
    files[dir .. "/main.lua"] = pkg.files[1].content
    files[dir .. "/manifest.json"] = id .. ":manifest"
    decoded[id .. ":manifest"] = pkg.manifest
    return { id = id, version = version }
end } end }

local apps = require("core.apps")
assert(apps.scan())
local catalog = assert(apps.available())
assert(#catalog == 2 and catalog[1].id == "org.test.allowed" and catalog[2].id == "org.test.none")
for _, id in ipairs({"org.test.privileged", "org.test.service"}) do
    local result, err = apps.install_local(id)
    assert(result == nil and err.code == "E_PERMISSION")
end
assert(staged == 0)
local control = require("core.control_modules")
local result = assert(control.dispatch("apps", "install", { app_id = "org.test.allowed" }))
assert(result.id == "org.test.allowed" and staged == 1)
assert(apps.get(result.id).pending_version == "1.0.0")
local duplicate, err = apps.install_local(result.id)
assert(duplicate == nil and err.code == "E_EXISTS" and staged == 1)
print("local_package_defaults_test: PASS")
