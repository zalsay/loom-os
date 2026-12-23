local storage = {
    get_root_dir = function() return "." end,
    join_path = function(...)
        return (table.concat({...}, "/"):gsub("^%./loom%-os/", ""))
    end,
    exists = function(path)
        if path=="packages/org.usb.json" then return true end
        local f = io.open(path, "rb")
        if f then f:close(); return true end
        return false
    end,
    listdir = function(dir)
        if dir=="http-inbox" then return {".pending","org.example.counter.json"} end
        return {}
    end,
    mkdir = mkdir_host,
    rename = os.rename,
    remove = os.remove,
    read_file = function(path)
        local f = assert(io.open(path, "rb"))
        local s = f:read("*a")
        f:close()
        return s
    end,
    write_file = function(path, data)
        local f = assert(io.open(path,"wb"))
        assert(f:write(data))
        return f:close()
    end
}
storage.stat=function(path) return {type="file",size=#storage.read_file(path)} end
package.loaded.storage=storage
local apps = require("core.apps")
assert(apps.scan())
function poll()
    upload_poll(apps.check_upload)
end
function verify_install()
    local pkg = storage.read_file("http-inbox/org.example.counter.json")
    assert(pkg==storage.read_file("counter.json")..(" "):rep(65536-#storage.read_file("counter.json")))
    local items = assert(apps.available())
    assert(#items==1 and items[1].name=="LAN Counter" and items[1].source=="http-inbox")
    local id=items[1].id
    assert(not apps.get(id) and not storage.exists("apps/"..id))
    local result,err=apps.install_local(id,items[1])
    assert(result, err and (err.code..": "..err.message))
    assert(apps.get(id).manifest.name=="LAN Counter" and #apps.available()==0)
    assert(apps.check_upload(pkg)==409)
    print("PASS local catalog, no implicit installation, explicit install and installed-ID conflict")
end
