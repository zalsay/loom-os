local settings = {
    snapshot = function()
        return { theme = "dark", brightness_available = false, volume_available = false }
    end,
    wifi_status = function() return { connected = false } end,
}

local widgets
local function make_widget(parent, options)
    local widget = {
        text = options.text or "",
        children = {},
        destroyed = false,
        handlers = {},
    }
    if parent then parent.children[#parent.children + 1] = widget end
    function widget:set_flex() end
    function widget:set_scroll() end
    function widget:set_style() assert(not self.destroyed, "style changed after destroy") end
    function widget:set_text(text)
        assert(not self.destroyed, "text changed after destroy")
        self.text = text
    end
    function widget:clean() self.children = {} end
    function widget:on(name, callback)
        assert(name == "clicked")
        self.handlers[name] = callback
    end
    function widget:click()
        assert(not self.destroyed, "clicked destroyed widget")
        assert(self.handlers.clicked, "widget has no click callback")
        self.handlers.clicked()
    end
    widgets[#widgets + 1] = widget
    return widget
end

local function new_ui()
    widgets = {}
    local layer = make_widget(nil, {})
    return {
        app_layer = layer,
        app_width = 480,
        app_height = 448,
        lvgl = {
            container = make_widget,
            label = make_widget,
            button = make_widget,
        },
    }
end

local function find(root, text)
    for _, child in ipairs(root.children) do
        if child.text == text then return child end
    end
    return nil
end

local function find_prefix(root, prefix)
    for _, child in ipairs(root.children) do
        if child.text:sub(1, #prefix) == prefix then return child end
    end
    return nil
end

local nav = { home = function() end }
local module = require("ui.settings")

-- Unknown/missing control preserves the original settings page.
do
    local root = module.show(new_ui(), settings, nav)
    assert(find(root, "设置") == nil)
    assert(find(root, "开始配对") == nil)
    assert(find(root, "切换深色 / 浅色主题"))
    module.close()
end

local status = { paired = false, active = false, available = true,
    remaining_ms = 0, attempts_left = 5 }
local calls = { begin = 0, cancel = 0, revoke = 0 }
local control = {
    begin_pairing = function()
        calls.begin = calls.begin + 1
        status.active = true
        status.remaining_ms = 120000
        status.attempts_left = 5
        return { code = "0007", expires_in_ms = 120000, attempts_left = 5 }
    end,
    pairing_status = function() return status end,
    cancel_pairing = function()
        calls.cancel = calls.cancel + 1
        status.active = false
        return true
    end,
    revoke_pairing = function()
        calls.revoke = calls.revoke + 1
        status.active, status.paired = false, false
        return true
    end,
}

-- Pairing is not started merely by opening settings; a code keeps leading zeroes.
local root = module.show(new_ui(), settings, nav, control)
assert(calls.begin == 0)
local begin = assert(find(root, "开始配对"))
local code_label = assert(find_prefix(root, "配对码："))
assert(code_label.text == "配对码：未生成")
begin:click()
assert(calls.begin == 1 and code_label.text == "配对码：0007")
assert(find_prefix(root, "配对码：0007"))
assert(find_prefix(root, "配对码：0007").text:find("token") == nil)

-- Tick reads authoritative status, rounds remaining time up, and clears expiry.
status.remaining_ms, status.attempts_left = 1501, 3
module.tick()
assert(find_prefix(root, "剩余 2 秒 · 剩余 3 次尝试"))
status.active, status.remaining_ms = false, 0
module.tick()
assert(code_label.text == "配对码：未生成")
assert(find_prefix(root, "配对已结束"))

-- A successful pairing clears the one-time code from the visible UI.
-- Re-pairing while an old authorization still exists must keep the new code
-- visible while the replacement pairing session is active.
status.paired = true
begin:click()
assert(code_label.text == "配对码：0007")
module.tick()
assert(code_label.text == "配对码：0007")
status.active = false
module.tick()
assert(code_label.text == "配对码：未生成")
assert(find_prefix(root, "已配对，远程授权有效"))

-- Cancel and revoke both clear the code; revoke delegates to HTTP shutdown.
status.paired = false
begin:click()
find(root, "取消配对"):click()
assert(calls.cancel == 1 and code_label.text == "配对码：未生成")
begin:click()
find(root, "撤销远程授权"):click()
assert(calls.revoke == 1 and code_label.text == "配对码：未生成")
assert(find_prefix(root, "已撤销远程授权"))
module.close()

-- Errors never fabricate a code; missing secure randomness gets a specific hint.
local unsupported = {
    begin_pairing = function() return nil, { code = "E_UNSUPPORTED" } end,
    pairing_status = function() return { paired = false, active = false, available = true } end,
    cancel_pairing = function() return true end,
    revoke_pairing = function() return true end,
}
root = module.show(new_ui(), settings, nav, unsupported)
find(root, "开始配对"):click()
assert(find_prefix(root, "配对码：未生成"))
assert(find_prefix(root, "无法安全生成配对码：此设备缺少安全随机源"))
module.close()

-- close cancels a pending attempt, drops references, and later ticks are inert.
calls.begin = 0
status.paired, status.active = false, false
root = module.show(new_ui(), settings, nav, control)
find(root, "开始配对"):click()
local current_widgets = widgets
assert(code_label ~= nil)
module.close()
assert(calls.cancel == 2)
for _, widget in ipairs(current_widgets) do widget.destroyed = true end
module.tick()

print("control_pairing_ui_test: PASS")
