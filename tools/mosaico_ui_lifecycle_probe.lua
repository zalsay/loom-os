local probe_id = "__MOSAICO_UI_PROBE_ID__"

if not probe_id:match("^[%x][%x][%x][%x][%x][%x][%x][%x][%x][%x][%x][%x]$") then
    error("probe id was not injected")
end

local system = require("system")
local lvgl = require("lvgl")

local function emit_unsupported()
    print("MUI " .. probe_id .. " UNSUPPORTED")
end

if type(system) ~= "table" or type(system.millis) ~= "function" or
   type(lvgl) ~= "table" or type(lvgl.init) ~= "function" or
   type(lvgl.screen) ~= "function" or type(lvgl.button) ~= "function" or
   type(lvgl.label) ~= "function" or type(lvgl.process_events) ~= "function" or
   type(lvgl.deinit) ~= "function" then
    emit_unsupported()
    return
end

local initialized = lvgl.init({
    buffer_lines = 10,
    tick_ms = 5,
    task_period_ms = 10,
})

-- A false/non-true init result does not prove ownership. In particular, do
-- not deinit a runtime that may belong to another Lua script.
if initialized ~= true then
    emit_unsupported()
    return
end

local function finish(outcome, width, height)
    if lvgl.deinit() ~= true then
        error("lvgl.deinit did not return true")
    end

    if outcome == "unsupported" then
        emit_unsupported()
    else
        local verdict = outcome == "clicked" and "CLICK" or "NOCLICK"
        print("MUI " .. probe_id .. " " .. string.format("%d", width) .. "x" ..
              string.format("%d", height) ..
              " " .. verdict .. " D1")
    end
end

local screen = lvgl.screen()
if screen == nil or type(screen.get_size) ~= "function" then
    finish("unsupported")
    return
end

local width, height = screen:get_size()
local function valid_dimension(value)
    return type(value) == "number" and value > 0 and value % 1 == 0
end

if not valid_dimension(width) or not valid_dimension(height) then
    finish("unsupported")
    return
end

local button_width = math.floor(width * 0.72)
local button_height = math.max(52, math.floor(height * 0.16))
local dimensions = string.format("%d", width) .. "x" .. string.format("%d", height)
-- Keep the centered hit target above the bottom-edge swipe area, with a small
-- margin beyond the firmware's 80-pixel gesture strip.
if button_width < 80 or (height - button_height) / 2 <= 80 then
    finish("unsupported", width, height)
    return
end

local status = lvgl.label(screen, {
    text = "MUI " .. probe_id:sub(-4) .. " " .. dimensions,
    align = "top_mid",
    y = 18,
})
local button = lvgl.button(screen, {
    text = "Tap to verify",
    align = "center",
    w = button_width,
    h = button_height,
})

if status == nil or type(status.set_text) ~= "function" or
   button == nil or type(button.on) ~= "function" then
    finish("unsupported", width, height)
    return
end

local click_count = 0
local feedback_started
button:on("clicked", function()
    if click_count == 0 then
        click_count = 1
        status:set_text("Clicked")
        feedback_started = system.millis()
    end
end)

local wait_started = system.millis()
if type(wait_started) ~= "number" then
    finish("unsupported", width, height)
    return
end

-- process_events(timeout_ms) is a monotonic, bounded wait in the pinned
-- firmware. The clock check also prevents an early/cancelled event loop from
-- being misreported as a full NOCLICK result. The fixed cap is a second bound
-- if an older runtime ignores the requested timeout.
for _ = 1, 620 do
    local elapsed = system.millis() - wait_started
    if elapsed >= 30000 or click_count > 0 then
        break
    end
    local timeout_ms = math.min(50, math.max(1, math.floor(30000 - elapsed)))
    lvgl.process_events(timeout_ms)
end

local waited_ms = system.millis() - wait_started
if click_count == 0 and waited_ms < 30000 then
    error("LVGL event wait ended before the click deadline")
end

if click_count > 0 then
    if type(feedback_started) ~= "number" then
        error("click callback did not record its feedback time")
    end
    for _ = 1, 22 do
        local elapsed = system.millis() - feedback_started
        if elapsed >= 1000 then
            break
        end
        local timeout_ms = math.min(50, math.max(1, math.floor(1000 - elapsed)))
        lvgl.process_events(timeout_ms)
    end
    if system.millis() - feedback_started < 1000 then
        error("LVGL feedback wait ended early")
    end
end

finish(click_count > 0 and "clicked" or "no-click", width, height)
