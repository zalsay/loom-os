            local function accept()
                local wrote,result=pcall(apps.store_source,proposed)
                if not wrote or not result then return message("Save failed","Check storage.") end
                base=proposed
                load()
            end
            local lines={}
            while #address>0 do
                local width=16
                if #address>width then
                    local cut=address:sub(1,width):match("^.*[./%-]()")
                    if cut and cut>9 then width=cut-1 end
                end
                lines[#lines+1]=address:sub(1,width)
                address=address:sub(width+1)
            end
            local function part(i)
                local more=i+3<#lines
                local back=i==1 and catalog or function() part(i-4) end
                message(more and "Store address" or "Use this store?",lines[i],
                    table.concat(lines,"\n",i+1,math.min(i+3,#lines)),back,
                    more and function() part(i+4) end or accept,more and "Next" or "Use store")
            end
            part(1)
