local assets, work = table.unpack(arg)
package.path, package.cpath = assets .. "/?.lua", ""
local lv, now = preview_lvgl, 0
local function yes() return true end
package.loaded.lvgl, package.loaded.gpio, package.loaded.board_manager = lv, {}, {}
package.loaded.loom_touch = {is_registered = yes, is_available = yes}
lv.deinit = yes
local owner = {EXIT = 1, CLOSING = 2, ADMITTED = 3, READY = 4}
owner.monotonic_ms = function() return now end
owner.take = function() return 0 end
local closed = false
owner.publish = function(state) if state == owner.CLOSING then closed = true end end

local starts, finishes, cancels = 0, 0, 0
local state, start_error = "idle", nil
local voice = {
    start = function()
        starts = starts + 1
        if start_error then return false, start_error end
        state = "preparing"
        return true
    end,
    status = function() return state end,
    finish = function()
        assert(state == "recording")
        finishes = finishes + 1
        state = "sending"
    end,
    cancel = function()
        cancels = cancels + 1
        state = "idle"
    end,
}
local function snap(name) lv.capture(work .. "/" .. name .. ".ppm") end
local function tap(x, y) lv.click(x, y); coroutine.yield() end
local scenario = coroutine.create(function()
    snap("01-home")
    tap(421, 61) -- top-right gear
    snap("02-settings")
    assert(starts == 0)
    tap(240, 390)
    snap("03-home-return")
    -- Install still opens the existing local install catalog.
    tap(345, 390)
    snap("04-install")
    tap(150, 205)
    snap("05-install-details")
    tap(130, 390)
    tap(240, 390)
    assert(starts == 0)
    -- Opening Voice starts the native provider without an extra tap.
    tap(130, 390)
    assert(starts == 1 and state == "preparing")
    snap("06-preparing")
    state = "recording"; coroutine.yield()
    snap("07-recording")
    tap(345, 390)
    assert(finishes == 1 and state == "sending")
    snap("08-sending")
    state = "sent"; coroutine.yield()
    snap("09-sent")
    tap(240, 390)
    tap(130, 390)
    state = "recording"; coroutine.yield()
    tap(130, 390) -- Cancel must not call finish.
    assert(state == "idle" and finishes == 1 and cancels == 2)
    snap("10-cancelled")
    -- If a previous worker is still ending, never show its recording state.
    start_error, state = "busy", "recording"
    tap(130, 390)
    snap("11-busy")
    tap(240, 390)
    assert(cancels == 2 and finishes == 1)
    tap(421, 61)
    tap(180, 258) -- Existing exit-to-IDEA action.
    error("Settings did not exit to IDEA")
end)

function lv.process_events(ms)
    if ms == 0 then return true end
    assert(ms == 20 and now < 3000)
    now = now + ms
    lv.tick(ms)
    local ok, err = coroutine.resume(scenario)
    if not ok then error(debug.traceback(scenario, tostring(err))) end
    return true
end
local run = assert(loadfile(assets .. "/main.lua"))({idea_owner = owner, idea_voice = voice})
assert(run() == "user_exit" and closed)
print("PASS native LVGL gear / settings / install / voice / send / cancel / busy / IDEA exit")
