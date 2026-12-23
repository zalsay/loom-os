-- Actual packaged validator, sandbox, navigation and UI Kit, with a fake LVGL surface.
package.path = "./?.lua"
package.loaded.storage = {join_path = function(...) return table.concat({...}, "/") end}
package.loaded.json = {}
local pkg = dofile("package.lua")
assert(require("core.app_installer").validate_package(pkg))
assert(require("core.permissions").check_foreground_manifest(pkg.manifest))
local sandbox, nav = require("core.sandbox"), require("core.navigation")
local record = {dir = "counter", manifest = pkg.manifest}
local home = false
nav.set_handler(function(action) home = action.type == "home"; return true end)
local taps, labels = {}, {}
local function ok() return true end
local function widget(parent, opts)
    return {set_scroll=ok, set_style=ok, add_flag=ok, clear_flag=ok, delete=ok,
            on=function(_,event,fn)
                assert(event == "clicked")
                taps[opts.text] = fn
                return true
            end}
end
local lv = {container=widget, button=widget, label=function(p,opts)
    labels[opts.text] = true
    return widget(p,opts)
end}
local function launch()
    local kit = require("api.ui").new_kit(lv, {}, 480, 432)
    local def = assert(sandbox.load_entry(record, assert(sandbox.build(record))))
    local ctx = assert(require("core.context").new_app(record, {}, {
        ui={kit=function() return kit end}, nav=require("api.nav").new()
    }))
    labels, taps = {}, {}
    def.on_create(ctx, {})
    assert(labels["0"] and taps.Add and taps.Home)
    return kit
end
local page = launch()
for i=1,2 do
    labels = {}
    taps.Add()
    page.step(20)
    assert(labels[tostring(i)])
end
taps.Home()
page.step(20)
nav.process_next()
assert(home)
launch()
print("PASS packaged counter: manifest, permissions, sandbox, UI Kit, 0 -> 1 -> 2, Home, reopen at 0")
