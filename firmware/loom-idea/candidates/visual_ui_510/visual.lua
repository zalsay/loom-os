-- Presentation only. Called by the 509 Launcher owner, never by Iris.
local visual = {}
do
    local black, panel, ink, muted = "#000000", "#181819", "#EFEFEF", "#B6B6BA"
    local orange, positive, negative = "#FF4C01", "#9BE3B4", "#FFA69C"
    -- Coordinates are in the app layer, 24 px below the top of the square display.
    -- 32 + 416 + 32 = 480; the two utility targets share 202 + 12 + 202 px.
    local function text(lv, parent, value, x, y, px, color)
        return assert(lv.label(parent, {
            text = value, x = x, y = y, loom_font_px = px, text_color = color or ink,
        }))
    end

    local function box(lv, parent, x, y, w, h, color, radius)
        local object = assert(lv.container(parent, {
            x = x, y = y, w = w, h = h, bg_color = color, bg_opa = 255,
            radius = radius, pad = 0, border_width = 0,
        }))
        assert(object:set_scroll({dir = "none"}))
        return object
    end

    local function button(lv, parent, label, x, y, w, h, primary, action)
        local object = assert(lv.button(parent, {
            text = label, x = x, y = y, w = w, h = h, loom_font_px = 24,
            bg_color = primary and ink or panel, text_color = primary and black or ink,
            bg_opa = 255, radius = 24, pad = 0, border_width = 0,
        }))
        assert(object:on("clicked", action))
    end

    local function header(state, title)
        local lv, root = state.lvgl, state.app_layer
        root:clean()
        -- A small warp-and-weft mark, drawn with integer LVGL shapes (no bitmap).
        for i = 0, 2 do
            for j = 0, 2 do
                local cross = (i + j) % 2 == 0
                box(lv, root, 34 + j * 12 + (cross and 0 or 3),
                    25 + i * 12 + (cross and 3 or 0),
                    cross and 11 or 5, cross and 5 or 11, orange, 2)
            end
        end
        text(lv, root, title, 84, 22, 36)
        text(lv, root, "IDEA", 386, 30, 24, muted)
        return lv, root
    end

    function visual.home(state, nav, demo_id, exit_id)
        local lv, root = header(state, "Loom")
        local lead = box(lv, root, 32, 94, 416, 212, panel, 28)
        text(lv, lead, "Local Demo", 24, 22, 36)
        text(lv, lead, "Runtime self-test", 24, 75, 24, muted)
        button(lv, lead, "Run self-test", 24, 132, 368, 56, true,
            function() return nav.open(demo_id) end)
        button(lv, root, "Settings", 32, 330, 202, 68, false, nav.settings)
        button(lv, root, "Exit to IDEA", 246, 330, 202, 68, false,
            function() return nav.open(exit_id) end)
    end

    function visual.demo(state, nav, passed)
        local lv, root = header(state, "Local Demo")
        local result = box(lv, root, 32, 94, 416, 212, panel, 28)
        local title, tone, line1, line2
        if passed == nil then
            title, tone = "Running", orange
            line1, line2 = "Checking the timer", "and service cleanup."
        elseif passed then
            title, tone = "Passed", positive
            line1, line2 = "Timer fired.", "Service stopped."
        else
            title, tone = "Failed", negative
            line1, line2 = "Self-test did not finish.", "No pass was recorded."
        end
        text(lv, result, title, 24, 31, 36, tone)
        text(lv, result, line1, 24, 102, 24)
        text(lv, result, line2, 24, 140, 24)
        if passed ~= nil then
            button(lv, root, "Back to Loom", 32, 330, 416, 68, false, nav.back)
        end
    end

    function visual.settings(state, nav)
        local lv, root = header(state, "Settings")
        local info = box(lv, root, 32, 94, 416, 212, panel, 28)
        text(lv, info, "Display", 24, 26, 24, muted)
        text(lv, info, state.width .. " x " .. state.height, 224, 26, 24)
        text(lv, info, "Mode", 24, 78, 24, muted)
        text(lv, info, "IDEA", 224, 78, 24)
        text(lv, info, "Settings are read only.", 24, 151, 24, muted)
        button(lv, root, "Back to Loom", 32, 330, 416, 68, false, nav.back)
    end
end
