return {
    on_create = function(ctx)
        local ui, count = ctx.ui.kit(), 0
        local path
        local function draw()
            ui.show {
                title="LAN Counter", badge="HTTP",
                card={title=tostring(count), detail=path or "HTTP unavailable"},
                actions={
                    {label="Add",primary=true,onPress=function() count=count+1; draw() end},
                    {label="Home",onPress=ctx.nav.home}
                }
            }
        end
        if ctx.network and ctx.network.serve then
            local function status() return '{"count":' .. count .. '}', "json" end
            path=ctx.network.serve("status",status)
            if path then
                local write=ctx.network.serve("add",function(req)
                    if req.body~="1" then return "Send 1","text",400 end
                    count=count+1
                    draw()
                    return status()
                end,"POST")
                if not write then ctx.network.unserve(path); path=nil end
            end
        end
        draw()
    end
}
