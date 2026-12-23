-- Loom OS core/board.lua
local errors = require("core.errors")


local M = {}
local current_adapter, current_info
local KNOWN = { mosaico = "boards.mosaico" }

local function board_info()
    local ok, manager = pcall(require, "board_manager")
    if not ok or type(manager) ~= "table" or type(manager.get_board_info) ~= "function" then
        return { name = "ESP-Mosaico", chip = "ESP32-S31", version = "CoreBoard V1.0" }
    end
    local got, info = pcall(manager.get_board_info)
    return got and type(info) == "table" and info or {
        name = "ESP-Mosaico", chip = "ESP32-S31", version = "CoreBoard V1.0"
    }
end


function M.load(id)
    local module_name = KNOWN[id]
    if not module_name then
        return nil, errors.new("E_NOT_FOUND", "unknown Loom OS board adapter", {board=id})
    end
    local ok, adapter = pcall(require, module_name)
    if not ok then
        return nil, errors.new("E_LOAD", "failed to load board adapter", {
            board=id, cause=tostring(adapter)
        })
    end
    local info = board_info()
    current_adapter, current_info = adapter, info
    return adapter, info
end


function M.detect()
    local ok, manager = pcall(require, "board_manager")
    if not ok or type(manager) ~= "table" or type(manager.get_board_info) ~= "function" then
        return nil, errors.new("E_UNSUPPORTED", "board detection is unavailable")
    end
    local got, info = pcall(manager.get_board_info)
    if not got or type(info) ~= "table" then
        return nil, errors.new("E_IO", "board_manager.get_board_info() failed", {
            cause=tostring(info)
        })
    end
    for id, module_name in pairs(KNOWN) do
        local loaded, adapter = pcall(require, module_name)
        if loaded and type(adapter) == "table" and type(adapter.matches) == "function" then
            local mok, result = pcall(adapter.matches, info)
            if mok and result == true then
                current_adapter, current_info = adapter, info
                return adapter, info, id
            end
        end
    end
    return nil, errors.new("E_UNSUPPORTED", "no Loom OS board adapter matched current board", {
        name=info.name, chip=info.chip, version=info.version
    })
end


function M.current()
    return current_adapter, current_info
end


return M
