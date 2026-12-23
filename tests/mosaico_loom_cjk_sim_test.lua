-- Reuse the exact eight-case host fixture, adding guest-only I/O contracts.
-- No production code is patched; none of these mocks are browser evidence.
local file=assert(io.open("tests/mosaico_loom_font_sim_test.lua","rb"))
local source=file:read("*a"); file:close()
local old='    local ok, err=pcall(dofile,bundle)'
local replacement=[=[
    local real_open, real_remove = io.open, os.remove
    local copied, removed = false, false
    io.open = function(path, mode)
        if path == "/fonts/fusion-pixel-12px.ttf" and mode == "rb" then
            local read = false
            return {read=function(_, size)
                if read then assert(size==1); return nil end
                assert(size==5159321); read=true; return string.rep("x",5159320)
            end, close=function() return true end}
        end
        assert(path=="/storage/loom-sim-fusion.ttf")
        if mode=="rb" then assert(not copied); return nil end
        assert(mode=="wb")
        copied=true
        return {write=function(self, bytes) assert(#bytes==5159320); return self end,
                close=function() return true end}
    end
    os.remove = function(path)
        assert(path=="/storage/loom-sim-fusion.ttf" and copied and calls.deinit==1)
        removed=true; return true
    end
    local real_font_load=lv.font_load
    if real_font_load then
        lv.font_load=function(path, opts)
            assert(path=="loom-sim-fusion.ttf" and opts.size==24 and copied)
            return real_font_load(opts)
        end
    end
    local ok, err=pcall(dofile,bundle)
    io.open,os.remove=real_open,real_remove
    assert(copied==removed,"owned guest font must be removed after shutdown, including failure")
]=]
local at=assert(source:find(old,1,true))
assert(not source:find(old,at+#old,true))
source=source:sub(1,at-1)..replacement..source:sub(at+#old)
local changed
source,changed=source:gsub("opts.size==20", "opts.size==24")
assert(changed==1)
assert(load(source,"cjk-host-contract","t",_G))()
