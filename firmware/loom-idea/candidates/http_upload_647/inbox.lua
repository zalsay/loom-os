-- Called only by the resident launcher, never the HTTP thread.
function M.check_upload(raw)
    if not current_paths then error("storage not ready") end
    if not utf8.len(raw) then return false end
    local pkg = require("json").decode(raw)
    if not require("core.app_installer").validate_package(pkg)
        or not permissions.check_foreground_manifest(pkg.manifest) then return false end
    local id = pkg.manifest.id
    if #id > 80 or #pkg.manifest.name > 96 or pkg.manifest.name:find("%c") then return false end
    local files = {}
    for _, file in ipairs(pkg.files) do files[file.path] = true end
    if not manifest.validate(pkg.manifest, current_paths.apps, {package_files = files}) then
        return false
    end
    if registry[id] or storage.exists(storage.join_path(current_paths.apps, id))
        or storage.exists(storage.join_path(current_paths.root, "packages", id .. ".json")) then
        return 409
    end
    return id
end

function M.available()
    local out, seen = {}, {}
    if not current_paths then return nil, errors.new("E_BUSY", "App scan required") end
    for _, source in ipairs({"packages", "http-inbox"}) do
        local dir = storage.join_path(current_paths.root, source)
        if storage.exists(dir) then
            local entries, err = listdir(dir)
            if not entries then return nil, err end
            for _, entry in ipairs(entries) do
                local name = entry_name(entry)
                local id = name and name:match("^(.+)%.json$")
                if id and not registry[id] and not seen[id] then
                    seen[id] = true
                    local pkg = read_package(id, source)
                    if pkg then
                        out[#out + 1] = {id = id, name = pkg.manifest.name,
                            version = pkg.manifest.version, source = source}
                    end
                end
            end
        end
    end
    table.sort(out, function(a, b) return a.id < b.id end)
    return out
end
