-- A failed first launch rolls back to an empty state but retains the release.
-- Re-arm only the package selected in Install, without touching its files or data.
local function identical(a, b)
    if type(a) ~= "table" then return a == b end
    if type(b) ~= "table" then return false end
    for k,v in pairs(a) do if not identical(v, b[k]) then return false end end
    for k in pairs(b) do if a[k] == nil then return false end end
    return true
end

local function matches_release(root, pkg)
    local join = storage.join_path
    if storage.exists(join(root,"manifest.json")) then return false end
    local raw = storage.read_file(join(root,"state.json"))
    if not raw:match("^%s*{%s*}%s*$") then return false end
    local dir = join(root, "releases", pkg.manifest.version)
    local saved = require("json").decode(storage.read_file(join(dir,"manifest.json")))
    if not identical(saved, pkg.manifest) then return false end
    local dirs = { [dir] = true }
    local expected = { [join(dir,"manifest.json")] = true }
    for _,file in ipairs(pkg.files) do
        local path = join(dir,file.path)
        if storage.read_file(path) ~= file.content then return false end
        expected[path] = true
        for prefix in file.path:gmatch("()/") do
            local sub = join(dir,file.path:sub(1,prefix-1))
            dirs[sub], expected[sub] = true, true
        end
    end
    for folder in pairs(dirs) do
        for _,entry in ipairs(assert(listdir(folder))) do
            local name = entry_name(entry)
            if name ~= "." and name ~= ".." and not expected[join(folder,name)] then return false end
        end
    end
    return app_backend.validate_staging(dir,pkg)
end

local function install_selected(id, pkg, selected)
    local root = storage.join_path(current_paths.apps,id)
    if not registry[id] then
        if not storage.exists(root) then return app_update.install(pkg) end
        if selected then
            local ok, matches = pcall(matches_release,root,pkg)
            if ok and matches then
                local version = pkg.manifest.version
                local saved, err = app_backend.write_state(id,{pending_version=version})
                if not saved then return nil, err end
                return {app_id=id, version=version, pending=true}
            end
        end
    end
    return nil, errors.new("E_EXISTS", "App directory already in use")
end
