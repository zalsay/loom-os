-- System Settings screen. Hardware changes stay behind core.settings providers.
local M = {}
local active_pairing_view

local function call_control(control, method)
    if type(control) ~= "table" or type(control[method]) ~= "function" then
        return nil, "unavailable"
    end
    local ok, result, err = pcall(control[method])
    if not ok then return nil, "failed" end
    return result, err
end

local function valid_code(code)
    return type(code) == "string" and code:match("^%d%d%d%d$") ~= nil
end

local function error_message(err)
    local code = type(err) == "table" and err.code or nil
    if code == "E_UNSUPPORTED" then
        return "无法安全生成配对码：此设备缺少安全随机源"
    elseif code == "E_BUSY" then
        return "当前已有配对操作，请稍后重试"
    end
    return "无法完成远程配对操作"
end

local function clear_pairing_code(view)
    view.code = nil
    if view.code_label then view.code_label:set_text("配对码：未生成") end
end

local function pairing_seconds(milliseconds)
    if type(milliseconds) ~= "number" or milliseconds <= 0 then return 0 end
    return math.ceil(milliseconds / 1000)
end

local function refresh_pairing_view(view)
    if not view or view.closed or not view.control or not view.state_label then return end
    local status = call_control(view.control, "pairing_status")
    if type(status) ~= "table" then
        view.state_label:set_text("远程配对状态暂不可用")
        return
    end
    if status.available == false then
        view.pending = false
        clear_pairing_code(view)
        view.state_label:set_text("HTTP 远程控制不可用")
        return
    end
    if status.active == true then
        view.pending = true
        local seconds = pairing_seconds(status.remaining_ms)
        local attempts = type(status.attempts_left) == "number" and
            math.max(0, math.floor(status.attempts_left)) or 0
        if seconds == 0 or attempts == 0 then
            view.pending = false
            clear_pairing_code(view)
            view.state_label:set_text("配对已结束")
            return
        end
        view.state_label:set_text(string.format("剩余 %d 秒 · 剩余 %d 次尝试", seconds, attempts))
        return
    end
    if status.paired == true then
        view.pending = false
        clear_pairing_code(view)
        view.state_label:set_text("已配对，远程授权有效")
        return
    end
    if view.pending or view.code then
        clear_pairing_code(view)
        view.pending = false
        view.state_label:set_text("配对已结束")
    else
        view.state_label:set_text("尚未开始配对")
    end
end

function M.show(ui, settings, nav, control, request_exit)
    M.close()
    ui.app_layer:clean()
    local lv = ui.lvgl
    local light = settings.snapshot().theme == "light"
    local root = lv.container(ui.app_layer, {
        x = 0, y = 0, w = ui.app_width, h = ui.app_height,
        bg_color = light and "#f5f7fa" or "#101820",
        border_width = 0, pad = 16, pad_row = 10,
    })
    root:set_flex({ flow = "column", main = "start", cross = "start" })
    root:set_scroll({ dir = "ver", scrollbar = "auto" })

    local width = math.max(180, ui.app_width - 40)
    local labels = {}
    local function label(text, muted)
        local widget = lv.label(root, { text = text, w = width,
            text_color = light and (muted and "#43596a" or "#142638") or
                (muted and "#c5d5e2" or "#ffffff") })
        labels[#labels + 1] = { widget = widget, muted = muted }
        return widget
    end
    local status = lv.label(root, { text = "", w = width,
        text_color = light and "#175480" or "#9bd3ff" })
    local function message(ok, err, success)
        status:set_text(ok and success or (err and err.message or "设置失败"))
    end

    local back = lv.button(root, { text = "返回桌面", w = 160, h = 44 })
    back:on("clicked", function() nav.home() end)
    if type(request_exit) == "function" then
        local exit = lv.button(root, { text = "退出 Loom", w = 180, h = 56 })
        exit:on("clicked", function() request_exit() end)
    end

    label("Wi-Fi")
    local wifi_label = label("正在读取网络状态", true)
    local function refresh_wifi()
        local info = settings.wifi_status()
        if not info then
            wifi_label:set_text("连接设备热点后打开 http://esp-claw.local/ 配置 Wi-Fi；若无法解析，请使用设备显示的 IP。更改后重启设备。")
        elseif info.connected then
            wifi_label:set_text("已连接：" .. tostring(info.ssid or "Wi-Fi") ..
                (info.ip and "  " .. tostring(info.ip) or ""))
        else
            wifi_label:set_text("未连接；可通过 ESP-Claw Web Console 配网。")
        end
    end
    local refresh = lv.button(root, { text = "刷新网络状态", w = 180, h = 44 })
    refresh:on("clicked", refresh_wifi)
    refresh_wifi()

    label("屏幕")
    local theme = lv.button(root, { text = "切换深色 / 浅色主题", w = 240, h = 44 })
    theme:on("clicked", function()
        local next_theme = settings.snapshot().theme == "dark" and "light" or "dark"
        local ok, err = settings.set_theme(next_theme)
        if ok then
            light = next_theme == "light"
            root:set_style({ bg_color = next_theme == "light" and "#f5f7fa" or "#101820" })
            for _, entry in ipairs(labels) do
                entry.widget:set_style({ text_color = light and
                    (entry.muted and "#43596a" or "#142638") or
                    (entry.muted and "#c5d5e2" or "#ffffff") })
            end
            status:set_style({ text_color = light and "#175480" or "#9bd3ff" })
        end
        message(ok, err, ok and ("主题已设为" .. (next_theme == "dark" and "深色" or "浅色")))
    end)

    local screen = settings.snapshot()
    local brightness = label("", true)
    local function refresh_brightness()
        local current = settings.snapshot()
        brightness:set_text(current.brightness_available and
            ("亮度：" .. (current.brightness and tostring(current.brightness) .. "%" or "设备默认")) or
            "亮度：此固件尚未提供屏幕调节接口")
    end
    refresh_brightness()
    if screen.brightness_available then
        for _, delta in ipairs({ -10, 10 }) do
            local button = lv.button(root, {
                text = delta < 0 and "降低亮度" or "提高亮度", w = 160, h = 44,
            })
            button:on("clicked", function()
                local value = settings.snapshot().brightness or 50
                local ok, err = settings.set_brightness(math.max(5, math.min(100, value + delta)))
                message(ok, err, "亮度已更新")
                refresh_brightness()
            end)
        end
    end

    label("声音")
    local volume = label("", true)
    local function refresh_volume()
        local current = settings.snapshot()
        volume:set_text(current.volume_available and
            ("音量：" .. (current.volume and tostring(current.volume) .. "%" or "设备默认")) or
            "音量：此固件尚未提供共享音频调节接口")
    end
    refresh_volume()
    if screen.volume_available then
        for _, delta in ipairs({ -10, 10 }) do
            local button = lv.button(root, {
                text = delta < 0 and "降低音量" or "提高音量", w = 160, h = 44,
            })
            button:on("clicked", function()
                local value = settings.snapshot().volume or 50
                local ok, err = settings.set_volume(math.max(0, math.min(100, value + delta)))
                message(ok, err, "音量已更新")
                refresh_volume()
            end)
        end
    end

    -- HTTP pairing is deliberately opt-in: status may be inspected when the
    -- page opens, but the server and a one-time code start only on button press.
    if type(control) == "table" and type(control.begin_pairing) == "function" and
        type(control.pairing_status) == "function" and
        type(control.cancel_pairing) == "function" and
        type(control.revoke_pairing) == "function" then
        label("HTTP 远程配对")
        local code_label = lv.label(root, { text = "配对码：未生成", w = width,
            text_color = light and "#175480" or "#9bd3ff" })
        local hint_label = label("仅在点击“开始配对”后生成一次性配对码。", true)
        local pairing_state = label("", true)
        local view = {
            control = control,
            code_label = code_label,
            hint_label = hint_label,
            state_label = pairing_state,
            pending = false,
            closed = false,
            code = nil,
        }
        active_pairing_view = view

        local begin = lv.button(root, { text = "开始配对", w = 180, h = 44 })
        begin:on("clicked", function()
            if view.closed then return end
            local result, err = call_control(view.control, "begin_pairing")
            if type(result) ~= "table" or not valid_code(result.code) then
                clear_pairing_code(view)
                view.pending = false
                view.hint_label:set_text("仅在点击“开始配对”后生成一次性配对码。")
                view.state_label:set_text(error_message(err))
                return
            end
            view.code = result.code
            view.pending = true
            view.code_label:set_text("配对码：" .. view.code)
            local expires = type(result.expires_in_ms) == "number" and
                result.expires_in_ms > 0 and result.expires_in_ms or 120000
            local attempts = type(result.attempts_left) == "number" and
                math.max(0, math.floor(result.attempts_left)) or 5
            view.hint_label:set_text(string.format("配对码有效 %d 秒 · 最多 %d 次尝试",
                pairing_seconds(expires), attempts))
            view.state_label:set_text(string.format("剩余 %d 秒 · 剩余 %d 次尝试",
                pairing_seconds(expires), attempts))
        end)

        local cancel = lv.button(root, { text = "取消配对", w = 180, h = 44 })
        cancel:on("clicked", function()
            if view.closed then return end
            local cancelled, err = true, nil
            if view.pending then cancelled, err = call_control(view.control, "cancel_pairing") end
            view.pending = false
            clear_pairing_code(view)
            view.hint_label:set_text("仅在点击“开始配对”后生成一次性配对码。")
            view.state_label:set_text(cancelled and "配对已取消" or error_message(err))
        end)

        local revoke = lv.button(root, { text = "撤销远程授权", w = 200, h = 44 })
        revoke:on("clicked", function()
            if view.closed then return end
            local result, err = call_control(view.control, "revoke_pairing")
            view.pending = false
            clear_pairing_code(view)
            view.hint_label:set_text("仅在点击“开始配对”后生成一次性配对码。")
            view.state_label:set_text(result and "已撤销远程授权" or
                error_message(err))
        end)

        refresh_pairing_view(view)
    end
    return root
end

function M.tick()
    if active_pairing_view then refresh_pairing_view(active_pairing_view) end
end

function M.close()
    local view = active_pairing_view
    if not view then return true end
    view.closed = true
    if view.pending then call_control(view.control, "cancel_pairing") end
    -- Do not leave the one-time code in the old page's label or in a retained
    -- closure. Navigation calls close before disposing the screen tree.
    if view.code_label and view.code then
        pcall(view.code_label.set_text, view.code_label, "配对码：未生成")
    end
    view.code = nil
    view.pending = false
    view.control = nil
    view.code_label = nil
    view.hint_label = nil
    view.state_label = nil
    active_pairing_view = nil
    return true
end

return M
