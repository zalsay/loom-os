-- Offline lifecycle harness for generated schema-2 owned probe entries.
-- Usage: lua tests/mosaico_owned_probe_entry_v2_test.lua ENTRY.lua [mode]
local entry_path = assert(arg and arg[1], "generated entry path required")
local f = assert(io.open(entry_path, "rb")); local source = f:read("*a"); f:close()
local NONCE = "a701c402a092"
local RP = "/nand/inbox/v2_" .. NONCE .. "-result.json"
local BP = "/nand/inbox/v2_" .. NONCE .. "-binding.json"
local SOURCE = "/nand/private/PRIVATE_CANARY.lua"
local OUT = "/nand/inbox/b_2679edd93d70-source-export.bin"
local REPORT = "/nand/inbox/b_2679edd93d70-source-export.report"
local MISS = "/nand/inbox/v2_" .. NONCE .. "-missing"
local PENDING = '{"nonce":"'..NONCE..'","schema":2,"state":"PENDING"}\n'
local STARTED = '{"nonce":"'..NONCE..'","schema":2,"state":"STARTED"}\n'
local mode = arg[2] or "three"
local ctx = {result=PENDING, reads=0, writes=0, stats=0, output={}}
local function quote(s)
    s=s:gsub("\\","\\\\"):gsub('"','\\"'):gsub("\n","\\n"):gsub("\r","\\r")
    return '"'..s..'"'
end
local function encode(v)
    if type(v)=="string" then return quote(v) end
    if type(v)=="boolean" or type(v)=="number" then return tostring(v) end
    assert(type(v)=="table")
    local keys={}; for k in pairs(v) do keys[#keys+1]=k end; table.sort(keys)
    local parts={}; for _,k in ipairs(keys) do parts[#parts+1]=quote(k)..":"..encode(v[k]) end
    return "{"..table.concat(parts,",").."}"
end
ctx.storage = {
    read_file=function(path)
        if path==RP then
            ctx.reads=ctx.reads+1
            if ctx.reads==1 and mode=="pending_missing" then return nil end
            if ctx.reads==1 and mode=="pending_foreign" then return "FOREIGN" end
            if ctx.reads==2 and mode=="started_mismatch" then return "FOREIGN_STARTED" end
            if ctx.reads==3 and mode=="owner_changed" then return "FOREIGN_OWNER" end
            if ctx.reads>=4 and mode=="final_read_mismatch" then return "FOREIGN_FINAL" end
            return ctx.result
        end
        if path==BP then return "binding-json" end
        error("PRIVATE_CANARY unexpected read")
    end,
    write_file=function(path,bytes)
        assert(path==RP,"write path must be nonce-owned result slot"); ctx.writes=ctx.writes+1
        if bytes==STARTED and mode=="started_write_false" then ctx.result=bytes; return false end
        if bytes==STARTED and mode=="started_write_throw" then ctx.result=bytes; error("PRIVATE_CANARY started write") end
        if bytes~=STARTED and mode=="final_write_false" then ctx.result=bytes; return false end
        ctx.result=bytes; return true
    end,
    exists=function(path)
        if path==MISS and mode=="contradiction" then return true end
        return false
    end,
    stat=function(path)
        ctx.stats=ctx.stats+1
        if path==SOURCE then return {type="file",size=37} end
        if path==OUT or path==REPORT then return nil,"PRIVATE_CANARY",{code="ENOENT",path=SOURCE} end
        assert(path==MISS)
        if mode=="zero" then return end
        if mode=="one" then return nil end
        if mode=="two" then return nil,"PRIVATE_CANARY" end
        if mode=="explicit_nil" then return nil,"PRIVATE_CANARY",nil end
        if mode=="non_table" then return nil,"PRIVATE_CANARY",false end
        if mode=="unknown" then return nil,"PRIVATE_CANARY",{code="PRIVATE_CANARY_ERRNO",message=SOURCE} end
        if mode=="eacces" then return nil,"PRIVATE_CANARY",{code="EACCES",message=SOURCE} end
        if mode=="eio" then return nil,"PRIVATE_CANARY",{code="EIO"} end
        if mode=="enotdir" then return nil,"PRIVATE_CANARY",{code="ENOTDIR"} end
        if mode=="code_nil" then return nil,"PRIVATE_CANARY",{} end
        if mode=="code_false" then return nil,"PRIVATE_CANARY",{code=false} end
        if mode=="code_unreadable" then return nil,"PRIVATE_CANARY",setmetatable({}, {__index=function() error("PRIVATE_CANARY detail") end}) end
        if mode=="extra" then return nil,"PRIVATE_CANARY",{code="ENOENT"},"secret" end
        if mode=="raise" then error("PRIVATE_CANARY exception") end
        return nil,"PRIVATE_CANARY",{code="ENOENT",path=SOURCE}
    end,
}
ctx.json={decode=function(s) assert(s=="binding-json"); return {schema=mode=="binding_v1" and 1 or 2,source=SOURCE} end,encode=function(v)
    if mode=="encode_throw" then error("PRIVATE_CANARY encoder") end
    return encode(v)
end}
ctx.system={millis=function() error("forbidden clock call") end}
local env={arg={},error=error,ipairs=ipairs,load=load,math=math,next=next,pairs=pairs,pcall=pcall,
    print=function(s) ctx.output[#ctx.output+1]=s end,rawget=rawget,setmetatable=setmetatable,require=function(n)
        if n=="storage" then return ctx.storage elseif n=="json" then return ctx.json elseif n=="system" then return ctx.system end
        error("unexpected module")
    end,select=select,string=string,table=table,tostring=tostring,type=type,io=nil}
env._G=env
local chunk,err=load(source,"@owned-probe-v2.lua","t",env); assert(chunk,err); chunk()
for _,s in ipairs(ctx.output) do assert(#s<=128 and not s:find("PRIVATE_CANARY",1,true) and not s:find(SOURCE,1,true)) end
assert(not ctx.result:find("PRIVATE_CANARY",1,true) and not ctx.result:find(SOURCE,1,true),"raw detail leaked")
if mode=="pending_missing" or mode=="pending_foreign" then
    assert(ctx.writes==0 and ctx.stats==0 and ctx.result==PENDING)
elseif mode=="started_write_false" or mode=="started_write_throw" or mode=="started_mismatch" then
    assert(ctx.writes==1 and ctx.stats==0)
elseif mode=="owner_changed" then
    assert(ctx.writes==1 and ctx.stats>0)
elseif mode=="final_write_false" or mode=="final_read_mismatch" then
    assert(ctx.writes==2 and ctx.stats>0)
elseif mode=="encode_throw" then
    assert(ctx.writes==1 and ctx.stats>0 and ctx.result==STARTED)
else
    assert(ctx.result:find('"schema":2',1,true))
    if mode=="binding_v1" then
        assert(ctx.result:find('"code":"binding_rejected"',1,true) and ctx.stats==0 and ctx.writes==2)
    else
        assert(ctx.result:find('"state":"COMPLETED"',1,true) and ctx.writes==2 and ctx.stats>0)
        print("RESULT="..ctx.result)
    end
end
