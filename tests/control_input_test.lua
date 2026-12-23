package.path = "./?.lua;./?/init.lua;" .. package.path
local ui = { width = 480, height = 480 }
package.preload["core.ui_runtime"] = function() return { state = function() return ui end } end
local native, taps = {}, {}
package.preload.loom_touch = function() return native end
local control = require("core.control_modules")
local function denied(params, code)
    local before = #taps
    local result, err = control.dispatch("input", "tap", params)
    assert(result == nil and err.code == code)
    assert(#taps == before, "invalid/unavailable request must not inject")
end
assert(not control.dispatch("input", "status", {}).available)
denied({ x = 1, y = 1 }, "E_UNSUPPORTED")
native.is_available = function() return true end
native.is_registered = function() return true end
native.tap = function(x, y, hold)
    taps[#taps + 1] = { x, y, hold }; return true
end
assert(control.dispatch("input", "status", {}).available)
for _, p in ipairs({ { x = -1, y = 0 }, { x = 480, y = 0 }, { x = 0, y = 480 },
    { x = 1.5, y = 1 }, { x = 0/0, y = 1 }, { x = math.huge, y = 1 },
    { x = "1", y = 1 }, { x = 1 }, { x = 1, y = 1, hold_ms = 15 },
    { x = 1, y = 1, hold_ms = 251 }, { x = 1, y = 1, hold_ms = false },
    { x = 1, y = 1, eval = "no" }, { x = 1, y = 1, repeat_count = 2 } }) do
    denied(p, "E_INVALID_ARG")
end
local result = assert(control.dispatch("input", "tap", { x = 0, y = 479 }))
assert(result.accepted and result.completion == "injected_not_verified")
assert(taps[1][1] == 0 and taps[1][2] == 479 and taps[1][3] == 32)
assert(control.dispatch("input", "tap", { x = 479, y = 0, hold_ms = 250 }))
assert(taps[2][3] == 250)
native.is_registered = function() return nil, "unknown" end
denied({ x = 1, y = 1 }, "E_UNSUPPORTED")
native.is_registered = function() error("probe failed") end
denied({ x = 1, y = 1 }, "E_UNSUPPORTED")
native.is_registered = function() return true end
ui = nil
denied({ x = 1, y = 1 }, "E_UNSUPPORTED")
ui = { width = 320, height = 240 }
denied({ x = 320, y = 0 }, "E_INVALID_ARG")
native.tap = function() return nil, "hardware failure" end
denied({ x = 1, y = 1 }, "E_IO")
native.tap = function() error("native failure") end
denied({ x = 1, y = 1 }, "E_IO")
assert(#taps == 2)
print("control_input_test: PASS")
