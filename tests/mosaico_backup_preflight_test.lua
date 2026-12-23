-- In-memory contracts only. Every source open and non-diagnostic write is fatal.
local module_path, entry_path, nonce = assert(arg[1]), assert(arg[2]), assert(arg[3])
local load_module, load_entry = assert(loadfile(module_path)), assert(loadfile(entry_path))
local original_io, original_require, original_print = io, require, print
local prefix = "/nand/inbox/owned-backup-" .. nonce
local report = "/nand/inbox/backup-preflight-" .. nonce .. ".report"
local source = "/nand/private/never-open-source.lua"
local function marker(role,state)
    return "schema=1\nversion=1\nnonce="..nonce.."\nrole="..role.."\nstate="..state.."\n"
end
local scenarios = {
    {"ready","ready","prerequisites_ready"},
    {"clock_missing","clock","clock_unavailable"}, {"clock_failed","clock","clock_failed"},
    {"clock_nan","clock","clock_failed"}, {"clock_backward","clock","clock_failed"},
    {"clock_timeout","clock","time_budget_exceeded"},
    {"binding_unknown","binding","binding_stat_failed"}, {"binding_dir","binding","binding_stat_failed"},
    {"binding_nan","binding","binding_stat_failed"}, {"binding_fraction","binding","binding_stat_failed"},
    {"binding_empty","binding","binding_size_invalid"}, {"binding_oversize","binding","binding_size_invalid"},
    {"binding_open","binding","binding_open_failed"}, {"binding_read","binding","binding_read_failed"},
    {"binding_short","binding","binding_read_failed"}, {"binding_read_extra_error","binding","binding_read_failed"},
    {"binding_close","binding","binding_close_failed"},
    {"json_missing","binding","json_unavailable"}, {"json_decode","binding","binding_decode_failed"},
    {"json_scalar","binding","binding_decode_failed"}, {"schema_bool","binding","binding_schema_invalid"},
    {"nonce_wrong","binding","binding_schema_invalid"}, {"extra_key","binding","binding_schema_invalid"},
    {"source_traversal","binding","source_path_invalid"}, {"source_binding","binding","source_path_invalid"},
    {"source_diag","binding","source_path_invalid"}, {"source_slot","binding","source_path_invalid"},
    {"slot_foreign","slots","backup_slot_not_owned"}, {"slot_unknown","slots","backup_slot_not_owned"},
    {"slot_close","slots","backup_slot_not_owned"}, {"slot_changed","slots","backup_slot_not_owned"},
    {"source_unknown","source","source_stat_failed"}, {"source_large","source","source_over_limit"},
    {"internal_error","internal","preflight_exception"},
    {"storage_missing",nil,"storage_unavailable"}, {"io_missing",nil,"io_unavailable"},
    {"report_foreign",nil,"report_not_owned"}, {"report_unknown",nil,"report_not_owned"},
    {"report_open",nil,"report_open_failed"}, {"report_write",nil,"report_write_failed"},
    {"report_flush",nil,"report_write_failed"}, {"report_close",nil,"report_write_failed"},
    {"report_readback",nil,"report_readback_failed"}, {"final_race",nil,"report_not_owned"},
    {"final_write",nil,"report_write_failed"},
}

for _, test in ipairs(scenarios) do
    local scenario, stage, code = table.unpack(test,1,3)
    local files = {[report]=marker("preflight","PENDING"),[prefix..".binding.json"]="binding",
        [prefix..".bin"]=marker("output","PENDING"),[prefix..".report"]=marker("report","PENDING")}
    local writes, source_stats, output_reads, opens, handles = 0,0,0,0,{}
    if scenario=="report_foreign" then files[report]="foreign" end
    if scenario=="slot_foreign" then files[prefix..".bin"]="foreign" end
    local storage={stat=function(path)
        if path==source then
            assert(files[report]==marker("preflight","STARTED"))
            source_stats=source_stats+1
            if scenario=="source_unknown" then return nil,"PRIVATE_ERROR" end
            if scenario=="final_race" then files[report]="foreign" end
            return {type="file",size=scenario=="source_large" and 131073 or 90189}
        end
        if path==report and scenario=="report_unknown" then return nil,"PRIVATE_ERROR" end
        if path==prefix..".binding.json" then
            assert(files[report]==marker("preflight","STARTED"))
            if scenario=="binding_unknown" then return nil,"PRIVATE_ERROR" end
            if scenario=="binding_dir" then return {type="dir",size=7} end
            if scenario=="binding_nan" then return {type="file",size=0/0} end
            if scenario=="binding_fraction" then return {type="file",size=1.5} end
            if scenario=="binding_empty" then return {type="file",size=0} end
            if scenario=="binding_oversize" then return {type="file",size=2049} end
        end
        if path==prefix..".bin" and scenario=="slot_unknown" then return nil,"PRIVATE_ERROR" end
        assert(files[path],"unexpected stat")
        return {type="file",size=#files[path]}
    end}
    io={open=function(path,mode)
        opens=opens+1; assert(opens<=16)
        assert(path~=source,"source bytes forbidden")
        assert(files[path]~=nil,"unexpected open")
        assert(mode=="rb" or (mode=="wb" and path==report),"non-diagnostic write forbidden")
        if mode=="wb" then
            writes=writes+1; assert(writes<=2)
            if scenario=="report_open" then return nil,"PRIVATE_ERROR" end
            files[path]=""
        elseif path==prefix..".binding.json" and scenario=="binding_open" then error("PRIVATE_ERROR") end
        local h={}; handles[#handles+1]=h
        function h:read(count)
            assert(type(count)=="number" and count<=2049)
            if path==prefix..".binding.json" then
                if scenario=="binding_read" then error("PRIVATE_ERROR") end
                if scenario=="binding_short" then return "x" end
                if scenario=="binding_read_extra_error" then return files[path],"PRIVATE_ERROR" end
            end
            if path==prefix..".bin" then
                output_reads=output_reads+1
                if scenario=="slot_changed" and output_reads==2 then return "foreign" end
            end
            if path==report and scenario=="report_readback" and writes==1 then return "corrupt" end
            return files[path]
        end
        function h:write(body)
            assert(path==report and #body<=512 and not body:find("PRIVATE",1,true) and not body:find(source,1,true))
            if scenario=="report_write" or (scenario=="final_write" and writes==2) then return nil,"PRIVATE_ERROR" end
            files[path]=body; return self
        end
        function h:flush()
            if scenario=="report_flush" then error("PRIVATE_ERROR") end
            return true
        end
        function h:close()
            self.closed=true
            if (scenario=="binding_close" and path==prefix..".binding.json") or
               (scenario=="slot_close" and path==prefix..".bin") or (scenario=="report_close" and mode=="wb") then return nil,"PRIVATE_ERROR" end
            return true
        end
        return h
    end}
    if scenario=="io_missing" then io=nil end
    local clocks=0
    require=function(name)
        if name=="storage" then
            if scenario=="storage_missing" then error("PRIVATE_ERROR") end
            return storage
        end
        if name=="system" then
            assert(files[report]==marker("preflight","STARTED"))
            if scenario=="clock_missing" then return {} end
            if scenario=="internal_error" then
                local gets=0
                return setmetatable({}, {__index=function()
                    gets=gets+1; if gets>1 then error("PRIVATE_ERROR") end
                    return function() return 1000 end
                end})
            end
            return {millis=function()
                clocks=clocks+1
                if scenario=="clock_failed" then error("PRIVATE_ERROR") end
                if scenario=="clock_nan" then return 0/0 end
                if scenario=="clock_backward" and clocks>1 then return 999 end
                if scenario=="clock_timeout" and clocks>1 then return 11000 end
                return 1000
            end}
        end
        if name=="json" then
            if scenario=="json_missing" then error("PRIVATE_ERROR") end
            return {decode=function(body)
                assert(body=="binding")
                if scenario=="json_decode" then error("PRIVATE_ERROR") end
                if scenario=="json_scalar" then return "PRIVATE_ERROR" end
                local value={schema=1,nonce=nonce,source=source}
                if scenario=="schema_bool" then value.schema=true end
                if scenario=="nonce_wrong" then value.nonce="ffffffffffff" end
                if scenario=="extra_key" then value.private="PRIVATE_ERROR" end
                if scenario=="source_traversal" then value.source="/nand/../private" end
                if scenario=="source_binding" then value.source=prefix..".binding.json" end
                if scenario=="source_slot" then value.source=prefix..".bin" end
                if scenario=="source_diag" then value.source=report end
                return value
            end}
        end
        error("unexpected require")
    end
    local printed={}
    print=function(value) printed[#printed+1]=value end
    local module=load_module()
    if stage then
        local result,failure=module.run(nonce)
        assert(result and not failure,scenario)
        assert(result.stage==stage and result.code==code,scenario)
        assert(writes==2 and files[report]:find("state=COMPLETED\n",1,true),scenario)
        assert((result.outcome=="ready")== (stage=="ready"))
        if stage=="binding" or stage=="clock" or scenario=="slot_foreign" or scenario=="slot_unknown" or scenario=="slot_close" then assert(source_stats==0) end
    else
        local result,failure=module.run(nonce)
        assert(result==nil and failure==code,scenario..":"..tostring(failure))
    end
    local before=writes; assert(module.run(nonce)==nil); assert(writes==before)
    for _,h in ipairs(handles) do assert(h.closed,scenario) end
    for path,body in pairs(files) do
        assert(not body:find("PRIVATE",1,true) and not body:find(source,1,true))
        if path~=report then
            assert(body==(path==prefix..".binding.json" and "binding" or
                path==prefix..".bin" and (scenario=="slot_foreign" and "foreign" or marker("output","PENDING")) or marker("report","PENDING")))
        end
    end
end

-- Real rendered entry bootstrap fails safely without touching IO.
require=function() error("PRIVATE_ERROR") end
io={open=function() error("must not open") end}
local printed={}; print=function(v) printed[#printed+1]=v end
assert(pcall(load_entry))
assert(#printed==1 and printed[1]=="LOOM_PREFLIGHT_"..nonce.."_storage_unavailable")
io,require,print=original_io,original_require,original_print
print("BACKUP_PREFLIGHT_PASS "..#scenarios.." scenarios; no source bytes; report-only writes")
