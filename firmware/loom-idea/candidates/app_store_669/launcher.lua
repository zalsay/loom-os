    local pending,elapsed,items,base,page
    local online,load,draw,inspect
    local function leave()
        if pending then owner.store("") end
        pending=nil
    end
    local function message(title,detail,note,back,retry,label)
        local actions={action("Back",back or catalog)}
        if retry then actions[2]=action(label or "Retry",retry,true) end
        view.show{title="App Store",card={title=title,detail=detail,note=note},actions=actions}
    end
    local function fetch(item,verb)
        local function back()
            leave()
            if item then draw() else catalog() end
        end
        local function retry() fetch(item,verb) end
        local function problem(code)
            local reason=({[409]="Download busy",[413]="Over 64 KiB",[422]="Invalid content",
                [503]="Check Wi-Fi",[504]="Connection lost",[302]="Redirect blocked"})[code]
            message(reason or "Download failed","Check store or Wi-Fi.",nil,back,retry)
        end
        local code=owner.store(base,item and item.sha256 or "")
        if code~=2 then return problem(code) end
        local previous=-1
        elapsed=0
        pending=function()
            local status,kb,raw=owner.store()
            if status==2 then
                if kb~=previous then
                    previous=kb
                    message(item and short(item.name) or "Loading store",kb.." KiB received",nil,back)
                end
                return
            end
            pending=nil
            if status~=200 or not raw then return problem(status) end
            if not item then
                local ok,list=pcall(apps.store_list,raw)
                if not ok or not list then return problem(422) end
                items,page=list,1
                if #items==0 then return message("No apps yet","Check back later.",nil,catalog,load,"Refresh") end
                return draw()
            end
            local ok,result,err=pcall(apps.install_store,raw,item,verb)
            if not ok or not result then
                return message("Install failed",err and err.code or "Invalid App",nil,draw,retry)
            end
            message(short(item.name),"Version "..item.version,"Open to finish setup.",draw,
                function() nav.open(item.id) end,"Open")
        end
        pending()
    end
    inspect=function(item)
        local record=apps.get(item.id)
        local verb=apps.store_action(item)
        local open=verb=="Open" or verb=="Open first"
        local detail=open and "Installed "..record.manifest.version or "Version "..item.version
        local note=verb=="Update" and "From "..record.manifest.version or
            verb=="Open first" and "Open before updating." or
            open and "Already installed" or math.ceil(item.size/1024).." KiB"
        message(short(item.name),detail,note,draw,function()
            if open then nav.open(item.id) else fetch(item,verb) end
        end,open and "Open" or verb)
    end
    draw=function()
        local rows={}
        local count=math.ceil(#items/3)
        for i=(page-1)*3+1,math.min(#items,page*3) do
            local item=items[i]
            local verb=apps.store_action(item)
            rows[#rows+1]={label=short(item.name),value=verb=="Open first" and "Open" or verb,
                onPress=function() inspect(item) end}
        end
        local more=page<count
        view.show{title="App Store",badge=page.."/"..count,rows=rows,actions={
            action("Back",function() if page==1 then catalog() else page=page-1; draw() end end),
            action(more and "Next" or "Refresh",function()
                if more then page=page+1; draw() else load() end
            end)}}
    end
    load=function() fetch() end
    online=function()
        local proposed,ip=owner.store("source")
        local ok,saved=pcall(apps.store_source)
        base=ok and saved or ""
        if proposed~="" and proposed~=base then
            local address=proposed:gsub("^https://","")
            local host,path=address:match("^([^/]+)(/.*)$")
            if not host or #host>20 or #path>20 then host,path=address:sub(1,20),address:sub(21) end
            message("Use this store?",host,path,catalog,function()
                local wrote,result=pcall(apps.store_source,proposed)
                if not wrote or not result then return message("Save failed","Check storage.") end
                base=proposed
                load()
            end,"Use store")
        elseif base~="" then load()
        elseif ip=="" then message("Wi-Fi offline","Connect in Tools > Wi-Fi",nil,catalog,online)
        else message("Set up store","http://"..ip,"/loom/config#store",catalog,online,"Check") end
    end
    local step=view.step
    function view.step(ms)
        local active=step(ms)
        if pending then
            elapsed=elapsed+ms
            if elapsed>=250 then elapsed=0; pending() end
        end
        return active or pending~=nil
    end
    local function local_apps()
        if owner and owner.disarm_install then owner.disarm_install() end
        local list,err=apps.available()
        if not list then return failure(err) end
        if #list==0 then return message("No local apps","Upload via Wi-Fi or USB.") end
        pages("Local apps",list,review,catalog)
    end
    catalog=function()
        leave()
        items=nil
        if owner and owner.disarm_install then owner.disarm_install() end
        view.show{title="App Store",rows={
            {label="Online",value="Browse",onPress=online},
            {label="Local apps",value="Wi-Fi / USB",onPress=local_apps}
        },actions={action("Back",home)}}
        return true
    end
