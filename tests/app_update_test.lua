local app_update = require("core.app_update")


local states = {}
local releases = {}
local staging = {}
local removed = {}


local backend = {}


function backend.read_state(app_id)
    return states[app_id]
end


function backend.write_state(app_id, state)
    states[app_id] = state
    return true
end


function backend.release_exists(app_id, version)
    return releases[app_id .. ":" .. version] == true
end


function backend.create_staging(app_id, version)
    local path = "staging/" .. app_id .. "-" .. version
    staging[path] = true
    return path
end


function backend.write_package(path, pkg)
    assert(staging[path])
    return true
end


function backend.validate_staging(path, pkg)
    assert(staging[path])
    return true
end


function backend.commit_release(path, app_id, version)
    assert(staging[path])
    staging[path] = nil
    releases[app_id .. ":" .. version] = true
    return true
end


function backend.remove_tree(path)
    staging[path] = nil
    return true
end

function backend.remove_app(app_id)
    if not states[app_id] then return nil, { code = "E_NOT_FOUND", message = "App not installed" } end
    removed[app_id] = true
    states[app_id] = nil
    releases[app_id .. ":1.0.0"] = nil
    releases[app_id .. ":1.1.0"] = nil
    return true
end


local updater = app_update.new(backend)


local pkg_100 = {
    manifest = {
        schema = 1, api = "0.1", min_loom_os = "0.1.0",
        id = "org.loom-os.demo",
        name = "Demo",
        version = "1.0.0",
        entry = "main.lua"
    },
    files = {
        { path = "main.lua", content = "return { on_create = function() end }" }
    }
}


assert(updater.install(pkg_100))
assert(states["org.loom-os.demo"].pending_version == "1.0.0")


assert(updater.confirm("org.loom-os.demo", "1.0.0"))
assert(states["org.loom-os.demo"].active_version == "1.0.0")
assert(states["org.loom-os.demo"].pending_version == nil)

local pkg_110 = {
    manifest = {
        schema = 1, api = "0.1", min_loom_os = "0.1.0",
        id = "org.loom-os.demo",
        name = "Demo",
        version = "1.1.0",
        entry = "main.lua"
    },
    files = {
        { path = "main.lua", content = "return { on_create = function() end }" }
    }
}


assert(updater.install(pkg_110))
assert(states["org.loom-os.demo"].pending_version == "1.1.0")
local pending_remove, pending_err = updater.uninstall("org.loom-os.demo")
assert(pending_remove == nil and pending_err.code == "E_BUSY")


assert(updater.rollback("org.loom-os.demo") == "1.0.0")
assert(states["org.loom-os.demo"].active_version == "1.0.0")
assert(states["org.loom-os.demo"].pending_version == nil)

local uninstalled = assert(updater.uninstall("org.loom-os.demo"))
assert(uninstalled.app_id == "org.loom-os.demo" and uninstalled.removed == true)
assert(removed["org.loom-os.demo"] and states["org.loom-os.demo"] == nil)
local missing, missing_err = updater.uninstall("org.loom-os.demo")
assert(missing == nil and missing_err.code == "E_NOT_FOUND")
local invalid, invalid_err = updater.uninstall("../escape")
assert(invalid == nil and invalid_err.code == "E_INVALID_ARG")


print("app_update_test: PASS")
