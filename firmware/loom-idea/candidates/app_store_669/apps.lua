-- Store packages are consumed in memory; never overwrite a USB or Wi-Fi inbox.
function M.store_source(base)
    local path=storage.join_path(current_paths.root,"app-store.url")
    if not base then
        if storage.exists(path) then return storage.read_file(path) end
        return ""
    end
    return storage.write_file(path,base)
end

function M.store_action(item)
    local record=registry[item.id]
    if not record then return "Install" end
    if record.managed and (manifest.compare_semver(item.version,record.manifest.version) or 0)>0 then
        return record.pending_version and "Open first" or "Update"
    end
    return "Open"
end

function M.store_list(raw)
    local doc=require("json").decode(raw)
    if doc.schema~=1 or type(doc.apps)~="table" or #doc.apps>64 then return nil end
    local seen={}
    for _,item in ipairs(doc.apps) do
        if not manifest.is_valid_app_id(item.id) or #item.id>80 or seen[item.id] or
           type(item.name)~="string" or #item.name==0 or #item.name>96 or
           item.name:find("%c") or not utf8.len(item.name) or
           not manifest.compare_semver(item.version,"0.0.0") or #item.version>32 or
           type(item.sha256)~="string" or #item.sha256~=64 or not item.sha256:match("^[0-9a-f]+$") or
           type(item.size)~="number" or item.size<=0 or item.size>65536 then return nil end
        seen[item.id]=true
    end
    table.sort(doc.apps,function(a,b)
        local x,y=M.store_action(a)=="Update",M.store_action(b)=="Update"
        if x~=y then return x end
        return a.name<b.name
    end)
    return doc.apps
end

function M.install_store(raw,item,action)
    local pkg=checked_package(raw)
    if not pkg or #raw~=item.size or pkg.manifest.id~=item.id or
        pkg.manifest.version~=item.version or pkg.manifest.name~=item.name then
        return nil,errors.new("E_APP_PACKAGE","App differs from listing")
    end
    if M.store_action(item)~=action or (action~="Install" and action~="Update") then
        return nil,errors.new("E_APP_VERSION","App already installed")
    end
    local result,err
    if action=="Update" then
        result,err=app_update.install(pkg)
    else
        result,err=install_selected(item.id,pkg,item)
    end
    if not result then return nil,err end
    return register_install(item.id,result)
end
