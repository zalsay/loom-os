-- Loom OS api/ui.lua
-- Loom UI Kit and the foreground App's scoped LVGL proxy.

local errors = require("core.errors")

local M = {}

-- One source for both the fixed IDEA owner and the provisioned foreground API.
local theme = {
    bg = "#000000", panel = "#19191B", raised = "#303034", line = "#38383C",
    ink = "#F4F4F5", muted = "#B8B8BF", accent = "#FF652D", primary = "#B33709",
    positive = "#96E6B1", negative = "#FFA69C",
    title = 36, body = 24, inset = 24, gap = 12, radius = 28, buttonRadius = 22,
    target = 56, footer = 68, travel = 8, duration = 120,
}

-- Keep display geometry out of page definitions. Dimensions exclude the system bar.
local function layout(w, h)
    assert(w >= 400 and h >= 400, "Loom UI Kit needs a 400 x 400 content area")
    local margin = math.floor(w / 15)
    local top = math.floor(h * 0.20)
    local bottom = h - math.floor(h / 8) - theme.footer
    return {w = w, h = h, x = margin, width = w - 2 * margin, top = top,
        bottom = bottom, height = bottom - top - theme.inset}
end

function M.new_kit(lv, root, width, height, wake)
    local ui, t, g = {}, theme, layout(width, height)
    local page, modal, pending, slide
    -- Keep page content and hit targets at their final coordinates from frame one.
    local motion = false

    local function box(parent, x, y, w, h, color, radius, opacity)
        local obj = assert(lv.container(parent, {
            x = x, y = y, w = w, h = h, bg_color = color, bg_opa = opacity or 255,
            radius = radius or 0, pad = 0, border_width = 0,
        }))
        assert(obj:set_scroll({dir = "none"}))
        return obj
    end

    local function label(parent, text, x, y, size, color, align)
        return assert(lv.label(parent, {
            text = text, x = x, y = y, align = align, loom_font_px = size, text_color = color or t.ink,
        }))
    end

    -- One intent per event batch. Never delete the emitting object in its callback.
    local function click(owner, obj, action)
        assert(type(action) == "function", "missing tap action")
        assert(obj:on("clicked", function()
            if owner == (modal or page) and not pending then
                pending = action
                if wake then wake() end
            end
        end))
    end

    local function button(owner, parent, spec, x, y, w, h, color)
        assert(w >= t.target and h >= t.target, "button below minimum touch size")
        local obj = assert(lv.button(parent, {
            text = spec.label, x = x, y = y, w = w, h = h, loom_font_px = t.body,
            bg_color = spec.primary and t.primary or color or t.panel, text_color = t.ink,
            bg_opa = 255, radius = t.buttonRadius, pad = 0, border_width = 0,
        }))
        click(owner, obj, spec.onPress)
        return obj
    end

    local function header(parent, title, badge, action)
        for i = 0, 2 do
            for j = 0, 2 do
                local horizontal = (i + j) % 2 == 0
                box(parent, g.x + j * 12 + (horizontal and 0 or 3),
                    25 + i * 12 + (horizontal and 3 or 0),
                    horizontal and 11 or 5, horizontal and 5 or 11, t.accent, 2)
            end
        end
        label(parent, title, g.x + 52, 21, t.title)
        if action then
            -- LVGL's settings symbol uses the same font as the other controls.
            button(parent, parent, {label = "\239\128\147", onPress = action.onPress},
                g.w - g.x - t.target, 13, t.target, t.target)
        elseif badge then
            label(parent, badge, -g.x, 30, t.body, t.muted, "top_right")
        end
    end

    local function card(owner, parent, spec)
        local p = box(parent, g.x, g.top, g.width, g.height, t.panel, t.radius)
        local pad = math.min(t.inset, math.floor((g.height - 146) / 2))
        label(p, spec.title, pad, pad, t.title, t[spec.tone or "ink"])
        label(p, spec.detail, pad, pad + 52, t.body, t.muted)
        if spec.action then
            button(owner, p, spec.action, pad, g.height - pad - t.target,
                g.width - 2 * pad, t.target, t.raised)
        elseif spec.note then
            label(p, spec.note, pad, pad + 90, t.body)
        end
    end

    local function switch(parent, x, y, value)
        local track = box(parent, x, y, 62, 34, value and t.accent or t.line, 17)
        local dot = box(track, value and 31 or 3, 3, 28, 28, t.ink, 14)
        assert(track:clear_flag("CLICKABLE"))
        assert(dot:clear_flag("CLICKABLE"))
        return function(enabled)
            assert(track:set_style({bg_color = enabled and t.accent or t.line}))
            assert(dot:set_pos(enabled and 31 or 3, 3))
        end
    end

    local function list(owner, parent, rows)
        assert(#rows > 0 and #rows * t.target <= g.height, "list exceeds visible area")
        local panel = box(parent, g.x, g.top, g.width, g.height, t.panel, t.radius)
        for i, row in ipairs(rows) do
            local y = math.floor((i - 1) * g.height / #rows)
            local h = math.floor(i * g.height / #rows) - y
            local mid = math.floor(h / 2)
            local item = box(panel, 0, y, g.width, h, t.panel, 0, 0)
            if row.onChange or row.onPress then assert(item:add_flag("CLICKABLE")) end
            label(item, row.label, t.inset, mid - 15, t.body)
            if row.onChange then
                local enabled = row.enabled == true
                local paint = switch(item, g.width - t.inset - 62, mid - 17, enabled)
                click(owner, item, function()
                    enabled = not enabled
                    paint(enabled)
                    row.onChange(enabled)
                end)
            else
                label(item, row.value or ">", -t.inset, 0, t.body,
                    row.onPress and t.accent or t.muted, "right_mid")
                if row.onPress then click(owner, item, row.onPress) end
            end
            if i > 1 then box(item, t.inset, 0, g.width - 2 * t.inset, 1, t.line) end
        end
    end

    -- Build behind HIDDEN. On a render error, keep the old tree and its handlers.
    local function stage(draw, opacity)
        local layer = box(root, 0, 0, g.w, g.h, t.bg, 0, 0)
        local ok, err = pcall(function()
            assert(layer:add_flag("HIDDEN"))
            assert(layer:set_style({bg_opa = opacity}))
            draw(layer)
            assert(layer:clear_flag("HIDDEN"))
        end)
        if not ok then layer:delete(); error(err, 0) end
        return layer
    end

    function ui.dismiss()
        if not modal then return false end
        modal:delete()
        modal, pending = nil, nil
        return true
    end

    function ui.dialog(spec)
        assert(page and not modal, "dialog requires a page without another dialog")
        modal = stage(function(layer)
            assert(layer:add_flag("CLICKABLE"))
            local p = box(layer, g.x, math.floor((g.h - 244) / 2), g.width, 244, t.panel, t.radius)
            label(p, spec.title, t.inset, 24, t.title)
            label(p, spec.detail, t.inset, 82, t.body, t.muted)
            if spec.note then label(p, spec.note, t.inset, 116, t.body, t.muted) end
            button(layer, p, {label = spec.close or "Done", onPress = ui.dismiss},
                t.inset, 164, g.width - 2 * t.inset, t.target, t.raised)
        end, 185)
        pending = nil
    end

    function ui.show(spec)
        local old, body = page, nil
        local offset = old and motion and t.travel or 0
        local nextPage = stage(function(layer)
            body = box(layer, 0, offset, g.w, g.h - t.travel, t.bg, 0, 0)
            if spec.rows then list(layer, body, spec.rows)
            else card(layer, body, assert(spec.card, "page requires rows or a card")) end
            local actions = spec.actions or {}
            assert(#actions <= 2, "footer supports up to two actions")
            local w = #actions == 2 and math.floor((g.width - t.gap) / 2) or g.width
            for i, action in ipairs(actions) do
                button(layer, body, action, g.x + (i - 1) * (w + t.gap), g.bottom, w, t.footer)
            end
            -- The transparent body can still receive taps; keep header controls above it.
            header(layer, spec.title, spec.badge, spec.header_action)
        end, 255)
        ui.dismiss()
        page, pending, slide = nextPage, nil, nil
        if old then old:delete() end
        if offset > 0 then
            slide = {body = body, elapsed = 0}
            if wake then wake() end
        end
    end

    function ui.motion(enabled)
        if enabled ~= nil then
            motion = enabled == true
            if not motion and slide then
                assert(slide.body:set_pos(0, 0))
                slide = nil
            end
        end
        return motion
    end

    function ui.step(ms)
        if slide then
            slide.elapsed = math.min(t.duration, slide.elapsed + ms)
            local remaining = 1 - slide.elapsed / t.duration
            assert(slide.body:set_pos(0, math.floor(t.travel * remaining * remaining + 0.5)))
            if slide.elapsed == t.duration then slide = nil end
        end
        local action = pending
        pending = nil
        if action then action() end
        return slide ~= nil or pending ~= nil
    end

    return ui
end

local SAFE_CONSTRUCTORS = {
    "object",
    "container",
    "label",
    "button",
    "bar",
    "slider",
    "arc",
    "scale",
    "checkbox",
    "switch",
    "dropdown",
    "roller",
    "keyboard",
    "textarea",
    "list",
    "table",
    "image",
    "line",
    "spinner",
    "buttonmatrix",
    "calendar",
    "canvas",
    "chart",
    "imagebutton",
    "led",
    "menu",
    "spangroup",
    "spinbox",
    "tabview",
    "tileview",
    "window",
}

local function readonly(data, label)
    return setmetatable({}, {
        __index = data,
        __newindex = function()
            error((label or "value") .. " is read-only", 2)
        end,
        __pairs = function() return pairs(data) end,
        __metatable = "locked",
    })
end

local function make_lv_proxy(lvgl)
    local proxy = {}

    for _, name in ipairs(SAFE_CONSTRUCTORS) do
        local ctor = lvgl[name]
        if type(ctor) == "function" then
            proxy[name] = function(parent, opts)
                if parent == nil then
                    error("Loom OS App widgets require an App-owned parent", 2)
                end
                return ctor(parent, opts)
            end
        end
    end

    return readonly(proxy, "ctx.ui.lv")
end

function M.new(lvgl, app_layer, width, height, resources)
    if type(lvgl) ~= "table" or app_layer == nil then
        return nil, errors.new("E_INVALID_ARG", "lvgl and app_layer are required")
    end

    local root = lvgl.container(app_layer, {
        x = 0,
        y = 0,
        w = width,
        h = height,
        bg_opa = 0,
        border_width = 0,
        pad = 0,
    })

    if resources and type(resources.add) == "function" then
        resources:add("ui_objects", root, function(obj)
            local ok, valid = pcall(function() return obj:is_valid() end)
            if ok and valid then
                obj:delete()
            end
            return true
        end)
    end

    local lv = make_lv_proxy(lvgl)
    local kit
    local function get_kit()
        if kit then return kit end
        local timer = assert(require("api.timer").new(resources))
        local view, tick
        -- A foreground App only pays for ticks while there is input or motion.
        local function wake()
            if tick then return end
            tick = assert(timer.every(20, function()
                local ok, more = pcall(view.step, 20)
                if not ok or not more then
                    timer.cancel(tick)
                    tick = nil
                end
                if not ok then error(more, 0) end
            end))
        end
        view = M.new_kit(lv, root, width, height, wake)
        kit = readonly({show = view.show, dialog = view.dialog, dismiss = view.dismiss,
                        motion = view.motion}, "ctx.ui.kit")
        return kit
    end
    return {root = root, lv = lv, kit = get_kit}
end

return M
