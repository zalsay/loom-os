    local watch, elapsed = false, 0
    local function online(start)
        local rev, code, kb, src, id = owner.ota(start)
        watch = rev .. ":" .. code .. ":" .. kb .. ":" .. src
        local actions = {action("Back", function() watch=false; catalog() end)}
        local detail, note, extra = "Send a link from", src, "/loom/config#ota"
        if code==0 and src=="" then detail,note,extra="Wi-Fi offline","Connect in Tools > Wi-Fi",nil end
        if code == 200 then
            local items,err=apps.available()
            if not items then watch=false; return failure(err) end
            for _,item in ipairs(items) do
                if item.id==id then watch=false; return review(item) end
            end
            detail,note,extra=apps.get(id) and "Already installed" or "Check local apps","Send another App link.",nil
        elseif code == 2 then
            detail, note, extra = "Downloading...", kb .. " KiB received",nil
        elseif code > 0 then
            detail = ({[302]="Use a direct link", [409]="Already available",
                [413]="Over 64 KiB", [422]="Invalid App", [502]="Download failed",
                [503]="Device not ready", [504]="Connection lost"})[code] or "Ready to download"
            local host=src:gsub("^https?://","")
            note,extra = #host>24 and "..."..host:sub(-21) or host,src:match("^https:") and "HTTPS" or "HTTP"
            if code~=409 then
                actions[2]=action(code==1 and "Download" or "Retry",function() online(rev) end,true)
            end
        end
        view.show {title="OTA Online",card={title=detail,detail=note,note=extra},actions=actions}
    end
    local step=view.step
    function view.step(ms)
        local active=step(ms)
        if watch then
            elapsed=elapsed+ms
            if elapsed>=300 then
                elapsed=0
                local r,c,k,s=owner.ota()
                if watch~=r..":"..c..":"..k..":"..s then online() end
            end
        end
        return active
    end
