-- On-device acceptance: no I/O until a person starts a specific check.
local labels = { "LVGL", "IMU", "Microphone", "HTTPS", "GPIO input", "External I2C" }
local descriptions = {
    "Check display and touch.", "Read the board sensor.", "Reads 40 ms; no recording saved.",
    "Sends one HTTPS GET.", "Read a wired input pin.", "Read one fixture ID byte.",
}

local function integer(n, lo, hi)
    return type(n) == "number" and n >= lo and n <= hi and n % 1 == 0
end

local function bounded_https(s)
    return type(s) == "string" and #s <= 512 and not s:find("[%s%c]")
        and s:match("^https://([^/%?#]+)") ~= nil
end

local function axes(v)
    return type(v) == "table" and integer(v.x, -32768, 32767)
        and integer(v.y, -32768, 32767) and integer(v.z, -32768, 32767)
end

local stop
return {
    on_create = function(ctx, args)
        args = type(args) == "table" and args or {}
        local kit, page, selected = ctx.ui.kit(), 1, nil
        local alive, pending = true, nil
        local seen_gpio = {}
        local results = {}
        local show_list, show_detail

        stop = function()
            alive = false
            if pending then ctx.network.cancel(pending); pending = nil end
        end

        local function report(i, state, detail, note)
            if not alive then return end
            results[i] = { state = state, detail = detail, note = note }
            if selected then
                if selected == i then show_detail(i) end
            else
                show_list()
            end
        end

        local function failure(i, err)
            local code = type(err) == "table" and err.code or "E_IO"
            if code == "E_UNSUPPORTED" or code == "E_NOT_FOUND" then
                report(i, "SKIP", "Unavailable on this host.", code)
            else
                report(i, "FAIL", "Check did not finish.", code)
            end
        end

        local checks = {}
        checks[1] = function()
            report(1, "PASS", "Touch action reached Loom.", "Check this card is readable.")
        end
        checks[2] = function()
            local result, err = ctx.sensor.read("imu")
            if not result then return failure(2, err) end
            if result.unit ~= "raw_counts" or not axes(result.accel) or not axes(result.gyro) then
                return failure(2)
            end
            local a, g = result.accel, result.gyro
            report(2, "PASS", ("A %d/%d/%d"):format(a.x, a.y, a.z),
                ("G %d/%d/%d"):format(g.x, g.y, g.z))
        end
        checks[3] = function()
            local input, err = ctx.mic.open()
            if not input then return failure(3, err) end
            -- Release the subscriber before processing or displaying the sample.
            local ok, pcm, read_err = pcall(input.read, input, 640)
            local closed, close_err = input:close()
            if not closed then return failure(3, close_err) end
            if not ok or type(pcm) ~= "string" or #pcm ~= 1280 then return failure(3, read_err) end
            local peak = 0
            for i = 1, #pcm, 2 do
                local lo, hi = pcm:byte(i, i + 1)
                local n = lo + hi * 256
                if n >= 32768 then n = n - 65536 end
                peak = math.max(peak, math.abs(n))
            end
            if peak == 0 then return report(3, "CHECK", "No signal in sample.", "Try while making a sound.") end
            report(3, "PASS", "640 frames, peak " .. peak, "Sample not saved or sent.")
        end
        checks[4] = function()
            if not bounded_https(args.https_url) then
                return report(4, "SKIP", "No HTTPS target set.", "Set https_url when opening.")
            end
            if pending then return end
            local id, err = ctx.network.get(args.https_url, function(response, why)
                if not alive or not pending then return end
                pending = nil
                if not response then return failure(4, why) end
                local status = response.status
                if not integer(status, 100, 599) then return failure(4) end
                if status >= 200 and status < 300 then
                    report(4, "PASS", "HTTPS " .. status, "Response body discarded.")
                else
                    report(4, "FAIL", "HTTPS " .. status, "Endpoint did not return 2xx.")
                end
            end)
            if not id then return failure(4, err) end
            pending = id
            report(4, "WAIT", "Waiting for HTTPS.")
        end
        checks[5] = function()
            if not integer(args.gpio_pin, 0, 63) then
                return report(5, "SKIP", "No input fixture set.", "Set gpio_pin when opening.")
            end
            local input, err = ctx.gpio.open(args.gpio_pin, "input")
            if not input then return failure(5, err) end
            local ok, level, read_err = pcall(input.read, input)
            local closed, close_err = input:close()
            if not closed then return failure(5, close_err) end
            if not ok or (level ~= 0 and level ~= 1) then return failure(5, read_err) end
            seen_gpio[level] = true
            if seen_gpio[0] and seen_gpio[1] then
                return report(5, "PASS", "Observed LOW and HIGH.", "Latest: " .. tostring(level))
            end
            report(5, "CHECK", "Observed " .. (level == 0 and "LOW." or "HIGH."), "Switch fixture, then retest.")
        end
        checks[6] = function()
            local p = args.i2c
            if type(p) ~= "table" or not integer(p.sda, 0, 63) or not integer(p.scl, 0, 63)
                or p.sda == p.scl or not integer(p.address, 0x08, 0x77)
                or (p.reg ~= nil and not integer(p.reg, 0, 254)) or not integer(p.expected, 0, 255) then
                return report(6, "SKIP", "No I2C fixture set.", "Set i2c when opening.")
            end
            local bytes, err = ctx.i2c.transfer {
                sda = p.sda, scl = p.scl, address = p.address, reg = p.reg, read = 1,
            }
            if type(bytes) ~= "string" or #bytes ~= 1 then return failure(6, err) end
            local actual = bytes:byte(1)
            report(6, actual == p.expected and "PASS" or "FAIL",
                ("Read 0x%02X, expected 0x%02X"):format(actual, p.expected), "No payload written.")
        end

        local function action(label, fn, primary)
            return { label = label, onPress = fn, primary = primary }
        end
        show_list = function()
            selected = nil
            local rows = {}
            for i = page * 3 - 2, page * 3 do
                rows[#rows + 1] = { label = labels[i], value = results[i] and results[i].state or "-",
                    onPress = function() show_detail(i) end }
            end
            kit.show { title = "HW Check", badge = page .. "/2", rows = rows, actions = {
                action("Loom Home", ctx.nav.home),
                action(page == 1 and "Next" or "Previous", function() page = 3 - page; show_list() end),
            } }
        end
        show_detail = function(i)
            selected = i
            local r = results[i]
            local actions = { action("Back", show_list) }
            if not r or r.state ~= "WAIT" then
                actions[2] = action(i == 3 and "Read 40 ms" or "Run check", function()
                    local ok = pcall(checks[i])
                    if not ok then failure(i) end
                end, true)
            end
            kit.show { title = labels[i], badge = r and r.state or nil,
                card = { title = r and r.state or "Ready",
                    detail = r and r.detail or descriptions[i], note = r and r.note or nil },
                actions = actions }
        end
        show_list()
    end,
    on_pause = function() if stop then stop(); stop = nil end end,
}
