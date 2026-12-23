-- Loom OS ui/launcher.lua
-- App library for Loom Runtime and a compact grid for standalone simulators.

local M = {}
local current_root = nil

-- Runtime view. The small standalone simulator still uses the grid below
-- when it has no package manager or DATA mount.
local function library(ui, nav, apps, exit_to_idea, voice)
    local view = require("api.ui").new_kit(ui.lvgl, ui.app_layer, ui.app_width, ui.app_height)
    local home, details, catalog
    local function action(label, callback, primary)
        return {label = label, onPress = callback, primary = primary}
    end
    local function short(text)
        if not utf8.len(text) then return "App" end
        local cut = utf8.offset(text, 11)
        return cut and cut <= #text and text:sub(1, cut - 1) .. "..." or text
    end
    local function failure(err)
        view.dialog {title = "App error", detail = err.code or "E_IO", note = "Check local storage."}
    end
    local function pages(title, items, select_item, back)
        local page, count = 1, math.max(1, math.ceil(#items / 3))
        local function draw()
            local rows = {}
            for i = (page - 1) * 3 + 1, math.min(page * 3, #items) do
                local item = items[i]
                local name = short((item.manifest or item).name)
                rows[#rows + 1] = {label = name, onPress = function() select_item(item) end}
            end
            local actions = {action("Back", back)}
            if count > 1 then
                actions[2] = action("Next", function() page = page % count + 1; draw() end)
            end
            view.show {title = title, badge = page .. "/" .. count, rows = rows, actions = actions}
        end
        draw()
    end
    local function confirm(record)
        view.show {title = "Uninstall?", card = {title = short(record.manifest.name),
            detail = "Deletes this app, its data", note = "and local logs."},
            actions = {action("Cancel", function() details(record) end), action("Uninstall", function()
                if apps.get(record.id) ~= record then return home() end
                local result, err = apps.uninstall(record.id)
                if not result then return failure(err) end
                home()
            end, true)}}
    end
    details = function(record)
        local actions = {action("Back", home)}
        if record.managed and not record.pending_update then
            actions[2] = action("Uninstall", function() confirm(record) end)
        end
        view.show {title = "App details", card = {title = short(record.manifest.name),
            detail = "Version " .. record.manifest.version,
            action = action("Open", function() nav.open(record.id) end, true)}, actions = actions}
    end
    catalog = function()
        local items, err = apps.available()
        if not items then return failure(err) end
        if #items == 0 then
            return view.dialog {title = "Local apps", detail = "No new apps available."}
        end
        pages("Local apps", items, function(item)
            view.show {title = "Install app", card = {title = short(item.name),
                detail = "Version " .. item.version, note = "Uses Loom App defaults."},
                actions = {action("Cancel", catalog), action("Install", function()
                    local result, install_err = apps.install_local(item.id, item)
                    if not result then return failure(install_err) end
                    home()
                end, true)}}
        end, home)
    end
    local function idea_settings()
        view.show {title = "Settings", rows = {
            {label = "Page motion", enabled = view.motion(), onChange = view.motion},
            {label = "Exit to IDEA Home", onPress = exit_to_idea},
        }, actions = {action("Back", home)}}
    end
    local observing = false
    local state = "idle"
    local messages = {
        preparing = "Opening microphone...",
        recording = "Tap Send to stop early.",
        sending = "Waiting for the cloud...",
        sent = "Voice received.",
        failed = "Voice turn did not finish.",
        setup = "Voice is not configured.",
        busy = "Previous turn still ending.",
        microphone = "Microphone unavailable.",
        empty = "No audio captured.",
        network = "Wi-Fi or cloud unavailable.",
        refused = "Cloud rejected this turn.",
        continuation = "Device tool not run.",
    }
    local function voice_show(next_state)
        state = next_state
        local can_cancel = state == "preparing" or state == "recording"
        local actions = {action(can_cancel and "Cancel" or "Back", function()
            if observing then voice.cancel() end
            observing = false
            home()
        end)}
        if state == "recording" then
            actions[2] = action("Send", voice.finish, true)
        end
        view.show {title = state == "recording" and "Recording" or "Voice",
            card = {title = state == "recording" and "Listening" or "ESP-Claw",
                detail = messages[state],
                note = state == "recording" and "Auto-send at 8 seconds."
                    or state == "sending" and "Audio may already be sent."
                    or state == "continuation" and "Audio reached the cloud."},
            actions = actions}
    end
    local function start_voice()
        if not voice then return voice_show("setup") end
        local ok, reason = voice.start()
        observing = ok == true
        voice_show(ok and "preparing" or messages[reason] and reason or "failed")
    end

    home = function()
        local records = apps.list()
        local actions = {action("Voice", start_voice), action("Install", catalog)}
        local card
        if #records == 0 then
            card = {title = "Your apps", detail = "No apps installed yet."}
        elseif #records == 1 then
            local record = records[1]
            card = {title = short(record.manifest.name), detail = "Version " .. record.manifest.version,
                action = action("Open", function() nav.open(record.id) end, true)}
            actions[2] = action("Manage", function()
                local rows = {{label = "Install apps", onPress = catalog}}
                if record.managed and not record.pending_update then
                    rows[2] = {label = "Uninstall " .. short(record.manifest.name),
                        onPress = function() confirm(record) end}
                end
                view.show {title = "Manage", rows = rows, actions = {action("Back", home)}}
            end)
        else
            card = {title = "Your apps", detail = #records .. " installed",
                action = action("View apps", function() pages("Your apps", records, details, home) end, true)}
        end
        view.show {title = "Loom", header_action = action("Settings", exit_to_idea and idea_settings or nav.settings),
            card = card, actions = actions}
    end
    local step = view.step
    function view.step(ms)
        local pending = step(ms)
        if observing then
            local next_state = voice.status()
            if next_state ~= state and messages[next_state] then voice_show(next_state) end
        end
        return pending
    end
    function view.close()
        if observing then voice.cancel() end
        observing = false
    end
    home()
    return view
end

function M.show(ui_state, app_records, nav, apps, exit_to_idea, voice)
    ui_state.app_layer:clean()
    if apps then
        current_root = ui_state.app_layer
        return library(ui_state, nav, apps, exit_to_idea, voice)
    end

    local lv = ui_state.lvgl
    local root = lv.container(ui_state.app_layer, {
        x = 0,
        y = 0,
        w = ui_state.app_width,
        h = ui_state.app_height,
        bg_opa = 0,
        border_width = 0,
        pad = 12,
        pad_row = 10,
        pad_column = 10,
    })
    root:set_flex({
        flow = "row_wrap",
        main = "start",
        cross = "start",
        track = "start",
    })
    root:set_scroll({ dir = "ver", scrollbar = "auto" })

    local settings_button = lv.button(root, {
        text = "设置", w = 138, h = 78,
        bg_color = "#286aa7", text_color = "#ffffff", radius = 12,
    })
    settings_button:on("clicked", function() nav.settings() end)

    for _, record in ipairs(app_records or {}) do
        if record.enabled and record.manifest then
            local button = lv.button(root, {
                text = record.manifest.name,
                w = 138,
                h = 78,
                bg_color = "#26323d",
                text_color = "#ffffff",
                radius = 12,
            })
            button:on("clicked", function()
                nav.open(record.id)
            end)
        end
    end

    if #(app_records or {}) == 0 then
        lv.label(root, {
            text = "No apps installed",
            align = "center",
            text_color = "#c7d0d9",
        })
    end

    current_root = root
    return root
end

function M.root()
    return current_root
end

return M
