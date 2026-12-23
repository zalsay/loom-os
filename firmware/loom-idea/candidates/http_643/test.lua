package.loaded.storage={
    join_path=function(...) return table.concat({...},"/") end,
    exists=function(path) return path=="example/main.lua" end
}
package.loaded.json={}
package.loaded["core.app_installer"]={load_lua=function(path,env) return loadfile(path,"t",env) end}
package.loaded["system.net.request"]={}
local M=require("api.network")
local P=require("core.permissions")
local R=require("core.resources")
local S=require("core.sandbox")
local record={manifest=dofile("manifest.lua"),dir="example"}
assert(require("core.manifest").validate(record.manifest,record.dir))
assert(P.check_foreground_manifest(record.manifest))
local r=R.new(1)
local api=M.new(P.foreground(record,r),r)
local function ok() return "ok" end
assert(not api.serve("test",ok))
M.attach_http({http_routes=http_routes,http_take=http_take,http_reply=http_reply})
poll=M.poll_http
for _,grant in ipairs({false,true,{enabled=true},{serve=true}}) do
    local net=M.new(P.foreground({manifest={id="foo.bar",permissions={network=grant}}},r),r)
    local path,err=net.serve("test",ok)
    assert(not path and err.code=="E_PERMISSION")
end
local id=record.manifest.id
local prefix="/loom/apps/"..id.."/"
local function start()
    local screen
    local ctx=require("core.context").new_app(record,r,{network=api,nav={home=function() end},
        ui={kit=function() return {show=function(t) screen=t end} end}})
    local env=S.build(record)
    assert(not env.http_routes)
    local app=assert(S.load_entry(record,env))
    app.on_create(ctx)
    assert(screen.card.detail==prefix.."status")
    return function() return screen.card.title end
end
local screen=start()
local status,body,mime=request(prefix.."status")
assert(status==200 and body=='{"count":0}' and mime=="application/json")
assert(request(prefix.."add","1")==403)
assert(request(prefix.."add","1","wrong")==403)
assert(request(prefix.."add","2",id)==400)
assert(request(prefix.."add","1",id)==200 and screen()=="1")
assert(select(2,request(prefix.."status"))=='{"count":1}')
assert(request(prefix.."add",("a"):rep(1025),id)==413)
assert(request("/loom/apps/org.other.counter/status")==404)
assert(request(prefix.."../config")==404 and request(prefix.."status/x")==404)
assert(request("/loom/config")==400)
assert(not api.serve("status",ok) and not api.serve("../config",ok) and not api.serve("x",ok,"PUT"))
print("PASS sandboxed LAN Counter, foreground permissions, GET/POST, status, body, header and path isolation")
local query=assert(api.serve("test",function(req)
    assert(req.method=="GET" and req.path==prefix.."test" and req.body=="")
    return req.query,"html",409
end))
status,body,mime=request(query.."?x=..&y=1")
assert(status==409 and body=="x=..&y=1" and mime:find("text/html"))
assert(api.unserve(query) and not api.unserve(query) and request(query)==404)
assert(api.serve("bad",function() error("secret") end))
status,body=request(prefix.."bad")
assert(status==500 and not body:find("secret"))
assert(api.serve("limit",function() return ("a"):rep(4097) end))
assert(request(prefix.."limit")==500)
for i=1,4 do assert(api.serve("u"..i,ok)) end
assert(not api.serve("full",ok))
assert(request(prefix.."status",nil,nil,"timeout")==504)
assert(select(2,request(prefix.."status"))=='{"count":1}')
assert(request(prefix.."status",nil,nil,"offline")==503)
assert(request(prefix.."status")==200)
assert(request(prefix.."status",nil,nil,"stop")==503)
assert(r:release_all() and not api.serve("again",ok))
assert(request(prefix.."status")==404)
r=R.new(2)
api=M.new(P.foreground(record,r),r)
assert(start()()=="0")
assert(r:release_all() and request(prefix.."status")==404)
print("PASS query, static HTML, unregistration, error isolation, limits, deadline, stale replies, offline, exit and reopen")
