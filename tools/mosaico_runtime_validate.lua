-- Fixed-input validation entry template. Compile/require only; never boot or install.
-- Replaced exactly once by mosaico_runtime_stage.mjs before upload.
local NONCE = __MOSAICO_NONCE__
local ROOT = __MOSAICO_RUNTIME_ROOT__
local FILES = __MOSAICO_FILES__
local MODULES = __MOSAICO_MODULES__
local RESULT = ROOT .. "/result.json"
local STARTED = ROOT .. "/started.json"
local storage_api = require("storage")
local json = require("json")

local function err_text(value)
    if type(value) == "table" then return tostring(value.message or value.code or value) end
    return tostring(value)
end

local function write_new(path, value)
    if storage_api.exists(path) then return nil, "refusing existing report: " .. path end
    local ok, encoded = pcall(json.encode, value)
    if not ok then return nil, "json encode failed: " .. tostring(encoded) end
    local wrote, result, detail = pcall(storage_api.write_file, path, encoded)
    if not wrote then return nil, tostring(result) end
    if result ~= true then return nil, tostring(detail or "storage.write_file did not return true") end
    return true
end

local report = {
    nonce = NONCE, source_root = ROOT, runtime_root = ROOT,
    validator_path = ROOT .. "/v.lua", files_count = #FILES,
    syntax = {}, requires = {}, boot_started = false, status = "COMPILE_REQUIRE_ONLY",
    lvgl_initialized = false, indev_registered = false, touch_function_tested = false,
}
local started_ok, started_err = write_new(STARTED, {
    nonce = NONCE, phase = "started", boot_started = false,
})
if not started_ok then error(started_err) end

for _, relative in ipairs(FILES) do
    local chunk, compile_err = loadfile(ROOT .. "/" .. relative, "t", {})
    local item = { path = relative, ok = chunk ~= nil }
    if not chunk then item.error = tostring(compile_err) end
    report.syntax[#report.syntax + 1] = item
end

local old_path = package.path
local saved = {}
local function in_runtime_namespace(name)
    return name:match("^core%.") or name:match("^api%.") or name:match("^ui%.")
        or name:match("^boards%.") or name:match("^system%.") or name:match("^update%.")
end
for name, value in pairs(package.loaded) do
    if in_runtime_namespace(name) then saved[name] = value; package.loaded[name] = nil end
end
package.path = ROOT .. "/?.lua;" .. ROOT .. "/?/init.lua;" .. old_path

for _, module_name in ipairs(MODULES) do
    local ok, value = pcall(require, module_name)
    local item = { module = module_name, ok = ok }
    if not ok then item.error = err_text(value) end
    report.requires[#report.requires + 1] = item
end

local ui_code = "BLOCKED"
local ui_message = "firmware touch status API is unavailable"
local touch_availability = "unknown"
local touch_ok, touch = pcall(require, "loom_touch")
if not touch_ok then
    ui_message = "firmware touch status API is unavailable: " .. err_text(touch)
elseif type(touch) ~= "table" or type(touch.is_available) ~= "function" then
    ui_message = "firmware touch availability API is incomplete"
else
    local available_ok, available, detail = pcall(touch.is_available)
    if not available_ok then
        ui_message = "firmware touch availability query failed: " .. err_text(available)
    elseif available == true then
        ui_code = "READY_FOR_SEPARATE_UI_TEST"
        touch_availability = "available"
        ui_message = "touch handle is present; LVGL, indev registration, and touch behavior were not tested"
    elseif available == false then
        touch_availability = "unavailable"
        ui_message = "touch handle is unavailable"
    else
        ui_message = "touch availability is unknown: " .. err_text(detail)
    end
end
report.ui_gate = {
    code = ui_code, message = ui_message, touch_availability = touch_availability,
    lvgl_initialized = false, indev_registered = false, touch_function_tested = false,
}

for name in pairs(package.loaded) do
    if in_runtime_namespace(name) then package.loaded[name] = nil end
end
for name, value in pairs(saved) do package.loaded[name] = value end
package.path = old_path

local compile_ok = #report.syntax == #FILES
for _, item in ipairs(report.syntax) do if not item.ok then compile_ok = false end end
local require_ok = #report.requires == #MODULES
for _, item in ipairs(report.requires) do if not item.ok then require_ok = false end end
report.compile_ok, report.require_ok = compile_ok, require_ok
report.status = "COMPILE_REQUIRE_ONLY"
report.marker = "LOOM " .. NONCE .. " COMPILE_REQUIRE_ONLY"
local result_ok, result_err = write_new(RESULT, report)
if not result_ok then error(result_err) end
print(report.marker)
