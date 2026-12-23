-- Offline contract test for schema-2 metadata and bounded stat-return capture.
local path = "tools/mosaico_export_probe_v2.lua"
local env = setmetatable({}, { __index = _G })
local calls = {}
local SOURCE, OUT, REPORT, MISS = "/nand/private/PRIVATE_CANARY.lua", "/nand/inbox/v2-out.bin", "/nand/inbox/v2-out.report", "/nand/inbox/v2-missing"
local mode = "three"
local storage = {}
storage.exists = function(p) calls[#calls+1] = "exists"; return mode == "contradiction" and p == MISS or false end
storage.stat = function(p)
    calls[#calls+1] = "stat"
    if p == SOURCE then return {type="file",size=37} end
    if p == OUT or p == REPORT then return nil, "not found", {code="ENOENT",path=SOURCE} end
    if mode == "two" then return nil, "PRIVATE_CANARY message" end
    if mode == "zero" then return end
    if mode == "one" then return nil end
    if mode == "explicit_nil" then return nil, "PRIVATE_CANARY message", nil end
    if mode == "non_table" then return nil, "PRIVATE_CANARY message", false end
    if mode == "unknown" then return nil, "PRIVATE_CANARY message", {code="PRIVATE_CANARY_ERRNO",message="PRIVATE_CANARY"} end
    if mode == "code_false" then return nil, "PRIVATE_CANARY message", {code=false} end
    if mode == "code_nil" then return nil, "PRIVATE_CANARY message", {} end
    if mode == "code_unreadable" then return nil, "PRIVATE_CANARY message", setmetatable({}, {__index=function() error("PRIVATE_CANARY detail") end}) end
    if mode == "eacces" then return nil, "PRIVATE_CANARY message", {code="EACCES"} end
    if mode == "eio" then return nil, "PRIVATE_CANARY message", {code="EIO"} end
    if mode == "enotdir" then return nil, "PRIVATE_CANARY message", {code="ENOTDIR"} end
    if mode == "extra" then return nil, "PRIVATE_CANARY message", {code="ENOENT"}, "private" end
    if mode == "raise" then error("PRIVATE_CANARY exception") end
    if mode == "contradiction" then return nil, "PRIVATE_CANARY message", {code="ENOENT"} end
    return nil, "PRIVATE_CANARY message", {code="ENOENT",path=SOURCE}
end
local system = {millis=function() error("must not call") end}
env.require = function(name) if name == "storage" then return storage elseif name == "system" then return system end; error("unexpected require") end
env.io = {open=function() error("must not call") end}
local chunk, err = loadfile(path, "t", env); assert(chunk, err)
local probe = chunk()
local function run(selected)
    mode = selected
    calls = {}
    return probe.inspect({source=SOURCE,output=OUT,report=REPORT,missing_probe=MISS})
end
local function private_free(value, seen)
    if type(value)=="string" then return not value:find("PRIVATE_CANARY",1,true) and value ~= SOURCE end
    if type(value)~="table" then return true end
    seen=seen or {}; if seen[value] then return true end; seen[value]=true
    for k,v in pairs(value) do if not private_free(k,seen) or not private_free(v,seen) then return false end end
    return true
end
local base = run("three")
assert(base.schema==2 and base.state=="inspected")
assert(base.source.state=="regular_file" and base.missing_probe.state=="missing")
assert(base.missing_probe.return_arity=="3" and base.missing_probe.return_arity_known and not base.missing_probe.return_arity_capped)
assert(base.missing_probe.first_return_type=="nil" and base.missing_probe.second_return_type=="string" and base.missing_probe.third_return_type=="table")
assert(base.missing_probe.third_detail_shape=="code_known" and base.missing_probe.detail_code=="ENOENT")
assert(private_free(base), "probe leaked unbounded data")
for _, selected in ipairs({"three","two","zero","one","explicit_nil","non_table","unknown","code_false","code_nil","code_unreadable","eacces","eio","enotdir","extra","raise","contradiction"}) do
    assert(private_free(run(selected)), "private metadata escaped in mode "..selected)
end
local legacy=run("two"); assert(legacy.missing_probe.state=="unknown" and legacy.missing_probe.return_arity=="2" and legacy.missing_probe.third_return_type=="not_returned" and legacy.missing_probe.third_detail_shape=="not_returned")
for _, item in ipairs({{"zero","0"},{"one","1"}}) do local v=run(item[1]); assert(v.missing_probe.return_arity==item[2] and v.missing_probe.state=="unknown" and private_free(v)) end
local explicit=run("explicit_nil"); assert(explicit.missing_probe.return_arity=="3" and explicit.missing_probe.third_return_type=="nil" and explicit.missing_probe.third_detail_shape=="nil" and explicit.missing_probe.state=="unknown")
local non_table=run("non_table"); assert(non_table.missing_probe.third_detail_shape=="non_table" and non_table.missing_probe.detail_code=="other" and non_table.missing_probe.state=="unknown")
local unknown=run("unknown"); assert(unknown.missing_probe.third_detail_shape=="code_other_string" and unknown.missing_probe.detail_code=="other" and unknown.missing_probe.state=="unknown")
local false_code=run("code_false"); assert(false_code.missing_probe.third_detail_shape=="code_non_string" and false_code.missing_probe.state=="unknown")
local code_nil=run("code_nil"); assert(code_nil.missing_probe.third_detail_shape=="code_nil" and code_nil.missing_probe.state=="unknown")
local unreadable=run("code_unreadable"); assert(unreadable.missing_probe.third_detail_shape=="unreadable_code" and unreadable.missing_probe.state=="unknown")
for _, item in ipairs({{"eacces","denied"},{"eio","stat_error"},{"enotdir","stat_error"}}) do local v=run(item[1]); assert(v.missing_probe.detail_code==item[1]:upper() and v.missing_probe.state==item[2] and private_free(v)) end
local capped=run("extra"); assert(capped.missing_probe.return_arity=="4_plus" and capped.missing_probe.return_arity_capped and capped.missing_probe.state=="missing")
local raised=run("raise"); assert(raised.missing_probe.state=="exception" and not raised.missing_probe.return_arity_known and raised.missing_probe.return_arity=="unknown")
local contradiction=run("contradiction"); assert(contradiction.missing_probe.state=="inconsistent" and contradiction.missing_probe.exists)
local bad=probe.inspect({source=SOURCE,output=OUT,report=REPORT,missing_probe=OUT}); assert(bad.schema==2 and bad.state=="invalid_options")
print("PASS Mosaico schema-2 probe offline contract")
