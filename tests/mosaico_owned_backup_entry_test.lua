-- Load the actual rendered entry, then replace IO/storage/json only in memory.
local load_entry = assert(loadfile(arg[1]))
local nonce = assert(arg[2])
local original_io, original_require, original_print = io, require, print
local prefix = "/nand/inbox/owned-backup-" .. nonce
local function pending(role) return "schema=1\nversion=1\nnonce=" .. nonce .. "\nrole=" .. role .. "\nstate=PENDING\n" end
for _, scenario in ipairs({"success", "binding_bad", "binding_oversize", "binding_read_error", "binding_close_error", "foreign_slot", "source_unknown"}) do
    local files = {[prefix .. ".binding.json"]="binding", [prefix .. ".bin"]=pending("output"),
        [prefix .. ".report"]=pending("report"), ["/nand/private/source.lua"]="abc"}
    if scenario == "foreign_slot" then files[prefix .. ".bin"] = "foreign" end
    local writes, source_reads, output, handles = 0, 0, {}, {}
    local storage = {stat=function(path)
        if scenario == "source_unknown" and path == "/nand/private/source.lua" then return nil,"private detail" end
        if path == prefix .. ".binding.json" and scenario == "binding_oversize" then return {type="file",size=2049} end
        local body=files[path]; if not body then return nil,"private detail" end
        return {type="file",size=#body}
    end}
    io = {open=function(path,mode)
        assert(path == prefix .. ".binding.json" or path == prefix .. ".bin" or path == prefix .. ".report" or path == "/nand/private/source.lua")
        assert(mode=="rb" or mode=="wb")
        if mode=="wb" then
            assert(path==prefix..".bin" or path==prefix..".report")
            files[path]=""; writes=writes+1
        end
        if path=="/nand/private/source.lua" then assert(mode=="rb"); source_reads=source_reads+1 end
        local cursor, h=1,{}
        handles[#handles+1]=h
        function h:read(count)
            assert(type(count)=="number" and count<=2049)
            if scenario=="binding_read_error" and path==prefix..".binding.json" then error("private detail") end
            local b=files[path] or ""; if cursor>#b then return nil end
            local part=b:sub(cursor,cursor+count-1); cursor=cursor+#part; return part
        end
        function h:write(body) files[path]=files[path]..body; return self end
        function h:flush() return true end
        function h:close()
            self.closed=true
            if scenario=="binding_close_error" and path==prefix..".binding.json" then return nil,"private detail" end
            return true
        end
        return h
    end}
    require=function(name)
        if name=="storage" then return storage end
        if name=="system" then return {millis=function() return 1000 end} end
        if name=="json" then return {decode=function(body)
            assert(body=="binding")
            return {schema=1,nonce=scenario=="binding_bad" and "bad" or nonce,source="/nand/private/source.lua"}
        end} end
        error("unexpected require")
    end
    print=function(value) output[#output+1]=value end
    assert(pcall(load_entry))
    for _,handle in ipairs(handles) do assert(handle.closed) end
    assert(#output==1 and not output[1]:find("private",1,true))
    if scenario=="success" then
        assert(files[prefix..".bin"]=="abc" and writes==3 and source_reads==1)
        assert(files[prefix..".report"]:find("state=COMPLETED",1,true))
        assert(files[prefix..".report"]:find("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",1,true))
        assert(output[1]=="LOOM_BACKUP_"..nonce.."_completed")
        local before=writes; assert(pcall(load_entry)); assert(writes==before)
    else assert(writes==0 and source_reads==0) end
end
io, require, print = original_io, original_require, original_print
print("OWNED_BACKUP_ENTRY_PASS 7 scenarios; actual rendered exporter; no real device")
