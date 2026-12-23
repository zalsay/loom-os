            if launcher and row.level then
                local value = label(item, row.level.."%", -168, 0, t.body, t.accent, "right_mid")
                local width = g.width - 2*t.inset
                local track = box(item, t.inset, h-22, width, 8, t.line, 4)
                local bar = box(track, 0, 0, width, 8, t.accent, 4)
                local function paint()
                    value:set_text(row.level.."%")
                    bar:set_pos(width*row.level//100-width, 0)
                end
                local function adjust(delta)
                    return function()
                        local next = math.max(row.min, math.min(100, row.level+delta))
                        if next == row.level then return end
                        local ok, level = row.adjust(next)
                        row.level = level
                        paint()
                        if not ok then ui.dialog {title="Settings", detail="Could not save "..row.label} end
                    end
                end
                button(owner, item, {label="-",onPress=adjust(-5)}, g.width-148, mid-36, 60, 60, t.raised)
                button(owner, item, {label="+",onPress=adjust(5)}, g.width-80, mid-36, 60, 60, t.raised)
                paint()
            elseif row.onChange then
