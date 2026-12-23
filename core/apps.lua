-- Loom OS core/apps.lua
-- Phase 1 App discovery and registry construction.

local storage = require("storage")
local paths_mod = require("core.paths")
local manifest = require("core.manifest")
local errors = require("core.errors")
local permissions = require("core.permissions")
local app_backend = require("core.app_backend")
local app_update = require("core.app_update").new(app_backend)

local M = {}
local registry = {}
local current_paths = nil

local function entry_name(entry)
    if type(entry) == "string" then
        return entry
    end
    if type(entry) == "table" then
        return entry.name or entry.filename or entry.basename
    end
    return nil
end

local function listdir(path)
    local ok, entries = pcall(storage.listdir, path)
    if not ok then
        return nil, errors.new("E_IO", "failed to list apps directory", {
            path = path,
            cause = tostring(entries),
        })
    end
    if type(entries) ~= "table" then
        return nil, errors.new("E_IO", "storage.listdir returned non-table", { path = path })
    end
    return entries
end

local function clone_registry(src)
    local out = {}
    for id, record in pairs(src) do
        out[id] = record
    end
    return out
end

local function safe_scan_one(apps_root, name, options)
    if type(name) ~= "string" or name == "" or name == "." or name == ".." then
        return nil
    end

    local app_dir = storage.join_path(apps_root, name)
    local state, state_err = app_backend.read_state(name)
    if state_err then
        return { id = nil, dir = app_dir, source_name = name, enabled = false, error = state_err }
    end
    local selected = state and (state.pending_version or state.active_version)
    if state then
        if not selected then return nil end
        if type(selected) ~= "string" or not selected:match("^%d+%.%d+%.%d+$") then
            return { enabled = false, source_name = name, dir = app_dir,
                error = errors.new("E_APP_STATE", "invalid release version") }
        end
        app_dir = storage.join_path(app_dir, "releases", selected)
    end
    local manifest_path = storage.join_path(app_dir, "manifest.json")

    local ok, exists = pcall(storage.exists, manifest_path)
    if not ok or not exists then
        return nil
    end

    local value, err = manifest.load(app_dir, options)
    if value and state and (value.id ~= name or value.version ~= selected) then
        value, err = nil, errors.new("E_APP_STATE", "release identity mismatch")
    end
    if not value and state and state.pending_version and not options.no_rollback then
        local rolled, rollback_err = app_update.rollback(name)
        if rolled then return safe_scan_one(apps_root, name, options) end
        err = rollback_err
    end
    if not value then
        return {
            id = nil,
            dir = app_dir,
            source_name = name,
            enabled = false,
            error = err,
        }
    end

    return {
        id = value.id,
        manifest = value,
        dir = app_dir,
        managed = state ~= nil,
        pending_update = state and state.pending_version and (state.active_version or state.previous_version) ~= nil,
        pending_version = state and state.pending_version,
        enabled = true,
        error = nil,
    }
end

function M.scan(options)
    options = options or {}

    local paths, err = paths_mod.resolve()
    if not paths then
        return nil, err
    end
    local ok
    ok, err = paths_mod.ensure_layout(paths)
    if not ok then
        return nil, err
    end

    local entries
    entries, err = listdir(paths.apps)
    if not entries then
        return nil, err
    end

    local next_registry = {}
    local invalid = {}
    local seen_ids = {}

    for _, raw_entry in ipairs(entries) do
        local name = entry_name(raw_entry)
        local record = safe_scan_one(paths.apps, name, options)
        if record then
            if record.enabled then
                local first = seen_ids[record.id]
                if first then
                    local duplicate = errors.new("E_EXISTS", "duplicate app id", {
                        id = record.id,
                        first_dir = first.dir,
                        second_dir = record.dir,
                    })

                    if first.enabled then
                        first.enabled = false
                        first.error = duplicate
                        invalid[#invalid + 1] = first
                    end

                    record.enabled = false
                    record.error = duplicate
                    invalid[#invalid + 1] = record
                    next_registry[record.id] = nil
                else
                    seen_ids[record.id] = record
                    next_registry[record.id] = record
                end
            else
                invalid[#invalid + 1] = record
            end
        end
    end

    registry = next_registry
    current_paths = paths

    return {
        apps = clone_registry(registry),
        invalid = invalid,
        paths = paths,
    }
end

function M.get(app_id)
    if type(app_id) ~= "string" then
        return nil
    end
    return registry[app_id]
end

function M.list(options)
    options = options or {}
    local out = {}
    for _, record in pairs(registry) do
        if options.include_disabled or record.enabled then
            out[#out + 1] = record
        end
    end
    table.sort(out, function(a, b)
        local an = (a.manifest and a.manifest.name) or a.id or ""
        local bn = (b.manifest and b.manifest.name) or b.id or ""
        return an < bn
    end)
    return out
end

-- Local packages use the foreground defaults. Do not admit system privileges
-- or background services through either the launcher or the Agent bridge.
local function read_package(id)
    if not current_paths or not manifest.is_valid_app_id(id) then
        return nil, errors.new("E_INVALID_ARG", "invalid package id")
    end
    local file = storage.join_path(current_paths.root, "packages", id .. ".json")
    local ok, info = pcall(storage.stat, file)
    if not ok or type(info) ~= "table" or info.type ~= "file"
        or type(info.size) ~= "number" or info.size <= 0 or info.size > 65536 then
        return nil, errors.new("E_APP_PACKAGE", "invalid local package")
    end
    local decoded, pkg = pcall(function()
        local raw = storage.read_file(file)
        if #raw ~= info.size or raw:find("%z") then return nil end
        return require("json").decode(raw)
    end)
    if not decoded or not require("core.app_installer").validate_package(pkg)
        or pkg.manifest.id ~= id then
        return nil, errors.new("E_APP_PACKAGE", "invalid local package")
    end
    local allowed, permission_err = permissions.check_foreground_manifest(pkg.manifest)
    if not allowed then return nil, permission_err end
    return pkg
end

function M.available()
    local out = {}
    if not current_paths then return nil, errors.new("E_BUSY", "App scan required") end
    local dir = storage.join_path(current_paths.root, "packages")
    if not storage.exists(dir) then return out end
    local entries, err = listdir(dir)
    if not entries then return nil, err end
    for _, entry in ipairs(entries) do
        local name = entry_name(entry)
        local id = name and name:match("^(.+)%.json$")
        if id and not registry[id] then
            local pkg = read_package(id)
            if pkg then
                out[#out + 1] = {id = id, name = pkg.manifest.name, version = pkg.manifest.version}
            end
        end
    end
    table.sort(out, function(a, b) return a.id < b.id end)
    return out
end

function M.install_local(id, expected)
    local pkg, err = read_package(id)
    if not pkg then return nil, err end
    if expected and (expected.id ~= id or expected.name ~= pkg.manifest.name
        or expected.version ~= pkg.manifest.version) then
        return nil, errors.new("E_APP_PACKAGE", "package changed since selection")
    end
    if registry[id] or storage.exists(storage.join_path(current_paths.apps, id)) then
        return nil, errors.new("E_EXISTS", "App directory already in use")
    end
    local result, install_err = app_update.install(pkg)
    if not result then return nil, install_err end
    local record = safe_scan_one(current_paths.apps, id, {no_rollback = true})
    if not record or not record.enabled or not record.managed or record.pending_version ~= result.version then
        return nil, errors.new("E_APP_STATE", "installed release unavailable")
    end
    registry[id] = record
    return result
end

-- Validate persisted state before affecting the live App. Never delete flat Apps.
function M.uninstall(id)
    if not manifest.is_valid_app_id(id) then return nil, errors.new("E_INVALID_ARG", "invalid App id") end
    local record = registry[id]
    if not record then return nil, errors.new("E_NOT_FOUND", "App not found") end
    if not record.managed then return nil, errors.new("E_UNSUPPORTED", "not a managed release") end
    local result, err = app_update.uninstall(id, function()
        local runtime = require("core.app_runtime")
        local active = runtime.current()
        if active and active.id == id then
            local stopped, stop_err = runtime.stop("uninstall")
            if not stopped then return nil, stop_err end
        end
        return require("core.service_runner").stop_app(id)
    end)
    if not result then return nil, err end
    registry[id] = nil
    result.running = false
    return result
end

function M.paths()
    return current_paths
end

return M
