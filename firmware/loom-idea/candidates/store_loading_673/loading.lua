        local busy={}
        view.show{title="App Store",card={title=item and short(item.name) or "Loading apps",
            detail=item and "Downloading..." or "Fetching catalog...",loading=busy},
            actions={action("Back",back)}}
        local previous,elapsed=0,0
        pending=function(ms)
            busy.advance(ms)
            elapsed=elapsed+ms
            if elapsed<250 then return end
            elapsed=elapsed-250
            local status,kb,raw=owner.store()
            if status==2 then
                if kb>previous then
                    previous=kb
                    busy.detail:set_text(kb.." KiB received")
                end
                return
            end
