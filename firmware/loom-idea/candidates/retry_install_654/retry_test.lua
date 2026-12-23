local backend=require("core.app_backend")
    local update=require("core.app_update").new(backend)
    local old=storage.listdir
    local root="apps/"..id
    local release=root.."/releases/"..items[1].version
    local extra
    storage.listdir=function(dir)
        if dir=="apps" then return {{name=id}} end
        if dir==release then return {"main.lua","manifest.json",{name="lib"}} end
        if dir==release.."/lib" then return {"lagoon.lua","sprites.lua", extra} end
        return old(dir)
    end
    local function refused(selection)
        local success, e=apps.install_local(id,selection)
        assert(not success and e.code=="E_EXISTS",e and e.message)
    end
    assert(update.rollback(id))
    assert(apps.scan())
    assert(not apps.get(id) and #apps.available()==1)
    local state=root.."/state.json"
    local empty=storage.read_file(state)
    print("First launch rolled back; state:",empty)
    if OLD_SYSTEM then
        refused(items[1])
        print("PASS reproduced 652 E_EXISTS")
        return
    end
    assert(not apps.install_local(id))
    for _,bad in ipairs({'[]','bad','{"active_version":"1.0.0"}','{"pending_version":"1.0.0"}','{"previous_version":"1.0.0"}'}) do
        storage.write_file(state,bad)
        refused(items[1])
        assert(storage.read_file(state)==bad)
    end
    storage.write_file(state,empty)
    storage.write_file(root.."/manifest.json","{}")
    refused(items[1])
    assert(os.remove(root.."/manifest.json"))
    for _,name in ipairs({"lib/lagoon.lua","manifest.json"}) do
        local path=release.."/"..name
        local content=storage.read_file(path)
        storage.write_file(path,name=="manifest.json" and "{}" or "return {}")
        refused(items[1])
        storage.write_file(path,content)
    end
    extra="old.lua"
    refused(items[1])
    extra=nil
    local original=storage.write_file
    storage.write_file=function(path,data)
        assert(path==state,"unexpected write: "..path)
        return original(path,data)
    end
    for cycle=1,2 do
        local selected=assert(apps.available()[1])
        local retry,problem=apps.install_local(id,selected)
        assert(retry,problem and problem.code)
        assert(retry.pending and apps.get(id).pending_version==selected.version)
        refused(selected)
        if cycle==1 then assert(update.rollback(id))
        else assert(update.confirm(id,selected.version)) end
        assert(apps.scan())
    end
    assert(apps.get(id) and not apps.get(id).pending_version and #apps.available()==0)
    refused(items[1])
    print("PASS 654 reselect twice, confirm, no release/data writes; reject extra or changed files, flat, duplicate and invalid state")
