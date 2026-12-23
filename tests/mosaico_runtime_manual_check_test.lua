-- Test the actual rendered wrapper, not a reimplementation of its control flow.
local f = assert(io.open(assert(arg[1]), "rb"))
local source = f:read("*a"); f:close()
local nonce = "0123456789ab"
local root = "/nand/inbox/r_" .. nonce
local pending = '{"schema":1,"nonce":"' .. nonce .. '","state":"PENDING"}\n'
local started = '{"schema":1,"nonce":"' .. nonce .. '","state":"STARTED"}\n'
local function case(mode)
    local slot = (mode == "foreign") and "foreign" or pending
    local calls, writes, markers, stored = 0, 0, {}, {}
    local result = {nonce=nonce,runtime_root=root,source_root=root,validator_path=root.."/v.lua",
        status="COMPILE_REQUIRE_ONLY",boot_started=false,marker="LOOM "..nonce.." COMPILE_REQUIRE_ONLY",
        lvgl_initialized=false,indev_registered=false,touch_function_tested=false,
        compile_ok=(mode ~= "compile_failure")}
    if mode == "wrong_nonce" then result.nonce = "000000000000" end
    if mode == "boot_claim" then result.boot_started = true end
    if mode == "ui_claim" then result.lvgl_initialized = true end
    local storage = {
        read_file=function(p)
            if p == root.."/manual-check.json" then return slot end
            assert(p == root.."/result.json", "unexpected read")
            if mode == "missing_result" then return nil end
            return "RESULT"
        end,
        write_file=function(p,b)
            assert(p == root.."/manual-check.json", "unexpected write")
            writes = writes + 1
            if b == started then
                if mode == "start_throw" then error("private error must not escape") end
                if mode == "start_false" then return false end
                slot = (mode == "start_replaced") and "foreign" or b
            else
                slot = b
            end
            return true
        end,
    }
    local json = {encode=function(value)
        local key = "JSON" .. tostring(#stored + 1); stored[#stored+1] = value; return key
    end,decode=function(s) assert(s=="RESULT"); return result end}
    local env
    env = setmetatable({require=function(name)
        if name=="storage" then return storage end
        assert(name=="json", "unexpected module"); return json
    end,print=function(s) markers[#markers+1]=s end,
    loadfile=function(p,m,e)
        assert(p==root.."/v.lua" and m=="t" and getmetatable(e).__index==env, "wrong validator load")
        if mode=="load_failure" then return nil,"private load error" end
        return function()
            calls=calls+1
            if mode=="validator_throw" then error("private validator error") end
            if mode=="owner_changed" then slot="foreign" end
        end
    end}, {__index=_G})
    -- _G must be the simulated device environment, not the host global table.
    env._G=env
    assert(load(source,"@actual-manual-runtime-check","t",env))()
    local expected_calls = ({foreign=0,start_throw=0,start_false=0,start_replaced=0,load_failure=0})[mode]
    assert(calls==(expected_calls or 1), mode..": wrong validator count")
    if mode=="foreign" then assert(writes==0 and #stored==0)
    elseif mode:match("^start_") then assert(writes==1 and #stored==0)
    elseif mode=="owner_changed" then assert(writes==1 and #stored==0)
    else
        assert(writes==2 and #stored==1)
        local r=stored[1]
        assert(r.runtime_boot_requested==false and r.install_requested==false and r.autostart_requested==false)
        if mode=="success" or mode=="compile_failure" then
            assert(r.state=="COMPLETED" and r.code=="validator_returned")
            -- Not a Runtime PASS; raw compile failure remains for host validation.
        else assert(r.state=="ERROR") end
    end
    local old_calls,old_writes=calls,writes
    assert(load(source,"@second-manual-runtime-check","t",env))()
    if mode~="start_throw" and mode~="start_false" then
        assert(calls==old_calls and writes==old_writes, "non-PENDING slot was reused")
    else assert(calls==0) end
    for _,s in ipairs(markers) do assert(not s:find("private",1,true), "private error leaked") end
end
for _,mode in ipairs({"success","foreign","start_throw","start_false","start_replaced","load_failure",
    "validator_throw","missing_result","wrong_nonce","boot_claim","ui_claim","owner_changed","compile_failure"}) do case(mode) end
print("MANUAL_RUNTIME_ENTRY_PASS 13 scenarios; memory-only device APIs")
