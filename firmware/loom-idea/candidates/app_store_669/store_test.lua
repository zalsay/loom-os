local apps=require("core.apps")
local storage=require("storage")
local backend=require("core.app_backend")
local update=require("core.app_update").new(backend)
local base=store("source")
assert(base==os.getenv("TEST_ORIGIN") and store("source")=="")
assert(apps.store_source(base) and apps.store_source()==base)
assert(store("http://bad.example/store")==400)
assert(store(base)==2)
store("")
worker()
assert(store()==0)
local function get(digest,want)
    assert(store(base,digest)==2 and store(base)==409)
    worker()
    local code,kb,body=store()
    assert(code==(want or 200),code)
    return body
end
local function catalog()
    local list=assert(apps.store_list(get()))
    assert(#list==2)
    return list
end
local id="org.loom-os.reef.lite"
for _,item in ipairs(catalog()) do
    assert(apps.store_action(item)=="Install")
    local data=get(item.sha256)
    local result,err=apps.install_store(data,item,"Install")
    assert(result,err and err.message)
    assert(update.confirm(item.id,item.version))
    assert(not storage.exists("http-inbox/"..item.id..".json"))
end
local function rescan()
    local listdir=storage.listdir
    storage.listdir=function(dir)
        if dir=="apps" then return {id,"org.loom-os.noel.lite","org.loom-os.reef"} end
        return listdir(dir)
    end
    assert(apps.scan())
    storage.listdir=listdir
end
rescan()
assert(apps.get(id).manifest.version=="1.1.0")
assert(os.execute(os.getenv("TEST_UPDATE")))
local list=catalog()
local item=list[1]
assert(item.id==id and apps.store_action(item)=="Update" and apps.store_action(list[2])=="Open")
local invalid=("a"):rep(64)
assert(not get(invalid,502))
assert(not get(("b"):rep(64),422))
assert(apps.get(id).manifest.version=="1.1.0")
local data=get(item.sha256)
assert(not apps.install_store(data,list[2],"Update"))
local result,err=apps.install_store(data,item,"Update")
assert(result,err and err.message)
assert(apps.get(id).pending_update and apps.store_action(item)=="Open")
assert(not apps.install_store(data,item,"Update"))
local state=backend.read_state(id)
assert(state.active_version=="1.1.0" and state.pending_version=="1.2.0")
assert(update.rollback(id)=="1.1.0")
rescan()
assert(apps.get(id).manifest.version=="1.1.0")
assert(os.execute(os.getenv("TEST_NEXT")))
item=catalog()[1]
assert(apps.install_store(get(item.sha256),item,"Update"))
assert(update.confirm(id,"1.3.0"))
rescan()
assert(apps.get(id).manifest.version=="1.3.0" and backend.read_state(id).previous_version=="1.1.0")
print("PASS real publisher, 2 App downloads, launch state, missing object, mismatch, pending, rollback 1.2 -> 1.1, confirmed update 1.3")
