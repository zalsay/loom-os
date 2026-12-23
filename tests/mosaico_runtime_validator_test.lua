-- Execute the rendered compile/require validator with fully in-memory device APIs.
-- This test never writes files and never invokes device, LVGL, or UI initialization.

local template_file = assert(io.open("tools/mosaico_runtime_validate.lua", "rb"))
local template = template_file:read("*a")
template_file:close()

local nonce = "0123456789ab"
local root = "/nand/inbox/r_" .. nonce
local file_paths = {
    "main.lua",
    "bootstrap.lua",
    "provision/install_initial.lua",
    "core/ui_runtime.lua",
}
local module_names = { "core.ui_runtime" }

local function lua_quote(value)
    return string.format("%q", value)
end

local function list_literal(values)
    local quoted = {}
    for index, value in ipairs(values) do quoted[index] = lua_quote(value) end
    return "{" .. table.concat(quoted, ",") .. "}"
end

local function replace_once(source, token, replacement)
    local first, last = source:find(token, 1, true)
    assert(first, "missing template token " .. token)
    assert(not source:find(token, last + 1, true), "duplicate template token " .. token)
    return source:sub(1, first - 1) .. replacement .. source:sub(last + 1)
end

local rendered = template
rendered = replace_once(rendered, "__MOSAICO_NONCE__", lua_quote(nonce))
rendered = replace_once(rendered, "__MOSAICO_RUNTIME_ROOT__", lua_quote(root))
rendered = replace_once(rendered, "__MOSAICO_FILES__", list_literal(file_paths))
rendered = replace_once(rendered, "__MOSAICO_MODULES__", list_literal(module_names))
assert(not rendered:find("__MOSAICO_[A-Z_]+__"), "unresolved validator placeholder")

local function run_case(options)
    options = options or {}
    local memory_files, executed_chunks, loaded_modules = {}, {}, {}
    local forbidden = { ui_init = 0, ui_shutdown = 0, lvgl_init = 0, touch_registered = 0 }
    local prior_runtime = { prior = true }
    local prior_api = { prior = true }
    local prior_external = { prior = true }
    local package_stub = {
        path = "prior/?.lua;prior/?/init.lua",
        loaded = {
            ["core.ui_runtime"] = prior_runtime,
            ["api.keep"] = prior_api,
            ["third.party"] = prior_external,
        },
    }
    local original_path = package_stub.path

    local storage_stub = {
        exists = function(path) return memory_files[path] ~= nil end,
        write_file = function(path, value)
            if memory_files[path] ~= nil then return false, "already exists" end
            memory_files[path] = value
            return true
        end,
    }
    local json_stub = { encode = function(value) return value end }
    local lvgl_stub = {
        init = function() forbidden.lvgl_init = forbidden.lvgl_init + 1; return true end,
    }
    local ui_stub = {
        init = function() forbidden.ui_init = forbidden.ui_init + 1; return true end,
        shutdown = function() forbidden.ui_shutdown = forbidden.ui_shutdown + 1; return true end,
    }
    local touch_stub
    if options.touch ~= "missing" then
        touch_stub = {}
        if options.touch ~= "incomplete" then
            touch_stub.is_available = function()
                if options.touch == "throw" then error("availability query failed") end
                if options.touch == "nil" then return nil, "unknown" end
                if options.touch == "false" then return false end
                return true
            end
        end
        touch_stub.is_registered = function()
            forbidden.touch_registered = forbidden.touch_registered + 1
            return true
        end
    end

    local env = setmetatable({
        package = package_stub,
        storage = storage_stub,
        json = json_stub,
        loadfile = function(path, mode, chunk_env)
            assert(mode == "t" and type(chunk_env) == "table", "validator must syntax-load in an empty environment")
            local relative = path:sub(#root + 2)
            if options.syntax_failure == relative then return nil, "synthetic syntax error" end
            return function() executed_chunks[relative] = true end
        end,
        require = function(name)
            if package_stub.loaded[name] ~= nil then return package_stub.loaded[name] end
            if name == "storage" then package_stub.loaded[name] = storage_stub; return storage_stub end
            if name == "json" then package_stub.loaded[name] = json_stub; return json_stub end
            if name == "lvgl" then package_stub.loaded[name] = lvgl_stub; return lvgl_stub end
            if name == "loom_touch" then
                if options.touch == "missing" then error("module 'loom_touch' not found") end
                package_stub.loaded[name] = touch_stub
                return touch_stub
            end
            if name == "core.ui_runtime" then
                if options.require_failure == name then error("synthetic module load error") end
                package_stub.loaded[name] = ui_stub
                loaded_modules[#loaded_modules + 1] = name
                return ui_stub
            end
            error("unexpected module require: " .. tostring(name))
        end,
    }, { __index = _G })

    local chunk, compile_error = load(rendered, "@rendered-mosaico-runtime-validator", "t", env)
    assert(chunk, compile_error)
    chunk()

    local report = memory_files[root .. "/result.json"]
    local started = memory_files[root .. "/started.json"]
    assert(type(report) == "table", "validator did not write result report")
    assert(type(started) == "table" and started.boot_started == false, "started report must remain non-booting")
    assert(report.nonce == nonce and report.runtime_root == root and report.source_root == root)
    assert(report.validator_path == root .. "/v.lua")
    assert(report.status == "COMPILE_REQUIRE_ONLY")
    assert(report.marker == "LOOM " .. nonce .. " COMPILE_REQUIRE_ONLY")
    assert(report.boot_started == false)
    assert(report.lvgl_initialized == false and report.indev_registered == false and report.touch_function_tested == false)
    assert(report.ui_gate.lvgl_initialized == false and report.ui_gate.indev_registered == false)
    assert(report.ui_gate.touch_function_tested == false)
    assert(report.files_count == #file_paths and #report.syntax == #file_paths)
    assert(#report.requires == #module_names)
    assert(report.syntax[1].path == "main.lua" and report.syntax[2].path == "bootstrap.lua")
    assert(report.syntax[3].path == "provision/install_initial.lua")
    assert(next(executed_chunks) == nil, "compile-only source chunk was executed")
    assert(forbidden.ui_init == 0 and forbidden.ui_shutdown == 0, "UI lifecycle was invoked")
    assert(forbidden.lvgl_init == 0 and forbidden.touch_registered == 0, "LVGL or indev registration was queried")
    assert(package_stub.path == original_path, "package.path was not restored")
    assert(package_stub.loaded["core.ui_runtime"] == prior_runtime)
    assert(package_stub.loaded["api.keep"] == prior_api)
    assert(package_stub.loaded["third.party"] == prior_external)
    assert(package_stub.loaded["core.unloaded"] == nil)

    if options.syntax_failure then
        assert(report.compile_ok == false)
        assert(report.syntax[1].ok == (options.syntax_failure ~= "main.lua"))
    else
        assert(report.compile_ok == true)
        for _, item in ipairs(report.syntax) do assert(item.ok == true) end
    end
    if options.require_failure then
        assert(report.require_ok == false and report.requires[1].ok == false)
    else
        assert(report.require_ok == true and report.requires[1].ok == true)
    end

    if options.touch == "true" then
        assert(report.ui_gate.code == "READY_FOR_SEPARATE_UI_TEST")
        assert(report.ui_gate.touch_availability == "available")
    elseif options.touch == "false" then
        assert(report.ui_gate.code == "BLOCKED")
        assert(report.ui_gate.touch_availability == "unavailable")
    else
        assert(report.ui_gate.code == "BLOCKED")
        assert(report.ui_gate.touch_availability == "unknown")
    end
    return report
end

for _, state in ipairs({ "true", "false", "nil", "throw", "missing", "incomplete" }) do
    run_case({ touch = state })
end

local syntax_failure = run_case({ touch = "true", syntax_failure = "main.lua" })
assert(syntax_failure.syntax[1].ok == false and syntax_failure.compile_ok == false)
assert(syntax_failure.require_ok == true, "syntax failure must not suppress module require checks")

local require_failure = run_case({ touch = "true", require_failure = "core.ui_runtime" })
assert(require_failure.syntax[1].ok == true and require_failure.compile_ok == true)
assert(require_failure.require_ok == false, "module require failure must be reported")

print("mosaico runtime validator dynamic contract passed")
